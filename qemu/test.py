"""Check the actual QCOW2 in a disposable QEMU snapshot with no network."""
import base64
import json
import os
import secrets
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager

CHECK = """
set -e
. /usr/lib/os-release
test "$ID" = tuxphone
test "$VARIANT_ID" = qemu
test -x /usr/bin/startplasmamobile
test -s /usr/share/wayland-sessions/plasma-mobile.desktop
test -x /usr/bin/plasma-keyboard
test -x /usr/lib/tuxphone/plasma-mobile-initial-start
test -s /usr/lib/tuxphone/wizard-data/wallpapers/Next/contents/images/1440x2960.png
test -x /usr/bin/plasma-discover
# Keep the mobile settings app, but hide the desktop System Settings launcher.
test "$(dpkg-query -W -f='${Status}' plasma-settings)" = 'install ok installed'
mobile_settings_desktop=$(dpkg-query -L plasma-settings | grep -E '/applications/[^/]+[.]desktop
test -x /usr/bin/gpg
test -x /usr/bin/monitor-sensor
test -s /usr/lib/systemd/system/iio-sensor-proxy.service
test -s /etc/ssl/certs/ca-certificates.crt
test -s /etc/pam.d/sudo
test -s /etc/sudoers
visudo -c
test -s /usr/lib/tuxphone/lockscreen.png
systemctl is-active --quiet systemd-timesyncd.service
if systemctl is-active --quiet ssh.service ssh.socket; then exit 19; fi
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



@contextmanager
def qmp_connection(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(30)
        sock.connect(path + ".qmp")
        with sock.makefile("rwb") as stream:
            if "QMP" not in json.loads(stream.readline()):
                raise RuntimeError("Missing QMP greeting")
            call(stream, "qmp_capabilities")
            yield stream


def screenshot(stream, path):
    filename = Path(path).with_name("screen.ppm")
    call(stream, "screendump", filename=str(filename))
    with filename.open("rb") as frame:
        if frame.readline().strip() != b"P6":
            raise RuntimeError("Expected QEMU PPM screenshot")
        width, height = map(int, frame.readline().split())
        if frame.readline().strip() != b"255":
            raise RuntimeError("Expected 8-bit QEMU screenshot")
        pixels = frame.read()
    return width, height, pixels


def tap(stream, x, y):
    def event(kind, axis="x", value=0, tracking_id=1):
        return {"type": "mtt", "data": {"type": kind, "slot": 0,
                                         "axis": axis, "value": value,
                                         "tracking-id": tracking_id}}

    call(stream, "input-send-event", events=[
        event("begin"),
        event("data", "x", round(x * 32767)),
        event("data", "y", round(y * 32767)),
    ])
    time.sleep(0.15)
    call(stream, "input-send-event", events=[event("end", tracking_id=-1)])
    time.sleep(0.4)


def dialpad_height(w, h, initial, frame):
    # Only the outer 5% on each side is wallpaper on BOTH setup pages.
    # The old full-row comparison mistook the vanished locale card for
    # the panel. Trace the contiguous full-width panel from the bottom.
    margin = max(1, w // 20)
    edges = list(range(0, margin, 2)) + list(range(w-margin, w, 2))
    gap = 0
    bottom = None
    top = h
    for y in reversed(range(h)):
        offsets = ((w*y+x)*3 for x in edges)
        changed = sum(initial[i:i+3] != frame[i:i+3] for i in offsets)
        if changed > len(edges) * 0.75:
            if bottom is None:
                bottom = y
            top = y
            gap = 0
        else:
            gap += 1
            if gap > max(4, h // 100):
                break
    if bottom is None or h-top < h//8 or h-top > h*2//3:
        return None
    return h-top


def check_dialpad_detection():
    for w, h, panel in ((360, 640, 172), (720, 1600, 480), (640, 900, 342)):
        first = bytearray(w*h*3)
        for y in range(h//2, h*2//3):
            offset = (y*w+w//10)*3
            first[offset:offset+w*2] = bytes([128])*(w*2)
        bg = bytes(w*h*3)
        assert dialpad_height(w, h, first, bg) is None
        frame = bg[:(h-panel)*w*3] + bytes([64])*(panel*w*3)
        assert dialpad_height(w, h, first, frame) == panel


def enter_setup(path, pin=None):
    # Send real guest touch events. The PIN is generated for this snapshot only.
    with qmp_connection(path) as stream:
        width, height, initial = screenshot(stream, path)
        def state(**expected):
            last = {}
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(40)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    def matches():
                        pid = call(agent, "guest-exec", path="/bin/sh",
                                   arg=["-c", "cat /run/user/$(id -u _greetd)/tuxphone-ui"],
                                   **{"capture-output": True})["pid"]
                        while True:
                            result = call(agent, "guest-exec-status", pid=pid)
                            if result["exited"]:
                                break
                            time.sleep(0.2)
                        if result.get("out-data"):
                            last.update(json.loads(base64.b64decode(result["out-data"])))
                        return all(last.get(k) == v for k, v in expected.items())
                    try:
                        wait_for(matches, f"Greeter did not reach {expected}", duration=120)
                    except SystemExit:
                        print("Last greeter state:", last, flush=True)
                        report(agent, "tail -30 /var/lib/greetd/greeter.log")
                        raise
            print("Greeter confirmed", expected, flush=True)
            return last

        def show_keyboard(step):
            tap(stream, *state(step=step)["input"])
            state(step=step, focus=True)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(30)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    query = """
                        address="unix:path=/run/user/$(id -u _greetd)/bus"
                        setpriv --reuid=_greetd --regid=_greetd --init-groups \\
                            busctl --address="$address" get-property org.kde.KWin \\
                            /VirtualKeyboard org.kde.kwin.VirtualKeyboard visible | grep -qx 'b true'
                    """
                    wait_for(lambda: guest_check(agent, query), "Plasma Keyboard did not open in setup")

        def type_keys(keys):
            # Physical key positions. Verify the resulting character in Qt.
            for key in keys:
                call(stream, "send-key", keys=[{"type": "qcode", "data": str(key)}], **{"hold-time": 70})
                time.sleep(0.24)

        first = pin is None
        if first:
            ui = state(step=-1, language="de_DE", keyboardLayout="de")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            type_keys(["down"] * 3 + ["ret"])
            ui = state(languageOpen=False, language="en_US", keyboardLayout="us", action="Next")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            type_keys(["up", "up", "ret"])
            ui = state(languageOpen=False, language="de_CH", keyboardLayout="ch", action="Weiter")
            tap(stream, *ui["keyboards"])
            state(keyboardOpen=True)
            type_keys(["down"] * 3 + ["ret"])
            ui = state(keyboardOpen=False, keyboardLayout="us", language="de_CH")
            tap(stream, *ui["next"])
            show_keyboard(0)
            type_keys("y")
            state(mapped=True)  # Swiss QWERTZ would produce Z
            type_keys(["backspace"])
            state(empty=True)
            type_keys("tuxcheck")
            state(named=True, valid=True)
            type_keys(["ret"])
            state(step=1, suggested=True, focus=True)
            type_keys(["ret"])
            pin = [int(secrets.choice("0123456789")) for _ in range(4)]
        for attempt in range(2 if first else 1):
            if not first:
                state(step=4, language="fr_CH", action="Connexion")
            show_keyboard(2 + attempt if first else 4)
            if first and attempt == 0:
                # Compare a known hardware-key sequence with the touch confirmation.
                type_keys(pin)
                # Wait until the PIN field has regained focus after the
                # onPinStepChanged input-method reset before sending Enter.
                state(complete=True, valid=True, focus=True)
                type_keys(["ret"])
                state(step=3, empty=True)
            elif first:
                w, h = width, height
                previous = None

                def stable_panel():
                    nonlocal previous
                    sw, sh, frame = screenshot(stream, path)
                    assert (sw, sh) == (w, h)
                    measured = dialpad_height(w, h, initial, frame)
                    stable = measured is not None and measured == previous
                    previous = measured
                    return stable

                wait_for(stable_panel, "No stable PIN panel at bottom of frame")
                print(f"Dialpad panel {w}x{previous} in {w}x{h}", flush=True)
                size = min(w, previous)
                for digit in pin:
                    row, col = divmod((digit or 11) - 1, 3)
                    tap(stream, 0.5 + (col - 1.5) * size / (4*w),
                        1 - (3.5 - row) * previous / (4*h))
                state(step=3, complete=True, valid=True)
                type_keys(["ret"])
            else:
                # Touch input is tested independently. Use deterministic QMP key
                # events for the post-OTA re-authentication to avoid coordinate
                # drift when the virtual keypad changes its occupied screen area.
                type_keys(pin)
                state(complete=True, valid=True)
                call(stream, "send-key", keys=[{"type": "qcode", "data": "ret"}],
                     **{"hold-time": 70})
    return pin


def check_wizard(path):
    # Check the actual wizard process rather than relying on plasmashell's locale.
    script = r"""
        set -eu
        pid=$(pgrep -u tuxcheck -f '^/usr/lib/tuxphone/plasma-mobile-initial-start( |$)' | head -1)
        test -n "$pid"
        envfile="/proc/$pid/environ"
        tr '\000' '\n' <"$envfile" | grep -qx 'LANGUAGE=de_CH'
        tr '\000' '\n' <"$envfile" | grep -qx 'LC_MESSAGES=de_CH.UTF-8'
        tr '\000' '\n' <"$envfile" | grep -q '^XDG_DATA_DIRS=/usr/lib/tuxphone/wizard-data:'
    """
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            wait_for(lambda: guest_check(agent, script),
                     "Plasma setup did not inherit the German locale and wallpaper directory")


def check_plasma(path):
    script = """
    set -eu
    grep -qx LayoutList=us /home/tuxcheck/.config/kxkbrc || exit 31
    grep -qx enabledLocales=en_US /home/tuxcheck/.config/plasmakeyboardrc || exit 32
    grep -qx LANG=de_CH.UTF-8 /home/tuxcheck/.config/plasma-localerc || exit 33
    test "$(cat /var/lib/tuxphone/owner)" = tuxcheck || exit 20
    source=$(findmnt --nofsroot -n -M /home/tuxcheck -o SOURCE) || exit 21
    device=$(readlink -f "$source") || exit 26
    mapper=/sys/class/block/${device##*/}
    grep -q '^CRYPT-LUKS2-' "$mapper/dm/uuid" || exit 26
    # homed stores LUKS inside a GPT partition of the backing image.
    set -- "$mapper"/slaves/*
    test "$#" = 1 && cryptsetup isLuks "/dev/${1##*/}" || exit 28
    setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups sh -ec '
        probe=$(mktemp /home/tuxcheck/.tuxphone-check.XXXXXX)
        rm -f "$probe"
    ' || exit 29
    sid=$(loginctl show-seat seat0 -p ActiveSession --value)
    test -n "$sid" || exit 27
    test "$(loginctl show-session "$sid" -p Name --value)" = tuxcheck || exit 27
    test "$(loginctl show-session "$sid" -p Type --value)" = wayland || exit 27
    pgrep -u tuxcheck -x kwin_wayland >/dev/null || exit 22
    pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
    test -n "$pid" || exit 23
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_PLATFORM=phone:handset' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_DEFAULT_SHELL=org.kde.plasma.mobileshell' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -Eq '^LANG=de_CH[.](UTF-8|utf8)$' || exit 30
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
                                  25: "Plasma Keyboard", 26: "LUKS2 mapping",
                                  27: "active Wayland login", 28: "LUKS header on the backing device",
                                  29: "write access as the signed-in user",
                                  30: "German locale in the Plasma session"}.get(code, code), flush=True)
                            last = code
                        break
                    time.sleep(2)
                time.sleep(8)
            report(stream, """
            systemctl --failed --no-pager
            journalctl -b -u 'tuxphone-account@*' -u systemd-homed -u greetd --no-pager -n 55
            journalctl -b _COMM=kwin_wayland --no-pager -n 12
            tail -n 45 /var/lib/greetd/greeter.log
            tail -n 60 "/run/user/$(id -u tuxcheck)/tuxphone-session.log" || true
            pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
            if test -n "$pid"; then
                tr '\\000' '\\n' <"/proc/$pid/environ" | grep -E '^(LANG|LANGUAGE|LC_ALL|LC_MESSAGES)=' || true
            fi
            loginctl list-sessions
            findmnt -M /home/tuxcheck -o SOURCE,FSROOT,FSTYPE,OPTIONS
            lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS
            ps -eo user,pid,comm | grep -Ei 'tuxcheck|greetd|kwin'
            """)
            raise SystemExit("No verified Plasma Mobile login in the disposable VM")


