#!/bin/bash
# Disposable diagnosis ONLY; no build, signing, promotion or release.
set -euo pipefail
repo=LiohMoeller/Tuxphone
run=51489908412
source=413ec7fbb9dd346b742b64664364a95e80b9638a
test_source=413ec7fbb9dd346b742b64664364a95e80b9638a
artifact=17730077456
digest=bbd6d4ce02332ed1217252fd88ffcb7c4321e94e96799ccb128b7334bc949876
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
from test import ready, report, guest_check, call

def wait_ready(path, vm, old_boot=None):
    deadline = time.monotonic() + 700
    while time.monotonic() < deadline:
        if vm.poll() is not None:
            raise SystemExit("VM exited")
        try:
            if ready(path):
                if old_boot is None:
                    return
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(35)
                    sock.connect(path)
                    with sock.makefile("rwb") as agent:
                        if guest_check(agent, 'test "$(cat /proc/sys/kernel/random/boot_id)" != ' + old_boot):
                            return
        except (OSError, ValueError):
            pass
        time.sleep(5)
    raise SystemExit("No guest readiness")

feed = r"""
set -eu
mkdir -p /run/tuxphone-feed
mountpoint -q /run/tuxphone-feed || mount -o ro /dev/vdb /run/tuxphone-feed
systemctl is-active tuxupdate-provider.socket
systemctl is-active --quiet tuxphone-test-feed.service || systemd-run --unit=tuxphone-test-feed --service-type=exec \
  /usr/bin/python3 -m http.server --bind 127.0.0.1 --directory /run/tuxphone-feed 8080
/usr/bin/python3 -c 'import time,urllib.request
for i in range(40):
    try:
        urllib.request.urlopen("http://127.0.0.1:8080/SHA256SUMS",timeout=1).close()
        break
    except OSError: time.sleep(1)
else: raise SystemExit("Feed unavailable")'
"""
inspect = r"""
set +e
systemctl list-units --all '*sysupdat*' --no-pager
systemctl show systemd-sysupdated.service dbus-org.freedesktop.sysupdate1.service -p Id -p Names -p LoadState -p LoadError -p FragmentPath -p DropInPaths -p Before -p After
systemctl cat systemd-sysupdated.service dbus-org.freedesktop.sysupdate1.service tuxphone-boot-menu.service
ls -l /usr/lib/systemd/system/*sysupdat* /etc/systemd/system/*sysupdat* /run/systemd/system/*sysupdat*
cat /usr/share/dbus-1/system-services/org.freedesktop.sysupdate1.service
journalctl -b --no-pager | grep -Ei 'sysupdate|duplicat|File exists|EEXIST' | tail -100
true
"""
check = r"""
set -eu
candidate=$(/usr/bin/updatectl check)
printf '%s\n' "$candidate"
printf '%s\n' "$candidate" | grep -F '20261224023006'
"""
def run(agent, command, timeout=180):
    out={}
    ok=guest_check(agent,command,timeout=timeout,output=out)
    print(out,flush=True)
    return ok

with tempfile.TemporaryDirectory() as d:
    path = str(Path(d) / "guest.sock")
    vm = subprocess.Popen(["bash","start.sh","--test"], env=dict(os.environ,QGA_SOCKET=path))
    try:
        wait_ready(path,vm)
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(60); sock.connect(path)
            with sock.makefile("rwb") as agent:
                assert run(agent,feed)
                report(agent,"systemctl list-units --all '*sysupdat*' --no-pager; cat /proc/sys/kernel/random/boot_id")
                original_ok=run(agent,check,timeout=200)
                report(agent,inspect)
                if original_ok:
                    raise SystemExit("Original image activation succeeded before login; collect further exact-session evidence, not a proven fix")
                command=r"""
                set -eu
                test -f /usr/lib/systemd/system/tuxphone-boot-menu.service
                grep -qx 'Before=systemd-sysupdated.service' /usr/lib/systemd/system/tuxphone-boot-menu.service
                test -f /usr/lib/systemd/system/systemd-sysupdated.service
                # The diagnosed source has TWO regular files with identical BusName.
                # Preserve the original boot ordering and suspend protection; restore
                # the intended upstream alias in the disposable writable /etc layer.
                unit=/usr/lib/systemd/system/systemd-sysupdated.service
                alias=/usr/lib/systemd/system/dbus-org.freedesktop.sysupdate1.service
                test -f "$alias" && test ! -L "$alias"
                cmp -s "$unit" "$alias"
                ln -s "$unit" /etc/systemd/system/dbus-org.freedesktop.sysupdate1.service
                test "$(bootctl --print-esp-path)" = /boot
                printf '# Wait a bit so we can select debug entries\ntimeout 1\n' > /boot/loader/loader.conf
                rm -f /var/lib/tuxphone/boot-menu-default-v1
                cat /proc/sys/kernel/random/boot_id
                """
                out={}
                assert guest_check(agent,command,timeout=120,output=out)
                print(out,flush=True)
                # Read current boot ID via guest-exec output from known file.
                import re
                boot=re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",str(out))
                assert boot, "Missing original boot ID"
                call(agent,"guest-exec",path="/usr/bin/systemctl",arg=["reboot","--no-block"])
        wait_ready(path,vm,boot.group(0))
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(60); sock.connect(path)
            with sock.makefile("rwb") as agent:
                assert run(agent,r"""
                    set -eu
                    grep -qx 'timeout 5' /boot/loader/loader.conf
                    grep -qx 'old shipped default migrated to five seconds' /var/lib/tuxphone/boot-menu-default-v1
                    systemctl show tuxphone-boot-menu.service -p Result -p ReadOnlyPaths -p ProtectHome -p NoNewPrivileges
                    systemctl list-units --all '*sysupdat*' --no-pager
                """)
                assert run(agent,feed)
                revised_ok=run(agent,check,timeout=240)
                report(agent,inspect)
                assert run(agent,r"""
                    set -eu
                    canonical=systemd-sysupdated.service
                    alias=dbus-org.freedesktop.sysupdate1.service
                    test "$(systemctl show -p Id --value "$canonical")" = "$canonical"
                    test "$(systemctl show -p Id --value "$alias")" = "$canonical"
                    test "$(systemctl show -p LoadState --value "$alias")" = loaded
                    systemctl show -p Names --value "$alias" | tr ' ' '\n' | grep -Fx "$canonical"
                    systemctl show -p Requires --value "$alias" | tr ' ' '\n' | grep -Fx tuxphone-ota-sleep-guard.service
                    systemctl is-active tuxphone-ota-sleep-guard.service
                    systemctl is-active "$canonical"
                """)
                if not revised_ok:
                    raise SystemExit("Restored alias did not fix actual sysupdate activation")
                print("Actual signed-feed discovery succeeded after fresh boot with the canonical alias and original boot/sleep-guard ordering; exact migration retained.",flush=True)
    finally:
        vm.terminate()
        try: vm.wait(timeout=10)
        except subprocess.TimeoutExpired: vm.kill(); vm.wait()

PY
cd "$root/out/qemu"
sha256sum --strict -c SHA256SUMS
export TUXPHONE_OTA_DISK="$PWD/ota-feed.ext4"
time python3 ../../qemu/diagnose.py
sha256sum --strict -c SHA256SUMS
