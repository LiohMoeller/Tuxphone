"""Check the actual QCOW2 in a disposable QEMU snapshot with no network."""
import base64
import hashlib
import shutil
import threading
import json
import math
import os
import re
import secrets
import shlex
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager, nullcontext

DPMS_PROBE = r"""
# Query KWin's native DPMS protocol directly. Unlike kscreen-doctor --dpms
# show, this receives the initial state even if Qt has already dispatched it.
import os
import socket
import struct

def words(*values):
    return struct.pack("=" + "I" * len(values), *values)

def string(value):
    data = value.encode() + b"\0"
    return words(len(data)) + data + b"\0" * (-len(data) % 4)

with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(10)
    client.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
    with client.makefile("rb") as stream:
        def send(obj, opcode, payload):
            client.sendall(words(obj, ((8 + len(payload)) << 16) | opcode) + payload)

        def receive():
            obj, header = struct.unpack("=II", stream.read(8))
            payload = stream.read((header >> 16) - 8)
            opcode = header & 0xffff
            if obj == 1 and opcode == 0:
                raise RuntimeError("Wayland protocol error: " + repr(payload))
            return obj, opcode, payload

        # wl_display.get_registry and sync, then find the single VM output.
        send(1, 1, words(2))
        send(1, 0, words(3))
        outputs = []
        manager = None
        while True:
            obj, opcode, payload = receive()
            if obj == 3 and opcode == 0:
                break
            if obj == 2 and opcode == 0:
                name, length = struct.unpack_from("=II", payload)
                interface = payload[8:8 + length - 1].decode()
                if interface == "wl_output":
                    outputs.append(name)
                elif interface == "org_kde_kwin_dpms_manager":
                    manager = name
        if len(outputs) != 1 or manager is None:
            raise RuntimeError("Expected one KWin DPMS output, got " + repr((outputs, manager)))

        # wl_registry.bind, manager.get: subscribing is read-only.
        send(2, 0, words(outputs[0]) + string("wl_output") + words(1, 4))
        send(2, 0, words(manager) + string("org_kde_kwin_dpms_manager") + words(1, 5))
        send(5, 0, words(6, 4))
        supported = mode = None
        while True:
            obj, opcode, payload = receive()
            if obj != 6:
                continue
            if opcode == 0:
                supported, = struct.unpack("=I", payload)
            elif opcode == 1:
                mode, = struct.unpack("=I", payload)
            elif opcode == 2:
                if supported != 1 or mode not in (0, 1, 2, 3):
                    raise RuntimeError("Unsupported or incomplete DPMS state " + repr((supported, mode)))
                print("dpms mode: " + ("on" if mode == 0 else "off"))
                break
"""

CHECK = r"""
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
test "$(dpkg-query -W -f='${Status}' plasma-discover-backend-flatpak)" = 'install ok installed'
test "$(dpkg-query -W -f='${Status}' plasma-mobile-full)" = 'install ok installed'
for file in /usr/lib/aarch64-linux-gnu/qt6/plugins/plasma/kcms/systemsettings/kcm_updates.so /usr/share/applications/kcm_updates.desktop; do
  disabled="/usr/lib/tuxphone/disabled-kcms/${file##*/}"
  test ! -e "$file"
  test -s "$disabled"
  test "$(dpkg-divert --truename "$file")" = "$disabled"
done
# Keep the mobile settings app, but hide the desktop System Settings launcher.
test "$(dpkg-query -W -f='${Status}' plasma-settings)" = 'install ok installed'
# The desktop multi-user plugin itself must not be discoverable.
desktop_users=/usr/lib/aarch64-linux-gnu/qt6/plugins/plasma/kcms/systemsettings/kcm_users.so
disabled_users=/usr/lib/tuxphone/disabled-kcms/kcm_users.so
test ! -e "$desktop_users"
test -s "$disabled_users"
test "$(dpkg-divert --truename "$desktop_users")" = "$disabled_users"
mobile_settings_desktop=$(dpkg-query -L plasma-settings | grep -E '/applications/[^/]+[.]desktop$' | head -1)
test -n "$mobile_settings_desktop"
test -f "$mobile_settings_desktop"
! grep -qx 'Hidden=true' "$mobile_settings_desktop"
python3 -I - <<'PYSETTINGS'
from pathlib import Path
source=Path("/usr/share/applications")
ids=("systemsettings.desktop","kdesystemsettings.desktop","systemsettings6.desktop",
     "org.kde.systemsettings.desktop","org.kde.systemsettings6.desktop")
launchers=[source / name for name in ids if (source / name).is_file()]
assert launchers
for item in launchers:
    primary=item.read_text().split("[Desktop Entry]",1)[1].split("\n[",1)[0]
    assert "Hidden=true" in primary.splitlines(),item
assert not Path("/usr/lib/tuxphone/settings_launchers.py").exists()
overrides=Path("/usr/lib/tuxphone/desktop-data/applications")
assert not any((overrides/name).exists() for name in ids)
PYSETTINGS
test -x /usr/lib/tuxphone/qa/tuxphone-settings-menu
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
            pid = call(stream, "guest-exec", path="/bin/sh",
                       arg=["-c", ("set -x\n" if diagnose else "") + CHECK],
                       **({"capture-output": True} if diagnose else {}))["pid"]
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
                        for key in ("out-data", "err-data"):
                            if result.get(key):
                                print(base64.b64decode(result[key]).decode(errors="replace"), flush=True)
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
            print("Guest readiness probe timed out", flush=True)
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


def portrait_ring_counts(width, height, pixels, center, diameter, viewport, color):
    """Count native screenshot pixels around the four quadrants of the ring."""
    if len(pixels) != width * height * 3 or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("Invalid portrait screenshot or colour")
    sx, sy = width / viewport[0], height / viewport[1]
    assert math.isclose(sx, sy, rel_tol=0.02), (width, height, viewport)
    cx, cy = center[0] * width, center[1] * height
    radius = diameter * sx / 2
    tolerance = max(2.5, 3 * sx)
    rgb = tuple(bytes.fromhex(color[1:]))
    counts = [0] * 4
    assert 0 < cx-radius-tolerance and cx+radius+tolerance < width
    assert 0 < cy-radius-tolerance and cy+radius+tolerance < height
    for y in range(int(cy-radius-tolerance), int(cy+radius+tolerance)+1):
        for x in range(int(cx-radius-tolerance), int(cx+radius+tolerance)+1):
            dx, dy = x + .5 - cx, y + .5 - cy
            if abs(math.hypot(dx, dy) - radius) > tolerance:
                continue
            offset = (y*width + x)*3
            if max(abs(a-b) for a,b in zip(pixels[offset:offset+3], rgb)) <= 45:
                quadrant = int((math.atan2(dy, dx) + math.pi) / (math.pi / 2)) % 4
                counts[quadrant] += 1
    return counts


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


def swipe(stream, x, start_y, end_y):
    # Actual touchscreen motion, not a wheel or a programmatic contentY update.
    def event(kind, axis="x", value=0, tracking_id=1):
        return {"type":"mtt","data":{"type":kind,"slot":0,"axis":axis,
                                    "value":value,"tracking-id":tracking_id}}
    call(stream,"input-send-event",events=[event("begin"),event("data","x",round(x*32767)),
                                          event("data","y",round(start_y*32767))])
    time.sleep(.1)
    for index in range(1,9):
        y=start_y+(end_y-start_y)*index/8
        call(stream,"input-send-event",events=[event("data","y",round(y*32767))])
        time.sleep(.065)
    call(stream,"input-send-event",events=[event("end",tracking_id=-1)])
    time.sleep(.65)


def enter_setup(path, pin=None, old_pin=None, *, login_language="fr_CH"):
    # Send real guest touch events. The PIN is generated for this snapshot only.
    with qmp_connection(path) as stream:
        def capture(name):
            time.sleep(0.8)
            folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
            folder.mkdir(exist_ok=True)
            call(stream, "screendump", filename=str(folder / (name + ".png")), format="png")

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

        def check_avatar_size(ui):
            width, height = ui["avatarViewport"]
            expected = 7 * ui["avatarGridUnit"]
            frame = expected + 2 * ui["avatarFramePadding"]
            assert ui["setupAvatarSquare"] and ui["loginAvatarSquare"]
            assert math.isclose(ui["setupAvatarDiameter"], expected), ui["setupAvatarDiameter"]
            assert math.isclose(ui["loginAvatarDiameter"], expected), ui["loginAvatarDiameter"]
            assert math.isclose(ui["setupAvatarFrameExtent"], frame)
            assert math.isclose(ui["loginAvatarFrameExtent"], frame)
            print(f"Native profile portrait: {width}×{height}, {expected:.2f} logical px, frame {frame:.2f}", flush=True)

        def check_setup_ring(ui):
            expected = ui["setupAvatarThemeHighlight"]
            assert ui["setupAvatarColor"] == expected, ui["setupAvatarColor"]
            def rendered():
                shot = screenshot(stream, path)
                args = (*shot, ui["avatarChooser"], ui["setupAvatarDiameter"], ui["avatarViewport"])
                counts = portrait_ring_counts(*args, expected)
                pink = portrait_ring_counts(*args, "#e93a9a")
                passed = min(counts) >= 5 and (expected.lower() == "#e93a9a" or min(pink) < 5)
                if passed:
                    print(f"Native setup portrait ring {expected}: quadrants {counts}; old pink {pink}", flush=True)
                return passed
            wait_for(rendered, "Setup portrait ring does not render the prior theme highlight", duration=30)

        def open_avatar():
            ui = state(step=0)
            if not ui["setupAvatarTouchable"]:
                top, bottom = ui["setupFormTop"], ui["setupFormBottom"]
                swipe(stream, 0.10, top + (bottom-top)*0.20, bottom - (bottom-top)*0.15)
                ui = state(setupAvatarTouchable=True)
            tap(stream, *ui["avatarChooser"])

        def select_row(picker, value):
            time.sleep(0.5)
            ui = state(**{picker + "Open": True})
            rows = ui[picker + "Rows"]
            if value not in rows:
                raise SystemExit(f"Missing visible {picker} row {value}: {list(rows)}")
            tap(stream, *rows[value])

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
            capture("languages")
            select_row("language", "en_US")
            ui = state(languageOpen=False, language="en_US", keyboardLayout="us", action="Next")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            select_row("language", "de_CH")
            ui = state(languageOpen=False, language="de_CH", keyboardLayout="ch", action="Weiter")
            tap(stream, *ui["keyboards"])
            state(keyboardOpen=True)
            capture("keyboards")
            select_row("keyboard", "us")
            ui = state(keyboardOpen=False, keyboardLayout="us", language="de_CH")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            select_row("language", "de_AT")
            ui = state(languageOpen=False, language="de_AT", keyboardLayout="us")
            tap(stream, *ui["languages"])
            state(languageOpen=True)
            select_row("language", "de_CH")
            ui = state(languageOpen=False, language="de_CH", keyboardLayout="us")
            tap(stream, *ui["next"])
            show_keyboard(0)
            ui = state(step=0, setupKeyboardVisible=True)
            diameter = ui["setupAvatarDiameter"]
            check_avatar_size(ui)
            open_avatar()
            ui = state(avatarOpen=True, avatarPickerFits=True, setupKeyboardVisible=False,
                       setupAvatarDiameter=diameter)
            if not ui["avatarChoices"]:
                time.sleep(1)
                ui = state(avatarOpen=True)
            if not ui["avatarChoices"]:
                raise SystemExit("No packaged avatars in the setup picture chooser")
            capture("avatars")
            if ui["avatarPickerScrollable"]:
                y0, y1 = ui["avatarGridTop"], ui["avatarGridBottom"]
                swipe(stream, ui["avatarGridCenter"][0], y0+.8*(y1-y0), y0+.2*(y1-y0))
                scrolled = state(avatarOpen=True, avatarSelected=False)
                if scrolled["avatarScrollY"] <= ui["avatarScrollY"]:
                    raise SystemExit("Dragging the avatar grid did not scroll")
                capture("avatars-scrolled")
                # Return to the first row by reopening, using the actual back control.
                tap(stream, *scrolled["closeAvatar"])
                state(avatarOpen=False, avatarSelected=False)
                open_avatar()
                ui=state(avatarOpen=True, avatarPickerFits=True)
            chosen = next(iter(ui["avatarChoices"]))
            if not re.fullmatch(r"[a-f0-9]{20}", chosen):
                raise SystemExit("Invalid packaged avatar ID")
            tap(stream, *ui["avatarChoices"][chosen])
            ui = state(avatarOpen=False, avatarSelected=True)
            open_avatar()
            ui = state(avatarOpen=True)
            tap(stream, *ui["defaultAvatar"])
            ui = state(avatarOpen=False, avatarSelected=False)
            open_avatar()
            ui = state(avatarOpen=True)
            tap(stream, *ui["avatarChoices"][chosen])
            state(avatarOpen=False, avatarSelected=True)
            show_keyboard(0)
            ui = state(step=0, setupKeyboardVisible=True, setupAvatarDiameter=diameter, setupInputVisible=True)
            check_setup_ring(ui)
            print("Setup avatar retains its diameter through keyboard and picture selection", flush=True)
            capture("name")
            type_keys("y")
            state(mapped=True)  # Swiss QWERTZ would produce Z
            type_keys(["backspace"])
            state(empty=True)
            type_keys("tuxcheck")
            state(named=True, valid=True)
            type_keys(["ret"])
            pin = [int(secrets.choice("0123456789")) for _ in range(4)]
            state(step=2, focus=True, empty=True)
            type_keys(pin)
            state(complete=True, valid=True)
            capture("setup-pin")
            type_keys(["ret"])
            ui = state(step=3, empty=True, focus=True)
            for digit in pin:
                tap(stream, *ui["buttons"][str(digit)])
            state(step=3, complete=True, valid=True)
            tap(stream, *ui["buttons"]["E"])
        else:
            # All callers except the direct large-home relogin have explicitly
            # switched to French in change_language(). Match the expected
            # product locale and messages without accepting an arbitrary UI state.
            login_action, wrong_pin_label = {
                "fr_CH": ("Connexion", "Code «\u00a0PIN\u00a0» incorrect"),
                "de_CH": ("Anmelden", "Falsche PIN"),
            }[login_language]
            ui = state(step=4, language=login_language, action=login_action, focus=True, profileVisible=True, profileStacked=True, pinMessageVisible=True)
            check_avatar_size(ui)
            if old_pin is not None:
                state(avatarLoaded=True)
            capture("greetd-light" if ui["light"] else "greetd-dark")
            if not ui["light"]:
                # Verify native greeter PowerDevil and KWin DPMS, including wake.
                def dpms_is(mode):
                    with socket.socket(socket.AF_UNIX) as sock:
                        sock.settimeout(30)
                        sock.connect(path)
                        with sock.makefile("rwb") as agent:
                            query = r"""
                                runtime="/run/user/$(id -u _greetd)"
                                display=
                                for candidate in "$runtime"/wayland-*; do
                                    if [ -S "$candidate" ]; then
                                        display=$(basename "$candidate")
                                        break
                                    fi
                                done
                                test -n "$display" || exit 1
                                timeout 15s setpriv --reuid=_greetd --regid=_greetd --init-groups \
                                    env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
                                    /usr/bin/python3 -I - <<'PY'
""" + DPMS_PROBE + "\nPY"
                            output = {}
                            ok = guest_check(agent, query, output=output)
                            print("Greetd DPMS query:", output, flush=True)
                            return ok and any(line.rstrip().endswith(": " + mode)
                                              for line in output.get("out-data", "").splitlines())

                def power_check(check, message, duration):
                    try:
                        wait_for(check, message, duration=duration)
                    except SystemExit:
                        with socket.socket(socket.AF_UNIX) as sock:
                            sock.settimeout(30)
                            sock.connect(path)
                            with sock.makefile("rwb") as agent:
                                report(agent, "tail -80 /var/lib/greetd/greeter.log")
                        raise

                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(30)
                    sock.connect(path)
                    with sock.makefile("rwb") as agent:
                        wait_for(lambda: guest_check(agent, r"""
                            runtime="/run/user/$(id -u _greetd)"
                            setpriv --reuid=_greetd --regid=_greetd --init-groups \
                                busctl --address="unix:path=$runtime/bus" --no-pager list |
                                grep -q '^org.kde.Solid.PowerManagement '
                        """), "Native PowerDevil did not acquire the greeter session bus")
                # The compositor may idle between the first status query and
                # the next one under TCG. Re-establish an awake starting state
                # with the real power key only after observing DPMS off.
                initial_wake_requested = False

                def initial_display_on():
                    nonlocal initial_wake_requested
                    if dpms_is("on"):
                        return True
                    if not initial_wake_requested and dpms_is("off"):
                        initial_wake_requested = True
                        type_keys(["power"])
                    return False

                power_check(initial_display_on, "Could not confirm initial greeter DPMS state", 45)
                type_keys(["power"])
                # Do not mistake the ordinary idle timeout for a successful key press.
                def received_power_key():
                    with socket.socket(socket.AF_UNIX) as sock:
                        sock.settimeout(30)
                        sock.connect(path)
                        with sock.makefile("rwb") as agent:
                            return guest_check(agent, "grep -q 'Greeter power key: DPMS off requested, started = True' /var/lib/greetd/greeter.log")
                power_check(received_power_key, "Power key was not forwarded by the greeter", 20)
                power_check(lambda: dpms_is("off"), "Power key did not blank greetd display", 35)
                type_keys(["power"])
                power_check(lambda: dpms_is("on"), "Power key did not wake manually blanked display", 35)
                time.sleep(1)
                if not dpms_is("on"):
                    raise SystemExit("Manual-wake power release blanked greetd display again")
                power_check(lambda: dpms_is("off"), "Greetd inactivity timer did not blank display", 150)
                type_keys(["power"])
                power_check(lambda: dpms_is("on"), "Power key did not wake after idle timeout", 35)
                time.sleep(1)
                if not dpms_is("on"):
                    raise SystemExit("Idle-wake power release blanked greetd display again")
                state(step=4, busy=False, empty=True, focus=True)
                type_keys(old_pin if old_pin is not None else [(pin[0] + 1) % 10, *pin[1:]])
                state(complete=True)
                type_keys(["ret"])
                state(step=4, busy=False, failed=True, empty=True, focus=True,
                      profileStacked=True, pinMessageVisible=True, pinLabel=wrong_pin_label)
                capture("wrong-pin")
            type_keys(pin)
            state(complete=True, valid=True, failed=False)
            type_keys(["ret"])
    return (pin, chosen) if first else pin


def check_initial_avatar(path, chosen):
    script = """
