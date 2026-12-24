"""Capture actual installed Plasma Mobile settings, with no network or credentials."""
import csv
import importlib.util
import os
import re
import shlex
import socket
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

spec = importlib.util.spec_from_file_location("phone_vm", Path(__file__).resolve().parents[1] / "qemu" / "test.py")
vmtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vmtest)
outdir = Path(os.environ["RUNNER_TEMP"]) / "backup-mobile-review"
outdir.mkdir(exist_ok=True)


def capture(qmp, name):
    path = outdir / (name + ".png")
    vmtest.call(qmp, "screendump", filename=str(path), format="png")
    return path


def text_boxes(path, psm=11):
    # Upscale only the OCR copy, leaving evidence untouched.
    rows = subprocess.check_output(
        ["convert", str(path), "-colorspace", "gray", "-auto-level", "-resize", "200%", "png:-"]
    )
    tsv = subprocess.check_output(["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", str(psm), "tsv"],
                                  input=rows, stderr=subprocess.DEVNULL).decode()
    lines = {}
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t"):
        if row.get("text", "").strip() and int(row["level"]) == 5:
            key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(row)
    return lines


def find_phrase(lines, text):
    def norm(v):
        v = unicodedata.normalize("NFKD", v.casefold())
        return re.sub(r"[^\w]", "", "".join(c for c in v if not unicodedata.combining(c)))
    words = [norm(w) for w in text.split()]
    matches = []
    for line in lines.values():
        for i in range(len(line) - len(words) + 1):
            group = line[i:i + len(words)]
            if [norm(r["text"]) for r in group] != words:
                continue
            left = min(int(r["left"]) for r in group)
            top = min(int(r["top"]) for r in group)
            right = max(int(r["left"]) + int(r["width"]) for r in group)
            bottom = max(int(r["top"]) + int(r["height"]) for r in group)
            matches.append(((left + right) / 4, (top + bottom) / 4))
    return matches


def wait_frame(qmp, name, phrases, seconds=100):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        path = capture(qmp, name)
        lines = text_boxes(path)
        matches = [find_phrase(lines, phrase) for phrase in phrases]
        if not all(len(group) == 1 for group in matches):
            # Large avatar artwork can split a short label into OCR regions.
            # Try the full text-line layout, still requiring unique matches.
            alternate = text_boxes(path, psm=6)
            matches = [find_phrase(alternate, phrase) for phrase in phrases]
        if all(len(group) == 1 for group in matches):
            print(f"Verified visible labels: {phrases}", flush=True)
            return path, [group[0] for group in matches]
        time.sleep(3)
    print("Last OCR:", [" ".join(w["text"] for w in line) for line in lines.values()], flush=True)
    raise SystemExit(f"Missing or ambiguous visual labels in {name}: {phrases}")


FIXTURE = 'set -eu\n# Entirely inside the disposable VM; never a real Nextcloud.\nbase=/tmp/tuxphone-qa-webdav\ninstall -d -m755 "$base" "$base/repo/remote.php/dav/files/test"\nopenssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \\\n    -addext subjectAltName=DNS:localhost,IP:127.0.0.1 \\\n    -keyout "$base/key.pem" -out "$base/cert.pem" >/dev/null 2>&1\nchmod 644 "$base/cert.pem"\nsystemd-run --unit=tuxphone-qa-webdav --service-type=exec /usr/bin/rclone serve webdav "$base/repo" \\\n    --addr 127.0.0.1:18443 --cert "$base/cert.pem" --key "$base/key.pem" \\\n    --user test --pass disposable-webdav-token\nfor i in $(seq 1 30); do\n    if test "$(curl --noproxy \'*\' --cacert "$base/cert.pem" -s -o /dev/null -w \'%{http_code}\' https://127.0.0.1:18443/ || true)" = 401; then break; fi\n    sleep 1\ndone\ntest "$(curl --noproxy \'*\' --cacert "$base/cert.pem" -s -o /dev/null -w \'%{http_code}\' https://127.0.0.1:18443/)" = 401\nsession sh -ec \'\n  mkdir -p "$HOME/Documents" "$HOME/Pictures"\n  printf "Willkommen bei Tuxphone.\\n" > "$HOME/Documents/Willkommen.txt"\n  printf "Synthetic photo list.\\n" > "$HOME/Pictures/Ferien.txt"\n\'\nprintf \'%s\\n\' \'{"action":"configure","kind":"nextcloud","server":"https://127.0.0.1:18443","username":"test","token":"disposable-webdav-token","folder":"Tuxphone-Backup","password":"disposable-test-only","mode":"new","unmeteredOnly":false}\' |\n    session /usr/bin/python3 -I /usr/lib/tuxphone/backupctl.py | tee "$base/configure.json"\npython3 -c \'import json,sys; assert json.load(open(sys.argv[1]))["ok"]\' "$base/configure.json"\nprintf \'%s\\n\' \'{"action":"backup"}\' |\n    session /usr/bin/python3 -I /usr/lib/tuxphone/backupctl.py | tee "$base/backup.json"\npython3 -c \'import json,sys; d=json.load(open(sys.argv[1])); assert d["ok"] and d["lastBackup"]\' "$base/backup.json"\nprintf \'%s\\n\' \'{"action":"options","unmeteredOnly":true}\' |\n    session /usr/bin/python3 -I /usr/lib/tuxphone/backupctl.py | tee "$base/options.json"\npython3 -c \'import json,sys; d=json.load(open(sys.argv[1])); assert d["ok"] and d["unmeteredOnly"]\' "$base/options.json"\n'