KEYBOARD_PROBE = r'''
import os
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.loadData(b"""
import QtQuick
import QtQuick.Window
Window {
    visibility: Window.FullScreen
    color: "#284967"
    TextInput {
        anchors.fill: parent
        color: "white"
        font.pixelSize: 28
        verticalAlignment: TextInput.AlignVCenter
        TapHandler {
            onTapped: {
                parent.forceActiveFocus()
                Qt.inputMethod.show()
            }
        }
        onTextChanged: {
            if (/[a-z]/i.test(text)) Qt.quit()
        }
    }
}
""")
window = engine.rootObjects()[0]
runtime = Path(os.environ['XDG_RUNTIME_DIR'])

def ready():
    (runtime / 'tuxphone-keyboard-probe').touch()
    window.frameSwapped.disconnect(ready)

window.frameSwapped.connect(ready)
engine.quit.connect(app.quit)
raise SystemExit(app.exec())
'''


def guest_check(stream, script):
    pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", script])["pid"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = call(stream, "guest-exec-status", pid=pid)
        if result["exited"]:
            return result.get("exitcode") == 0
        time.sleep(0.5)
    raise RuntimeError("Guest command timed out after 30 seconds")


def wait_for(check, message, duration=90):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    raise SystemExit(message)


def check_keyboard(path):
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(30)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            shell = r'''
                set -eu
                runtime=/run/user/$(id -u tuxcheck)
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                display=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p')
                test -n "$display"
                exec runuser -u tuxcheck -- env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
                    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" QT_QPA_PLATFORM=wayland \
                    /usr/bin/python3 -I -c "$1"
            '''
            process = call(agent, "guest-exec", path="/bin/sh",
                           arg=["-c", shell, "keyboard-probe", KEYBOARD_PROBE])["pid"]
            wait_for(lambda: guest_check(
                agent, 'test -f "/run/user/$(id -u tuxcheck)/tuxphone-keyboard-probe"'),
                "Qt input probe did not render in Plasma Mobile")
            time.sleep(3)
            width, height, before = screenshot(qmp, path)
            tap(qmp, 0.5, 0.25)
            keyboard_query = r'''
                address="unix:path=/run/user/$(id -u tuxcheck)/bus"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups \
                    busctl --address="$address" get-property org.kde.KWin \
                    /VirtualKeyboard org.kde.kwin.VirtualKeyboard
            '''.strip() + " "
            try:
                wait_for(lambda: guest_check(agent, keyboard_query + "visible | grep -qx 'b true'"),
                         "Touching the Qt input did not show Plasma Keyboard")
            except SystemExit:
                report(agent, '\n'.join(keyboard_query + prop for prop in
                            ("available", "activeClientSupportsTextInput", "active", "visible")))
                raise
            time.sleep(3)
            new_width, new_height, after = screenshot(qmp, path)
            if (new_width, new_height) != (width, height):
                raise SystemExit("QEMU output changed size during the keyboard test")

            # Detect a sustained region, not a single changed row.
            changed = set()
            for row in range(height // 3, height - 4, 4):
                offset = row * width * 3
                if sum(before[i:i + 3] != after[i:i + 3]
                       for i in range(offset, offset + width * 3, 3)) > width // 2:
                    changed.add(row)
            starts = sorted(y for y in changed if all(y + d in changed for d in (4, 8, 12, 16)))
            if not starts:
                raise SystemExit("Plasma Keyboard did not appear in the QEMU frame")
            top = starts[0]
            print(f"Keyboard candidate region: y={top}..{height}, frame={width}x{height}", flush=True)

            def typed_letter():
                result = call(agent, "guest-exec-status", pid=process)
                if result["exited"] and result.get("exitcode") != 0:
                    raise SystemExit("Qt input probe exited with an error")
                return result["exited"]

            # Try several interior alphabet-row positions; require real input.
            for fraction, x in ((0.26, 0.23), (0.43, 0.45), (0.58, 0.55),
                                (0.35, 0.65), (0.50, 0.30)):
                y = (top + fraction * (height - top)) / height
                print(f"Touch keyboard at {x:.3f}, {y:.3f}", flush=True)
                tap(qmp, x, y)
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if typed_letter():
                        break
                    time.sleep(0.5)
                else:
                    continue
                break
            else:
                report(agent, '\n'.join(keyboard_query + prop for prop in
                            ("available", "activeClientSupportsTextInput", "active", "visible")))
                raise SystemExit("Tapping Plasma Keyboard did not type a letter")
            print("Confirmed touch setup and a letter typed with Plasma Keyboard in the mobile session.")


# Folio loads its model during shell startup. KConfig may defer the disk write
# until after the wizard. Query the actual containment without changing its data.
FOLIO_CHECK = r"""
set -eu
runtime=/run/user/$(id -u tuxcheck)
setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env HOME=/home/tuxcheck \
    XDG_RUNTIME_DIR="$runtime" DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    /usr/bin/python3 -u - "$1" <<'PY'
import dbus, json, sys
from pathlib import Path

expected = json.loads(Path('/usr/lib/tuxphone/favorites').read_text())
if len(expected) != 4:
    sys.exit("Expected four packaged Folio favourites")
print("Connecting to Plasma session bus")
bus = dbus.SessionBus()
query = '''
var screens = desktopsForActivity(currentActivity());
var result = [];
for (var i = 0; i < screens.length; i++) {
    var d = screens[i];
    if (d.type !== "org.kde.plasma.mobile.homescreen.folio") continue;
    d.currentConfigGroup = ["Folio"];
    result.push([d.id, d.readConfig("favorites", "[]")]);
}
print(JSON.stringify(result));
'''
# The signature is known. Avoid a separate proxy introspection round trip.
print("Reading active Folio containment")
reply = bus.call_blocking("org.kde.plasmashell", "/PlasmaShell",
                          "org.kde.PlasmaShell", "evaluateScript", "s", (query,), timeout=35)
print("Folio reply:", str(reply)[:1024])
rows = json.loads(str(reply))
if not rows:
    sys.exit("No Folio desktop for the current activity")
for desktop, raw in rows:
    if json.loads(raw) != expected:
        sys.exit(f"Folio {desktop}: got {raw}, expected {expected}")
    if sys.argv[1] == "persisted":
        path = Path.home() / ".config/plasma-org.kde.plasma.mobileshell-appletsrc"
        group = ""
        for line in path.read_text().splitlines():
            if line.startswith("["):
                group = line
            elif group == f"[Containments][{desktop}][Folio]" and line.startswith("favorites="):
                if json.loads(line.partition("=")[2]) == expected:
                    break
        else:
            sys.exit(f"Folio {desktop}: favourites not persisted after reboot")
PY
"""


def check_folio(agent, phase):
    # Retry transient shell startup failures without launching overlapping probes.
    deadline = time.monotonic() + 180
    attempt = 0
    while (remaining := deadline - time.monotonic()) > 6:
        attempt += 1
        limit = min(55, int(remaining) - 5)
        pid = call(agent, "guest-exec", path="/usr/bin/timeout",
                   arg=["-k", "2s", f"{limit}s", "/bin/sh", "-c",
                        FOLIO_CHECK, "folio", phase],
                   **{"capture-output": True})["pid"]
        while True:
            status = call(agent, "guest-exec-status", pid=pid)
            if status["exited"]:
                break
            if time.monotonic() >= deadline:
                raise SystemExit(f"Folio {phase}: guest agent did not return probe {pid} within 180s")
            time.sleep(0.5)
        code = status.get("exitcode")
        print(f"Folio {phase} attempt {attempt}: exit={code}, signal={status.get('signal')}", flush=True)
        for key in ("out-data", "err-data"):
            if status.get(key):
                print(base64.b64decode(status[key]).decode(errors="replace"), flush=True)
        if code == 0:
            return
        if code == 124:
            print(f"Folio {phase}: guest probe exceeded {limit}s", flush=True)
        time.sleep(2)
    raise SystemExit(f"Folio {phase}: no successful check within 180s")


def check_owner(path, pin):
    # A disposable PIN goes to sudo over stdin. Never put it in argv or logs.
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            script = r"""
                set -eu
                cfg=/home/tuxcheck/.config
                # KConfig may omit user entries identical to inherited defaults.
                # Read the effective value with the running Plasma session's paths.
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
                scheme=$(setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups \
                    env HOME=/home/tuxcheck XDG_CONFIG_HOME="$cfg" XDG_CONFIG_DIRS="$dirs" \
                    XDG_RUNTIME_DIR=/run/user/$(id -u tuxcheck) \
                    kreadconfig6 --file kdeglobals --group General --key ColorScheme)
                test "$scheme" = BreezeDark
                grep -qx 'colorScheme=BreezeModified' "$cfg/qmlkonsolerc"
                grep -qx 'Image=file:///usr/lib/tuxphone/lockscreen.png' "$cfg/kscreenlockerrc"
                test "$(df -B1 --output=avail /home | tail -1)" -gt 1073741824
                findmnt -n -M /usr -O ro
                id -nG tuxcheck | tr ' ' '\n' | grep -qx sudo
                test "$(passwd -S root | cut -d' ' -f2)" = L
            """
            try:
                wait_for(lambda: guest_check(agent, script), "Owner defaults or filesystem checks failed")
            except SystemExit:
                # Trace only the configuration checks, never the PIN or sudo input.
                report(agent, "set -x\n" + script)
                report(agent, r"""
                    cd /home/tuxcheck/.config || exit 1
                    grep -HE '^(ColorScheme|colorScheme|Image|favorites)=' kdeglobals qmlkonsolerc kscreenlockerrc plasma-org.kde.plasma.mobileshell-appletsrc
                    df -B1 /home
                    findmnt -M /usr
                    id tuxcheck
                    passwd -S root
                """)
                raise
            commands = r"""
                set -eu
                sudo -k
                if sudo -n true 2>/dev/null; then exit 1; fi
                sudo -S -p "" systemctl start ssh.service
                systemctl is-active --quiet ssh.service
                sudo -S -p "" systemctl stop ssh.service
                if systemctl is-active --quiet ssh.service; then exit 1; fi
            """
            process = call(agent, "guest-exec", path="/usr/bin/setpriv",
                           arg=["--reuid=tuxcheck", "--regid=tuxcheck", "--init-groups",
                                "/bin/sh", "-c", commands],
                           **{"input-data": base64.b64encode(
                               (("".join(map(str, pin)) + "\n") * 2).encode()).decode()})["pid"]

            def done():
                status = call(agent, "guest-exec-status", pid=process)
                if status["exited"] and status.get("exitcode") != 0:
                    raise SystemExit("Authenticated sudo or SSH lifecycle failed")
                return status["exited"]

            wait_for(done, "SSH lifecycle timed out", duration=180)
            checks = (
                ("SSH effective configuration", r"""
                    set -eu
                    mkdir -p /run/sshd
                    /usr/sbin/sshd -T -f /etc/ssh/sshd_config \
                        -C user=root,host=localhost,addr=127.0.0.1 >/run/ssh-policy
                """),
                ("SSH root login policy", "grep -Eiq '^[[:space:]]*permitrootlogin[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH password policy", "grep -Eiq '^[[:space:]]*passwordauthentication[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH public-key policy", "grep -Eiq '^[[:space:]]*authenticationmethods[[:space:]]+publickey([[:space:]]|$)' /run/ssh-policy"),
                ("SSH persistent Ed25519 public host key", "test -s /etc/ssh/ssh_host_ed25519_key.pub"),
            )
            failed = []
            for name, script in checks:
                ok = guest_check(agent, script)
                print(f"{name}: {'PASS' if ok else 'FAIL'}", flush=True)
                if not ok:
                    failed.append(name)
            if failed:
                report(agent, r"""
                    set +e
                    echo '--- sshd_config ---'
                    cat /etc/ssh/sshd_config
                    echo '--- sshd_config.d ---'
                    ls -la /etc/ssh/sshd_config.d
                    for file in /etc/ssh/sshd_config.d/*.conf; do
                        test -f "$file" && { echo "--- $file ---"; cat "$file"; }
                    done
                    echo '--- effective sshd policy (root context) ---'
                    wc -c /run/ssh-policy
                    cat /run/ssh-policy
                    echo '--- explicit sshd evaluation ---'
                    /usr/sbin/sshd -T -f /etc/ssh/sshd_config -C user=root,host=localhost,addr=127.0.0.1 2>&1
                    echo '--- sshd config validation ---'
                    /usr/sbin/sshd -t 2>&1
                    echo '--- host keys ---'
                    ls -l /etc/ssh/ssh_host_*_key.pub
                    systemctl cat ssh.service
                """)
                raise SystemExit("SSH checks failed: " + ", ".join(failed))


OWNER_SCHEME = r'''
set -eu
pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
test -n "$pid"
dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env HOME=/home/tuxcheck XDG_CONFIG_HOME=/home/tuxcheck/.config XDG_CONFIG_DIRS="$dirs" XDG_RUNTIME_DIR=/run/user/$(id -u tuxcheck) kreadconfig6 --file kdeglobals --group General --key ColorScheme
'''


def check_flathub(path, phase):
    # start.sh --test uses -nic none. Run through the actual owner manager
    # so HOME, the session bus and XDG directories match Plasma's.
    import shlex

    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            def owner(script):
                return guest_check(agent, "systemd-run --quiet --wait --pipe --user --expand-environment=no "
                                   "--machine=tuxcheck@.host /bin/sh -ec " +
                                   shlex.quote(r"""
                    test "$(id -un)" = tuxcheck
                    test "$HOME" = /home/tuxcheck
                    marker="${XDG_STATE_HOME:-$HOME/.local/state}/tuxphone/flathub-initialized"
                    unit=tuxphone-flathub.service
                    present() {
                        names=$(flatpak remotes --user --show-disabled --columns=name) || return 1
                        test "$(printf '%s\n' "$names" | grep -cx flathub)" = 1
                    }
                    done_ok() {
                        test -O "$marker" && test -f "$marker" &&
                        test "$(systemctl --user show "$unit" -p ActiveState --value)" = inactive
                    }
                """ + script))

            def require(script, label, duration=0):
                try:
                    wait_for(lambda: owner(script), label, duration or 1)
                except SystemExit:
                    report(agent, "journalctl -b --no-pager -n 50 _SYSTEMD_USER_UNIT=tuxphone-flathub.service; ls -l /home/tuxcheck/.local/state/tuxphone; systemctl --user --machine=tuxcheck@.host status tuxphone-flathub.service")
                    raise

            if not guest_check(agent, r"""
                set -e
                names=$(flatpak remotes --system --show-disabled --columns=name)
                ! echo "$names" | grep -qx flathub
            """):
                raise SystemExit("Unexpected system Flathub remote or unreadable installation")

            if phase == "removed":
                require(r"""
                    done_ok
                    names=$(flatpak remotes --user --show-disabled --columns=name)
                    ! echo "$names" | grep -qx flathub
                """, "Removed source returned after OTA")
                # Exercise migration of an uninitialised profile on the updated /usr.
                require('rm "$marker" && systemctl --user start "$unit"', "Cannot simulate old profile")
                require("done_ok && present", "OTA profile migration failed", 90)
                return

            require("done_ok && present", "Missing offline user Flathub or marker: " + phase, 90)
            if phase == "login":
                require(r"""
                    test -s "$HOME/.local/share/flatpak/repo/flathub.trustedkeys.gpg"
                    grep -qx 'gpg-verify=true' "$HOME/.local/share/flatpak/repo/config"
                    QT_QPA_PLATFORM=offscreen python3 - <<'PY'
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPluginLoader
app = QApplication([])
plugin = QPluginLoader("/usr/lib/aarch64-linux-gnu/qt6/plugins/discover/flatpak-backend.so")
if not plugin.instance():
    raise SystemExit(plugin.errorString())
PY
                """, "Discover Flatpak plugin or signing key unavailable")
                # Keep the existing remote disabled and compare its configuration.
                require(r"""
                    flatpak remote-modify --user --disable flathub
                    sha256sum "$HOME/.local/share/flatpak/repo/config" > "$HOME/config.sha256"
                    rm "$marker"
                    systemctl --user start "$unit"
                """, "Cannot prepare existing remote test")
                require('done_ok && sha256sum -c "$HOME/config.sha256"', "Existing source changed", 45)
                return

            require(r"""
                sha256sum -c "$HOME/config.sha256"
                flatpak remote-delete --user flathub
                systemctl --user start "$unit"
            """, "Login changed existing Flathub")
            require('done_ok && ! present', "Deleted source was restored", 30)
            if os.environ.get("TUXPHONE_OTA_DISK"):
                # Carry an intentional deletion across the actual reboot.
                return

            # Simulate an old profile without a marker. Force a real failure
            # before registration by blocking the state directory temporarily.
            require(r"""
                rm "$marker"
                dir=$(dirname "$marker")
                mv "$dir" "$dir.saved"
                touch "$dir"
                systemctl --user start "$unit"
            """, "Cannot inject a temporary state error")
            require(r"""
                test "$(systemctl --user show "$unit" -p SubState --value)" = auto-restart &&
                test ! -e "$marker" && ! present
            """, "Failure did not schedule a retry", 20)
            require(r"""
                dir=$(dirname "$marker")
                rm "$dir"
                mv "$dir.saved" "$dir"
            """, "Cannot restore state directory")
            require("done_ok && present", "Automatic retry failed", 90)


def change_language(path, pin):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, """
                set -eu
                grep -qx de_CH /var/lib/tuxphone/locale
                test "$(stat -c %u:%a /var/lib/tuxphone/locale)" = 0:644
                systemd-run --quiet --wait --pipe --user --machine=tuxcheck@.host \
                    kwriteconfig6 --notify --file plasma-localerc --group Translations --key LANGUAGE fr_CH
            """):
                raise SystemExit("Cannot change Plasma language")
            wait_for(lambda: guest_check(agent, "grep -qx fr_CH /var/lib/tuxphone/locale"),
                     "Plasma language did not reach greeter")
            if not guest_check(agent, """
                sid=$(loginctl show-seat seat0 -p ActiveSession --value)
                test "$(loginctl show-session "$sid" -p Name --value)" = tuxcheck &&
                    loginctl terminate-session "$sid"
            """):
                raise SystemExit("Cannot log out of Plasma")
    wait_for(lambda: ready(path), "No greeter after logout", duration=300)
    enter_setup(path, pin)
    check_plasma(path)
    verify_language(path)


