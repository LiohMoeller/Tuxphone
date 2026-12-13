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
test -f /usr/lib/tuxphone/Welcome.qml
test -s /usr/lib/udev/hwdb.bin || exit 13
mountpoint -q /home || exit 14
probe=$(mktemp /home/.tuxphone-check.XXXXXX) || exit 14
rm -f "$probe"
if systemctl is-active --quiet emergency.target; then exit 15; fi
test -c /dev/dri/card0 || test -c /dev/dri/card1 || exit 10
systemctl is-active --quiet greetd.service || exit 11
pgrep -f "^/usr/bin/python3 -I /usr/lib/tuxphone/welcome.py" >/dev/null || exit 12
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
                    if code in (13, 15):
                        raise SystemExit({13: "Missing prebuilt hardware database",
                                          15: "Guest entered emergency mode"}[code])
                    if diagnose:
                        report(stream, """
                        systemctl --no-pager --failed
                        systemctl --no-pager status greetd.service home.mount
                        journalctl -b -u greetd.service -n 25 --no-pager
                        journalctl -b _COMM=cage -n 15 --no-pager
                        """)
                    reason = {10: "DRM device", 11: "greetd", 12: "Qt greeter process",
                              14: "writable /home mount"}
                    print("Waiting for", reason.get(code, "Tuxphone session files"), flush=True)
                    return False
                time.sleep(1)
    return False


def main():
    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "guest.sock")
        vm = subprocess.Popen(["bash", "start.sh", "--test"],
                              env=dict(os.environ, QGA_SOCKET=path))
        try:
            deadline = time.monotonic() + 1200
            diagnose_at = time.monotonic() + 540
            while time.monotonic() < deadline:
                if vm.poll() is not None:
                    raise SystemExit(f"QEMU exited before login, status {vm.returncode}")
                try:
                    diagnose = time.monotonic() > diagnose_at
                    if ready(path, diagnose):
                        print("Tuxphone QEMU: writable /home, DRM, greetd and Qt greeter process confirmed.")
                        return
                    if diagnose:
                        diagnose_at = time.monotonic() + 300
                except (OSError, ValueError):
                    # The channel exists before the agent is started in the guest.
                    pass
                time.sleep(5)
            raise SystemExit("No confirmed graphical login within 20 minutes")
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