SESSION = r"""
set -eu
runtime=/run/user/$(id -u user)
pid=$(pgrep -u user -x plasmashell | head -1)
display=$(tr '\000' '\n' </proc/$pid/environ | sed -n 's/^WAYLAND_DISPLAY=//p' | head -1)
test -n "$display"
configdirs=$(tr '\000' '\n' </proc/$pid/environ | sed -n 's/^XDG_CONFIG_DIRS=//p' | head -1)
test -n "$configdirs"
datadirs=$(tr '\000' '\n' </proc/$pid/environ | sed -n 's/^XDG_DATA_DIRS=//p' | head -1)
test -n "$datadirs"
session() {
    runuser -u user -- env HOME=/home/user XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" PLASMA_PLATFORM=phone:handset XDG_CONFIG_DIRS="$configdirs" XDG_DATA_DIRS="$datadirs" \
        XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=KDE XDG_SESSION_DESKTOP=plasma-mobile \
        LANG=de_CH.UTF-8 LANGUAGE=de_CH LC_MESSAGES=de_CH.UTF-8 \
        SSL_CERT_FILE=/tmp/tuxphone-qa-webdav/cert.pem CURL_CA_BUNDLE=/tmp/tuxphone-qa-webdav/cert.pem \
        NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost "$@"
}
"""

# Hold an ordinary session idle inhibitor for the duration of this disposable
# screenshot session. Changing KConfig after KWin starts does not reliably
# reload the live screen-lock timer. This is not a product configuration.
INHIBITOR = r"""
import dbus
import time
from pathlib import Path
import os

bus = dbus.SessionBus()
screensaver = dbus.Interface(bus.get_object("org.freedesktop.ScreenSaver", "/ScreenSaver"),
                             "org.freedesktop.ScreenSaver")
cookie = screensaver.Inhibit("Tuxphone QA", "Capturing native settings on the test phone")
assert int(cookie) > 0
assert not screensaver.GetActive(), "Screen already locked"
(Path(os.environ["XDG_RUNTIME_DIR"]) / "qa-idle-inhibited").write_text(str(int(cookie)))
try:
    while True:
        time.sleep(2)
        assert not screensaver.GetActive(), "Screen unexpectedly locked while inhibited"
finally:
    screensaver.UnInhibit(cookie)
"""