def verify_language(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, r"""
                set -eu
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LANGUAGE=fr_CH'
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LC_MESSAGES=fr_CH.UTF-8'
                grep -qx LANGUAGE=fr_CH /home/tuxcheck/.config/plasma-localerc
            """):
                raise SystemExit("Changed translation language lost after login")


def ota_update(path, pin, vm):
    old_version = Path("version.txt").read_text().strip()
    new_version = Path("ota-version.txt").read_text().strip()
    assert old_version.isdecimal() and new_version.isdecimal() and new_version > old_version
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            stage = r'''
                exec >/dev/ttyAMA0 2>&1
                set -eux
                . /usr/lib/os-release
                test "$VERSION_ID" = "$1"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups sh -ec '
                    printf "%s\n" "$1" >/home/tuxcheck/ota-test-marker
                ' marker "$1"
                sha256sum /etc/ssh/ssh_host_ed25519_key.pub >/var/lib/tuxphone/hostkey.sha256
                flatpak --version
                plasma_pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                test -n "$plasma_pid"
                plasma_env="/proc/$plasma_pid/environ"
                session_env() {
                    tr '\000' '\n' <"$plasma_env" | sed -n "s/^$1=//p" | head -1
                }
                runtime=$(session_env XDG_RUNTIME_DIR)
                wayland=$(session_env WAYLAND_DISPLAY)
                bus=$(session_env DBUS_SESSION_BUS_ADDRESS)
                test -n "$runtime" && test -n "$wayland" && test -n "$bus"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env \
                    HOME=/home/tuxcheck XDG_CONFIG_HOME=/home/tuxcheck/.config \
                    XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$wayland" \
                    DBUS_SESSION_BUS_ADDRESS="$bus" QT_QPA_PLATFORM=wayland \
                    plasma-apply-colorscheme BreezeLight
                for i in $(seq 1 30); do
                    if grep -qx BreezeLight /var/lib/tuxphone/palette; then break; fi
                    sleep 1
                done
                grep -qx BreezeLight /var/lib/tuxphone/palette
                test "$(''' + OWNER_SCHEME + r''')" = BreezeLight
                mkdir -p /run/tuxphone-feed /etc/sysupdate.d
                mount -o ro /dev/vdb /run/tuxphone-feed
                for config in /usr/lib/sysupdate.d/*.transfer; do
                    sed 's|^Path=https://tuxphone-test.invalid/feed/|Path=http://127.0.0.1:8080/|' "$config" \
                        >"/etc/sysupdate.d/${config##*/}"
                done
                systemd-run --unit=tuxphone-test-feed --service-type=exec \
                    /usr/bin/python3 -m http.server --bind 127.0.0.1 --directory /run/tuxphone-feed 8080
                /usr/bin/python3 -c 'import time, urllib.request
for i in range(30):
    try:
        urllib.request.urlopen("http://127.0.0.1:8080/SHA256SUMS", timeout=1).close()
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Local OTA feed did not start")'
                owner() {
                    systemd-run --quiet --wait --pipe --user --machine=tuxcheck@.host "$@"
                }
                candidate=$(owner /usr/bin/updatectl check)
                printf '%s\n' "$candidate"
                printf '%s\n' "$candidate" | grep -F -- "$2"
                owner /usr/bin/updatectl update
                bootctl list --no-pager
            '''
            print(f"Installing signed OTA {old_version} -> {new_version}.", flush=True)
            pid = call(agent, "guest-exec", path="/bin/sh", arg=["-c", stage, "ota", old_version, new_version])["pid"]

            def installed():
                result = call(agent, "guest-exec-status", pid=pid)
                if not result["exited"]:
                    return False
                if result.get("exitcode") != 0:
                    raise SystemExit("Failed to stage a signed OTA update")
                return True

            try:
                # TCG can transfer and verify the full /usr image at about 1 MiB/s.
                wait_for(installed, "Timed out installing the signed OTA update", duration=3600)
            except SystemExit:
                report(agent, """
                    journalctl -u tuxphone-test-feed -u systemd-sysupdated --no-pager -n 60
                    lsblk -o NAME,PARTLABEL,TYPE,SIZE,MOUNTPOINTS
                    ps -eo pid,ppid,state,wchan:24,etime,args | grep -E 'sysupdate|systemd-pull|http.server'
                """)
                raise
            call(agent, "guest-exec", path="/usr/bin/systemctl", arg=["reboot", "--no-block"])

    # Start polling immediately; booted_update already tolerates the reboot gap
    # and waits for both the guest agent and the updated system version.
    def booted_update():
        if vm.poll() is not None:
            raise SystemExit("QEMU exited while rebooting into the OTA update")
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(12)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    version_ok = guest_check(
                        agent, f'. /usr/lib/os-release; test "$VERSION_ID" = {new_version}')
            return version_ok and ready(path)
        except (OSError, ValueError):
            return False

    wait_for(booted_update, "Did not boot the updated system version", duration=600)
    time.sleep(15)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, 'grep -qx ColorScheme=BreezeLight /run/user/$(id -u _greetd)/tuxphone-greeter/kdeglobals'):
                raise SystemExit("Greeter lost Light Mode on OTA")
    enter_setup(path, pin)
    check_plasma(path)
    verify_language(path)
    check_flathub(path, "removed")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            checks = (
                ("encrypted-home test marker", f'test "$(cat /home/tuxcheck/ota-test-marker)" = {old_version}'),
                ("persistent SSH host-key integrity", "sha256sum -c /var/lib/tuxphone/hostkey.sha256"),
                ("persisted user color scheme", 'test "$(' + OWNER_SCHEME + ')" = BreezeLight'),
                ("persisted terminal color scheme", "grep -qx colorScheme=BreezeModified /home/tuxcheck/.config/qmlkonsolerc"),
                ("sudoers syntax", "visudo -c"),
                ("previous boot entry", f"bootctl list --no-pager | grep -Fq Tuxphone_{old_version}"),
                ("updated /usr mount", "findmnt --nofsroot -n -M /usr -o SOURCE"),
            )
            failed = []
            for label, command in checks:
                passed = guest_check(agent, command)
                print(f"OTA post-update check — {label}: {'PASS' if passed else 'FAIL'}", flush=True)
                if not passed:
                    failed.append(label)
            if failed:
                report(agent, """
                    echo '--- home mount and marker ---'
                    findmnt -M /home
                    ls -l /home/tuxcheck/ota-test-marker
                    echo '--- boot entries ---'
                    bootctl list --no-pager
                    echo '--- usr mount ---'
                    findmnt --nofsroot -n -M /usr -o SOURCE,FSTYPE,OPTIONS
                    echo '--- persisted settings ---'
                    echo '--- KDE effective color scheme ---'
                    """ + OWNER_SCHEME + """
                    echo '--- raw KDE config ---'
                    grep -HnE 'ColorScheme|colorScheme' /home/tuxcheck/.config/kdeglobals /home/tuxcheck/.config/qmlkonsolerc || true
                    echo '--- mirrored pre-login palette ---'
                    cat /var/lib/tuxphone/palette
                    echo '--- encrypted volume state ---'
                    lsblk -o NAME,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS
                """)
                raise SystemExit("OTA post-update checks failed: " + ", ".join(failed))
    print(f"Verified signed OTA {old_version} -> {new_version}, existing PIN login and home data.", flush=True)