set -eu
test -s /var/cache/systemd/home/user/avatar
runuser -u _greetd -- test -r /var/cache/systemd/home/user/avatar
runuser -u user -- test -r /home/user/.identity-blob/avatar
cmp /var/cache/systemd/home/user/avatar /home/user/.identity-blob/avatar
python3 -I - <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0, '/usr/lib/tuxphone')
import avatars
assert Path('/var/cache/systemd/home/user/avatar').read_bytes() == avatars.resolve_picture(CHOSEN).read_bytes()
PYTHON
account=$(busctl call org.freedesktop.Accounts /org/freedesktop/Accounts org.freedesktop.Accounts FindUserByName s user | cut -d'"' -f2)
icon=$(busctl get-property org.freedesktop.Accounts "$account" org.freedesktop.Accounts.User IconFile | cut -d'"' -f2)
test -s "$icon"
"""
    script = script.replace('CHOSEN', repr(chosen))
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent,script):
                raise SystemExit("Initial picture missing from encrypted home, public greeter cache or native lock screen")
    print("First-run chooser: selected packaged avatar preserved in homed and AccountsService.", flush=True)


# Read the actual KScreenLocker D-Bus state. A missing owner or failed
# reply is unknown, never equivalent to unlocked.
def native_screen_locked(agent):
    query = r"""
        runtime="/run/user/$(id -u user)"
        setpriv --reuid=user --regid=user --init-groups \
            busctl --timeout=20s --address="unix:path=$runtime/bus" call \
            org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive
    """
    output = {}
    ok = guest_check(agent, query, timeout=30, output=output)
    value = output.get("out-data", "").strip()
    if ok and value in ("b true", "b false"):
        return value == "b true"
    print("Native screen-lock state unavailable:", output, flush=True)
    return None


def unlock_qa_session_if_needed(path, pin):
    # The startup idle timer can lock before PowerDevil registers the
    # scoped QA inhibitor. Never bypass the lock: authenticate through the
    # actual Plasma Mobile lock screen with this throwaway user's own PIN.
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            state = None
            def ready():
                nonlocal state
                state = native_screen_locked(agent)
                return state is not None
            wait_for(ready, "Native screen-lock state not available", duration=120)
            if not state:
                print("Native session already unlocked before wizard QA.", flush=True)
                return
            print("Native session locked before wizard QA; authenticating disposable test account.", flush=True)
            wake_keyboard_display(agent, qmp)
            swipe(qmp, .5, .91, .28)
            time.sleep(2)
            if native_screen_locked(agent) is not True:
                raise SystemExit("Native lock state changed before PIN authentication")
            if not pin or any(str(digit) not in "0123456789" or len(str(digit)) != 1 for digit in pin):
                raise SystemExit("Invalid disposable QA PIN")
            # Plasma Mobile LockScreen.qml handles physical keys and Return
            # through PasswordBar and its native PAM authenticator.
            for key in [*map(str, pin), "ret"]:
                call(qmp, "send-key", keys=[{"type": "qcode", "data": key}], **{"hold-time": 70})
                time.sleep(.3)
            wait_for(lambda: native_screen_locked(agent) is False,
                     "Native lock screen did not accept the disposable QA PIN", duration=120)
            print("Native lock screen authenticated the disposable QA PIN; session unlocked.", flush=True)


def wizard_welcome_frame(width, height, pixels):
    """Recognise the tested welcome title/brand/Next layout, not wallpaper."""
    if width <= 0 or height <= 0 or len(pixels) != width * height * 3:
        return False
    def white_fraction(x1, y1, x2, y2):
        left, top, right, bottom = int(x1*width), int(y1*height), int(x2*width), int(y2*height)
        if right <= left or bottom <= top:
            return 0
        count = 0
        for y in range(top, bottom):
            for x in range(left, right):
                rgb = pixels[(y*width+x)*3:(y*width+x)*3+3]
                count += min(rgb) > 195 and max(rgb) - min(rgb) < 25
        return count / ((right-left)*(bottom-top))
    # Fresh and legacy native frames have the two-line central welcome title,
    # the Tuxphone attribution below, and Next at lower right. The actual
    # lock-screen clock has none of these and many white pixels at the top.
    return (white_fraction(.33,.47,.67,.53) > .03
            and white_fraction(.86,.95,.99,.995) > .005
            and white_fraction(.35,.93,.65,.98) > .01
            and white_fraction(.25,.02,.75,.16) < .01)


def check_wizard(path, pin):
    unlock_qa_session_if_needed(path, pin)
    # Check the actual wizard process rather than relying on plasmashell's locale.
    script = r"""
        set -eu
        pid=$(pgrep -u user -f '^/usr/lib/tuxphone/plasma-mobile-initial-start( |$)' | head -1)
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

    # The similarly coloured lock-screen wallpaper is not the wizard.
    # Require native unlocked state and the actual welcome title, brand
    # and Next-button landmarks in three consecutive compositor frames.
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            stable = 0
            def composed():
                nonlocal stable
                unlocked = native_screen_locked(agent) is False
                frame = screenshot(qmp, path)
                stable = stable + 1 if unlocked and wizard_welcome_frame(*frame) else 0
                return stable >= 3
            folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
            folder.mkdir(exist_ok=True)
            try:
                wait_for(composed, "Plasma setup welcome landmarks not rendered in an unlocked session", duration=180)
                if native_screen_locked(agent) is not False:
                    raise SystemExit("Session locked before wizard screenshot")
                call(qmp, "screendump", filename=str(folder / "plasma-wizard-visible.png"), format="png")
                if not wizard_welcome_frame(*screenshot(qmp, path)):
                    raise SystemExit("Native wizard changed before final visual verification")
            except (RuntimeError, SystemExit):
                call(qmp, "screendump", filename=str(folder / "plasma-wizard-failed.png"), format="png")
                raise


def check_flashlight(stream):
    report(stream, "id messagebus; stat -c '%a %u:%g %n' /usr/lib/dbus-1.0/dbus-daemon-launch-helper")
    # Exercise D-Bus activation as an ordinary user without
    # setting brightness or requiring an LED in the VM.
    output = {}
    if not guest_check(stream, r"""
        set -eu
        name=org.kde.plasma.mobileshell.flashlighthelper
        setpriv --reuid=user --regid=user --init-groups \
            busctl --system --timeout=15s call "$name" / org.freedesktop.DBus.Peer Ping
        busctl --system call org.freedesktop.DBus /org/freedesktop/DBus \
            org.freedesktop.DBus GetConnectionUnixUser s "$name" | grep -qx 'u 0'
    """, output=output):
        report(stream, "journalctl -b -u dbus -u dbus-org.kde.plasma.mobileshell.flashlighthelper.service -n 25 --no-pager")
        raise SystemExit(f"Flashlight D-Bus activation failed: {output}")
    print("Plasma Mobile flashlight helper activated through the system bus.", flush=True)


# Use the actual logged-in Plasma session's menu environment. In particular,
# startplasma sets XDG_MENU_PREFIX=plasma- after the greeter starts the session.
# Rebuilding KSycoca without it selects a different applications.menu.
SETTINGS_SESSION_ENV = r"""
import os
import sys
from pathlib import Path
source = {}
for record in Path(sys.argv[1]).read_bytes().split(b"\0"):
    key, sep, value = record.partition(b"=")
    if sep:
        source[os.fsdecode(key)] = os.fsdecode(value)
names = (
    "HOME", "XDG_RUNTIME_DIR", "XDG_DATA_HOME", "XDG_DATA_DIRS",
    "XDG_CONFIG_HOME", "XDG_CONFIG_DIRS", "XDG_CACHE_HOME", "XDG_STATE_HOME",
    "XDG_MENU_PREFIX", "XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP",
    "XDG_SESSION_TYPE", "DESKTOP_SESSION", "PLASMA_PLATFORM",
    "LANG", "LANGUAGE", "LC_ALL", "LC_MESSAGES", "LC_CTYPE", "LC_COLLATE",
    "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS",
)
required = (
    "HOME", "XDG_RUNTIME_DIR", "XDG_DATA_DIRS", "XDG_CONFIG_DIRS",
    "XDG_MENU_PREFIX", "XDG_CURRENT_DESKTOP", "PLASMA_PLATFORM",
)
missing = [name for name in required if not source.get(name)]
if missing:
    raise SystemExit("Logged-in Plasma menu environment missing: " + ", ".join(missing))
# Do not inherit the root/QGA session's values for absent XDG variables.
args = ["runuser", "-u", "user", "--", "env"]
for name in names:
    if name not in source:
        args.extend(("-u", name))
args.extend(name + "=" + source[name] for name in names if name in source)
os.execvp(args[0], args + sys.argv[2:])
"""

SETTINGS_SESSION = r"""
set -eu
pid=$(pgrep -u user -x plasmashell | head -1)
test -n "$pid"
envfile=/proc/$pid/environ
session() {
    python3 -I -c """ + shlex.quote(SETTINGS_SESSION_ENV) + r""" "$envfile" "$@"
}
"""


def check_native_settings(agent, phase):
    script = SETTINGS_SESSION + r"""
# Source KServiceGroup::root entries are exactly what Folio reads, and
# the QA app also applies Folio's native platform and blacklist filters.
session sh -ec 'printf "Native Plasma menu prefix: %s\n" "$XDG_MENU_PREFIX"'
session /usr/lib/tuxphone/qa/tuxphone-settings-menu
modules=$(session plasma-settings --list --formfactor handset)
printf '%s\n' "$modules" | grep -q '^kcm_tuxphone_profile '
printf '%s\n' "$modules" | grep -q '^kcm_tuxphone_backup '
printf '%s\n' "$modules" | grep -q '^kcm_mobile_wifi '
if printf '%s\n' "$modules" | grep -Eq '^kcm_(users|updates) '; then exit 1; fi
"""
    if phase != "fresh":
        # Existing personal files stay byte-identical; no login migration.
        script += r"""
sha256sum -c /var/lib/tuxphone/qa-existing-settings.sha256
"""
    output = {}
    if not guest_check(agent, script, timeout=150, output=output):
        print(output, flush=True)
        report(agent, "tail -40 /run/user/$(id -u user)/tuxphone-session.log")
        raise SystemExit(f"Native Plasma Mobile settings menu check failed ({phase})")
    print(f"Native settings menu ({phase}): {output}", flush=True)
    if phase == "fresh":
        # Reproduce the prior regression using the installed, exact KDE
        # cache builder in isolated test dirs, never the user's live cache.
        reproduction = SETTINGS_SESSION + r"""
session python3 -I - <<'PYREPRO'
import os, subprocess, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    high, low, home, config = (root / name for name in ("high","low","home","config"))
    for folder in (high/"applications", low/"applications", home, config/"menus"):
        folder.mkdir(parents=True)
    name = "tuxphone.qa.desktop-settings.desktop"
    original = "[Desktop Entry]\nType=Application\nName=Desktop Settings QA\nExec=systemsettings\nCategories=Settings;\n"
    (low/"applications"/name).write_text(original)
    (config/"menus/applications.menu").write_text(
        '<Menu><Name>Applications</Name><DefaultAppDirs/><Include><All/></Include></Menu>')
    env = dict(os.environ, XDG_DATA_HOME=str(home), XDG_DATA_DIRS=f"{high}:{low}:/usr/share",
               XDG_CONFIG_HOME=str(config), XDG_CONFIG_DIRS=str(config), XDG_CACHE_HOME=str(root/"cache"))
    def visible():
        proc = subprocess.run(["kbuildsycoca6","--noincremental","--menutest"],
                              text=True,capture_output=True,check=True,env=env)
        return any(len(line.split("\t")) >= 2 and line.split("\t")[1] == name
                   for line in proc.stdout.splitlines())
    override = high/"applications"/name
    override.write_text("[Desktop Entry]\nType=Application\nHidden=true\nNoDisplay=true\n")
    assert visible(), "Could not reproduce old KService Hidden tombstone failure"
    override.unlink()
    # Direct Hidden on the package-owned file avoids a lower visible entry.
    (low/"applications"/name).write_text(original+"Hidden=true\n")
    assert not visible(), "Canonical Hidden entry did not suppress launcher"
    # A deliberately visible user entry has standard XDG precedence.
    (home/"applications").mkdir()
    user=home/"applications"/name
    user.write_text(original)
    assert visible(), "Native KService did not reproduce user override precedence"
    user.write_text(original+"NoDisplay=true\n")
    assert not visible(), "Previously hidden user entry became visible"
    print("Native KService: canonical Hidden suppresses the package launcher; explicit visible user override takes precedence; existing hidden entry stays hidden.")
PYREPRO
"""
        if not guest_check(agent, reproduction, timeout=120, output=output):
            print(output, flush=True)
            raise SystemExit("Native KDE menu tombstone regression test failed")
        print(output, flush=True)


def seed_existing_settings_override(agent, alias="systemsettings.desktop"):
    """Fixture only: retain an already-hidden personal entry and its exact bytes."""
    assert alias in {"systemsettings.desktop", "systemsettings6.desktop"}
    script = SETTINGS_SESSION + f"\nalias={alias}\n" + r"""
session python3 -I - "$alias" <<'PYSEED'
import os, sys
from pathlib import Path
source = Path("/usr/share/applications/systemsettings.desktop").read_text()
lines = source.splitlines()
start = lines.index("[Desktop Entry]")
end = next((i for i in range(start+1,len(lines)) if lines[i].startswith("[")),len(lines))
group = [line for line in lines[start+1:end] if not line.startswith(("Hidden=","NoDisplay=","X-Tuxphone-QA-Marker="))]
group.extend(("NoDisplay=true","X-Tuxphone-QA-Marker=preserved"))
data = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
path = data/"applications"/sys.argv[1]
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text("\n".join(lines[:start+1]+group+lines[end:])+"\n")
PYSEED
path=$(session sh -ec 'printf "%s/applications/%s\n" "${XDG_DATA_HOME:-$HOME/.local/share}" "$1"' settings "$alias")
sha256sum "$path" >>/var/lib/tuxphone/qa-existing-settings.sha256
session /usr/lib/tuxphone/qa/tuxphone-settings-menu
"""
    output = {}
    if not guest_check(agent, script, timeout=120, output=output):
        print(output, flush=True)
        raise SystemExit("Could not seed existing hidden Settings launcher")
    print("Existing hidden user launcher retained; native mobile menu remains correct:", output, flush=True)


def check_plasma(path, phase="fresh"):
    script = """
    set -eu
    grep -qx LayoutList=us /home/user/.config/kxkbrc || exit 31
    grep -qx enabledLocales=en_US /home/user/.config/plasmakeyboardrc || exit 32
    grep -qx LANG=de_CH.UTF-8 /home/user/.config/plasma-localerc || exit 33
    test "$(cat /var/lib/tuxphone/owner)" = user || exit 20
    source=$(findmnt --nofsroot -n -M /home/user -o SOURCE) || exit 21
    device=$(readlink -f "$source") || exit 26
    mapper=/sys/class/block/${device##*/}
    grep -q '^CRYPT-LUKS2-' "$mapper/dm/uuid" || exit 26
    # homed stores LUKS inside a GPT partition of the backing image.
    set -- "$mapper"/slaves/*
    test "$#" = 1 && cryptsetup isLuks "/dev/${1##*/}" || exit 28
    setpriv --reuid=user --regid=user --init-groups sh -ec '
        probe=$(mktemp /home/user/.tuxphone-check.XXXXXX)
        rm -f "$probe"
    ' || exit 29
    sid=$(loginctl show-seat seat0 -p ActiveSession --value)
    test -n "$sid" || exit 27
    test "$(loginctl show-session "$sid" -p Name --value)" = user || exit 27
    test "$(loginctl show-session "$sid" -p Type --value)" = wayland || exit 27
    pgrep -u user -x kwin_wayland >/dev/null || exit 22
    pid=$(pgrep -u user -x plasmashell | head -1)
    test -n "$pid" || exit 23
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_PLATFORM=phone:handset' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -qx 'PLASMA_DEFAULT_SHELL=org.kde.plasma.mobileshell' || exit 24
    tr '\\000' '\\n' <"/proc/$pid/environ" | grep -Eq '^LANG=de_CH[.](UTF-8|utf8)$' || exit 30
    pgrep -u user -fx '(/usr/bin/)?plasma-keyboard( .*)?' >/dev/null || exit 25
    datadirs=$(tr '\\000' '\\n' <"/proc/$pid/environ" | sed -n 's/^XDG_DATA_DIRS=//p' | head -1)
    case ":$datadirs:" in *:/usr/lib/tuxphone/desktop-data:*) ;; *) exit 35 ;; esac
    test ! -e /usr/lib/tuxphone/settings_launchers.py || exit 35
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
                            check_flashlight(stream)
                            check_native_settings(stream, phase)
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
            tail -n 60 "/run/user/$(id -u user)/tuxphone-session.log" || true
            pid=$(pgrep -u user -x plasmashell | head -1)
            if test -n "$pid"; then
                tr '\\000' '\\n' <"/proc/$pid/environ" | grep -E '^(LANG|LANGUAGE|LC_ALL|LC_MESSAGES)=' || true
            fi
            loginctl list-sessions
            findmnt -M /home/user -o SOURCE,FSROOT,FSTYPE,OPTIONS
            lsblk -o NAME,TYPE,FSTYPE,MOUNTPOINTS
            ps -eo user,pid,comm | grep -Ei 'user|greetd|kwin'
            """)
            raise SystemExit("No verified Plasma Mobile login in the disposable VM")