def review(path):
    with socket.socket(socket.AF_UNIX) as sock, vmtest.qmp_connection(path) as qmp:
        sock.settimeout(65)
        sock.connect(path)
        with sock.makefile("rwb") as agent:
            def run(shell, timeout=90):
                out={}
                ok=vmtest.guest_check(agent, SESSION+shell, timeout=timeout, output=out)
                if not ok:
                    print(out, flush=True)
                    raise RuntimeError("Native handset setup command failed")
                return out["out-data"]
            def assert_unlocked():
                run(r"""
                    test -s "$runtime/qa-idle-inhibited"
                    session systemctl --user is-active --quiet tuxphone-qa-idle-inhibit.service
                    session busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive | grep -qx 'b false'
                """)
            def launch(module):
                assert_unlocked()
                run("pkill -u user -x plasma-settings || true; sleep 2")
                cmd=SESSION+f"session plasma-settings --formfactor handset --module {module} >/home/user/qa-settings.log 2>&1"
                process=vmtest.call(agent,"guest-exec",path="/bin/sh",arg=["-c",cmd])["pid"]
                vmtest.wait_for(lambda: vmtest.guest_check(agent, f"""
                    for pid in $(pgrep -u user -x plasma-settings); do
                        grep -q '/{module}.so' /proc/$pid/maps && exit 0
                    done
                    exit 1
                """), "Native settings plugin not loaded",duration=120)
                # On the narrow handset the native settings navigation can
                # remain open after --module. Select the actual matching row
                # if the page content is not already in view.
                title, ready_label = {
                    "kcm_tuxphone_profile": ("Benutzerprofil", "PIN ändern"),
                    "kcm_tuxphone_backup": ("Datensicherung", "Sichere deine Dateien"),
                }[module]
                for attempt in range(16):
                    path_frame = capture(qmp, "00-native-navigation")
                    boxes = text_boxes(path_frame)
                    hits = find_phrase(boxes, ready_label)
                    if len(hits) == 1:
                        break
                    nav = find_phrase(boxes, title)
                    if len(nav) == 1 and nav[0][0] < 420 and nav[0][1] < 420:
                        w,h,_ = vmtest.screenshot(qmp,path)
                        vmtest.tap(qmp,nav[0][0]/w,nav[0][1]/h)
                        time.sleep(8)
                        break
                    time.sleep(3)
                return process
            def point(name, phrases, index=0, seconds=100):
                assert_unlocked()
                _, points=wait_frame(qmp,name,phrases,seconds=seconds)
                width,height,_=vmtest.screenshot(qmp,path)
                x,y=points[index]
                return x/width,y/height
            try:
                # Hold the current authenticated session awake through the
                # native screen saver API; it disappears with the snapshot.
                run('rm -f "$runtime/qa-idle-inhibited"; ' +
                    "session systemd-run --user --unit=tuxphone-qa-idle-inhibit --service-type=exec " +
                    "--setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=$runtime/bus " +
                    "--setenv=XDG_RUNTIME_DIR=$runtime /usr/bin/python3 -c " +
                    shlex.quote(INHIBITOR), timeout=90)
                vmtest.wait_for(lambda: vmtest.guest_check(agent, SESSION +
                    'test -s "$runtime/qa-idle-inhibited" && session systemctl --user is-active --quiet tuxphone-qa-idle-inhibit.service'),
                    "Native screen saver inhibitor not active", duration=45)
                assert_unlocked()
                # The product intentionally blanks the display after 60 s.
                # In this disposable review session, the user opts out of
                # display blanking as when taking a long screenshot series.
                run(r"""
                    for profile in AC Battery LowBattery; do
                        session kwriteconfig6 --file powerdevilrc --group "$profile" --group Display --key TurnOffDisplayWhenIdle --type bool false
                        test "$(session kreadconfig6 --file powerdevilrc --group "$profile" --group Display --key TurnOffDisplayWhenIdle)" = false
                    done
                    session kwriteconfig6 --file kscreenlockerrc --group Daemon --key Autolock --type bool false
                """,timeout=180)
                print("Configured disposable review session display settings.", flush=True)
                run("session systemctl --user restart plasma-powerdevil.service; "
                    "session systemctl --user is-active plasma-powerdevil.service", timeout=240)
                print("Native PowerDevil restarted and active.", flush=True)
                run("session kscreen-doctor --dpms on", timeout=120)
                display=run(r"""
                    # kscreen-doctor emits ANSI colors even with stdout piped.
                    # Strip only SGR codes, then identify the single actual output.
                    plain() { session kscreen-doctor -o | sed -E 's/\x1b\[[0-9;]*m//g'; }
                    before=$(plain)
                    printf '%s\n' "$before"
                    output=$(printf '%s\n' "$before" | sed -n 's/^Output: \([0-9][0-9]*\).*/\1/p')
                    case "$output" in ''|*[!0-9]*) exit 1 ;; esac
                    session kscreen-doctor "output.$output.scale.2"
                    sleep 4
                    session kscreen-doctor --dpms on
                    plain
                """)
                print(display,flush=True)
                assert re.search(r'Scale:\s*2(?:\.0+)?\b',display,re.I), "Missing handset output scale"
                assert re.search(r'Geometry:\s*0,0 360x640\b',display), "Missing 360x640 logical handset geometry"
                # Activity in the already authenticated test session wakes the screen.
                vmtest.tap(qmp,.5,.08)
                time.sleep(3)
                dpms_probe = "session /usr/bin/python3 -I - <<'PY'\n" + vmtest.DPMS_PROBE + "\nPY\n"
                assert "dpms mode: on" in run(dpms_probe), "Display did not wake"
                w,h,_=vmtest.screenshot(qmp,path)
                assert (w,h)==(720,1280),(w,h)
                assert_unlocked()
                run("session plasma-settings --help | grep -q -- --module; session plasma-settings --list --formfactor handset | grep -q '^kcm_tuxphone_backup '")
                errors=[]
                if os.environ.get("REVIEW_SCOPE") in ("profile","both",None):
                    try:
                        launch("kcm_tuxphone_profile")
                        point("01-profile",["Name","PIN ändern","tuxcheck"])
                        time.sleep(4)
                        frame,points=wait_frame(qmp,"01-profile",["Name","PIN ändern","tuxcheck"])
                        w,h,_=vmtest.screenshot(qmp,path)
                        assert abs(points[0][0]/w-.5)<.04, ("Name label off center",points[0])
                        assert abs(points[2][0]/w-.5)<.04, ("Name text off center",points[2])
                        assert abs(points[1][0]/w-.5)<.08, ("PIN action off center",points[1])
                        y=points[0][1]/h
                        print("Native Name label, field text and PIN action centered.",flush=True)
                        # Native avatar button is centered above the Name row.
                        vmtest.tap(qmp,.5,max(.12,y-.13))
                        point("02-profile-avatar",["Plasma-Bild auswählen","Bilddatei auswählen"])
                        time.sleep(8)
                        capture(qmp,"02-profile-avatar")
                        vmtest.swipe(qmp,.5,.59,.34)
                        time.sleep(6)
                        capture(qmp,"03-profile-avatar-scrolled")
                        launch("kcm_tuxphone_profile")
                        vmtest.tap(qmp,*point("01-profile",["PIN ändern"]))
                        point("04-profile-pin",["Aktuelle PIN","Neue PIN","PIN wiederholen"])
                        capture(qmp,"04-profile-pin")
                    except (Exception, SystemExit) as error:
                        capture(qmp,"98-profile-failure")
                        vmtest.report(agent,SESSION+"session systemctl --user status tuxphone-qa-idle-inhibit.service --no-pager || true; tail -40 /home/user/qa-settings.log || true")
                        errors.append(f"Profile: {error}")
                        print(errors[-1],flush=True)
                if os.environ.get("REVIEW_SCOPE") in ("backup","both",None):
                    try:
                        launch("kcm_tuxphone_backup")
                        vmtest.tap(qmp,*point("05-backup-unconfigured",["Datensicherung einrichten"]))
                        point("06-nextcloud-setup",["Nextcloud-Server"])
                        capture(qmp,"06-nextcloud-setup")
                        run("pkill -u user -x plasma-settings || true")
                        run(FIXTURE,timeout=600)
                        launch("kcm_tuxphone_backup")
                        point("07-backup",["Sicherungen aufbewahren"])
                        capture(qmp,"07-backup")
                        for i in range(5):
                            frame=capture(qmp,"10-restore-entry")
                            matches=find_phrase(text_boxes(frame),"Dateien wiederherstellen")
                            if len(matches)==1 and matches[0][1]<1120: break
                            vmtest.swipe(qmp,.5,.80,.38)
                            time.sleep(3)
                        vmtest.tap(qmp,*point("10-restore-entry",["Dateien wiederherstellen"]))
                        point("11-restore",["Versteckte Dateien anzeigen","Documents"])
                        _, docs_y=point("11-restore",["Documents"])
                        vmtest.tap(qmp,.13,docs_y)
                        point("12-restore-expanded",["Documents","Willkommen.txt","Downloads"],seconds=120)
                        capture(qmp,"12-restore-expanded")
                        print("Verified Nextcloud setup, encrypted TLS backup and expanded restore tree.",flush=True)
                    except (Exception, SystemExit) as error:
                        capture(qmp,"98-backup-failure")
                        vmtest.report(agent,SESSION+"session systemctl --user status tuxphone-qa-idle-inhibit.service --no-pager || true; tail -40 /home/user/qa-settings.log || true")
                        errors.append(f"Backup: {error}")
                        print(errors[-1],flush=True)
                if os.environ.get("REVIEW_SCOPE") in ("help","backup","both",None):
                    try:
                        launch("kcm_tuxphone_backup")
                        x,y=point("07-backup",["Sichere deine Dateien"])
                        # The unconfigured screen has no surrounding scrollbar.
                        vmtest.tap(qmp,.93 if os.environ.get("REVIEW_SCOPE")=="help" else .872,y)
                        point("08-backup-help",["Was wird gesichert"])
                        capture(qmp,"08-backup-help")
                        # Scroll through real touch motion from within the body.
                        # Under TCG more than one motion can be necessary, so
                        # stop when the retention section is actually visible.
                        for i in range(6):
                            vmtest.swipe(qmp,.5,.78,.32)
                            time.sleep(3)
                            frame=capture(qmp,"09-backup-help-scrolled")
                            if find_phrase(text_boxes(frame),"Wie lange deine Sicherungen bleiben"):
                                break
                        else:
                            raise RuntimeError("Retention section did not scroll into view from a touch gesture")
                        point("09-backup-help-scrolled",["Wie lange deine Sicherungen bleiben"],seconds=45)
                        capture(qmp,"09-backup-help-scrolled")
                        for i in range(6):
                            frame=capture(qmp,"09b-backup-help-bottom")
                            if find_phrase(text_boxes(frame),"Deine Dateien zurückholen"):
                                break
                            vmtest.swipe(qmp,.5,.78,.32)
                            time.sleep(3)
                        point("09b-backup-help-bottom",["Deine Dateien zurückholen"],seconds=45)
                        capture(qmp,"09b-backup-help-bottom")
                        print("Verified native touch-scrolled help and both retention/recovery sections.",flush=True)
                    except (Exception, SystemExit) as error:
                        capture(qmp,"98-help-failure")
                        errors.append(f"Help: {error}")
                        print(errors[-1],flush=True)
                if errors:
                    raise SystemExit("; ".join(errors))
            except BaseException:
                capture(qmp,"99-failure")
                vmtest.report(agent,"tail -80 /home/user/qa-settings.log; pgrep -a -u user plasma-settings || true")
                raise