def main():
    check_dialpad_detection()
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
            pin = enter_setup(path)
            check_plasma(path)
            check_wizard(path)
            check_keyboard(path)
            check_owner(path, pin)
            check_flathub(path, "login")
            change_language(path, pin)
            check_flathub(path, "relogin")
            if os.environ.get("TUXPHONE_OTA_DISK"):
                ota_update(path, pin, vm)
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
 | head -1)
test -n "$mobile_settings_desktop"
test -f "$mobile_settings_desktop"
! grep -qx 'Hidden=true' "$mobile_settings_desktop"
hidden_systemsettings=0
for desktop in /usr/share/applications/*.desktop; do
  if grep -Eq '^(Exec|TryExec)=([^[:space:]]*/)?systemsettings(6)?([[:space:]]|$)' "$desktop"; then
    override="/usr/local/share/applications/${desktop##*/}"
    test -f "$override"
    grep -qx 'Hidden=true' "$override"
    hidden_systemsettings=1
  fi
done
test "$hidden_systemsettings" = 1
# Plasma Mobile games must not be preinstalled; users may add games later.
if dpkg-query -W -f='${Status}' plasma-mobile-games 2>/dev/null | grep -qx 'install ok installed'; then
  echo 'Plasma Mobile games metapackage must not be installed' >&2
  exit 20