KEYBOARD_PROBE = r'''
import os
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtCore import QTimer

app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.loadData(b"""
import QtQuick
import QtQuick.Window
Window {
    title: "Tuxphone QA Keyboard Probe"
    visibility: Window.FullScreen
    color: "#284967"
    Rectangle {
        x: parent.width * 0.1
        y: parent.height * 0.25 - height / 2
        width: parent.width * 0.8
        height: 52
        radius: 5
        color: "#1b2836"
        border.color: "#8cc6ec"
        TextInput {
            id: entry
            anchors.fill: parent
            anchors.margins: 8
            color: "white"
            font.pixelSize: 28
            verticalAlignment: TextInput.AlignVCenter
            TapHandler {
                onTapped: {
                    entry.forceActiveFocus()
                    Qt.inputMethod.update(Qt.ImHints | Qt.ImEnabled)
                    // Wait for the newly focused item to be exposed to Wayland.
                    Qt.callLater(function() { Qt.inputMethod.show() })
                }
            }
            onTextChanged: {
                if (/[a-z]/i.test(text)) Qt.quit()
            }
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
# Ask the compositor to foreground this disposable test app if the
# native first-run wizard just claimed focus. No system UI is disabled.
activation = QTimer(window)
activation.setInterval(2000)
activation.timeout.connect(lambda: window.requestActivate() if not window.isActive() else None)
activation.start()
window.requestActivate()
engine.quit.connect(app.quit)
raise SystemExit(app.exec())
'''