def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "guest.sock")
        vm = subprocess.Popen(["bash", "start.sh", "--test"],
                              # This screenshot-only VM uses the already validated
                              # fast preview configuration; never the OTA VM flag.
                              env=dict(os.environ, QGA_SOCKET=path,
                                       TUXPHONE_FAST_PREVIEW_TEST="1"))
        try:
            def ready():
                if vm.poll() is not None:
                    raise SystemExit(f"QEMU exited: {vm.returncode}")
                try:
                    return vmtest.ready(path, False)
                except (OSError, ValueError):
                    return False
            vmtest.wait_for(ready, "No greeter in the verified image", duration=510)
            vmtest.enter_setup(path)
            vmtest.check_plasma(path)
            # The stock first-login wizard maps late under TCG. Confirm its
            # real frame before dismissing it in this disposable review VM.
            vmtest.check_wizard(path)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(45)
                sock.connect(path)
                with sock.makefile("rwb") as agent:
                    vmtest.guest_check(agent, "pkill -TERM -u user -f '^/usr/lib/tuxphone/plasma-mobile-initial-start( |$)' || true")
                    vmtest.wait_for(lambda: vmtest.guest_check(agent, "if pgrep -u user -f '^/usr/lib/tuxphone/plasma-mobile-initial-start( |$)' >/dev/null; then exit 1; fi"), "Welcome wizard still covers the native settings",duration=75)
            review(path)
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
