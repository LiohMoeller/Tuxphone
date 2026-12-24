#!/bin/bash
# Disposable diagnosis ONLY; no build, signing, promotion or release.
set -euo pipefail
repo=LiohMoeller/Tuxphone
run=51466551095
source=2d19edf0f29e10bfc25213c6d55207912377705e
test_source=90faec49bfe1f75fb2af6b06b4f6fe6a6cdfcf6c
artifact=17720581916
digest=fdc9c0c27ca8a3d871db88f5d8ed2cac6433a37bc5650a174e3120118d7b5df3
gh api "repos/$repo/actions/runs/$run" | jq -e --arg sha "$source" --arg repo "$repo" '
    .head_sha == $sha and .head_repository.full_name == $repo and .head_branch == "feature/next-phone-integration" and
    .status == "completed" and .conclusion == "failure"'
gh api "repos/$repo/actions/runs/$run/jobs?per_page=100" | jq -e '
    any(.jobs[]; .name == "ota / vm" and .conclusion == "failure" and
        any(.steps[]; .name == "Build and audit QEMU image" and .conclusion == "success"))'
gh api "repos/$repo/actions/artifacts/$artifact" | jq -e --arg digest "sha256:$digest" --arg sha "$source" --argjson run "$run" '
    .name == "Tuxphone-qemu-ota-arm64" and .digest == $digest and .expired == false and
    .workflow_run.id == $run and .workflow_run.head_sha == $sha'
root=$(mktemp -d "$RUNNER_TEMP/qemu-diagnose.XXXXXXXX")
trap 'rm -rf -- "$root"' EXIT
mkdir -p "$root/qemu" "$root/tests" "$root/out/qemu"
curl --fail --silent --show-error --location --retry 3 \
    --header "Authorization: Bearer $GH_TOKEN" \
    --header 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$repo/actions/artifacts/$artifact/zip" -o "$root/image.zip"
printf '%s  %s\n' "$digest" "$root/image.zip" | sha256sum --strict -c -
unzip -q "$root/image.zip" -d "$root/out/qemu"
rm -f "$root/image.zip"
git show "$source:qemu/test.py" > "$root/qemu/test.py"
git show "$test_source:tests/greeter.py" > "$root/tests/greeter.py"
cat > "$root/qemu/diagnose.py" <<'PY'
from pathlib import Path
import os, socket, subprocess, tempfile, time
from test import ready, report, guest_check

with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "guest.sock")
    vm = subprocess.Popen(["bash","start.sh","--test"], env=dict(os.environ,QGA_SOCKET=path))
    try:
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if vm.poll() is not None:
                raise SystemExit("VM exited")
            try:
                if ready(path):
                    break
            except (OSError, ValueError):
                pass
            time.sleep(5)
        else:
            raise SystemExit("No guest readiness")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(60)
            sock.connect(path)
            with sock.makefile("rwb") as agent:
                report(agent, """
                systemctl status tuxphone-boot-menu.service --no-pager
                journalctl -b -u tuxphone-boot-menu.service --no-pager
                systemctl cat tuxphone-boot-menu.service
                systemctl show multi-user.target -p Wants
                findmnt -M /boot -o SOURCE,TARGET,FSTYPE,OPTIONS
                findmnt --target /boot/loader/loader.conf -o SOURCE,TARGET,FSTYPE,OPTIONS
                bootctl --print-esp-path
                bootctl status --no-pager
                stat /boot/loader/loader.conf /var/lib/tuxphone/boot-menu-default-v1
                """)
                test=(Path(__file__).resolve().parents[1]/"tests/greeter.py").read_text()
                command="runuser -u _greetd -- python3 -I - <<'PYTEST'\n"+test+"\nPYTEST"
                output={}
                ok=guest_check(agent,command,timeout=270,output=output)
                print(output,flush=True)
                if not ok: raise SystemExit("Native offscreen avatar test still failed")
                print("Native offscreen greeter test passed on exact image.")
    finally:
        vm.terminate()
        try: vm.wait(timeout=10)
        except subprocess.TimeoutExpired:
            vm.kill()
            vm.wait()
PY
cd "$root/out/qemu"
sha256sum --strict -c SHA256SUMS
export TUXPHONE_OTA_DISK="$PWD/ota-feed.ext4"
time python3 ../../qemu/diagnose.py
sha256sum --strict -c SHA256SUMS
