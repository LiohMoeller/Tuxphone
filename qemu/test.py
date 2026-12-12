"""Check the actual QCOW2 in a disposable QEMU snapshot with no network."""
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
test -x /usr/bin/vibeos-launcher
test -s /usr/share/wayland-sessions/vibeos.desktop
test -x /usr/bin/tuxos-store
test -c /dev/dri/card0 || test -c /dev/dri/card1 || exit 10
systemctl is-active --quiet gdm.service || exit 11
pgrep -x gnome-shell >/dev/null || exit 12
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


def ready(path):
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
                        return True
                    reason = {10: "DRM device", 11: "GDM service", 12: "GNOME Shell"}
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
            deadline = time.monotonic() + 900
            while time.monotonic() < deadline:
                if vm.poll() is not None:
                    raise SystemExit(f"QEMU exited before login, status {vm.returncode}")
                try:
                    if ready(path):
                        print("Tuxphone QEMU: DRM, GDM and GNOME Shell are running.")
                        return
                except (OSError, ValueError):
                    # The channel exists before the agent is started in the guest.
                    pass
                time.sleep(5)
            raise SystemExit("No confirmed graphical login within 15 minutes")
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()


if __name__ == "__main__":
    main()