fi
test -x /usr/bin/updatectl
test -x /usr/bin/gpg
test -x /usr/bin/monitor-sensor
test -s /usr/lib/systemd/system/iio-sensor-proxy.service
test -s /etc/ssl/certs/ca-certificates.crt
test -s /etc/pam.d/sudo
test -s /etc/sudoers
visudo -c
test -s /usr/lib/tuxphone/lockscreen.png
systemctl is-active --quiet systemd-timesyncd.service
if systemctl is-active --quiet ssh.service ssh.socket; then exit 19; fi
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



@contextmanager
def qmp_connection(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(30)
        sock.connect(path + ".qmp")
        with sock.makefile("rwb") as stream:
            if "QMP" not in json.loads(stream.readline()):
                raise RuntimeError("Missing QMP greeting")
            call(stream, "qmp_capabilities")
            yield stream


def screenshot(stream, path):
    filename = Path(path).with_name("screen.ppm")
    call(stream, "screendump", filename=str(filename))
    with filename.open("rb") as frame:
        if frame.readline().strip() != b"P6":
            raise RuntimeError("Expected QEMU PPM screenshot")
        width, height = map(int, frame.readline().split())
        if frame.readline().strip() != b"255":
            raise RuntimeError("Expected 8-bit QEMU screenshot")
        pixels = frame.read()
    return width, height, pixels


def tap(stream, x, y):
    def event(kind, axis="x", value=0, tracking_id=1):
        return {"type": "mtt", "data": {"type": kind, "slot": 0,
                                         "axis": axis, "value": value,
                                         "tracking-id": tracking_id}}

    call(stream, "input-send-event", events=[
        event("begin"),
        event("data", "x", round(x * 32767)),
        event("data", "y", round(y * 32767)),
    ])
    time.sleep(0.15)
    call(stream, "input-send-event", events=[event("end", tracking_id=-1)])
    time.sleep(0.4)


def dialpad_height(w, h, initial, frame):
    # Only the outer 5% on each side is wallpaper on BOTH setup pages.
    # The old full-row comparison mistook the vanished locale card for
    # the panel. Trace the contiguous full-width panel from the bottom.
    margin = max(1, w // 20)
    edges = list(range(0, margin, 2)) + list(range(w-margin, w, 2))
    gap = 0
    bottom = None
    top = h
    for y in reversed(range(h)):
        offsets = ((w*y+x)*3 for x in edges)
        changed = sum(initial[i:i+3] != frame[i:i+3] for i in offsets)
        if changed > len(edges) * 0.75:
            if bottom is None:
                bottom = y
            top = y
            gap = 0
        else:
            gap += 1
            if gap > max(4, h // 100):
                break
    if bottom is None or h-top < h//8 or h-top > h*2//3:
        return None
    return h-top


def check_dialpad_detection():
    for w, h, panel in ((360, 640, 172), (720, 1600, 480), (640, 900, 342)):
        first = bytearray(w*h*3)
        for y in range(h//2, h*2//3):
            offset = (y*w+w//10)*3
            first[offset:offset+w*2] = bytes([128])*(w*2)
        bg = bytes(w*h*3)
        assert dialpad_height(w, h, first, bg) is None
        frame = bg[:(h-panel)*w*3] + bytes([64])*(panel*w*3)
        assert dialpad_height(w, h, first, frame) == panel


def enter_setup(path, pin=None):
    # Send real guest touch events. The PIN is generated for this snapshot only.
    with qmp_connection(path) as stream:
        width, height, initial = screenshot(stream, path)
        def state(**expected):
            last = {}
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(40)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    def matches():
                        pid = call(agent, "guest-exec", path="/bin/sh",
                                   arg=["-c", "cat /run/user/$(id -u _greetd)/tuxphone-ui"],
                                   **{"capture-output": True})["pid"]
                        while True:
                            result = call(agent, "guest-exec-status", pid=pid)
                            if result["exited"]:
                                break
                            time.sleep(0.2)
                        if result.get("out-data"):
                            last.update(json.loads(base64.b64decode(result["out-data"])))
                        return all(last.get(k) == v for k, v in expected.items())
                    try:
                        wait_for(matches, f"Greeter did not reach {expected}", duration=120)
                    except SystemExit:
                        print("Last greeter state:", last, flush=True)
                        report(agent, "tail -30 /var/lib/greetd/greeter.log")
                        raise
            print("Greeter confirmed", expected, flush=True)
            return last

        def show_keyboard(step):
            tap(stream, *state(step=step)["input"])
            state(step=step, focus=True)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(30)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    query = """
                        address="unix:path=/run/user/$(id -u _greetd)/bus"
                        setpriv --reuid=_greetd --regid=_greetd --init-groups \\
                            busctl --address="$address" get-property org.kde.KWin \\
                            /VirtualKeyboard org.kde.kwin.VirtualKeyboard visible | grep -qx 'b true'
                    """
                    wait_for(lambda: guest_check(agent, query), "Plasma Keyboard did not open in setup")

        def type_keys(keys):
            # Physical key positions. Verify the resulting character in Qt.
            for key in keys:
                call(stream, "send-key", keys=[{"type": "qcode", "data": str(key)}], **{"hold-time": 70})
                time.sleep(0.24)

        first = pin is None
        if first:
            ui = state(step=-1, language="de_DE", keyboardLayout="de")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            type_keys(["down"] * 3 + ["ret"])
            ui = state(languageOpen=False, language="en_US", keyboardLayout="us", action="Next")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            type_keys(["up", "up", "ret"])
            ui = state(languageOpen=False, language="de_CH", keyboardLayout="ch", action="Weiter")
            tap(stream, *ui["keyboards"])
            state(keyboardOpen=True)
            type_keys(["down"] * 3 + ["ret"])
            ui = state(keyboardOpen=False, keyboardLayout="us", language="de_CH")
            tap(stream, *ui["next"])
            show_keyboard(0)
            type_keys("y")
            state(mapped=True)  # Swiss QWERTZ would produce Z
            type_keys(["backspace"])
            state(empty=True)
            type_keys("tuxcheck")
            state(named=True, valid=True)
            type_keys(["ret"])
            state(step=1, suggested=True, focus=True)
            type_keys(["ret"])
            pin = [int(secrets.choice("0123456789")) for _ in range(4)]
        for attempt in range(2 if first else 1):
            if not first:
                state(step=4, language="fr_CH", action="Connexion")
            show_keyboard(2 + attempt if first else 4)
            if first and attempt == 0:
                # Compare a known hardware-key sequence with the touch confirmation.
                type_keys(pin)
                # Wait until the PIN field has regained focus after the
                # onPinStepChanged input-method reset before sending Enter.
                state(complete=True, valid=True, focus=True)
                type_keys(["ret"])
                state(step=3, empty=True)
            elif first:
                w, h = width, height
                previous = None

                def stable_panel():
                    nonlocal previous
                    sw, sh, frame = screenshot(stream, path)
                    assert (sw, sh) == (w, h)
                    measured = dialpad_height(w, h, initial, frame)
                    stable = measured is not None and measured == previous
                    previous = measured
                    return stable

                wait_for(stable_panel, "No stable PIN panel at bottom of frame")
                print(f"Dialpad panel {w}x{previous} in {w}x{h}", flush=True)
                size = min(w, previous)
                for digit in pin:
                    row, col = divmod((digit or 11) - 1, 3)
                    tap(stream, 0.5 + (col - 1.5) * size / (4*w),
                        1 - (3.5 - row) * previous / (4*h))
                state(step=3, complete=True, valid=True)
                type_keys(["ret"])
            else:
                # Touch input is tested independently. Use deterministic QMP key
                # events for the post-OTA re-authentication to avoid coordinate
                # drift when the virtual keypad changes its occupied screen area.
                type_keys(pin)
                state(complete=True, valid=True)
                call(stream, "send-key", keys=[{"type": "qcode", "data": "ret"}],
                     **{"hold-time": 70})
    return pin


def check_wizard(path):
    # Check the actual wizard process rather than relying on plasmashell's locale.
    script = r"""
        set -eu
        pid=$(pgrep -u tuxcheck -f '^/usr/lib/tuxphone/plasma-mobile-initial-start( |$)' | head -1)
        test -n "$pid"
        envfile="/proc/$pid/environ"
        tr '\000' '\n' <"$envfile" | grep -qx 'LANGUAGE=de_CH'
        tr '\000' '\n' <"$envfile" | grep -qx 'LC_MESSAGES=de_CH.UTF-8'
        tr '\000' '\n' <"$envfile" | grep -q '^XDG_DATA_DIRS=/usr/lib/tuxphone/wizard-data:'
    """
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            wait_for(lambda: guest_check(agent, script),
                     "Plasma setup did not inherit the German locale and wallpaper directory")


def check_plasma(path):
    script = """
    set -eu
    grep -qx LayoutList=us /home/tuxcheck/.config/kxkbrc || exit 31
    grep -qx enabledLocales=en_US /home/tuxcheck/.config/plasmakeyboardrc || exit 32
    grep -qx LANG=de_CH.UTF-8 /home/tuxcheck/.config/plasma-localerc || exit 33
    test "$(cat /var/lib/tuxphone/owner)" = tuxcheck || exit 20
    source=$(findmnt --nofsroot -n -M /home/tuxcheck -o SOURCE) || exit 21
    device=$(readlink -f "$source") || exit 26
    mapper=/sys/class/block/${device##*/}
    grep -q '^CRYPT-LUKS2-' "$mapper/dm/uuid" || exit 26
    # homed stores LUKS inside a GPT partition of the backing image.
    set -- "$mapper"/slaves/*
    test "$#" = 1 && cryptsetup isLuks "/dev/${1##*/}" || exit 28
    setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups sh -ec '
        probe=$(mktemp /home/tuxcheck/.tuxphone-check.XXXXXX)
        rm -f "$probe"
    ' || exit 29
    sid=$(loginctl show-seat seat0 -p ActiveSession --value)
    test -n "$sid" || exit 27
    test "$(loginctl show-session "$sid" -p Name --value)" = tuxcheck || exit 27
    test "$(loginctl show-session "$sid" -p Type --value)" = wayland || exit 27
    pgrep -u tuxcheck -x kwin_wayland >/dev/null || exit 22
    pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
    test -n "$pid" || exit 23
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_PLATFORM=phone:handset' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_DEFAULT_SHELL=org.kde.plasma.mobileshell' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -Eq '^LANG=de_CH[.](UTF-8|utf8)$' || exit 30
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
                                  25: "Plasma Keyboard", 26: "LUKS2 mapping",
                                  27: "active Wayland login", 28: "LUKS header on the backing device",
                                  29: "write access as the signed-in user",
                                  30: "German locale in the Plasma session"}.get(code, code), flush=True)
                            last = code
                        break
                    time.sleep(2)
                time.sleep(8)
            report(stream, """
            systemctl --failed --no-pager
            journalctl -b -u 'tuxphone-account@*' -u systemd-homed -u greetd --no-pager -n 55
            journalctl -b _COMM=kwin_wayland --no-pager -n 12
            tail -n 45 /var/lib/greetd/greeter.log
            tail -n 60 "/run/user/$(id -u tuxcheck)/tuxphone-session.log" || true
            pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
            if test -n "$pid"; then
                tr '\\000' '\\n' <"/proc/$pid/environ" | grep -E '^(LANG|LANGUAGE|LC_ALL|LC_MESSAGES)=' || true
            fi
            loginctl list-sessions
            findmnt -M /home/tuxcheck -o SOURCE,FSROOT,FSTYPE,OPTIONS
            lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS
            ps -eo user,pid,comm | grep -Ei 'tuxcheck|greetd|kwin'
            """)
            raise SystemExit("No verified Plasma Mobile login in the disposable VM")


KEYBOARD_PROBE = r'''
import os
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.loadData(b"""
import QtQuick
import QtQuick.Window
Window {
    visibility: Window.FullScreen
    color: "#284967"
    TextInput {
        anchors.fill: parent
        color: "white"
        font.pixelSize: 28
        verticalAlignment: TextInput.AlignVCenter
        TapHandler {
            onTapped: {
                parent.forceActiveFocus()
                Qt.inputMethod.show()
            }
        }
        onTextChanged: {
            if (/[a-z]/i.test(text)) Qt.quit()
        }
    }
}
""")
window = engine.rootObjects()[0]
runtime = Path(os.environ['XDG_RUNTIME_DIR'])

def ready():
    (runtime / 'tuxphone-keyboard-probe').touch()
    window.frameSwapped.disconnect(ready)

window.frameSwapped.connect(ready)
engine.quit.connect(app.quit)
raise SystemExit(app.exec())
'''


def guest_check(stream, script):
    pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", script])["pid"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = call(stream, "guest-exec-status", pid=pid)
        if result["exited"]:
            return result.get("exitcode") == 0
        time.sleep(0.5)
    raise RuntimeError("Guest command timed out after 30 seconds")


def wait_for(check, message, duration=90):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    raise SystemExit(message)


def check_keyboard(path):
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(30)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            shell = r'''
                set -eu
                runtime=/run/user/$(id -u tuxcheck)
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                display=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p')
                test -n "$display"
                exec runuser -u tuxcheck -- env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
                    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" QT_QPA_PLATFORM=wayland \
                    /usr/bin/python3 -I -c "$1"
            '''
            process = call(agent, "guest-exec", path="/bin/sh",
                           arg=["-c", shell, "keyboard-probe", KEYBOARD_PROBE])["pid"]
            wait_for(lambda: guest_check(
                agent, 'test -f "/run/user/$(id -u tuxcheck)/tuxphone-keyboard-probe"'),
                "Qt input probe did not render in Plasma Mobile")
            time.sleep(3)
            width, height, before = screenshot(qmp, path)
            tap(qmp, 0.5, 0.25)
            keyboard_query = r'''
                address="unix:path=/run/user/$(id -u tuxcheck)/bus"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups \
                    busctl --address="$address" get-property org.kde.KWin \
                    /VirtualKeyboard org.kde.kwin.VirtualKeyboard
            '''.strip() + " "
            try:
                wait_for(lambda: guest_check(agent, keyboard_query + "visible | grep -qx 'b true'"),
                         "Touching the Qt input did not show Plasma Keyboard")
            except SystemExit:
                report(agent, '\n'.join(keyboard_query + prop for prop in
                            ("available", "activeClientSupportsTextInput", "active", "visible")))
                raise
            time.sleep(3)
            new_width, new_height, after = screenshot(qmp, path)
            if (new_width, new_height) != (width, height):
                raise SystemExit("QEMU output changed size during the keyboard test")

            # Detect a sustained region, not a single changed row.
            changed = set()
            for row in range(height // 3, height - 4, 4):
                offset = row * width * 3
                if sum(before[i:i + 3] != after[i:i + 3]
                       for i in range(offset, offset + width * 3, 3)) > width // 2:
                    changed.add(row)
            starts = sorted(y for y in changed if all(y + d in changed for d in (4, 8, 12, 16)))
            if not starts:
                raise SystemExit("Plasma Keyboard did not appear in the QEMU frame")
            top = starts[0]
            print(f"Keyboard candidate region: y={top}..{height}, frame={width}x{height}", flush=True)

            def typed_letter():
                result = call(agent, "guest-exec-status", pid=process)
                if result["exited"] and result.get("exitcode") != 0:
                    raise SystemExit("Qt input probe exited with an error")
                return result["exited"]

            # Try several interior alphabet-row positions; require real input.
            for fraction, x in ((0.26, 0.23), (0.43, 0.45), (0.58, 0.55),
                                (0.35, 0.65), (0.50, 0.30)):
                y = (top + fraction * (height - top)) / height
                print(f"Touch keyboard at {x:.3f}, {y:.3f}", flush=True)
                tap(qmp, x, y)
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if typed_letter():
                        break
                    time.sleep(0.5)
                else:
                    continue
                break
            else:
                report(agent, '\n'.join(keyboard_query + prop for prop in
                            ("available", "activeClientSupportsTextInput", "active", "visible")))
                raise SystemExit("Tapping Plasma Keyboard did not type a letter")
            print("Confirmed touch setup and a letter typed with Plasma Keyboard in the mobile session.")


# Folio loads its model during shell startup. KConfig may defer the disk write
# until after the wizard. Query the actual containment without changing its data.
FOLIO_CHECK = r"""
set -eu
runtime=/run/user/$(id -u tuxcheck)
setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env HOME=/home/tuxcheck \
    XDG_RUNTIME_DIR="$runtime" DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    /usr/bin/python3 -u - "$1" <<'PY'
import dbus, json, sys
from pathlib import Path

expected = json.loads(Path('/usr/lib/tuxphone/favorites').read_text())
if len(expected) != 4:
    sys.exit("Expected four packaged Folio favourites")
print("Connecting to Plasma session bus")
bus = dbus.SessionBus()
query = '''
var screens = desktopsForActivity(currentActivity());
var result = [];
for (var i = 0; i < screens.length; i++) {
    var d = screens[i];
    if (d.type !== "org.kde.plasma.mobile.homescreen.folio") continue;
    d.currentConfigGroup = ["Folio"];
    result.push([d.id, d.readConfig("favorites", "[]")]);
}
print(JSON.stringify(result));
'''
# The signature is known. Avoid a separate proxy introspection round trip.
print("Reading active Folio containment")
reply = bus.call_blocking("org.kde.plasmashell", "/PlasmaShell",
                          "org.kde.PlasmaShell", "evaluateScript", "s", (query,), timeout=35)
print("Folio reply:", str(reply)[:1024])
rows = json.loads(str(reply))
if not rows:
    sys.exit("No Folio desktop for the current activity")
for desktop, raw in rows:
    if json.loads(raw) != expected:
        sys.exit(f"Folio {desktop}: got {raw}, expected {expected}")
    if sys.argv[1] == "persisted":
        path = Path.home() / ".config/plasma-org.kde.plasma.mobileshell-appletsrc"
        group = ""
        for line in path.read_text().splitlines():
            if line.startswith("["):
                group = line
            elif group == f"[Containments][{desktop}][Folio]" and line.startswith("favorites="):
                if json.loads(line.partition("=")[2]) == expected:
                    break
        else:
            sys.exit(f"Folio {desktop}: favourites not persisted after reboot")
PY
"""


def check_folio(agent, phase):
    # Retry transient shell startup failures without launching overlapping probes.
    deadline = time.monotonic() + 180
    attempt = 0
    while (remaining := deadline - time.monotonic()) > 6:
        attempt += 1
        limit = min(55, int(remaining) - 5)
        pid = call(agent, "guest-exec", path="/usr/bin/timeout",
                   arg=["-k", "2s", f"{limit}s", "/bin/sh", "-c",
                        FOLIO_CHECK, "folio", phase],
                   **{"capture-output": True})["pid"]
        while True:
            status = call(agent, "guest-exec-status", pid=pid)
            if status["exited"]:
                break
            if time.monotonic() >= deadline:
                raise SystemExit(f"Folio {phase}: guest agent did not return probe {pid} within 180s")
            time.sleep(0.5)
        code = status.get("exitcode")
        print(f"Folio {phase} attempt {attempt}: exit={code}, signal={status.get('signal')}", flush=True)
        for key in ("out-data", "err-data"):
            if status.get(key):
                print(base64.b64decode(status[key]).decode(errors="replace"), flush=True)
        if code == 0:
            return
        if code == 124:
            print(f"Folio {phase}: guest probe exceeded {limit}s", flush=True)
        time.sleep(2)
    raise SystemExit(f"Folio {phase}: no successful check within 180s")


def check_owner(path, pin):
    # A disposable PIN goes to sudo over stdin. Never put it in argv or logs.
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            script = r"""
                set -eu
                cfg=/home/tuxcheck/.config
                # KConfig may omit user entries identical to inherited defaults.
                # Read the effective value with the running Plasma session's paths.
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
                scheme=$(setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups \
                    env HOME=/home/tuxcheck XDG_CONFIG_HOME="$cfg" XDG_CONFIG_DIRS="$dirs" \
                    XDG_RUNTIME_DIR=/run/user/$(id -u tuxcheck) \
                    kreadconfig6 --file kdeglobals --group General --key ColorScheme)
                test "$scheme" = BreezeDark
                grep -qx 'colorScheme=BreezeModified' "$cfg/qmlkonsolerc"
                grep -qx 'Image=file:///usr/lib/tuxphone/lockscreen.png' "$cfg/kscreenlockerrc"
                test "$(df -B1 --output=avail /home | tail -1)" -gt 1073741824
                findmnt -n -M /usr -O ro
                id -nG tuxcheck | tr ' ' '\n' | grep -qx sudo
                test "$(passwd -S root | cut -d' ' -f2)" = L
            """
            try:
                wait_for(lambda: guest_check(agent, script), "Owner defaults or filesystem checks failed")
            except SystemExit:
                # Trace only the configuration checks, never the PIN or sudo input.
                report(agent, "set -x\n" + script)
                report(agent, r"""
                    cd /home/tuxcheck/.config || exit 1
                    grep -HE '^(ColorScheme|colorScheme|Image|favorites)=' kdeglobals qmlkonsolerc kscreenlockerrc plasma-org.kde.plasma.mobileshell-appletsrc
                    df -B1 /home
                    findmnt -M /usr
                    id tuxcheck
                    passwd -S root
                """)
                raise
            commands = r"""
                set -eu
                sudo -k
                if sudo -n true 2>/dev/null; then exit 1; fi
                sudo -S -p "" systemctl start ssh.service
                systemctl is-active --quiet ssh.service
                sudo -S -p "" systemctl stop ssh.service
                if systemctl is-active --quiet ssh.service; then exit 1; fi
            """
            process = call(agent, "guest-exec", path="/usr/bin/setpriv",
                           arg=["--reuid=tuxcheck", "--regid=tuxcheck", "--init-groups",
                                "/bin/sh", "-c", commands],
                           **{"input-data": base64.b64encode(
                               (("".join(map(str, pin)) + "\n") * 2).encode()).decode()})["pid"]

            def done():
                status = call(agent, "guest-exec-status", pid=process)
                if status["exited"] and status.get("exitcode") != 0:
                    raise SystemExit("Authenticated sudo or SSH lifecycle failed")
                return status["exited"]

            wait_for(done, "SSH lifecycle timed out", duration=180)
            checks = (
                ("SSH effective configuration", r"""
                    set -eu
                    mkdir -p /run/sshd
                    /usr/sbin/sshd -T -f /etc/ssh/sshd_config \
                        -C user=root,host=localhost,addr=127.0.0.1 >/run/ssh-policy
                """),
                ("SSH root login policy", "grep -Eiq '^[[:space:]]*permitrootlogin[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH password policy", "grep -Eiq '^[[:space:]]*passwordauthentication[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH public-key policy", "grep -Eiq '^[[:space:]]*authenticationmethods[[:space:]]+publickey([[:space:]]|$)' /run/ssh-policy"),
                ("SSH persistent Ed25519 public host key", "test -s /etc/ssh/ssh_host_ed25519_key.pub"),
            )
            failed = []
            for name, script in checks:
                ok = guest_check(agent, script)
                print(f"{name}: {'PASS' if ok else 'FAIL'}", flush=True)
                if not ok:
                    failed.append(name)
            if failed:
                report(agent, r"""
                    set +e
                    echo '--- sshd_config ---'
                    cat /etc/ssh/sshd_config
                    echo '--- sshd_config.d ---'
                    ls -la /etc/ssh/sshd_config.d
                    for file in /etc/ssh/sshd_config.d/*.conf; do
                        test -f "$file" && { echo "--- $file ---"; cat "$file"; }
                    done
                    echo '--- effective sshd policy (root context) ---'
                    wc -c /run/ssh-policy
                    cat /run/ssh-policy
                    echo '--- explicit sshd evaluation ---'
                    /usr/sbin/sshd -T -f /etc/ssh/sshd_config -C user=root,host=localhost,addr=127.0.0.1 2>&1
                    echo '--- sshd config validation ---'
                    /usr/sbin/sshd -t 2>&1
                    echo '--- host keys ---'
                    ls -l /etc/ssh/ssh_host_*_key.pub
                    systemctl cat ssh.service
                """)
                raise SystemExit("SSH checks failed: " + ", ".join(failed))


OWNER_SCHEME = r'''
set -eu
pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
test -n "$pid"
dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env HOME=/home/tuxcheck XDG_CONFIG_HOME=/home/tuxcheck/.config XDG_CONFIG_DIRS="$dirs" XDG_RUNTIME_DIR=/run/user/$(id -u tuxcheck) kreadconfig6 --file kdeglobals --group General --key ColorScheme
'''


def check_flathub(path, phase):
    # start.sh --test uses -nic none. Run through the actual owner manager
    # so HOME, the session bus and XDG directories match Plasma's.
    import shlex

    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            def owner(script):
                return guest_check(agent, "systemd-run --quiet --wait --pipe --user --expand-environment=no "
                                   "--machine=tuxcheck@.host /bin/sh -ec " +
                                   shlex.quote(r"""
                    test "$(id -un)" = tuxcheck
                    test "$HOME" = /home/tuxcheck
                    marker="${XDG_STATE_HOME:-$HOME/.local/state}/tuxphone/flathub-initialized"
                    unit=tuxphone-flathub.service
                    present() {
                        names=$(flatpak remotes --user --show-disabled --columns=name) || return 1
                        test "$(printf '%s\n' "$names" | grep -cx flathub)" = 1
                    }
                    done_ok() {
                        test -O "$marker" && test -f "$marker" &&
                        test "$(systemctl --user show "$unit" -p ActiveState --value)" = inactive
                    }
                """ + script))

            def require(script, label, duration=0):
                try:
                    wait_for(lambda: owner(script), label, duration or 1)
                except SystemExit:
                    report(agent, "journalctl -b --no-pager -n 50 _SYSTEMD_USER_UNIT=tuxphone-flathub.service; ls -l /home/tuxcheck/.local/state/tuxphone; systemctl --user --machine=tuxcheck@.host status tuxphone-flathub.service")
                    raise

            if not guest_check(agent, r"""
                set -e
                names=$(flatpak remotes --system --show-disabled --columns=name)
                ! echo "$names" | grep -qx flathub
            """):
                raise SystemExit("Unexpected system Flathub remote or unreadable installation")

            if phase == "removed":
                require(r"""
                    done_ok
                    names=$(flatpak remotes --user --show-disabled --columns=name)
                    ! echo "$names" | grep -qx flathub
                """, "Removed source returned after OTA")
                # Exercise migration of an uninitialised profile on the updated /usr.
                require('rm "$marker" && systemctl --user start "$unit"', "Cannot simulate old profile")
                require("done_ok && present", "OTA profile migration failed", 90)
                return

            require("done_ok && present", "Missing offline user Flathub or marker: " + phase, 90)
            if phase == "login":
                require(r"""
                    test -s "$HOME/.local/share/flatpak/repo/flathub.trustedkeys.gpg"
                    grep -qx 'gpg-verify=true' "$HOME/.local/share/flatpak/repo/config"
                    QT_QPA_PLATFORM=offscreen python3 - <<'PY'
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPluginLoader
app = QApplication([])
plugin = QPluginLoader("/usr/lib/aarch64-linux-gnu/qt6/plugins/discover/flatpak-backend.so")
if not plugin.instance():
    raise SystemExit(plugin.errorString())
PY
                """, "Discover Flatpak plugin or signing key unavailable")
                # Keep the existing remote disabled and compare its configuration.
                require(r"""
                    flatpak remote-modify --user --disable flathub
                    sha256sum "$HOME/.local/share/flatpak/repo/config" > "$HOME/config.sha256"
                    rm "$marker"
                    systemctl --user start "$unit"
                """, "Cannot prepare existing remote test")
                require('done_ok && sha256sum -c "$HOME/config.sha256"', "Existing source changed", 45)
                return

            require(r"""
                sha256sum -c "$HOME/config.sha256"
                flatpak remote-delete --user flathub
                systemctl --user start "$unit"
            """, "Login changed existing Flathub")
            require('done_ok && ! present', "Deleted source was restored", 30)
            if os.environ.get("TUXPHONE_OTA_DISK"):
                # Carry an intentional deletion across the actual reboot.
                return

            # Simulate an old profile without a marker. Force a real failure
            # before registration by blocking the state directory temporarily.
            require(r"""
                rm "$marker"
                dir=$(dirname "$marker")
                mv "$dir" "$dir.saved"
                touch "$dir"
                systemctl --user start "$unit"
            """, "Cannot inject a temporary state error")
            require(r"""
                test "$(systemctl --user show "$unit" -p SubState --value)" = auto-restart &&
                test ! -e "$marker" && ! present
            """, "Failure did not schedule a retry", 20)
            require(r"""
                dir=$(dirname "$marker")
                rm "$dir"
                mv "$dir.saved" "$dir"
            """, "Cannot restore state directory")
            require("done_ok && present", "Automatic retry failed", 90)


def change_language(path, pin):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, """
                set -eu
                grep -qx de_CH /var/lib/tuxphone/locale
                test "$(stat -c %u:%a /var/lib/tuxphone/locale)" = 0:644
                systemd-run --quiet --wait --pipe --user --machine=tuxcheck@.host \
                    kwriteconfig6 --notify --file plasma-localerc --group Translations --key LANGUAGE fr_CH
            """):
                raise SystemExit("Cannot change Plasma language")
            wait_for(lambda: guest_check(agent, "grep -qx fr_CH /var/lib/tuxphone/locale"),
                     "Plasma language did not reach greeter")
            if not guest_check(agent, """
                sid=$(loginctl show-seat seat0 -p ActiveSession --value)
                test "$(loginctl show-session "$sid" -p Name --value)" = tuxcheck &&
                    loginctl terminate-session "$sid"
            """):
                raise SystemExit("Cannot log out of Plasma")
    wait_for(lambda: ready(path), "No greeter after logout", duration=300)
    enter_setup(path, pin)
    check_plasma(path)
    verify_language(path)


def verify_language(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, r"""
                set -eu
                pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LANGUAGE=fr_CH'
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LC_MESSAGES=fr_CH.UTF-8'
                grep -qx LANGUAGE=fr_CH /home/tuxcheck/.config/plasma-localerc
            """):
                raise SystemExit("Changed translation language lost after login")


def ota_update(path, pin, vm):
    old_version = Path("version.txt").read_text().strip()
    new_version = Path("ota-version.txt").read_text().strip()
    assert old_version.isdecimal() and new_version.isdecimal() and new_version > old_version
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            stage = r'''
                exec >/dev/ttyAMA0 2>&1
                set -eux
                . /usr/lib/os-release
                test "$VERSION_ID" = "$1"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups sh -ec '
                    printf "%s\n" "$1" >/home/tuxcheck/ota-test-marker
                ' marker "$1"
                sha256sum /etc/ssh/ssh_host_ed25519_key.pub >/var/lib/tuxphone/hostkey.sha256
                flatpak --version
                plasma_pid=$(pgrep -u tuxcheck -x plasmashell | head -1)
                test -n "$plasma_pid"
                plasma_env="/proc/$plasma_pid/environ"
                session_env() {
                    tr '\000' '\n' <"$plasma_env" | sed -n "s/^$1=//p" | head -1
                }
                runtime=$(session_env XDG_RUNTIME_DIR)
                wayland=$(session_env WAYLAND_DISPLAY)
                bus=$(session_env DBUS_SESSION_BUS_ADDRESS)
                test -n "$runtime" && test -n "$wayland" && test -n "$bus"
                setpriv --reuid=tuxcheck --regid=tuxcheck --init-groups env \
                    HOME=/home/tuxcheck XDG_CONFIG_HOME=/home/tuxcheck/.config \
                    XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$wayland" \
                    DBUS_SESSION_BUS_ADDRESS="$bus" QT_QPA_PLATFORM=wayland \
                    plasma-apply-colorscheme BreezeLight
                for i in $(seq 1 30); do
                    if grep -qx BreezeLight /var/lib/tuxphone/palette; then break; fi
                    sleep 1
                done
                grep -qx BreezeLight /var/lib/tuxphone/palette
                test "$(''' + OWNER_SCHEME + r''')" = BreezeLight
                mkdir -p /run/tuxphone-feed /etc/sysupdate.d
                mount -o ro /dev/vdb /run/tuxphone-feed
                for config in /usr/lib/sysupdate.d/*.transfer; do
                    sed 's|^Path=https://tuxphone-test.invalid/feed/|Path=http://127.0.0.1:8080/|' "$config" \
                        >"/etc/sysupdate.d/${config##*/}"
                done
                systemd-run --unit=tuxphone-test-feed --service-type=exec \
                    /usr/bin/python3 -m http.server --bind 127.0.0.1 --directory /run/tuxphone-feed 8080
                /usr/bin/python3 -c 'import time, urllib.request
for i in range(30):
    try:
        urllib.request.urlopen("http://127.0.0.1:8080/SHA256SUMS", timeout=1).close()
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Local OTA feed did not start")'
                owner() {
                    systemd-run --quiet --wait --pipe --user --machine=tuxcheck@.host "$@"
                }
                candidate=$(owner /usr/bin/updatectl check)
                printf '%s\n' "$candidate"
                printf '%s\n' "$candidate" | grep -F -- "$2"
                owner /usr/bin/updatectl update
                bootctl list --no-pager
            '''
            print(f"Installing signed OTA {old_version} -> {new_version}.", flush=True)
            pid = call(agent, "guest-exec", path="/bin/sh", arg=["-c", stage, "ota", old_version, new_version])["pid"]

            def installed():
                result = call(agent, "guest-exec-status", pid=pid)
                if not result["exited"]:
                    return False
                if result.get("exitcode") != 0:
                    raise SystemExit("Failed to stage a signed OTA update")
                return True

            try:
                # TCG can transfer and verify the full /usr image at about 1 MiB/s.
                wait_for(installed, "Timed out installing the signed OTA update", duration=3600)
            except SystemExit:
                report(agent, """
                    journalctl -u tuxphone-test-feed -u systemd-sysupdated --no-pager -n 60
                    lsblk -o NAME,PARTLABEL,TYPE,SIZE,MOUNTPOINTS
                    ps -eo pid,ppid,state,wchan:24,etime,args | grep -E 'sysupdate|systemd-pull|http.server'
                """)
                raise
            call(agent, "guest-exec", path="/usr/bin/systemctl", arg=["reboot", "--no-block"])

    # Start polling immediately; booted_update already tolerates the reboot gap
    # and waits for both the guest agent and the updated system version.
    def booted_update():
        if vm.poll() is not None:
            raise SystemExit("QEMU exited while rebooting into the OTA update")
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(12)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    version_ok = guest_check(
                        agent, f'. /usr/lib/os-release; test "$VERSION_ID" = {new_version}')
            return version_ok and ready(path)
        except (OSError, ValueError):
            return False

    wait_for(booted_update, "Did not boot the updated system version", duration=600)
    time.sleep(15)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, 'grep -qx ColorScheme=BreezeLight /run/user/$(id -u _greetd)/tuxphone-greeter/kdeglobals'):
                raise SystemExit("Greeter lost Light Mode on OTA")
    enter_setup(path, pin)
    check_plasma(path)
    verify_language(path)
    check_flathub(path, "removed")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            checks = (
                ("encrypted-home test marker", f'test "$(cat /home/tuxcheck/ota-test-marker)" = {old_version}'),
                ("persistent SSH host-key integrity", "sha256sum -c /var/lib/tuxphone/hostkey.sha256"),
                ("persisted user color scheme", 'test "$(' + OWNER_SCHEME + ')" = BreezeLight'),
                ("persisted terminal color scheme", "grep -qx colorScheme=BreezeModified /home/tuxcheck/.config/qmlkonsolerc"),
                ("sudoers syntax", "visudo -c"),
                ("previous boot entry", f"bootctl list --no-pager | grep -Fq Tuxphone_{old_version}"),
                ("updated /usr mount", "findmnt --nofsroot -n -M /usr -o SOURCE"),
            )
            failed = []
            for label, command in checks:
                passed = guest_check(agent, command)
                print(f"OTA post-update check — {label}: {'PASS' if passed else 'FAIL'}", flush=True)
                if not passed:
                    failed.append(label)
            if failed:
                report(agent, """
                    echo '--- home mount and marker ---'
                    findmnt -M /home
                    ls -l /home/tuxcheck/ota-test-marker
                    echo '--- boot entries ---'
                    bootctl list --no-pager
                    echo '--- usr mount ---'
                    findmnt --nofsroot -n -M /usr -o SOURCE,FSTYPE,OPTIONS
                    echo '--- persisted settings ---'
                    echo '--- KDE effective color scheme ---'
                    """ + OWNER_SCHEME + """
                    echo '--- raw KDE config ---'
                    grep -HnE 'ColorScheme|colorScheme' /home/tuxcheck/.config/kdeglobals /home/tuxcheck/.config/qmlkonsolerc || true
                    echo '--- mirrored pre-login palette ---'
                    cat /var/lib/tuxphone/palette
                    echo '--- encrypted volume state ---'
                    lsblk -o NAME,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS
                """)
                raise SystemExit("OTA post-update checks failed: " + ", ".join(failed))
    print(f"Verified signed OTA {old_version} -> {new_version}, existing PIN login and home data.", flush=True)


def main():
    check_dialpad_detection()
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
            pin = enter_setup(path)
            check_plasma(path)
            check_wizard(path)
            check_keyboard(path)
            check_owner(path, pin)
            check_flathub(path, "login")
            change_language(path, pin)
            check_flathub(path, "relogin")
            if os.environ.get("TUXPHONE_OTA_DISK"):
                ota_update(path, pin, vm)
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
