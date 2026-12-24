#!/bin/bash
# Disposable diagnosis ONLY; no build, signing, promotion or release.
set -euo pipefail
repo=LiohMoeller/Tuxphone
run=51473636590
source=4a33821eec44848a5eb5036e441375fafad67bb6
test_source=4a33821eec44848a5eb5036e441375fafad67bb6
artifact=17724020530
digest=8f5695f680c3448c3233e9650db87de455101fb26a3b23f620c7c1e0372b0b0d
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
                # The runtime-only drop-in is tested against the actual failed
                # service, not an unsandboxed invocation of its script.
                command = r"""
                set -eu
                systemctl start boot.mount
                test "$(bootctl --print-esp-path)" = /boot
                test ! -e /var/lib/tuxphone/boot-menu-default-v1
                # Test only on the disposable VM snapshot. Introduce exact old default.
                printf '# Wait a bit so we can select debug entries\ntimeout 1\n' > /boot/loader/loader.conf
                mkdir -p /run/systemd/system/tuxphone-boot-menu.service.d
                cat > /run/systemd/system/tuxphone-boot-menu.service.d/qa.conf <<'EOF'
[Unit]
Requires=boot.mount
After=boot.mount

[Service]
ProtectSystem=no
ReadOnlyPaths=/usr /etc -/efi
ReadWritePaths=
EOF
                systemctl daemon-reload
                systemctl reset-failed tuxphone-boot-menu.service
                systemctl start tuxphone-boot-menu.service
                grep -qx 'timeout 5' /boot/loader/loader.conf
                grep -qx 'old shipped default migrated to five seconds' /var/lib/tuxphone/boot-menu-default-v1
                systemctl show tuxphone-boot-menu.service -p Result -p ProtectSystem -p ReadOnlyPaths -p ProtectHome -p NoNewPrivileges
                journalctl -b -u tuxphone-boot-menu.service --no-pager
                """
                output={}
                ok=guest_check(agent,command,timeout=180,output=output)
                print(output,flush=True)
                if not ok:
                    report(agent,"systemctl status tuxphone-boot-menu.service --no-pager; journalctl -b -u tuxphone-boot-menu.service --no-pager; findmnt --target /boot/loader/loader.conf -o TARGET,FSTYPE,OPTIONS,MAJ:MIN")
                    raise SystemExit("Sandboxed boot-menu migration failed")
                print("Actual sandboxed service migrated the exact old default.")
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
