"""Check the actual QCOW2 in a disposable QEMU snapshot with no network."""
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

CHECK = """
set -e
. /usr/lib/os-release
test "$ID" = tuxphone
test "$VARIANT_ID" = qemu
test -x /usr/bin/startplasmamobile
test -s /usr/share/wayland-sessions/plasma-mobile.desktop
test -x /usr/bin/plasma-keyboard
test -x /usr/bin/plasma-discover
test -x /usr/bin/updatectl
test -S /run/tuxphone-account
test "$(systemctl is-enabled plasma-mobile.service)" = masked || exit 16
test -f /usr/lib/tuxphone/Welcome.qml
test -s /usr/lib/udev/hwdb.bin || exit 13
mountpoint -q /home || exit 14
probe=$(mktemp /home/.tuxphone-check.XXXXXX) || exit 14
rm -f "$probe"
if systemctl is-active --quiet emergency.target; then exit 15; fi
test -c /dev/dri/card0 || test -c /dev/dri/card1 || exit 10
systemctl is-active --quiet greetd.service || exit 11
test -f "/run/user/$(id -u _greetd)/tuxphone-visible" || exit 12
pgrep -x kwin_wayland >/dev/null || exit 12
"""


def call(stream, name, **args):
    request = {"execute": name, "arguments": args, "id": time.monotonic_ns()}
    stream.write(json.dumps(request).encode() + b"\n")
    stream.flush()
    while True:
        line = stream.readline()
        if not line:
            raise ConnectionError("guest agent disconnected")
        reply = json.loads(line)
        if reply.get("id") == request["id"]:
            break
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply["return"]


def report(stream, script):
    pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", script],
               **{"capture-output": True})["pid"]
    for _ in range(30):
        result = call(stream, "guest-exec-status", pid=pid)
        if result["exited"]:
            for key in ("out-data", "err-data"):
                print(base64.b64decode(result.get(key, "")).decode(errors="replace"), flush=True)
            return
        time.sleep(1)


def ready(path, diagnose=False):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(20)
        sock.connect(path)
        with sock.makefile("rwb") as stream:
            pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", CHECK])["pid"]
            for _ in range(20):
                result = call(stream, "guest-exec-status", pid=pid)
                if result["exited"]:
                    code = result.get("exitcode")
                    if code == 0:
                        report(stream, """
                        systemd-analyze critical-chain home.mount
                        systemd-analyze blame | head -15
                        systemctl --failed --no-pager
                        findmnt -n -o SOURCE,FSTYPE,TARGET /home
                        """)
                        return True
                    if code in (13, 15, 16):
                        raise SystemExit({13: "Missing prebuilt hardware database",
                                          15: "Guest entered emergency mode",
                                          16: "Direct Plasma login service is not masked"}[code])
                    if diagnose:
                        report(stream, """
                        systemctl --no-pager --failed
                        systemctl --no-pager status greetd.service home.mount plasma-mobile.service
                        journalctl -b -u greetd.service -n 25 --no-pager
                        tail -n 60 /var/lib/greetd/greeter.log
                        journalctl -b --no-pager | grep -Ei "greeter|session-c[0-9]|kwin|greetd|signal|segfault|denied|killed process" | tail -40
                        ps -eo pid,ppid,sid,pgid,state,wchan,comm | grep -Ei 'greet|kwin|catatonit|python|welcome'
                        cat /sys/class/tty/tty0/active
                        loginctl seat-status seat0 | head -12
                        test ! -e /dev/vcs7 || head -c 3500 /dev/vcs7
                        journalctl -b -u systemd-logind --no-pager -n 10
                        loginctl list-sessions
                        ls -ld /var/lib/greetd /usr/lib/tuxphone/* /etc/greetd /dev/dri/*
                        journalctl -b _UID="$(id -u _greetd)" --no-pager | grep -Ei "fail|error|unable|kwin|python|xdg_runtime" | tail -25
                        systemctl cat greetd.service
                        ps -u _greetd -o pid,stat,comm,args
                        ls -la /run/user/$(id -u _greetd)
                        """)
                    reason = {10: "DRM device", 11: "greetd", 12: "Qt greeter frame",
                              14: "writable /home mount"}
                    print("Waiting for", reason.get(code, "Tuxphone session files"), flush=True)
                    return False
                time.sleep(1)
    return False



