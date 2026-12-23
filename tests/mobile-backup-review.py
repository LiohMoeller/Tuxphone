"""Capture actual installed Plasma Mobile settings, with no network or credentials."""
import csv
import importlib.util
import os
import re
import socket
import subprocess
import tempfile
import time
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


def text_boxes(path):
    # Upscale only the OCR copy, leaving evidence untouched.
    rows = subprocess.check_output(
        ["convert", str(path), "-colorspace", "gray", "-auto-level", "-resize", "200%", "png:-"]
    )
    tsv = subprocess.check_output(["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", "11", "tsv"],
                                  input=rows, stderr=subprocess.DEVNULL).decode()
    lines = {}
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t"):
        if row.get("text", "").strip() and int(row["level"]) == 5:
            key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(row)
    return lines


def find_phrase(lines, text):
    def norm(v):
        return re.sub(r"[^\w]", "", v.lower())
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
        if all(len(group) == 1 for group in matches):
            print(f"Verified visible labels: {phrases}", flush=True)
            return path, [group[0] for group in matches]
        time.sleep(3)
    print("Last OCR:", [" ".join(w["text"] for w in line) for line in lines.values()], flush=True)
    raise SystemExit(f"Missing or ambiguous visual labels in {name}: {phrases}")


def review(path):
    with socket.socket(socket.AF_UNIX) as sock, vmtest.qmp_connection(path) as qmp:
        sock.settimeout(50)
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
                        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" PLASMA_PLATFORM=phone:handset \
                        LANG=de_CH.UTF-8 LANGUAGE=de_CH LC_MESSAGES=de_CH.UTF-8 "$@"
                }
                session plasma-settings --help | grep -q -- --module
                session plasma-settings --list --formfactor handset | grep -q '^kcm_tuxphone_backup '
                session plasma-settings --formfactor handset --module kcm_tuxphone_backup \
                        >/home/user/backup-review.log 2>&1
            """
            # QGA starts a foreground process asynchronously; the VM is disposable.
            process = vmtest.call(agent, "guest-exec", path="/bin/sh", arg=["-c", script])["pid"]
            try:
                vmtest.wait_for(lambda: vmtest.guest_check(agent, r"""
                    for pid in $(pgrep -u user -x plasma-settings); do
                        grep -q '/kcm_tuxphone_backup.so' /proc/$pid/maps && exit 0
                    done
                    exit 1
                """), "Native Backup KCM was not loaded into Plasma Settings", duration=120)
                _, points = wait_frame(qmp, "01-backup", ["Datensicherung einrichten", "Sichere deine Dateien"])
                width, height, _ = vmtest.screenshot(qmp, path)
                x, y = points[0]
                vmtest.tap(qmp, x / width, y / height)
                wait_frame(qmp, "02-nextcloud-setup", ["Nextcloud-Server"], seconds=100)
                result = vmtest.call(agent, "guest-exec-status", pid=process)
                assert not result["exited"], "Plasma Settings exited while displaying Backup"
                print("Verified native handset KCM and real Nextcloud setup dialog.", flush=True)
            except BaseException:
                capture(qmp, "99-failure")
                vmtest.report(agent, "tail -80 /home/user/backup-review.log; pgrep -a -u user plasma-settings || true")
                raise


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "guest.sock")
        vm = subprocess.Popen(["bash", "start.sh", "--test"],
                              env=dict(os.environ, QGA_SOCKET=path))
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