def guest_check(stream, script, timeout=30, output=None):
    options = {"capture-output": True} if output is not None else {}
    pid = call(stream, "guest-exec", path="/bin/sh", arg=["-c", script], **options)["pid"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = call(stream, "guest-exec-status", pid=pid)
        if result["exited"]:
            if output is not None:
                output.clear()
                for key in ("out-data", "err-data"):
                    output[key] = base64.b64decode(result.get(key, "")).decode(errors="replace")
                output["exitcode"] = result.get("exitcode")
            return result.get("exitcode") == 0
        time.sleep(0.5)
    raise RuntimeError(f"Guest command timed out after {timeout} seconds")


def wait_for(check, message, duration=90):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    raise SystemExit(message)


# Qt on Wayland may not be allowed to activate a newly created window while
# the native first-run wizard owns fullscreen. Use KWin's own user-session
# activation API for this disposable, uniquely titled QA window only.
KWIN_ACTIVATE_KEYBOARD_PROBE = r'''
import dbus
import os
import tempfile

source = """
var matches = [];
var windows = workspace.windowList();
for (var i = 0; i < windows.length; ++i) {
    if (windows[i].caption === "Tuxphone QA Keyboard Probe")
        matches.push(windows[i]);
}
if (matches.length !== 1)
    throw new Error("Expected exactly one mapped keyboard QA probe");
workspace.activeWindow = matches[0];
"""
bus = dbus.SessionBus()
service = "org.kde.KWin"
scripting = "org.kde.kwin.Scripting"
plugin = "tuxphone-qa-keyboard-probe-" + str(os.getpid())
with tempfile.NamedTemporaryFile(mode="w", suffix=".js", dir=os.environ["XDG_RUNTIME_DIR"]) as script:
    script.write(source)
    script.flush()
    script_id = bus.call_blocking(service, "/Scripting", scripting, "loadScript",
                                  "ss", (script.name, plugin), timeout=30)
    assert int(script_id) >= 0, "KWin could not load keyboard QA activation"
    try:
        bus.call_blocking(service, "/Scripting/Script" + str(script_id),
                          "org.kde.kwin.Script", "run", "", (), timeout=30)
    finally:
        assert bus.call_blocking(service, "/Scripting", scripting, "unloadScript",
                                 "s", (plugin,), timeout=30)
print("Activated the mapped keyboard probe through native KWin scripting")
'''


def wait_keyboard_probe_foreground(visible, activate):
    # Only recover foreground placement, not keyboard input or validation.
    # Exactly the same compositor pixel test must pass before any touch.
    for attempt in range(3):
        try:
            wait_for(visible, "Keyboard probe not in foreground", duration=10 if attempt == 0 else 35)
            return
        except SystemExit:
            if attempt == 2:
                raise SystemExit("Qt input probe did not become visible above the native setup wizard")
            activate()


# The native wizard/keyboard probe follows several minutes of noninteractive
# storage and session checks. Keep only that disposable QA interval awake,
# using the actual logind idle inhibitor PowerDevil honours. Never modify
# the installed power policy; real greeter DPMS tests occur after release.
KEYBOARD_IDLE_GUARD = "tuxphone-qa-keyboard-idle"
KEYBOARD_IDLE_LABEL = "Tuxphone-QA-keyboard"


@contextmanager
def keyboard_idle_guard(path, *, unit_name=KEYBOARD_IDLE_GUARD, duration=2400):
    label = KEYBOARD_IDLE_LABEL
    reason = "Native-keyboard-QA"
    def check(script, timeout=45):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(45)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                output = {}
                if not guest_check(agent, "set -eu\n" + script, timeout=timeout, output=output):
                    print("Keyboard QA idle guard:", output, flush=True)
                    raise SystemExit("Keyboard QA idle guard failed")
                return output["out-data"]
    list_command = ("busctl --timeout=20s --system call org.freedesktop.login1 /org/freedesktop/login1 "
                    "org.freedesktop.login1.Manager ListInhibitors")
    token = shlex.quote('"' + label + '"')
    exact = shlex.quote('"idle" "' + label + '" "' + reason + '" "block"')
    # Never interpret a failed ListInhibitors as an absent inhibitor.
    def count(expected):
        return ("entries=$(" + list_command + ") || exit 1\n"
                "test \"$(printf '%s\\n' \"$entries\" | grep -oF " + token
                + " | wc -l)\" = " + str(expected)
                + (" && printf '%s\\n' \"$entries\" | grep -F " + exact if expected else ""))

    unit = unit_name
    attempted = False
    def start():
        check("systemd-run --quiet --unit=" + unit + f" --property=RuntimeMaxSec={duration}s "
              + "/usr/bin/systemd-inhibit --what=idle --mode=block --who=" + label
              + " --why=" + reason + f" /usr/bin/sleep {duration}")
        check("for i in $(seq 1 30); do if " + count(1)
              + "; then exit 0; fi; sleep 1; done; exit 1", timeout=90)

    def stop():
        check("systemctl stop " + unit + "\nfor i in $(seq 1 30); do if "
              + count(0) + "; then exit 0; fi; sleep 1; done; exit 1", timeout=90)

    def refresh():
        nonlocal unit, attempted
        if attempted:
            raise SystemExit("Keyboard QA idle inhibitor refresh already used")
        attempted = True
        stop()
        # A distinct transient unit avoids a stale systemd unit name. Keep
        # the exact same logind token; prove removal before reacquisition.
        unit = unit_name + "-retry"
        start()
        print("Reacquired only the scoped keyboard QA idle inhibitor.", flush=True)

    check(count(0))
    try:
        start()
        yield refresh
    finally:
        stop()
        print("Scoped keyboard QA idle inhibitor released; product display policy unchanged.", flush=True)


def keyboard_idle_observed(output):
    return bool(re.search(r'"(?:sleep:)?idle" "Tuxphone-QA-keyboard" "Native-keyboard-QA" "block" \d+(?=\s|$)',
                          output))


def await_keyboard_idle_inhibition(observe, refresh, wait=wait_for):
    # PowerDevil initially queries logind asynchronously and enforces each
    # inhibition on a 5s timer. If its first query raced startup, allow one
    # real re-acquisition after it has proven readiness. Never fake its reply.
    wait(lambda: observe()[0], "PowerDevil did not initialise its logind session integration", duration=180)
    try:
        wait(lambda: observe() == (True, True),
             "PowerDevil did not recognise the scoped keyboard QA idle inhibitor", duration=120)
    except SystemExit:
        if not observe()[0]:
            raise SystemExit("PowerDevil became unavailable before keyboard QA inhibitor refresh")
        refresh()
        wait(lambda: observe() == (True, True),
             "PowerDevil did not recognise the refreshed scoped keyboard QA idle inhibitor", duration=120)


def verify_keyboard_idle_inhibition(path, refresh):
    # Prove readiness via a query to the actual session PolicyAgent plus
    # its own power-key logind inhibitor from that same D-Bus owner PID.
    # Capture the real reply or error (no successful grep of stale output).
    query = r"""
        set -eu
        runtime="/run/user/$(id -u user)"
        bus() {
            setpriv --reuid=user --regid=user --init-groups \
                busctl --timeout=20s --address="unix:path=$runtime/bus" "$@"
        }
        service=org.kde.Solid.PowerManagement.PolicyAgent
        owner=$(bus call org.freedesktop.DBus /org/freedesktop/DBus \
            org.freedesktop.DBus GetConnectionUnixProcessID s "$service")
        case "$owner" in "u "*) pid=${owner#u };; *) exit 1;; esac
        case "$pid" in ''|*[!0-9]*) exit 1;; esac
        entries=$(busctl --timeout=20s --system call org.freedesktop.login1 \
            /org/freedesktop/login1 org.freedesktop.login1.Manager ListInhibitors)
        printf '%s\n' "$entries"
        printf '%s\n' "$entries" | grep -E "\"PowerDevil\" \"KDE handles power events\" \"block\" $(id -u user) $pid( |$)" >/dev/null
        bus get-property "$service" /org/kde/Solid/PowerManagement/PolicyAgent "$service" ActiveInhibitions
    """
    last = None
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            def observe():
                nonlocal last
                output = {}
                ok = guest_check(agent, query, timeout=75, output=output)
                # Exclude the system ListInhibitors line: only the actual
                # PowerDevil property reply may establish the active token.
                prop = output.get("out-data", "").splitlines()[-1:]
                ready = ok and bool(prop) and bool(re.match(r"a\(ssss[ui]\) ", prop[0]))
                active = ready and keyboard_idle_observed(prop[0])
                status = (ready, active, output)
                if status != last:
                    print("Keyboard QA PowerDevil observation:", output, flush=True)
                    last = status
                return ready, active

            await_keyboard_idle_inhibition(observe, refresh)
    print("Native PowerDevil confirmed the scoped keyboard QA idle inhibitor.", flush=True)


def mobile_dpms_mode(agent):
    query = r"""
        set -eu
        runtime="/run/user/$(id -u user)"
        pid=$(pgrep -u user -x plasmashell | head -1)
        display=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p')
        test -n "$display"
        timeout 30s setpriv --reuid=user --regid=user --init-groups \
            env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
            /usr/bin/python3 -I - <<'PY'
""" + DPMS_PROBE + "\nPY"
    output = {}
    if not guest_check(agent, query, timeout=45, output=output):
        raise SystemExit("Could not read native mobile display state: " + str(output))
    modes = [line.split(": ")[1] for line in output["out-data"].splitlines()
             if line in ("dpms mode: on", "dpms mode: off")]
    if len(modes) != 1:
        raise SystemExit("Unexpected native mobile display state: " + str(output))
    return modes[0]


def wake_keyboard_display(agent, qmp):
    # KWin's DPMS input filter wakes on a real non-media key while off.
    # Shift is nonprinting, so it can never satisfy the typed-letter proof.
    if mobile_dpms_mode(agent) == "off":
        print("Keyboard QA display was idle/off; waking with real nonprinting Shift.", flush=True)
        call(qmp, "send-key", keys=[{"type": "qcode", "data": "shift"}], **{"hold-time": 70})
        wait_for(lambda: mobile_dpms_mode(agent) == "on",
                 "Native mobile display did not wake", duration=60)


def check_keyboard(path):
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(30)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if native_screen_locked(agent) is not False:
                raise SystemExit("Native session not unlocked before keyboard probe")
            wake_keyboard_display(agent, qmp)
            shell = r'''
                set -eu
                runtime=/run/user/$(id -u user)
                pid=$(pgrep -u user -x plasmashell | head -1)
                display=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p')
                test -n "$display"
                exec runuser -u user -- env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
                    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" QT_QPA_PLATFORM=wayland \
                    /usr/bin/python3 -I -c "$1"
            '''
            process = call(agent, "guest-exec", path="/bin/sh",
                           arg=["-c", shell, "keyboard-probe", KEYBOARD_PROBE])["pid"]
            wait_for(lambda: guest_check(
                agent, 'test -f "/run/user/$(id -u user)/tuxphone-keyboard-probe"'),
                "Qt input probe did not render in Plasma Mobile")
            # A frame-swapped signal can be emitted even while another
            # fullscreen window is in front. Require the actual visible probe
            # including its input field, not merely a ready file or a delay.
            def probe_frame():
                width,height,pixels=screenshot(qmp,path)
                def pixel(x,y):
                    i=(int(height*y)*width+int(width*x))*3
                    return tuple(pixels[i:i+3])
                return (width,height,pixels) if (
                    all(pixel(x,y)==(40,73,103) for x,y in
                        ((.1,.15),(.9,.15),(.1,.45),(.9,.45),(.2,.8),(.8,.8)))
                    and pixel(.5,.25)==(27,40,54)) else None
            before_frame=None
            def visible_probe():
                nonlocal before_frame
                before_frame=probe_frame()
                return before_frame is not None
            folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
            folder.mkdir(exist_ok=True)

            def activate_probe():
                if native_screen_locked(agent) is not False:
                    raise SystemExit("Native session locked during keyboard probe")
                wake_keyboard_display(agent, qmp)
                command = r'''
                    set -eu
                    runtime="/run/user/$(id -u user)"
                    exec runuser -u user -- env XDG_RUNTIME_DIR="$runtime" \
                        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
                        /usr/bin/python3 -I -c "$1"
                '''
                activation = "sh -ec " + shlex.quote(command) + " activate " + shlex.quote(KWIN_ACTIVATE_KEYBOARD_PROBE)
                result = {}
                if not guest_check(agent, activation, timeout=120, output=result):
                    print("Native KWin probe activation failed:", result, flush=True)
                    raise SystemExit("Native KWin keyboard QA activation failed")
                print(result["out-data"], flush=True)

            try:
                # Exercise the native activation itself on every qualification;
                # if focus changes again, the same bounded recovery applies.
                activate_probe()
                wait_keyboard_probe_foreground(visible_probe, activate_probe)
            except (RuntimeError, SystemExit):
                call(qmp, "screendump", filename=str(folder / "keyboard-probe-foreground-failed.png"), format="png")
                report(agent, "tail -50 /run/user/$(id -u user)/tuxphone-session.log; "
                              "ps -u user -o pid,comm,state,etime | grep -E 'kwin|python|plasma'")
                raise
            width,height,before=before_frame
            keyboard_query = r'''
                address="unix:path=/run/user/$(id -u user)/bus"
                setpriv --reuid=user --regid=user --init-groups \
                    busctl --address="$address" get-property org.kde.KWin \
                    /VirtualKeyboard org.kde.kwin.VirtualKeyboard
            '''.strip() + " "
            # The mobile wizard may still be mapping its own window while the
            # probe renders. A real second touch is the same recovery a user
            # would make; keep the visible-keyboard and real-letter assertions.
            folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
            folder.mkdir(exist_ok=True)
            call(qmp, "screendump", filename=str(folder / "keyboard-probe-before.png"), format="png")
            for attempt in range(3):
                wait_keyboard_probe_foreground(visible_probe, activate_probe)
                width,height,before=before_frame
                tap(qmp, 0.5, 0.25)
                try:
                    wait_for(lambda: guest_check(agent, keyboard_query + "visible | grep -qx 'b true'"),
                             "Touching the Qt input did not show Plasma Keyboard", duration=30)
                    break
                except SystemExit:
                    print(f"Keyboard not visible after touch {attempt + 1}", flush=True)
                    report(agent, '\n'.join(keyboard_query + prop for prop in
                                ("available", "activeClientSupportsTextInput", "active", "visible")))
            else:
                call(qmp, "screendump", filename=str(folder / "keyboard-probe-failed.png"), format="png")
                raise SystemExit("Touching the Qt input did not show Plasma Keyboard")
            time.sleep(3)
            call(qmp, "screendump", filename=str(folder / "keyboard-probe-visible.png"), format="png")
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

            # Plasma Keyboard has four rows. Sample the centers of the
            # three letter rows, not their gaps (the prior 0.26 sample fell
            # between row one and two). Reopen after an unintended dismissal.
            for attempt, (fraction, x) in enumerate(((0.13, 0.23), (0.38, 0.45), (0.62, 0.55),
                                                    (0.13, 0.65), (0.38, 0.30)), 1):
                if not guest_check(agent, keyboard_query + "visible | grep -qx 'b true'"):
                    wake_keyboard_display(agent, qmp)
                    wait_keyboard_probe_foreground(visible_probe, activate_probe)
                    tap(qmp, 0.5, 0.25)
                    wait_for(lambda: guest_check(agent, keyboard_query + "visible | grep -qx 'b true'"),
                             "Plasma Keyboard did not reopen after touch", duration=30)
                    time.sleep(2)
                y = (top + fraction * (height - top)) / height
                print(f"Touch keyboard at {x:.3f}, {y:.3f}", flush=True)
                tap(qmp, x, y)
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if typed_letter():
                        break
                    time.sleep(0.5)
                else:
                    call(qmp, "screendump", filename=str(folder / f"keyboard-probe-touch-{attempt}.png"), format="png")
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
runtime=/run/user/$(id -u user)
setpriv --reuid=user --regid=user --init-groups env HOME=/home/user \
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
                cfg=/home/user/.config
                # KConfig may omit user entries identical to inherited defaults.
                # Read the effective value with the running Plasma session's paths.
                pid=$(pgrep -u user -x plasmashell | head -1)
                dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
                scheme=$(setpriv --reuid=user --regid=user --init-groups \
                    env HOME=/home/user XDG_CONFIG_HOME="$cfg" XDG_CONFIG_DIRS="$dirs" \
                    XDG_RUNTIME_DIR=/run/user/$(id -u user) \
                    kreadconfig6 --file kdeglobals --group General --key ColorScheme)
                test "$scheme" = BreezeDark
                grep -qx 'colorScheme=BreezeModified' "$cfg/qmlkonsolerc"
                grep -qx 'Image=file:///usr/lib/tuxphone/lockscreen.png' "$cfg/kscreenlockerrc"
                test "$(df -B1 --output=avail /home | tail -1)" -gt 1073741824
                findmnt -n -M /usr -O ro
                id -nG user | tr ' ' '\n' | grep -qx sudo
                test "$(passwd -S root | cut -d' ' -f2)" = L
            """
            try:
                wait_for(lambda: guest_check(agent, script), "Owner defaults or filesystem checks failed")
            except SystemExit:
                # Trace only the configuration checks, never the PIN or sudo input.
                report(agent, "set -x\n" + script)
                report(agent, r"""
                    cd /home/user/.config || exit 1
                    grep -HE '^(ColorScheme|colorScheme|Image|favorites)=' kdeglobals qmlkonsolerc kscreenlockerrc plasma-org.kde.plasma.mobileshell-appletsrc
                    df -B1 /home
                    findmnt -M /usr
                    id user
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
                           arg=["--reuid=user", "--regid=user", "--init-groups",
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
                ("SSH session sleep inhibitors", r"""
                    set -eu
                    grep -Eiq '^[[:space:]]*usepam[[:space:]]+yes[[:space:]]*$' /run/ssh-policy
                    dir=$(mktemp -d /run/ssh-test.XXXXXX)
                    cleanup() {
                        if test -n "${server:-}"; then kill "$server" || :; fi
                        rm -rf "$dir"
                    }
                    trap cleanup EXIT
                    chmod 755 "$dir"
                    ssh-keygen -q -t ed25519 -N '' -f "$dir/id"
                    chmod 644 "$dir/id.pub"
                    awk '{print "[127.0.0.1]:2222", $1, $2}' /etc/ssh/ssh_host_ed25519_key.pub >"$dir/hosts"
                    /usr/sbin/sshd -D -e -p 2222 -o ListenAddress=127.0.0.1 \
                        -o PidFile="$dir/pid" -o AuthorizedKeysFile="$dir/id.pub" &
                    server=$!
                    count() {
                        for attempt in $(seq 1 75); do
                            locks=$(busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager ListInhibitors)
                            if test "$(echo "$locks" | grep -o '"Tuxphone-SSH" "block"' | wc -l)" -eq "$1"; then return 0; fi
                            sleep .1
                        done
                        return 1
                    }
                    for i in $(seq 1 40); do test ! -e "$dir/pid" || break; sleep .1; done
                    kill -0 "$server"
                    count 0
                    connect() {
                        ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes -i "$dir/id" \
                            -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$dir/hosts" \
                            -p 2222 user@127.0.0.1 "$1" &
                        client=$!
                    }
                    touch "$dir/hold"
                    connect "while test -e $dir/hold; do sleep .2; done"
                    first=$client
                    count 1
                    connect 'sleep 5'
                    count 2
                    rm "$dir/hold"
                    wait "$first"
                    count 1
                    kill -KILL "$client"
                    wait "$client" || :
                    count 0
                """),
                ("SSH root login policy", "grep -Eiq '^[[:space:]]*permitrootlogin[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH password policy", "grep -Eiq '^[[:space:]]*passwordauthentication[[:space:]]+no([[:space:]]|$)' /run/ssh-policy"),
                ("SSH public-key policy", "grep -Eiq '^[[:space:]]*authenticationmethods[[:space:]]+publickey([[:space:]]|$)' /run/ssh-policy"),
                ("SSH persistent Ed25519 public host key", "test -s /etc/ssh/ssh_host_ed25519_key.pub"),
            )
            failed = []
            for name, script in checks:
                ok = guest_check(agent, script, timeout=180 if name == "SSH session sleep inhibitors" else 30)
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
pid=$(pgrep -u user -x plasmashell | head -1)
test -n "$pid"
dirs=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^XDG_CONFIG_DIRS=//p')
setpriv --reuid=user --regid=user --init-groups env HOME=/home/user XDG_CONFIG_HOME=/home/user/.config XDG_CONFIG_DIRS="$dirs" XDG_RUNTIME_DIR=/run/user/$(id -u user) kreadconfig6 --file kdeglobals --group General --key ColorScheme
'''


def check_flathub(path, phase):
    # start.sh --test uses -nic none. Run through the actual owner manager
    # so HOME, the session bus and XDG directories match Plasma's.
    import shlex

    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            last_output = {}
            def owner(script):
                return guest_check(agent, "systemd-run --quiet --wait --pipe --user --expand-environment=no "
                                   "--machine=user@.host /bin/sh -ec " +
                                   shlex.quote(r"""
                    test "$(id -un)" = user
                    test "$HOME" = /home/user
                    marker="${XDG_STATE_HOME:-$HOME/.local/state}/tuxphone/flathub-initialized"
                    unit=tuxphone-flathub.service
                    catalog="$(dirname "$marker")/flathub-appstream-initialized"
                    present() {
                        names=$(flatpak remotes --user --show-disabled --columns=name) || return 1
                        test "$(printf '%s\n' "$names" | grep -cx flathub)" = 1
                    }
                    absent() {
                        names=$(flatpak remotes --user --show-disabled --columns=name) || return 1
                        ! printf '%s\n' "$names" | grep -qx flathub
                    }
                    remote_snapshot() {
                        python3 - "${XDG_DATA_HOME:-$HOME/.local/share}/flatpak/repo/config" <<'PY'
import configparser
import json
import sys
config = configparser.ConfigParser(interpolation=None)
config.read(sys.argv[1])
remote = config['remote "flathub"']
assert remote.get("xa.disable", "").lower() == "true", "Flathub must remain disabled"
print(json.dumps(dict(remote), sort_keys=True))
PY
                    }
                    # Inspect the service properties from one D-Bus snapshot:
                    # code 75 is intentionally a successful exit that forces a
                    # delayed restart; 0 is a completed, non-retrying run.
                    snapshot_unit() {
                        systemctl --user show "$unit" -p ActiveState -p SubState \
                            -p ExecMainStatus -p ExecMainStartTimestampMonotonic -p Result
                    }
                    done_ok() {
                        test -O "$marker" && test -f "$marker" || return 1
                        properties=$(snapshot_unit) || return 1
                        printf '%s\n' "$properties" | grep -qx ActiveState=inactive &&
                        printf '%s\n' "$properties" | grep -qx SubState=dead &&
                        printf '%s\n' "$properties" | grep -qx ExecMainStatus=0 &&
                        printf '%s\n' "$properties" | grep -qx Result=success &&
                        printf '%s\n' "$properties" | grep -Eq '^ExecMainStartTimestampMonotonic=[1-9][0-9]*$'
                    }
                    retry_pending() {
                        properties=$(snapshot_unit) || return 1
                        printf '%s\n' "$properties" | grep -qx ActiveState=activating &&
                        printf '%s\n' "$properties" | grep -qx SubState=auto-restart &&
                        printf '%s\n' "$properties" | grep -qx ExecMainStatus=75
                    }
                    registered_offline() {
                        test -O "$marker" && test -f "$marker" && present &&
                        test ! -e "$catalog" && retry_pending
                    }
                    stop_initializer() {
                        systemctl --user stop "$unit" || return 1
                        test "$(systemctl --user show "$unit" -p ActiveState --value)" = inactive
                    }
                """ + script), timeout=240 if "plasma-discover" in script else 90, output=last_output)

            def require(script, label, duration=0):
                try:
                    if duration:
                        wait_for(lambda: owner(script), label, duration)
                    elif not owner(script):
                        raise SystemExit(label)
                except (SystemExit, RuntimeError):
                    print("Last Flathub probe:", last_output, flush=True)
                    report(agent, "tail -40 /home/user/discover-test.log; journalctl -b --no-pager -n 50 _SYSTEMD_USER_UNIT=tuxphone-flathub.service; ls -l /home/user/.local/state/tuxphone; systemctl --user --machine=user@.host status tuxphone-flathub.service; systemctl --user --machine=user@.host show tuxphone-flathub.service -p ActiveState -p SubState -p ExecMainStatus -p Result -p NRestarts -p ExecMainStartTimestampMonotonic; runuser -u user -- flatpak remotes --user --show-disabled --columns=name,url,options")
                    raise

            if not guest_check(agent, r"""
                set -e
                names=$(flatpak remotes --system --show-disabled --columns=name)
                ! echo "$names" | grep -qx flathub
            """):
                raise SystemExit("Unexpected system Flathub remote or unreadable installation")

            if phase == "removed":
                require(r"""
                    done_ok && absent && test ! -e "$catalog"
                """, "Removed source returned after OTA", 120)
                # Exercise migration of an uninitialised profile on the updated /usr.
                require('stop_initializer && rm "$marker" && systemctl --user start "$unit"', "Cannot simulate old profile")
                require("registered_offline", "OTA profile migration failed", 120)
                return

            if phase == "relogin":
                # The previous phase deliberately disabled the remote.
                # A disabled remote must finish without scheduling a retry.
                require("done_ok && present && test ! -e \"$catalog\"", "Missing initialized user Flathub after relogin", 120)
            else:
                require("registered_offline", "Missing offline user Flathub or marker: " + phase, 120)
            if phase == "login":
                require(r"""
                    repo="${XDG_DATA_HOME:-$HOME/.local/share}/flatpak/repo"
                    test -s "$repo/flathub.trustedkeys.gpg"
                    python3 - "$repo/config" <<'PYTHON'
import configparser, sys
config = configparser.ConfigParser(interpolation=None)
config.read(sys.argv[1])
remote = config['remote "flathub"']
assert remote.getboolean("gpg-verify")
assert remote["url"] == "https://dl.flathub.org/repo/"
PYTHON
                """, "Missing Flathub signing key or GPG verification")
                print("Confirmed offline user Flathub and trusted key", flush=True)
                require(r"""
                    plasma-discover >"$HOME/discover-test.log" 2>&1 &
                    app=$!
                    trap 'kill "$app" 2>/dev/null || true; wait "$app" 2>/dev/null || true' EXIT
                    for attempt in $(seq 1 90); do
                        kill -0 "$app"
                        if grep -q '/discover/flatpak-backend.so' "/proc/$app/maps"; then
                            sleep 3
                            grep -q '/discover/flatpak-backend.so' "/proc/$app/maps"
                            exit 0
                        fi
                        sleep 2
                    done
                    exit 1
                """, "Discover Flatpak plugin unavailable")
                # Keep the existing remote disabled and compare its configuration.
                require(r"""
                    stop_initializer
                    flatpak remote-modify --user --disable flathub
                    remote_snapshot > "$HOME/config.stable"
                    rm "$marker"
                    systemctl --user start "$unit"
                """, "Cannot prepare existing remote test")
                require('done_ok && snapshot=$(remote_snapshot) && test "$snapshot" = "$(cat "$HOME/config.stable")"', "Existing source changed", 120)
                return

            require(r"""
                snapshot=$(remote_snapshot)
                test "$snapshot" = "$(cat "$HOME/config.stable")"
                stop_initializer
                flatpak remote-delete --user flathub
                systemctl --user start "$unit"
            """, "Login changed existing Flathub")
            require('done_ok && absent && test ! -e "$catalog"', "Deleted source was restored", 120)
            if os.environ.get("TUXPHONE_OTA_DISK"):
                # Carry an intentional deletion across the actual reboot.
                return

            # Simulate an old profile and inject an invalid marker. Repair it
            # with a single atomic rmdir while a retry is pending; replacing
            # an entire directory with two renames would introduce a race.
            require(r"""
                stop_initializer
                rm "$marker"
                mkdir "$marker"
                systemctl --user start "$unit"
            """, "Cannot inject a temporary state error")
            require(r"""
                retry_pending && test -d "$marker" && absent
            """, "Failure did not schedule a retry", 90)
            require(r"""
                rmdir "$marker"
            """, "Cannot repair invalid marker")
            require("registered_offline", "Automatic retry failed", 150)


def check_profile(path, pin):
    # New PIN is a disposable VM credential. QGA transfers it only on stdin.
    wrong = [(pin[0] + 1) % 10, *pin[1:]]
    new = [(pin[0] + 2) % 10, *pin[1:]]
    values = ("".join(map(str, p)) for p in (pin, wrong, new))
    data = base64.b64encode(("\n".join(values) + "\n").encode()).decode()
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            script = r"""
                set -eu
                runtime=/run/user/$(id -u user)
                pid=$(pgrep -u user -x plasmashell | head -1)
                display=$(tr '\000' '\n' </proc/$pid/environ | sed -n 's/^WAYLAND_DISPLAY=//p' | head -1)
                test -n "$display"
                session() {
                    runuser -u user -- env XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
                        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" PLASMA_PLATFORM=phone:handset XDG_CONFIG_DIRS="$XDG_CONFIG_DIRS" "$@"
                }
                # The actual logged-in session must use KDE's native
                # system-wide policy, including after updating an old home.
                configdirs=$(tr '\000' '\n' </proc/$pid/environ | sed -n 's/^XDG_CONFIG_DIRS=//p' | head -1)
                case ":$configdirs:" in *:/usr/lib/tuxphone/settings-policy:*) ;; *) exit 1 ;; esac
                export XDG_CONFIG_DIRS="$configdirs"
                modules=$(session plasma-settings --list --formfactor handset)
                printf '%s\n' "$modules" | grep -q '^kcm_tuxphone_profile '
                printf '%s\n' "$modules" | grep -q '^kcm_tuxphone_backup '
                if printf '%s\n' "$modules" | grep -Eq '^kcm_(users|updates) '; then
                    printf '%s\n' "$modules" >&2
                    echo 'Desktop account-management or software-update KCM is still offered on Tuxphone' >&2
                    exit 1
                fi
                # Mimic the upstream KDE KCM modifying AccountsService
                # before the phone's KCM updates the homed avatar.
                account=$(busctl --system call org.freedesktop.Accounts /org/freedesktop/Accounts org.freedesktop.Accounts FindUserByName s user | cut -d'"' -f2)
                other=$(find /usr/share/plasma/avatars -type f -name '*.png' | sort | head -1)
                test -n "$other"
                session busctl --system --allow-interactive-authorization=no call org.freedesktop.Accounts "$account" org.freedesktop.Accounts.User SetIconFile s "$other"
                session systemd-run --user --wait --pipe --collect --unit=qa-profile \
                    /usr/lib/tuxphone/qa/tuxphone-profile-lifecycle
            """
            process = call(agent, "guest-exec", path="/bin/sh", arg=["-c", script],
                           **{"input-data": data, "capture-output": True})["pid"]
            def done():
                result = call(agent, "guest-exec-status", pid=process)
                if not result["exited"]:
                    return False
                if result.get("exitcode") != 0:
                    out = base64.b64decode(result.get("err-data", "")).decode(errors="replace")
                    print(out[-3000:], flush=True)
                    report(agent, "homectl list --no-pager")
                    raise SystemExit("KCM profile lifecycle failed")
                return True
            wait_for(done, "KCM profile lifecycle timed out", duration=600)
            checks = r"""
                set -eu
                test "$(cat /var/lib/tuxphone/owner)" = user
                getent passwd user | cut -d: -f5 | grep -Fq 'Tuxphone QA'
                test -s /var/cache/systemd/home/user/avatar
                runuser -u _greetd -- test -r /var/cache/systemd/home/user/avatar
                runuser -u user -- touch /home/user/.qa-profile
                sha256sum /var/cache/systemd/home/user/avatar >/var/lib/tuxphone/qa-avatar.sha256
            """
            if not guest_check(agent, checks):
                raise SystemExit("Updated profile or encrypted-home marker missing")
    print("Verified native mobile KCM: changed name and avatar without PIN; changed PIN separately and rejected wrong current PIN.")
    return new


def change_language(path, pin, old_pin=None):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            seed_existing_settings_override(agent)
            if not guest_check(agent, """
                set -eu
                grep -qx de_CH /var/lib/tuxphone/locale
                test "$(stat -c %u:%a /var/lib/tuxphone/locale)" = 0:644
                systemd-run --quiet --wait --pipe --user --machine=user@.host \
                    kwriteconfig6 --notify --file plasma-localerc --group Translations --key LANGUAGE fr_CH
            """):
                raise SystemExit("Cannot change Plasma language")
            wait_for(lambda: guest_check(agent, "grep -qx fr_CH /var/lib/tuxphone/locale"),
                     "Plasma language did not reach greeter")
            if not guest_check(agent, """
                sid=$(loginctl show-seat seat0 -p ActiveSession --value)
                test "$(loginctl show-session "$sid" -p Name --value)" = user &&
                    loginctl terminate-session "$sid"
            """):
                raise SystemExit("Cannot log out of Plasma")
    wait_for(lambda: ready(path), "No greeter after logout", duration=300)
    # Verify genuine reactivation on the disposable VM. A graphical logout
    # alone can leave the user manager and encrypted mapping alive.
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, "if mountpoint -q /home/user; then loginctl terminate-user user || ! mountpoint -q /home/user; fi", timeout=90):
                raise SystemExit("Could not end disposable previous owner session")
            wait_for(lambda: guest_check(agent, "! mountpoint -q /home/user"),
                     "Encrypted home did not deactivate after logout", duration=180)
            print("QA_HOMED_ACTUALLY_DEACTIVATED", flush=True)
    enter_setup(path, pin, old_pin)
    check_plasma(path, "relogin")
    verify_language(path)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, "test -f /home/user/.qa-profile && sha256sum -c /var/lib/tuxphone/qa-avatar.sha256 && cmp /var/cache/systemd/home/user/avatar /home/user/.identity-blob/avatar && getent passwd user | cut -d: -f5 | grep -Fq 'Tuxphone QA'"):
                raise SystemExit("Changed PIN did not preserve the encrypted home and avatar")


def verify_language(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, r"""
                set -eu
                pid=$(pgrep -u user -x plasmashell | head -1)
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LANGUAGE=fr_CH'
                tr '\000' '\n' <"/proc/$pid/environ" | grep -qx 'LC_MESSAGES=fr_CH.UTF-8'
                grep -qx LANGUAGE=fr_CH /home/user/.config/plasma-localerc
            """):
                raise SystemExit("Changed translation language lost after login")


def check_home_storage(path, phase, fs, mode, installed_mode, log_diagnostics=True):
    assert phase in ("initial", "relogin", "ota") and fs in ("ext4", "btrfs")
    script = (Path(__file__).resolve().parents[1] / "tests/home-storage.py").read_text()
    command = f"/usr/bin/python3 -I - {phase} {fs} {mode} {installed_mode} <<'PY'\n" + script + "\nPY"
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            output = {}
            if not guest_check(agent, command, timeout=1200 if fs == "btrfs" else 420, output=output):
                print(output, flush=True)
                if log_diagnostics:
                    report(agent, "findmnt -M /home; findmnt -M /home/user; "
                                  "journalctl -b -u systemd-homed --no-pager -n 50")
                else:
                    report(agent, "findmnt -M /home; findmnt -M /home/user")
                raise SystemExit("Native encrypted-home storage check failed: " + phase)
            print(output["out-data"], flush=True)


def check_donation(path, phase):
    assert phase in ("login", "ota")
    script = (Path(__file__).resolve().parents[1] / "tests/donation-session.sh").read_text()
    script = "phase=" + shlex.quote(phase) + "\n" + script
    # Login and OTA checks involve consecutive native KDED/systemd operations
    # and bounded waits in the ARM TCG guest. Give only this disposable QA
    # unit an explicit runtime budget; do not change the product service.
    # OTA additionally waits up to 120s for the real Notify reply and state write.
    guest_budget, host_budget = (720, 840) if phase == "ota" else (420, 540)
    unit = "tuxphone-donation-qa-" + phase
    log = "/run/tuxphone-qa/donation-" + phase + ".log"
    command = (
        "set -eu\ninstall -d -m700 /run/tuxphone-qa\nstatus=0\n"
        "systemd-run --quiet --wait --pipe --user --expand-environment=no "
        f"--machine=user@.host --unit={unit} --property=RuntimeMaxSec={guest_budget}s "
        "/bin/sh -ec " + shlex.quote(script) + f" >{log} 2>&1 || status=$?\n"
        f"cat {log}\nexit \"$status\""
    )

    def diagnostics():
        # guest_check only returns captured output when the command exits.
        # On a deadline/transport failure read the persistent guest QA log
        # over a fresh connection before the disposable VM is terminated.
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(45)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    report(agent, f"""
                        echo '--- native donation QA progress ---'
                        tail -n 100 {log} 2>/dev/null || true
                        echo '--- native donation unit journal ---'
                        journalctl -b _UID="$(id -u user)" _SYSTEMD_USER_UNIT=tuxphone-donation.service --no-pager -n 40
                        echo '--- QA and donation service processes ---'
                        ps -eo pid,ppid,state,wchan:24,etime,comm | grep -E 'kded|dbus-monitor|systemd-run|python3|busctl' || true
                    """)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Donation QA diagnostics unavailable: {error}", flush=True)

    print(f"Starting native donation {phase} checks (guest budget {guest_budget}s).", flush=True)
    output = {}
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(45)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                passed = guest_check(agent, command, timeout=host_budget, output=output)
    except (OSError, RuntimeError, ValueError):
        diagnostics()
        raise
    if not passed:
        print(output, flush=True)
        diagnostics()
        raise SystemExit("Donation notification or native KDE policy failed: " + phase)
    print(output["out-data"], flush=True)


# Native QA only: the immutable Bengal root does not seed arbitrary package
# conffiles into its sparse writable /etc. Bootstrap must preserve that
# absence. After the real baseline has committed, this disposable fixture
# explicitly models an existing installation with unmodified stock defaults.
ETCGUARD_QA_SEED = r"""
python3 -I - <<'PY'
import hashlib
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, '/usr/lib/etcguard/etcguard.pyz')
from etcguard_boot import cmdline_identity
from etcguard_transaction import validate

def seed(root, uid=0, gid=0):
    source = root / 'usr/share/etcguard'
    manifest = json.loads((source / 'manifest.json').read_text())
    entries, _ = validate(manifest, uid, gid)
    state = json.loads((root / 'var/lib/etcguard/state.json').read_text())
    current = cmdline_identity((root / 'proc/cmdline').read_text())
    assert state['baseline'] == manifest and state['pending'] is None
    assert state['boot'] == current and current['image'] == manifest['image']
    target = root / 'etc/tuxphone-etcguard-qa'
    # Fail if bootstrap unexpectedly materialized any fixture conffile.
    assert not target.exists() and not target.is_symlink()
    names = ('stock', 'custom', 'deleted')
    paths = {f'/etc/tuxphone-etcguard-qa/{name}' for name in names}
    assert {p for p in entries if p.startswith('/etc/tuxphone-etcguard-qa/')} == paths
    payloads = {}
    for name in names:
        path = f'/etc/tuxphone-etcguard-qa/{name}'
        meta = entries[path]
        factory = root / 'usr/share/factory' / path.lstrip('/')
        blob = source / 'defaults' / meta.sha256
        s = factory.lstat()
        assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1
        assert (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (uid, gid, 0o644)
        assert (meta.uid, meta.gid, meta.mode) == (uid, gid, 0o644)
        assert stat.S_ISREG(blob.lstat().st_mode)
        data = factory.read_bytes()
        assert data == f'version-1-{name}\n'.encode()
        assert hashlib.sha256(data).hexdigest() == meta.sha256 and blob.read_bytes() == data
        payloads[name] = data
    print('ETCGUARD_QA_BOOTSTRAP_ABSENCE_PRESERVED', flush=True)
    target.mkdir(mode=0o755)
    target.chmod(0o755)
    for name, data in payloads.items():
        destination = target / name
        with destination.open('xb') as stream:
            stream.write(data)
        destination.chmod(0o644)
    print('ETCGUARD_QA_V1_STOCK_FROM_SIGNED_FACTORY PASS', flush=True)

seed(Path('/'))
PY
"""


@contextmanager
def restart_notice_awake_guard(path, pin):
    # A signed native OTA can take many minutes. Acquire the existing
    # scoped native idle inhibitor BEFORE staging it, and authenticate the
    # disposable test user through the real lock screen if already locked.
    # Keep the guard longer than the independent 5400s signed OTA deadline.
    with keyboard_idle_guard(path, unit_name="tuxphone-qa-restart-idle", duration=6000) as refresh:
        verify_keyboard_idle_inhibition(path, refresh)
        unlock_qa_session_if_needed(path, pin)
        with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
            sock.settimeout(45)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                assert native_screen_locked(agent) is False
                wake_keyboard_display(agent, qmp)
                assert mobile_dpms_mode(agent) == "on"
                assert native_screen_locked(agent) is False
                print("TUXUPDATE_NATIVE_PRE_OTA_UNLOCKED_DISPLAY_ON", flush=True)
        yield
    print("TUXUPDATE_NATIVE_IDLE_GUARD_RELEASED", flush=True)


def ota_update(path, pin, vm, home_mode, installed_mode):
    old_version = Path("version.txt").read_text().strip()
    new_version = Path("ota-version.txt").read_text().strip()
    assert old_version.isdecimal() and new_version.isdecimal() and new_version > old_version
    qa_sha = os.environ.get("TUXUPDATE_NATIVE_QA_SHA", "")
    if qa_sha:
        assert qa_sha == "ec933e529318a153abbd4046d3b2c9bfadc960ee"
    guard = restart_notice_awake_guard(path, pin) if qa_sha else nullcontext()
    with guard, socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            seed_existing_settings_override(agent, "systemsettings6.desktop")
            stage = r'''
                exec >/dev/ttyAMA0 2>&1
                set -eux
                . /usr/lib/os-release
                test "$VERSION_ID" = "$1"
                systemctl is-active tuxphone-etcguard.service
''' + ETCGUARD_QA_SEED + r'''
                grep -qx version-1-stock /etc/tuxphone-etcguard-qa/stock
                grep -qx version-1-custom /etc/tuxphone-etcguard-qa/custom
                grep -qx version-1-deleted /etc/tuxphone-etcguard-qa/deleted
                test ! -e /etc/tuxphone-etcguard-qa/new
                printf 'user-custom\n' >/etc/tuxphone-etcguard-qa/custom
                rm /etc/tuxphone-etcguard-qa/deleted
                journalctl -b -u tuxphone-etcguard.service --no-pager | grep -F ETCGUARD_RUNTIME

                # The old migration is retired. An existing installation can
                # retain a custom timeout or the original one-second default.
                # Exercise an actual custom ESP plus a historical marker on a
                # signed legacy-home OTA, and verify byte-for-byte preservation.
                printf '# User-selected boot menu\ntimeout 7\neditor no\n' >/boot/loader/loader.conf
                sha256sum /boot/loader/loader.conf >/var/lib/tuxphone/boot-menu-config.sha256
                printf 'old shipped default migrated to five seconds\n' >/var/lib/tuxphone/boot-menu-default-v1
                sha256sum /var/lib/tuxphone/boot-menu-default-v1 >/var/lib/tuxphone/boot-menu-marker.sha256
                grep -qx 'timeout 7' /boot/loader/loader.conf
                setpriv --reuid=user --regid=user --init-groups sh -ec '
                    printf "%s\n" "$1" >/home/user/ota-test-marker
                ' marker "$1"
                sha256sum /etc/ssh/ssh_host_ed25519_key.pub >/var/lib/tuxphone/hostkey.sha256
                flatpak --version
                plasma_pid=$(pgrep -u user -x plasmashell | head -1)
                test -n "$plasma_pid"
                plasma_env="/proc/$plasma_pid/environ"
                session_env() {
                    tr '\000' '\n' <"$plasma_env" | sed -n "s/^$1=//p" | head -1
                }
                runtime=$(session_env XDG_RUNTIME_DIR)
                wayland=$(session_env WAYLAND_DISPLAY)
                bus=$(session_env DBUS_SESSION_BUS_ADDRESS)
                test -n "$runtime" && test -n "$wayland" && test -n "$bus"
                setpriv --reuid=user --regid=user --init-groups env \
                    HOME=/home/user XDG_CONFIG_HOME=/home/user/.config \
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
                systemctl is-active tuxupdate-provider.socket
                grep -Fx 'http://127.0.0.1:8080' /usr/lib/tuxupdate/feed
                for config in /usr/lib/sysupdate.d/*.transfer; do
                    grep -Fx 'Path=provider:[/run/tuxupdate-provider.sock]/feed' "$config"
                    grep -Fx 'Verify=yes' "$config"
                done
                systemd-run --unit=tuxphone-test-feed --service-type=exec \
                    /usr/bin/python3 -m http.server --bind 127.0.0.1 --directory /run/tuxphone-feed 8080
                /usr/bin/python3 -c 'import time, urllib.request
from pathlib import Path
feed = Path("/run/tuxphone-feed")
for i in range(30):
    try:
        for name in ("SHA256SUMS", "SHA256SUMS.gpg"):
            with urllib.request.urlopen("http://127.0.0.1:8080/" + name, timeout=2) as response:
                if response.read() != (feed / name).read_bytes():
                    raise RuntimeError("Local OTA feed returned wrong signed bytes: " + name)
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Local signed OTA manifest and signature did not start")
print("ETCGUARD_QA_SIGNED_FEED_LOOPBACK_READY", flush=True)'
                owner() {
                    systemd-run --quiet --wait --pipe --user --machine=user@.host "$@"
                }
                canonical=systemd-sysupdated.service
                activation=$(sed -n 's/^SystemdService=//p' /usr/share/dbus-1/system-services/org.freedesktop.sysupdate1.service)
                test "$(systemctl show -p Id --value "$activation")" = "$canonical"
                test "$(systemctl show -p LoadState --value "$activation")" = loaded
                systemctl show -p Requires --value "$activation" | tr ' ' '\n' | grep -Fx tuxphone-ota-sleep-guard.service
                # TCG resource discovery can cross libsystemd's 25-second
                # D-Bus method deadline even after a valid manifest is verified.
                # Extend only this test client; keep all native update checks.
                candidate=$(owner /usr/bin/env SYSTEMD_BUS_TIMEOUT=2min /usr/bin/updatectl check)
                printf '%s\n' "$candidate"
                printf '%s\n' "$candidate" | grep -F -- "$2"
                systemctl is-active "$canonical"
                systemctl is-active tuxphone-ota-sleep-guard.service
                echo "ETCGUARD_QA_SIGNED_PROVIDER_CHECK PASS"
                echo "Confirmed canonical D-Bus unit and native OTA sleep guard."
                # Reproduce v262's tracked partial acquisition in this disposable
                # VM, using the same native filename prefix used for interrupted
                # UKI writes. Never modify the currently installed image.
                esp=$(bootctl --print-esp-path)
                current_uki=$(find "$esp/EFI/Linux" -maxdepth 1 -type f -name "*$1*.efi" -print -quit)
                test -n "$current_uki"
                new_uki=$(basename "$current_uki" | sed "s/$1/$2/")
                partial="$esp/EFI/Linux/.sysupdate.partial.$new_uki"
                test ! -e "$partial"
                sha256sum "$current_uki" >/run/tuxphone-test-uki.sha256
                printf 'interrupted test acquisition\n' >"$partial"
                LC_ALL=C owner /usr/bin/env SYSTEMD_BUS_TIMEOUT=2min LC_ALL=C \
                    /usr/bin/updatectl list "host@$2" | grep -Ei 'State:.*partial'
                # The actual passwordless Vacuum must work from the owner's
                # user manager, without relying on any /etc policy.
                test ! -e /etc/polkit-1/rules.d/49-tuxphone-sysupdate.rules
                owner /usr/bin/env SYSTEMD_BUS_TIMEOUT=2min /usr/bin/updatectl vacuum host
                test ! -e "$partial"
                sha256sum -c /run/tuxphone-test-uki.sha256
                test "$(sed -n 's/^VERSION_ID=//p' /usr/lib/os-release | tr -d '"')" = "$1"
                owner /usr/bin/env SYSTEMD_BUS_TIMEOUT=2min /usr/bin/updatectl check | grep -F -- "$2"
                owner /usr/bin/updatectl update
                # Model existing current reminder state and obsolete KDE date
                # keys. The signed OTA must preserve state and mask only the stock module.
                owner systemctl --user stop tuxphone-donation.timer tuxphone-donation.service
                owner --expand-environment=no /bin/sh -ec '
                    mkdir -p "$HOME/.config" "$HOME/.local/state"
                    printf "\n[Module-donationmessage]\nautoload=true\n[TuxphoneDonationQA]\nKeep=yes\n" >>"$HOME/.config/kded5rc"
                    kwriteconfig6 --file "$HOME/.local/state/plasmashellstaterc" --group General --key SystemInstallDate "$(date -d "-60 days" +%F)"
                    kwriteconfig6 --file "$HOME/.local/state/plasmashellstaterc" --group ShowDonationMessage --key yearLastSuppressedOrDonated "$(date +%Y)"
                    mkdir -p "$HOME/.local/state/tuxphone"
                    printf "{\"first_seen\":\"%s\",\"last_shown\":\"%s\",\"last_year\":%s}\n" "$(date -d "-60 days" +%F)" "$(date +%F)" "$(date +%Y)" >"$HOME/.local/state/tuxphone/donation.json"
                '
                systemctl is-active tuxupdate-provider.socket
                test -z "$(find /home/user/.cache/tuxupdate -name 'ota-*.part' -print -quit 2>/dev/null)"
                bootctl list --no-pager
            '''
            if qa_sha:
                qa_script = (Path(__file__).resolve().parent / "native-restart-notice.guest.sh").read_text()
                dpms_placeholder = "# TUXUPDATE_NATIVE_INJECT_DPMS_PROBE"
                assert qa_script.count(dpms_placeholder) == 1
                qa_script = qa_script.replace(dpms_placeholder, DPMS_PROBE.strip())
                hook = "                owner /usr/bin/updatectl update\n"
                assert stage.count(hook) == 1
                stage = stage.replace(hook, hook +
                    'test "$(cat /usr/lib/tuxphone/tuxupdate-native-qa-source)" = ' + qa_sha + "\n"
                    "sha256sum -c /usr/lib/tuxphone/tuxupdate-native-qa.sha256\n"
                    "test ! -e /usr/lib/tuxphone/tuxupdate-native-qa-diagnostic\n"
                    "systemd-inhibit --what=idle:sleep --who='Tuxupdate native QA' --why='Disposable native GUI test' "
                    '/bin/sh -s -- user "$2" phone >/run/tuxupdate-native-qa.log 2>&1 ' +
                    "<<'NATIVE_RESTART_NOTICE_QA'\n" + qa_script + "\nNATIVE_RESTART_NOTICE_QA\n", 1)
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
                wait_for(installed, "Timed out installing the signed OTA update", duration=5400 if qa_sha else 3600)
            except SystemExit:
                if qa_sha:
                    try:
                        print("TUXUPDATE_NATIVE_FAILURE_SCREEN_LOCKED", native_screen_locked(agent), flush=True)
                        folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
                        folder.mkdir(parents=True, exist_ok=True)
                        with qmp_connection(path) as qmp:
                            call(qmp, "screendump", filename=str(folder / "tuxupdate-native-failure.png"), format="png")
                    except Exception as error:
                        print("Native QA failure screenshot unavailable:", error, flush=True)
                report(agent, """
                    cat /run/tuxupdate-native-qa.log 2>/dev/null || :
                    journalctl -u tuxphone-test-feed -u tuxupdate-provider.socket -u 'tuxupdate-provider@*.service' -u systemd-sysupdated -u tuxphone-ota-sleep-guard -u dbus-org.freedesktop.sysupdate1 --no-pager -n 100
                    lsblk -o NAME,PARTLABEL,TYPE,SIZE,MOUNTPOINTS
                    ps -eo pid,ppid,state,wchan:24,etime,args | grep -E 'sysupdate|systemd-pull|http.server'
                """)
                raise
            if qa_sha:
                output = {}
                if not guest_check(
                        agent, "cat /run/tuxupdate-native-qa.log", output=output, timeout=45):
                    raise SystemExit("Missing native Tuxupdate QA evidence")
                evidence = output["out-data"]
                print(evidence, flush=True)
                for scenario in ("FOREGROUND", "BACKGROUND", "DUPLICATE"):
                    assert f"TUXUPDATE_NATIVE_{scenario} phone {new_version} PASS" in evidence
            if not qa_sha:
                call(agent, "guest-exec", path="/usr/bin/systemctl", arg=["reboot", "--no-block"])
    if qa_sha:
        # Close the stage QGA connection first; the scoped guard verifies
        # inhibitor removal before the restored-policy reboot.
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(40)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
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
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, 'grep -qx ColorScheme=BreezeLight /run/user/$(id -u _greetd)/tuxphone-greeter/kdeglobals'):
                raise SystemExit("Greeter lost Light Mode on OTA")
    enter_setup(path, pin)
    check_plasma(path, "ota")
    check_home_storage(path, "ota", "ext4" if home_mode == "legacy" else "btrfs", home_mode, installed_mode)
    verify_language(path)
    check_flathub(path, "removed")
    check_donation(path, "ota")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(40)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            checks = (
                ("profile avatar and home marker", "test -f /home/user/.qa-profile && sha256sum -c /var/lib/tuxphone/qa-avatar.sha256"),
                ("encrypted-home test marker", f'test "$(cat /home/user/ota-test-marker)" = {old_version}'),
                ("persistent SSH host-key integrity", "sha256sum -c /var/lib/tuxphone/hostkey.sha256"),
                ("persisted user color scheme", 'test "$(' + OWNER_SCHEME + ')" = BreezeLight'),
                ("persisted terminal color scheme", "grep -qx colorScheme=BreezeModified /home/user/.config/qmlkonsolerc"),
                ("sudoers syntax", "visudo -c"),
                ("previous boot entry", f"bootctl list --no-pager | grep -Fq Tuxphone_{old_version}"),
                ("custom boot menu ESP preserved", "sha256sum -c /var/lib/tuxphone/boot-menu-config.sha256 && grep -qx 'timeout 7' /boot/loader/loader.conf"),
                ("historical bookkeeping marker preserved", "sha256sum -c /var/lib/tuxphone/boot-menu-marker.sha256"),
                ("obsolete boot menu service absent", "test ! -e /usr/lib/tuxphone/boot_menu.py && test ! -e /usr/lib/systemd/system/tuxphone-boot-menu.service && test ! -e /usr/lib/systemd/system/multi-user.target.d/90-tuxphone-boot-menu.conf && wants=$(systemctl show -p Wants --value multi-user.target) && test -n \"$wants\" && ! printf '%s\\n' \"$wants\" | tr ' ' '\\n' | grep -Fxq tuxphone-boot-menu.service"),
                ("updated /usr mount", "findmnt --nofsroot -n -M /usr -o SOURCE"),
                ("etcguard new default", "systemctl is-active tuxphone-etcguard.service && grep -qx version-2-new /etc/tuxphone-etcguard-qa/new"),
                ("etcguard replaced stock", "grep -qx version-2-stock /etc/tuxphone-etcguard-qa/stock"),
                ("etcguard preserved local config", "grep -qx user-custom /etc/tuxphone-etcguard-qa/custom && test ! -e /etc/tuxphone-etcguard-qa/deleted"),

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
                    ls -l /home/user/ota-test-marker
                    echo '--- boot entries ---'
                    bootctl list --no-pager
                    echo '--- usr mount ---'
                    findmnt --nofsroot -n -M /usr -o SOURCE,FSTYPE,OPTIONS
                    echo '--- persisted settings ---'
                    echo '--- KDE effective color scheme ---'
                    """ + OWNER_SCHEME + """
                    echo '--- raw KDE config ---'
                    grep -HnE 'ColorScheme|colorScheme' /home/user/.config/kdeglobals /home/user/.config/qmlkonsolerc || true
                    echo '--- mirrored pre-login palette ---'
                    cat /var/lib/tuxphone/palette
                    echo '--- encrypted volume state ---'
                    lsblk -o NAME,TYPE,FSTYPE,PARTLABEL,MOUNTPOINTS
                """)
                raise SystemExit("OTA post-update checks failed: " + ", ".join(failed))
    print(f"Verified signed OTA {old_version} -> {new_version}, existing PIN login and home data.", flush=True)


# Firmware systemd-boot uses the bare lower-case UKI ID for profile zero,
# while the bootctl v263 userspace lists that same primary profile as @main.
# Check the actual selected EFI variable and signed ESP entries before writing
# the one-shot variable with bootctl. Do not change the persistent default.
ETCGUARD_QA_SELECT = r"""
set -eu
python3 -I - "$1" "$2" <<'PY'
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, '/usr/lib/etcguard/etcguard.pyz')
from etcguard_boot import collect, query_boot_entries, boot_entries, cmdline_identity

def primary_id(version, entries):
    if not re.fullmatch(r'[0-9]{14}', version):
        raise ValueError('invalid QA UKI version')
    pattern = re.compile(r'Tuxphone_' + version + r'_arm64(?:\+[0-9]+(?:-[0-9]+)?)?\.efi')
    matches = [e for e in entries if e.get('type') == 'type2' and
               e.get('source') == 'esp' and type(e.get('profile')) is int and
               e['profile'] == 0 and pattern.fullmatch(Path(e.get('path') or '').name)]
    if len(matches) != 1:
        raise ValueError('missing or ambiguous primary UKI')
    entry = matches[0]
    if cmdline_identity(entry['options'])['image'] != version:
        raise ValueError('primary UKI identity mismatch')
    return f'tuxphone_{version}_arm64.efi'

def efi_value(directory, name):
    path = directory / (name + '-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f')
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    if len(data) < 6 or len(data) % 2 or not data.endswith(b'\0\0'):
        raise ValueError('invalid EFI string: ' + name)
    value = data[4:].decode('utf-16-le')[:-1]
    if not value or '\0' in value:
        raise ValueError('invalid EFI string: ' + name)
    return value

def choose(current, target, entries, directory, run=subprocess.run):
    if current == target:
        raise ValueError('rollback must change slot')
    current_id = primary_id(current, entries)
    target_id = primary_id(target, entries)
    if efi_value(directory, 'LoaderEntrySelected') != current_id:
        raise ValueError('unexpected firmware profile-zero ID')
    info = efi_value(directory, 'LoaderInfo')
    if not info or not info.startswith('systemd-boot '):
        raise ValueError('unexpected firmware loader')
    if efi_value(directory, 'LoaderEntryOneShot') is not None:
        raise ValueError('unexpected pre-existing one-shot')
    default = efi_value(directory, 'LoaderEntryDefault')
    run(['bootctl', 'set-oneshot', target_id], check=True)
    if efi_value(directory, 'LoaderEntryOneShot') != target_id:
        raise ValueError('one-shot EFI readback mismatch')
    if efi_value(directory, 'LoaderEntryDefault') != default:
        raise ValueError('persistent default changed')
    return {'loader': info, 'selected': current_id, 'oneshot': target_id, 'default': default}

current, target = sys.argv[1:]
verified = collect(current)
assert verified is not None and set(verified['entries']) == {current, target}
entries = query_boot_entries()
boot_entries(entries, Path('/boot'))
selection = choose(current, target, entries, Path('/sys/firmware/efi/efivars'))
selection['boot_id'] = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
print(json.dumps(selection))
PY
"""

ETCGUARD_QA_SLOT_RECEIPT = r"""
set -eu
systemctl is-active --quiet tuxphone-etcguard.service
test "$(systemctl show -p Result --value tuxphone-etcguard.service)" = success
test "$(systemctl show -p ExecMainStatus --value tuxphone-etcguard.service)" = 0
journalctl -b -u tuxphone-etcguard.service --no-pager -o cat | grep -E '^ETCGUARD_RUNTIME migrated '
python3 -I - "$1" <<'PY'
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, '/usr/lib/etcguard/etcguard.pyz')
from etcguard_boot import collect
from etcguard_transaction import validate

version = sys.argv[1]
efi = Path('/sys/firmware/efi/efivars')
selected = (efi / 'LoaderEntrySelected-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f').read_bytes()
assert selected[4:].decode('utf-16-le') == f'tuxphone_{version}_arm64.efi\0'
assert not (efi / 'LoaderEntryOneShot-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f').exists()
root = Path('/var/lib/etcguard')
receipt = root / 'state.json'
d = root.lstat()
s = receipt.lstat()
assert stat.S_ISDIR(d.st_mode) and (d.st_uid, d.st_gid, stat.S_IMODE(d.st_mode)) == (0, 0, 0o700)
assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (0, 0, 0o600)
manifest = json.loads(Path('/usr/share/etcguard/manifest.json').read_text())
validate(manifest, 0, 0)
state = json.loads(receipt.read_text())
verified = collect(version)
assert verified is not None and len(verified['entries']) == 2
assert set(state) == {'baseline', 'pending', 'seen_paths', 'boot'}
assert state['baseline'] == manifest and state['pending'] is None
assert state['boot'] == verified['current'] and version == manifest['image']
assert set(manifest['declared']) <= set(state['seen_paths'])
print('ETCGUARD_QA_SLOT_RECEIPT PASS', version)
PY
"""


def rollback_boot_identity(previous_boot, expected, output):
    """A stale agent connection is not a fresh boot; wrong new slot is fatal."""
    boot_id, version = output.strip().splitlines()
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', boot_id):
        raise ValueError('invalid guest boot id')
    if boot_id == previous_boot:
        return False
    if version != expected:
        raise SystemExit(f"Etcguard reboot selected {version}, expected {expected}")
    return True


def etcguard_rollback(path,pin,vm,home_mode,installed_mode):
    """Boot the actual previous signed UKI once; no change to user home."""
    old=Path("version.txt").read_text().strip()
    new=Path("ota-version.txt").read_text().strip()
    for current,version,expected in ((new,old,"version-1-stock"),(old,new,"version-2-stock")):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(40)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                result={}
                command="sh -c " + shlex.quote(ETCGUARD_QA_SELECT) + " qa " + shlex.quote(current) + " " + shlex.quote(version)
                if not guest_check(agent,command,timeout=60,output=result):
                    print(result,flush=True)
                    report(agent,"bootctl status --no-pager; bootctl list --no-pager")
                    raise SystemExit("Could not select and read back signed UKI one-shot")
                selection=json.loads(result["out-data"])
                print("ETCGUARD_QA_ONESHOT",selection,flush=True)
                call(agent,"guest-exec",path="/usr/bin/systemctl",arg=["reboot","--no-block"])
        def booted():
            if vm.poll() is not None:raise SystemExit("QEMU exited during etcguard rollback")
            try:
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(12);sock.connect(path)
                    with sock.makefile("rwb") as agent:
                        output={}
                        okay=guest_check(agent, 'cat /proc/sys/kernel/random/boot_id; . /usr/lib/os-release; printf "%s\\n" "$VERSION_ID"',output=output)
                        if not okay:return False
                        try:
                            changed=rollback_boot_identity(selection["boot_id"],version,output["out-data"])
                        except SystemExit:
                            report(agent,"bootctl status --no-pager; bootctl list --no-pager; journalctl -b -u tuxphone-etcguard.service --no-pager")
                            raise
                return changed and ready(path)
            except (OSError,ValueError):return False
        try:
            wait_for(booted,"Signed etcguard rollback/return failed",duration=600)
        except SystemExit:
            try:
                ready(path,diagnose=True)
            except (OSError,ValueError,RuntimeError,SystemExit) as error:
                print("Rollback diagnostics:",error,flush=True)
            raise
        enter_setup(path,pin)
        check_plasma(path,"etcguard-rollback")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(40);sock.connect(path)
            with sock.makefile("rwb") as agent:
                receipt={}
                command="sh -c " + shlex.quote(ETCGUARD_QA_SLOT_RECEIPT) + " qa " + shlex.quote(version)
                if not guest_check(agent,command,timeout=60,output=receipt):
                    print(receipt,flush=True)
                    report(agent,"journalctl -b -u tuxphone-etcguard.service --no-pager; bootctl list --no-pager")
                    raise SystemExit("Etcguard rollback/return signed boot receipt failed")
                print(receipt["out-data"],flush=True)
                cmd=(f"systemctl is-active tuxphone-etcguard.service && grep -qx {expected} /etc/tuxphone-etcguard-qa/stock"
                     " && grep -qx user-custom /etc/tuxphone-etcguard-qa/custom"
                     " && test ! -e /etc/tuxphone-etcguard-qa/deleted"
                     " && grep -qx version-2-new /etc/tuxphone-etcguard-qa/new"
                     f" && grep -qx {old} /home/user/ota-test-marker")
                if not guest_check(agent,cmd):
                    report(agent,"journalctl -b -u tuxphone-etcguard.service --no-pager; bootctl list --no-pager")
                    raise SystemExit("Etcguard rollback/return did not preserve verified defaults and state")
        print(f"ETCGUARD_NATIVE_SLOT {version} {expected} PASS",flush=True)


def delete_fixture_backend(stream, timeout=60):
    """Wait for QEMU's asynchronous PCI unplug to release this QA node."""
    node = "qa-nested-gpt"
    deadline = time.monotonic() + timeout
    while True:
        try:
            call(stream, "blockdev-del", **{"node-name": node})
            return
        except RuntimeError as error:
            # A guest's partition links disappear before QEMU finishes the
            # device deletion. Retrying this exact transient is safe; every
            # other QMP error and a backend that never detaches fail the test.
            if error.args != ({"class": "GenericError", "desc": "Node qa-nested-gpt is in use"},):
                raise
            if time.monotonic() >= deadline:
                raise SystemExit("Disposable nested GPT backend remained in use after unplug")
            time.sleep(0.5)


def check_nested_gpt(path):
    """Exercise the actual upstream udev rule on a real guest partition.

    The extra disk is not the boot disk. Inject only the QA-specific
    boot-UUID-derived flag after the native blkid probe has determined the
    sector-size mismatch. The installed 99-systemd.rules must trigger the
    real loop service and expose both inner GPT partitions. Physical boot
    still verifies the genuine EFI boot-UUID discovery path.
    """
    from nested_gpt import create, OUTER_UUID
    disk = Path(path).with_name("nested-gpt.raw")
    create(disk)
    rule = ('SUBSYSTEM=="block", ENV{DEVTYPE}=="partition", '
            'ENV{ID_PART_ENTRY_UUID}=="' + OUTER_UUID + '", '
            'ENV{ID_PART_GPT_SECTOR_SIZE}=="4096", '
            'ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}="1"')
    setup = r"""
set -eu
test ! -e /usr/lib/udev/rules.d/98-mark-subpartitions-workaround.rules
test ! -e /run/udev/rules.d/97-tuxphone-qa-nested.rules
mkdir -p /run/udev/rules.d
printf '%s\n' """ + shlex.quote(rule) + r""" >/run/udev/rules.d/97-tuxphone-qa-nested.rules
udevadm control --reload
"""
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(60)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            if not guest_check(agent, setup):
                raise SystemExit("Could not prepare isolated nested GPT test fixture")
            attached = False
            try:
                with qmp_connection(path) as qmp:
                    call(qmp, "blockdev-add", driver="raw", **{"node-name":"qa-nested-gpt",
                         "file":{"driver":"file","filename":str(disk)}})
                    call(qmp, "device_add", driver="virtio-blk-pci", id="qa-nested-gpt-device",
                         drive="qa-nested-gpt", bus="qa-gpt-port", serial="tuxphone-qa-nested")
                    attached = True
                check = r"""
set -eu
outer=/dev/disk/by-partlabel/Tuxphone-QA-Android-userdata
esp=/dev/disk/by-partlabel/Tuxphone-QA-Nested-ESP
root=/dev/disk/by-partlabel/Tuxphone-QA-Nested-root
for n in $(seq 1 60); do
    if test -b "$outer" && test -b "$esp" && test -b "$root"; then break; fi
    sleep 1
done
test -b "$outer" && test -b "$esp" && test -b "$root"
outer=$(readlink -f "$outer")
case "$outer" in /dev/vd*[0-9]) ;; *) exit 2;; esac
udevadm info --query=property --name="$outer" >/tmp/qa-nested-properties
grep -Fx 'DEVTYPE=partition' /tmp/qa-nested-properties
grep -Fx 'ID_PART_GPT_SECTOR_SIZE=4096' /tmp/qa-nested-properties
grep -Fx 'ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP=1' /tmp/qa-nested-properties
grep -E '^SYSTEMD_WANTS=.*systemd-loop@[^ ]*\.service' /tmp/qa-nested-properties
esp=$(readlink -f "$esp")
root=$(readlink -f "$root")
case "$esp:$root" in /dev/loop*p*:/dev/loop*p*) ;; *) exit 3;; esac
esp_loop=$(lsblk -dn -o PKNAME "$esp")
root_loop=$(lsblk -dn -o PKNAME "$root")
test -n "$esp_loop" && test "$esp_loop" = "$root_loop"
test "$(cat "/sys/class/block/$esp_loop/queue/logical_block_size")" = 4096
backing=$(cat "/sys/class/block/$esp_loop/loop/backing_file")
test "$(readlink -f "$backing")" = "$outer"
echo "Native upstream nested GPT rule attached actual partition and exposed 4096-byte ESP/root partitions"
"""
                output = {}
                if not guest_check(agent, check, timeout=120, output=output):
                    print(output, flush=True)
                    report(agent, "lsblk -o NAME,TYPE,LOG-SEC,PARTLABEL; systemctl list-units 'systemd-loop@*'; journalctl -b --no-pager -g systemd-loop | tail -60")
                    raise SystemExit("Native upstream nested GPT discovery failed")
                print(output["out-data"], flush=True)
            finally:
                # Only the QA fixture. No product rule or user state is touched.
                cleanup = r"""
set -eu
rm -f /run/udev/rules.d/97-tuxphone-qa-nested.rules
udevadm control --reload
outer=/dev/disk/by-partlabel/Tuxphone-QA-Android-userdata
if test -b "$outer"; then
    outer=$(readlink -f "$outer")
    case "$outer" in /dev/vd*[0-9]) ;; *) exit 4;; esac
    unit=$(systemd-escape --path --template=systemd-loop@.service "$outer")
    if systemctl is-active --quiet "$unit"; then systemctl stop "$unit"; fi
fi
"""
                if not guest_check(agent, cleanup, timeout=60):
                    raise SystemExit("Could not remove disposable QA udev rule/loop device")
                if attached:
                    with qmp_connection(path) as qmp:
                        call(qmp, "device_del", id="qa-nested-gpt-device")
                    if not guest_check(agent, r"""
for n in $(seq 1 30); do
    test ! -e /dev/disk/by-partlabel/Tuxphone-QA-Android-userdata && exit 0
    sleep 1
done
exit 1
""", timeout=45):
                        raise SystemExit("Disposable nested GPT disk did not detach")
                    with qmp_connection(path) as qmp:
                        delete_fixture_backend(qmp)
                    print("Disposable nested GPT loop, guest disk and QMP backend detached.", flush=True)



def capture_tuxupdate_ota(path):
    """Restore only the real signed QA feed after reboot, then capture the actual app."""
    version = Path("ota-version.txt").read_text().strip()
    assert version.isdecimal()
    # This is the same read-only OTA disk, signed manifest and ResourceProvider
    # used by the mandatory successful update. No invented update or product
    # state; the app should show the newly installed system as up to date.
    setup = r'''
set -eu
. /usr/lib/os-release
test "$VERSION_ID" = "$1"
mkdir -p /run/tuxphone-feed
mount -o ro /dev/vdb /run/tuxphone-feed
systemctl is-active tuxupdate-provider.socket
grep -Fx 'http://127.0.0.1:8080' /usr/lib/tuxupdate/feed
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
    raise SystemExit("Local signed OTA feed did not restart")'
owner() {
    systemd-run --quiet --wait --pipe --user --machine=user@.host "$@"
}
target=/org/freedesktop/sysupdate1/target/host
interface=org.freedesktop.sysupdate1.Target
svc=org.freedesktop.sysupdate1
local=$(owner busctl --timeout=2min call "$svc" "$target" "$interface" GetVersion)
test "$local" = "s \"$1\""
candidate=$(owner busctl --timeout=2min call "$svc" "$target" "$interface" CheckNew)
test "$candidate" = 's ""' || test "$candidate" = "s \"$1\""
'''
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(60)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                output = {}
                if not guest_check(agent, "/bin/sh -ec " + shlex.quote(setup) + " gallery " + version,
                                   timeout=300, output=output):
                    raise RuntimeError("Real signed OTA feed check failed: " + str(output))
        print(f"Native signed feed confirms installed {version} and no newer candidate.", flush=True)
        # Close the setup agent before opening the capture agent.
        capture_tuxupdate(path)
    except (RuntimeError, SystemExit, OSError, ValueError) as error:
        print("Optional signed-feed Tuxupdate portrait not captured:", error, flush=True)
    finally:
        # This guest is discarded immediately after the gallery check.
        # Stop and unmount our real test feed before guest shutdown.
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(60)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    if not guest_check(agent, r"""
if systemctl is-active --quiet tuxphone-test-feed.service; then
    systemctl stop tuxphone-test-feed.service || exit 1
fi
if mountpoint -q /run/tuxphone-feed; then umount /run/tuxphone-feed || exit 1; fi
""", timeout=60):
                        raise RuntimeError("Could not cleanly stop optional signed-feed QA context")
        except (RuntimeError, OSError, ValueError) as error:
            # Mandatory native checks have all completed. The existing main()
            # finally always terminates this disposable VM; do not reject an
            # otherwise qualified system because the optional gallery failed.
            print("Optional gallery cleanup:", error, flush=True)


def capture_tuxupdate(path):
    """Optional genuine portrait of the installed app; no simulated update."""
    unit = "tuxphone-qa-tuxupdate-capture.service"
    lock = Path(__file__).resolve().parents[1] / "mobile/update-app.lock"
    version = next(line.split("=", 1)[1] for line in lock.read_text().splitlines() if line.startswith("version="))
    with socket.socket(socket.AF_UNIX) as sock, qmp_connection(path) as qmp:
        sock.settimeout(60)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            session = r'''
set -eu
runtime="/run/user/$(id -u user)"
pid=$(pgrep -u user -x plasmashell | head -1)
display=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p')
test -n "$display"
lang=$(tr '\000' '\n' <"/proc/$pid/environ" | sed -n 's/^LANG=//p')
test -n "$lang"
as_user() {
    runuser -u user -- env XDG_RUNTIME_DIR="$runtime" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" WAYLAND_DISPLAY="$display" "$@"
}
'''
            attempted = False
            try:
                before = screenshot(qmp, path)
                # Observe the app's real completed refresh, not a fixed pause
                # during the asynchronous metadata/network check.
                result = {}
                if not guest_check(agent, r"""
test ! -f /home/user/.config/Spacefun/Tuxupdate.conf ||
    sed -n '/^lastCheck=/p' /home/user/.config/Spacefun/Tuxupdate.conf
""", output=result):
                    raise RuntimeError("Could not read initial Tuxupdate check timestamp")
                previous_check = result["out-data"].strip()
                attempted = True
                if not guest_check(agent, session + "test \"$(dpkg-query -W -f='${Version}' tuxupdate)\" = " + shlex.quote(version) + r'''
as_user systemd-run --user --unit=tuxphone-qa-tuxupdate-capture --collect \
    --property=Type=exec --setenv=QT_QPA_PLATFORM=wayland \
    --setenv="WAYLAND_DISPLAY=$display" --setenv="LANG=$lang" --setenv=PLASMA_PLATFORM=phone:handset \
    /usr/bin/tuxupdate
'''):
                    raise RuntimeError("Could not start installed Tuxupdate")
                marker = "TUXPHONE-QA-TUXUPDATE-" + secrets.token_hex(8)
                probe = r'''
import dbus, os, sys, tempfile
pid, marker = int(sys.argv[1]), sys.argv[2]
source = """
var matches = workspace.windowList().filter(function(w) {
    return w.pid === %d && w.caption === "Tuxupdate";
});
if (matches.length === 1) {
    workspace.activeWindow = matches[0];
    if (workspace.activeWindow === matches[0])
        print("%s");
}
""" % (pid, marker)
bus = dbus.SessionBus()
plugin = "tuxphone-qa-tuxupdate-" + str(os.getpid())
with tempfile.NamedTemporaryFile(mode="w", suffix=".js", dir=os.environ["XDG_RUNTIME_DIR"]) as script:
    script.write(source)
    script.flush()
    script_id = bus.call_blocking("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
                                  "loadScript", "ss", (script.name, plugin), timeout=30)
    assert int(script_id) >= 0
    try:
        bus.call_blocking("org.kde.KWin", "/Scripting/Script" + str(script_id),
                          "org.kde.kwin.Script", "run", "", (), timeout=30)
    finally:
        bus.call_blocking("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
                          "unloadScript", "s", (plugin,), timeout=30)
'''
                activation = session + '''
pid=$(as_user systemctl --user show -p MainPID --value ''' + unit + ''')
test "$pid" -gt 0
for i in $(seq 1 5); do
    as_user /usr/bin/python3 -I -c ''' + shlex.quote(probe) + ''' "$pid" ''' + shlex.quote(marker) + '''
    if journalctl -b --no-pager _UID="$(id -u user)" -g ''' + shlex.quote(marker) + ''' | grep -Fq ''' + shlex.quote(marker) + '''; then exit 0; fi
    sleep 2
done
exit 1
'''
                if not guest_check(agent, activation, timeout=120):
                    raise RuntimeError("No confirmed active Tuxupdate window from its native process")
                refresh = r"""
set -eu
previous="$1"
for i in $(seq 1 90); do
    now=$(sed -n '/^lastCheck=/p' /home/user/.config/Spacefun/Tuxupdate.conf 2>/dev/null || true)
    test -n "$now" && test "$now" != "$previous" && exit 0
    sleep 2
done
exit 1
"""
                if not guest_check(agent, "/bin/sh -ec " + shlex.quote(refresh) + " gallery " +
                                   shlex.quote(previous_check), timeout=210):
                    raise RuntimeError("No completed native Tuxupdate refresh; skipping gallery screenshot")
                time.sleep(2)
                width, height, pixels = screenshot(qmp, path)
                if width >= height or pixels == before[2] or len(set(pixels[::3])) < 8:
                    raise RuntimeError("Tuxupdate portrait frame not distinguishable")
                folder = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "greeter-screens"
                folder.mkdir(exist_ok=True)
                call(qmp, "screendump", filename=str(folder / "tuxupdate-native-portrait.png"), format="png")
                print(f"Captured actual Tuxupdate {version} native portrait (no update data invented).", flush=True)
            except (RuntimeError, SystemExit, OSError, ValueError) as error:
                print("Optional Tuxupdate portrait not captured:", error, flush=True)
            finally:
                if attempted and not guest_check(agent, session +
                    "if as_user systemctl --user is-active --quiet " + unit +
                    "; then as_user systemctl --user stop " + unit + "; fi\n"
                    "! as_user systemctl --user is-active --quiet " + unit):
                    raise SystemExit("Could not safely close optional Tuxupdate QA window")


GIB = 1024**3
LARGE_HOME_SOURCE = "52172841080"
LARGE_HOME_REPEAT_SOURCE = "52226490405"
LARGE_HOME_VIRTUAL_SIZE = 110 * GIB
LARGE_HOME_MIN_HOST_FREE = 12 * GIB
LARGE_HOME_ABORT_HOST_FREE = 2 * GIB
LARGE_HOME_UNIT = "tuxphone-qa-large-home-observer.service"
LARGE_HOME_LOG = "/run/tuxphone-qa/large-home.jsonl"


def large_home_retest(source=None):
    """Run only on an explicit exact-source diagnostic dispatch, never a build."""
    if os.environ.get("TUXPHONE_OTA_DISK"):
        return False
    if os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or os.environ.get("GITHUB_REF") != "refs/heads/main":
        return False
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    inputs = event.get("inputs", {})
    return (str(inputs.get("retest_run_id", "")) in ((source,) if source else (LARGE_HOME_SOURCE, LARGE_HOME_REPEAT_SOURCE))
            and inputs.get("mode") == "qemu"
            and not inputs.get("run_id") and not inputs.get("validation_run_id"))


@contextmanager
def large_home_boot_dir(enabled):
    original = Path.cwd().resolve()
    if not enabled:
        yield original, {}
        return
    # The existing strict reused-image gate has already identified the
    # exact source artifact. Check all original files again, even on failure.
    manifest = original / "SHA256SUMS"
    digest = hashlib.sha256(manifest.read_bytes()).digest()
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=original, check=True)
    try:
        # The signed source artifact is deliberately read-only. Put the
        # disposable overlay and snapshot on a separate capacity-checked path.
        scratch = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()).resolve(strict=True)
        if scratch == original or original in scratch.parents:
            raise RuntimeError("Large-home QA scratch must be outside the signed source artifact")
        if shutil.disk_usage(scratch).free < LARGE_HOME_MIN_HOST_FREE:
            raise RuntimeError("Host lacks 12 GiB free for large sparse QA overlay")
        source = (original / "Tuxphone-qemu-arm64.qcow2").resolve(strict=True)
        assert not (original / "Tuxphone-qemu-arm64.qcow2").is_symlink()
        with tempfile.TemporaryDirectory(prefix=".large-home-qa-", dir=scratch) as temp:
            target = Path(temp)
            overlay = target / source.name
            subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                            str(source), str(overlay), str(LARGE_HOME_VIRTUAL_SIZE)], check=True)
            info = json.loads(subprocess.check_output(["qemu-img", "info", "--output=json",
                                                       str(overlay)], text=True))
            assert info["format"] == "qcow2"
            assert Path(info["full-backing-filename"]).resolve() == source
            assert info["backing-filename-format"] == "qcow2"
            assert info["virtual-size"] == LARGE_HOME_VIRTUAL_SIZE
            assert info["actual-size"] < 256 * 1024**2, "Diagnostic overlay not sparse"
            shutil.copy2(original / "start.sh", target / "start.sh")
            assert (target / "start.sh").read_bytes() == (original / "start.sh").read_bytes()
            print("QA_LARGE_HOME_SPARSE_DISK", info["virtual-size"], info["actual-size"], flush=True)
            # start.sh keeps snapshot=on. Put transient QEMU snapshot files on
            # the same capacity-checked filesystem as this disposable overlay.
            yield target, {"TMPDIR": str(target)}
    finally:
        assert hashlib.sha256(manifest.read_bytes()).digest() == digest, "Source manifest changed"
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=original, check=True)
        print("QA_LARGE_HOME_ORIGINAL_UNCHANGED", flush=True)


@contextmanager
def large_home_capacity_guard(vm, directory, enabled):
    if not enabled:
        yield
        return
    stop = threading.Event()
    exhausted = threading.Event()

    def watch():
        while not stop.wait(2):
            if shutil.disk_usage(directory).free < LARGE_HOME_ABORT_HOST_FREE:
                exhausted.set()
                if vm.poll() is None:
                    vm.terminate()  # only this disposable child process
                return

    monitor = threading.Thread(target=watch, name="large-home-host-free", daemon=True)
    monitor.start()
    try:
        yield
    finally:
        stop.set()
        monitor.join(5)
        assert not exhausted.is_set(), "Host capacity watchdog stopped large disposable VM"


def large_home_guest(path, script, timeout=45):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            output = {}
            if not guest_check(agent, script, timeout=timeout, output=output):
                print("Large-home observer:", output, flush=True)
                raise SystemExit("Native large-home observer failed")
            return output["out-data"]


def start_large_home_observer(path):
    script = (Path(__file__).resolve().parents[1] / "tests/home-large-disk.py").read_text()
    large_home_guest(path, "set -eu\ninstall -d -m700 /run/tuxphone-qa\n"
                     "test ! -e " + LARGE_HOME_LOG + "\n"
                     "cat >/run/tuxphone-qa/large-home.py <<'PY'\n" + script + "PY\n"
                     "systemd-run --quiet --unit=" + LARGE_HOME_UNIT +
                     " --property=RuntimeMaxSec=6600s /usr/bin/python3 -I /run/tuxphone-qa/large-home.py\n"
                     "for i in $(seq 1 30); do\n"
                     "  systemctl is-active --quiet " + LARGE_HOME_UNIT + "\n"
                     "  if test -s " + LARGE_HOME_LOG + "; then exit 0; fi\n"
                     "  sleep 1\ndone\nexit 1", timeout=90)
    print("QA_LARGE_HOME_OBSERVER_STARTED_BEFORE_LOGIN", flush=True)


def validate_large_home_samples(samples, fixed=False):
    assert samples and not samples[0]["mounted"], "Missing pre-activation sample"
    assert all(sample["outer_total"] >= 90 * GIB for sample in samples), "Guest backing is smaller than 90GiB"
    assert all(a["second"] <= b["second"] for a, b in zip(samples, samples[1:])), "Unordered samples"
    epochs = []
    previous = False
    for sample in samples:
        if sample["mounted"]:
            if not epochs or not previous:
                epochs.append([])
            epochs[-1].append(sample)
        previous = sample["mounted"]
    assert len(epochs) >= 2, "Actual encrypted home reactivation not observed"
    for epoch in epochs[-2:]:
        assert any(s["outer_free"] > GIB and s["inner_free"] > GIB for s in epoch), "Reserve not observed"
    if fixed:
        assert all(s["outer_free"] > GIB for s in samples), "Fixed home exhausted backing"
        sizes = {s["logical"] for s in samples if s["mounted"]}
        assert len(sizes) == 1 and min(sizes) > 80 * GIB, sizes
        assert all(s["inner_free"] > GIB for s in samples if s["mounted"]), "Fixed home unexpectedly full"
        print("QA_FIXED_HOME_MIN_BACKING_FREE", min(s["outer_free"] for s in samples), flush=True)
    print("QA_LARGE_HOME_OBSERVED_REACTIVATION", len(epochs), flush=True)


def finish_large_home_observer(path, require_success, fixed=False):
    text = large_home_guest(path, "set -eu\n"
                           "systemctl show --property=ActiveState --value " + LARGE_HOME_UNIT + "\n"
                           "systemctl stop " + LARGE_HOME_UNIT + "\n"
                           "cat " + LARGE_HOME_LOG, timeout=90)
    state, *lines = text.splitlines()
    samples = [json.loads(line) for line in lines if line.strip()]
    for sample in samples:
        print("Large-home early sample", json.dumps(sample, sort_keys=True), flush=True)
    if require_success:
        assert state == "active", "Guest storage observer failed before completion"
        validate_large_home_samples(samples, fixed)


def check_repeated_home_rebalance(path):
    script = (Path(__file__).resolve().parents[1] / "tests/home-rebalance-repeat.py").read_text()
    print("QA_REPEAT_DIAGNOSTIC_START", flush=True)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(45)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            output = {}
            ok = guest_check(agent, "/usr/bin/python3 -I - <<'PY'\n" + script + "\nPY", timeout=3000, output=output)
            print(output.get("out-data", ""), flush=True)
            if not ok:
                # Do not emit arbitrary guest stderr or identity records.
                raise SystemExit("Repeated native rebalance diagnostic failed")


def prepare_prior_btrfs_fixture(path):
    # Companion QA only: the signed legacy-ext4 VM image remains read-only.
    # Temporarily expose the actual prior Btrfs provisioning code to its
    # real account socket before creating the one disposable QA account.
    source = "c7314a0b2041b561394ac464cf2dd74c5176cd87"
    repo = Path(__file__).resolve().parents[1]
    previous = subprocess.check_output(["git", "-C", str(repo), "show", source + ":mobile/account.py"])
    blob = hashlib.sha1(b"blob " + str(len(previous)).encode() + b"\x00" + previous).hexdigest()
    assert blob == "f3b5b5d2dd840316ca3643657d408829587270c6", "Prior provisioning blob changed"
    prepare = subprocess.check_output(["git", "-C", str(repo), "show", source + ":prepare.sh"]).decode()
    assert "DefaultFileSystemType=btrfs" in prepare
    # A private throwaway QEMU guest, not the host/product image. Bind only
    # the precise two files; no writable /usr, identity edits, or auth bypass.
    command = (
        "set -eu\n"
        "test ! -e /var/lib/tuxphone/owner\n"
        "test ! -e /home/user.home\n"
        "test ! -d /home/user\n"
        "python3 -c 'import dbus; b=dbus.SystemBus(); o=b.get_object(\"org.freedesktop.home1\",\"/org/freedesktop/home1\"); assert not dbus.Interface(o,\"org.freedesktop.home1.Manager\").ListHomes()'\n"
        "install -d -m700 /run/tuxphone-qa/prior-btrfs\n"
        "printf %s " + shlex.quote(base64.b64encode(previous).decode()) +
        " | base64 -d >/run/tuxphone-qa/prior-btrfs/account.py\n"
        "printf '[Home]\\nDefaultFileSystemType=btrfs\\n' >/run/tuxphone-qa/prior-btrfs/homed.conf\n"
        "chmod 644 /run/tuxphone-qa/prior-btrfs/account.py /run/tuxphone-qa/prior-btrfs/homed.conf\n"
        "sha256sum /usr/lib/tuxphone/account.py /usr/lib/systemd/homed.conf.d/90-tuxphone.conf >/run/tuxphone-qa/prior-btrfs/base.sha256\n"
        "mount --bind /run/tuxphone-qa/prior-btrfs/account.py /usr/lib/tuxphone/account.py\n"
        "mount -o remount,bind,ro /usr/lib/tuxphone/account.py\n"
        "mount --bind /run/tuxphone-qa/prior-btrfs/homed.conf /usr/lib/systemd/homed.conf.d/90-tuxphone.conf\n"
        "mount -o remount,bind,ro /usr/lib/systemd/homed.conf.d/90-tuxphone.conf\n"
        "systemctl restart systemd-homed.service\n"
        "grep -F 'DefaultFileSystemType=btrfs' /usr/lib/systemd/homed.conf.d/90-tuxphone.conf\n"
    )
    large_home_guest(path, command, timeout=90)
    print("QA_PRIOR_BTRFS_EXACT_PROVISIONING_BLOB", blob, flush=True)


def finish_prior_btrfs_fixture(path):
    large_home_guest(path, "set -eu; umount /usr/lib/tuxphone/account.py; "
                           "umount /usr/lib/systemd/homed.conf.d/90-tuxphone.conf; "
                           "sha256sum -c /run/tuxphone-qa/prior-btrfs/base.sha256; "
                           "grep -F DefaultFileSystemType=ext4 /usr/lib/systemd/homed.conf.d/90-tuxphone.conf",
                     timeout=90)
    print("QA_PRIOR_BTRFS_SIGNED_BASE_RESTORED", flush=True)


def check_etcguard_service(agent):
    # The initial native boot must have genuinely committed the signed
    # baseline, without editing /etc. The service must remain active even if
    # the ESP has since returned to its normal idle automount state.
    script = r"""
set -eu
unit=tuxphone-etcguard.service
systemctl is-active --quiet "$unit"
test "$(systemctl show -p Result --value "$unit")" = success
test "$(systemctl show -p ExecMainStatus --value "$unit")" = 0
requires=$(systemctl show -p Requires --value "$unit")
wants=$(systemctl show -p Wants --value "$unit")
after=$(systemctl show -p After --value "$unit")
if printf '%s\n' "$requires" | tr ' ' '\n' | grep -Fxq boot.mount; then
    echo 'Unexpected hard dependency on boot.mount' >&2
    exit 1
fi
printf '%s\n' "$wants" | tr ' ' '\n' | grep -Fxq boot.mount
printf '%s\n' "$after" | tr ' ' '\n' | grep -Fxq boot.mount
journalctl -b -u "$unit" --no-pager -o cat | grep -Fx 'ETCGUARD_RUNTIME bootstrap-preserve {}'
python3 -I - <<'PY'
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, '/usr/lib/etcguard/etcguard.pyz')
from etcguard_boot import cmdline_identity
from etcguard_transaction import validate

root = Path('/var/lib/etcguard')
receipt = root / 'state.json'
d = root.lstat()
s = receipt.lstat()
assert stat.S_ISDIR(d.st_mode) and (d.st_uid, d.st_gid, stat.S_IMODE(d.st_mode)) == (0, 0, 0o700)
assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (0, 0, 0o600)
manifest = json.loads(Path('/usr/share/etcguard/manifest.json').read_text())
validate(manifest, 0, 0)
state = json.loads(receipt.read_text())
current = cmdline_identity(Path('/proc/cmdline').read_text())
assert set(state) == {'baseline', 'pending', 'seen_paths', 'boot'}
assert state['baseline'] == manifest and state['pending'] is None
assert state['boot'] == current and current['image'] == manifest['image']
assert state['seen_paths'] == sorted(manifest['declared'])
print('ETCGUARD_NATIVE_INITIAL_RECEIPT PASS')
PY
"""
    output = {}
    if not guest_check(agent, script, timeout=60, output=output):
        print(output, flush=True)
        report(agent, "systemctl show -p Result -p ExecMainCode -p ExecMainStatus -p Requires -p Wants -p After tuxphone-etcguard.service; "
                      "journalctl -b -u tuxphone-etcguard.service -u boot.mount -u boot.automount --no-pager -n 80")
        report(agent, "findmnt --target /boot -o TARGET,FSTYPE,OPTIONS,MAJ:MIN; "
                      "bootctl --print-esp-path; bootctl list --no-pager")
        raise SystemExit("Etcguard service or committed initial boot receipt failed")
    print(output['out-data'], flush=True)
    print("ETCGUARD_NATIVE_INITIAL_SERVICE PASS", flush=True)


def main():
    start_time = time.monotonic()
    old_large = large_home_retest()
    fixed_large = os.environ.get("TUXPHONE_QA_FIXED_LARGE") == "1"
    large = old_large or fixed_large
    repeat = large_home_retest(LARGE_HOME_REPEAT_SOURCE)
    ota = bool(os.environ.get("TUXPHONE_OTA_DISK"))
    assert not (fixed_large and (ota or old_large)), "Fixed large test requires a fresh image"
    prior_btrfs = os.environ.get("TUXPHONE_QA_PRIOR_BTRFS") == "1"
    home_mode = ("dynamic" if old_large else "fixed") if not ota else ("dynamic" if prior_btrfs else "legacy")
    # Old explicitly trusted test-only retests also preserve their OTA payload policy.
    old_source = False
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        inputs = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()).get("inputs", {})
        old_source = str(inputs.get("retest_run_id", "")) in (LARGE_HOME_SOURCE, LARGE_HOME_REPEAT_SOURCE)
    installed_mode = "dynamic" if old_source else "fixed"
    home_fs = "ext4" if home_mode == "legacy" else "btrfs"
    with large_home_boot_dir(large) as (boot_dir, extra_env), tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "guest.sock")
        vm = subprocess.Popen(["bash", "start.sh", "--test"], cwd=boot_dir,
                              env=dict(os.environ, QGA_SOCKET=path, **extra_env))
        observer_started = False
        guard = large_home_capacity_guard(vm, boot_dir, large)
        guard.__enter__()
        try:
            deadline = time.monotonic() + 510
            diagnose_at = time.monotonic() + 180
            while time.monotonic() < deadline:
                if vm.poll() is not None:
                    raise SystemExit(f"QEMU exited before login, status {vm.returncode}")
                try:
                    diagnose = time.monotonic() > diagnose_at
                    if ready(path, diagnose):
                        print(f"Tuxphone QEMU: writable /home, DRM, greetd and Qt greeter frame confirmed after {time.monotonic() - start_time:.1f}s.", flush=True)
                        break
                    if diagnose:
                        diagnose_at = time.monotonic() + 120
                except (OSError, ValueError):
                    # The channel exists before the agent is started in the guest.
                    pass
                time.sleep(5)
            else:
                raise SystemExit("No confirmed graphical login within 510 seconds")
            if large:
                start_large_home_observer(path)
                observer_started = True
            check_nested_gpt(path)
            test = (Path(__file__).resolve().parents[1] / 'tests/greeter.py').read_text()
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(60)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    # Only explicitly trusted old-image retests omit this new
                    # unit; current fresh and OTA images both must activate it.
                    if not old_source:
                        check_etcguard_service(agent)
                    if not guest_check(agent, "grep -qx 'timeout 5' /boot/loader/loader.conf && "
                                       "test \"$(grep -cE '^[[:space:]]*timeout[[:space:]]' /boot/loader/loader.conf)\" = 1 && "
                                       "test ! -e /usr/lib/tuxphone/boot_menu.py && "
                                       "test ! -e /usr/lib/systemd/system/tuxphone-boot-menu.service && "
                                       "test ! -e /usr/lib/systemd/system/multi-user.target.d/90-tuxphone-boot-menu.conf && "
                                       "test ! -e /var/lib/tuxphone/boot-menu-default-v1 && "
                                       "wants=$(systemctl show -p Wants --value multi-user.target) && "
                                       "test -n \"$wants\" && ! printf '%s\\n' \"$wants\" | tr ' ' '\\n' | grep -Fxq tuxphone-boot-menu.service"):
                        report(agent, "cat /boot/loader/loader.conf; "
                                      "systemctl show -p Wants multi-user.target; "
                                      "findmnt --target /boot/loader/loader.conf -o TARGET,FSTYPE,OPTIONS,MAJ:MIN; "
                                      "bootctl --print-esp-path")
                        raise SystemExit("Fresh five-second boot menu or retirement check failed")
                    print("Fresh ESP timeout is five seconds; legacy service and marker absent.", flush=True)
                    command = "runuser -u _greetd -- python3 -I - <<'PY'\n" + test + "\nPY"
                    output = {}
                    # The real PySide windows run on emulated ARM with
                    # software rendering; allow enough time without skipping checks.
                    if not guest_check(agent, command, timeout=360, output=output):
                        print(output, flush=True)
                        raise SystemExit("Offscreen greeter test failed")
            if prior_btrfs:
                assert ota and not old_source, "Prior Btrfs companion requires candidate OTA"
                prepare_prior_btrfs_fixture(path)
            if home_mode == "fixed":
                large_home_guest(path, "set -eu; /usr/bin/python3 -c 'import os; s=os.statvfs(\"/home\"); print(s.f_bavail*s.f_frsize)' > /var/lib/tuxphone/qa-home-precreate")
            login_time = time.monotonic()
            pin, chosen_avatar = enter_setup(path)
            with keyboard_idle_guard(path) as refresh_keyboard_idle:
                check_plasma(path)
                check_initial_avatar(path, chosen_avatar)
                check_home_storage(path, "initial", home_fs, home_mode, home_mode)
                print(f"First graphical login: {time.monotonic() - login_time:.1f}s", flush=True)
                if not fixed_large:
                    verify_keyboard_idle_inhibition(path, refresh_keyboard_idle)
                    check_wizard(path, pin)
                    check_keyboard(path)
            if fixed_large:
                # The shared native relogin settings audit checks a pre-existing
                # hidden user launcher and its saved hash. The normal path seeds
                # this fixture in change_language(); this path stays in de_CH.
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(45)
                    sock.connect(path)
                    with sock.makefile("rwb") as agent:
                        seed_existing_settings_override(agent)
                # Actual graphical logout, encrypted deactivation and native login.
                large_home_guest(path, "set -eu; sid=$(loginctl show-seat seat0 -p ActiveSession --value); test \"$(loginctl show-session \"$sid\" -p Name --value)\" = user; loginctl terminate-session \"$sid\"")
                wait_for(lambda: ready(path), "No greeter after logout", duration=300)
                large_home_guest(path, "if mountpoint -q /home/user; then loginctl terminate-user user || ! mountpoint -q /home/user; fi", timeout=90)
                wait_for(lambda: large_home_guest(path, "mountpoint -q /home/user && echo active || echo inactive").strip() == "inactive", "Encrypted home did not deactivate", duration=180)
                print("QA_HOMED_ACTUALLY_DEACTIVATED", flush=True)
                enter_setup(path, pin, login_language="de_CH")
                check_plasma(path, "relogin")
                check_home_storage(path, "relogin", home_fs, home_mode, home_mode)
                finish_large_home_observer(path, require_success=True, fixed=True)
                observer_started = False
                print("QA_FIXED_LARGE_HOME_COMPLETE", flush=True)
                return
            check_owner(path, pin)
            check_flathub(path, "login")
            check_donation(path, "login")
            old_pin = pin
            pin = check_profile(path, pin)
            change_language(path, pin, old_pin)
            check_home_storage(path, "relogin", home_fs, home_mode, home_mode)
            check_flathub(path, "relogin")
            if os.environ.get("TUXPHONE_OTA_DISK"):
                if prior_btrfs:
                    finish_prior_btrfs_fixture(path)
                ota_time = time.monotonic()
                ota_update(path, pin, vm, home_mode, installed_mode)
                print(f"Signed OTA and post-update checks: {time.monotonic() - ota_time:.1f}s", flush=True)
                capture_tuxupdate_ota(path)
                etcguard_rollback(path,pin,vm,home_mode,installed_mode)
            if repeat:
                check_repeated_home_rebalance(path)
                check_home_storage(path, "relogin", home_fs, home_mode, home_mode, log_diagnostics=False)
            if observer_started:
                finish_large_home_observer(path, require_success=True)
                observer_started = False
            print(f"QEMU validation completed in {time.monotonic() - start_time:.1f}s", flush=True)
        finally:
            if observer_started:
                try:
                    finish_large_home_observer(path, require_success=False)
                except (Exception, SystemExit) as error:
                    print("Could not recover additional observer diagnostics:", type(error).__name__, flush=True)
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()
            guard.__exit__(None, None, None)


if __name__ == "__main__":
    main()