def enter_setup(path):
    # Exercise the actual Qt Quick key handlers, homed, PAM and greetd.
    # No credentials are saved in the image, command line or job log.
    import secrets
    with socket.socket(socket.AF_UNIX) as qmp:
        qmp.settimeout(20)
        qmp.connect(path + ".qmp")
        with qmp.makefile("rwb") as stream:
            if "QMP" not in json.loads(stream.readline()):
                raise RuntimeError("Missing QMP greeting")
            call(stream, "qmp_capabilities")
            pin = [secrets.choice("0123456789") for _ in range(4)]
            for key in list("tuxcheck") + ["ret"] + (pin + ["ret"]) * 2:
                call(stream, "send-key", keys=[{"type": "qcode", "data": key}],
                     **{"hold-time": 70})
                time.sleep(0.35)


def check_plasma(path):
    script = """
    set -eu
    test "$(cat /var/lib/tuxphone/owner)" = tuxcheck || exit 20
    source=$(findmnt -n -M /home/tuxcheck -o SOURCE) || exit 21
    test "$(lsblk -dn -o TYPE "$source")" = crypt || exit 26
    cryptsetup isLuks /home/tuxcheck.home || exit 26
    runuser -u tuxcheck -- test -w /home/tuxcheck || exit 26
    sid=$(loginctl show-seat seat0 -p ActiveSession --value)
    test -n "$sid" || exit 27
    test "$(loginctl show-session "$sid" -p Name --value)" = tuxcheck || exit 27
    test "$(loginctl show-session "$sid" -p Type --value)" = wayland || exit 27
    pgrep -u tuxcheck -x kwin_wayland >/dev/null || exit 22
    pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
    test -n "$pid" || exit 23
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_PLATFORM=phone:handset' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_DEFAULT_SHELL=org.kde.plasma.mobileshell' || exit 24
    pgrep -u tuxcheck -fx '(/usr/bin/)?plasma-keyboard( .*)?' >/dev/null || exit 25
    """
    last = None
    deadline = time.monotonic() + 840
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as stream:
            while time.monotonic() < deadline:
                pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", script])["pid"]
                while time.monotonic() < deadline:
                    result = call(stream, "guest-exec-status", pid=pid)
                    if result["exited"]:
                        code = result.get("exitcode")
                        if code == 0:
                            print("Confirmed writable LUKS home, active Wayland login, mobile plasmashell and Plasma Keyboard process.")
                            return
                        if last != code:
                            print("Waiting for", {20: "first account", 21: "home login",
                                  22: "KWin", 23: "Plasma", 24: "phone environment",
                                  25: "Plasma Keyboard", 26: "writable LUKS home",
                                  27: "active Wayland login"}.get(code, code), flush=True)
                            last = code
                        break
                    time.sleep(2)
                time.sleep(8)
            report(stream, """
            systemctl --failed --no-pager
            journalctl -b -u 'tuxphone-account@*' -u systemd-homed -u greetd --no-pager -n 55
            journalctl -b _COMM=kwin_wayland --no-pager -n 12
            tail -n 45 /var/lib/greetd/greeter.log
            loginctl list-sessions
            ps -eo user,pid,comm | grep -Ei 'tuxcheck|greetd|kwin'
            """)
            raise SystemExit("No verified Plasma Mobile login in the disposable VM")


def main():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "guest.sock")
        vm = subprocess.Popen(["bash", "start.sh", "--test"],
                              env=dict(os.environ, QGA_SOCKET=path))
        try:
            deadline = time.monotonic() + 510
            diagnose_at = time.monotonic() + 180
            while time.monotonic() < deadline:
                if vm.poll() is not None:
                    raise SystemExit(f"QEMU exited before login, status {vm.returncode}")
                try:
                    diagnose = time.monotonic() > diagnose_at
                    if ready(path, diagnose):
                        print("Tuxphone QEMU: writable /home, DRM, greetd and Qt greeter frame confirmed.")
                        break
                    if diagnose:
                        diagnose_at = time.monotonic() + 120
                except (OSError, ValueError):
                    # The channel exists before the agent is started in the guest.
                    pass
                time.sleep(5)
            else:
                raise SystemExit("No confirmed graphical login within 510 seconds")
            time.sleep(30)
            enter_setup(path)
            check_plasma(path)
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
