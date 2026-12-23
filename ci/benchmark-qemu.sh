#!/bin/bash
# Disposable benchmark only. No build, signing, release or OTA promotion.
set -euo pipefail
mode=$1 artifact=$2 digest=$3
run=51429151121
source=775a831ca67f34a4fdc0d99158080c9929b131db
repo=LiohMoeller/Tuxphone
case "$mode" in
    preview) name=Tuxphone-qemu-arm64 ;;
    ota) name=Tuxphone-qemu-ota-arm64 ;;
    *) exit 1 ;;
esac
[[ "$artifact" =~ ^[0-9]+$ && "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
gh api "repos/$repo/actions/runs/$run" | jq -e --arg sha "$source" --arg repo "$repo" '
    .head_sha == $sha and .head_repository.full_name == $repo and .head_branch == "main" and
    .path == ".github/workflows/preview.yml" and .status == "completed" and .conclusion == "success"'
gh api "repos/$repo/actions/runs/$run/jobs?per_page=100" | jq -e --arg name "qemu-$mode / vm" '
    any(.jobs[]; .name == $name and .conclusion == "success")'
gh api "repos/$repo/actions/artifacts/$artifact" | jq -e --arg name "$name" --arg digest "$digest" --arg sha "$source" --argjson run "$run" '
    .name == $name and .digest == $digest and .expired == false and
    .workflow_run.id == $run and .workflow_run.head_sha == $sha'
test "$(uname -m)" = aarch64
test "$(nproc)" -ge 4
# Leave at least 4 GB to the runner and QEMU itself.
test "$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)" -ge 10485760
printf 'Host CPUs: %s; ' "$(nproc)"
grep '^MemTotal:' /proc/meminfo
if [[ -c /dev/kvm ]]; then ls -l /dev/kvm; else echo 'No /dev/kvm on this runner'; fi
root=$(mktemp -d "$RUNNER_TEMP/qemu-bench.XXXXXXXX")
trap 'rm -rf -- "$root"' EXIT
mkdir -p "$root/qemu" "$root/tests" "$root/out/qemu" "$root/bin"
# Match the exact archive digest, not just its name, before extracting.
curl --fail --silent --show-error --location --retry 3 \
    --header "Authorization: Bearer $GH_TOKEN" \
    --header 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$repo/actions/artifacts/$artifact/zip" -o "$root/image.zip"
printf '%s  %s\n' "${digest#sha256:}" "$root/image.zip" | sha256sum --strict -c -
unzip -q "$root/image.zip" -d "$root/out/qemu"
rm -f "$root/image.zip"
git show "$source:qemu/test.py" > "$root/qemu/test.py"
git show "$source:tests/greeter.py" > "$root/tests/greeter.py"
# The two first resource benchmarks showed the native first-run wizard taking
# foreground during the keyboard probe (actual screenshots: blue probe with
# keyboard followed by a blank composited transition). Apply ONLY the exact
# QA focus fix from 62245a4a0ccb162a17b79883b9ccd3a652bdac42 to the original
# released test script. No hardware image bytes or assertions change.
patch_file="$(realpath ci/benchmark-focus.patch)"
printf '%s  %s\n' e28c91acd88f32d60afad15fd3c248523a0abc4463e0a44cac2e33facea7c3c3 "$root/qemu/test.py" | sha256sum --strict -c -
printf '%s  %s\n' d49b191337773cacd27cc47b956412a2eeffaf539c7080f59db77bf19acc5423 "$patch_file" | sha256sum --strict -c -
(cd "$root" && git apply --check "$patch_file" && git apply "$patch_file")
printf '%s  %s\n' 3fad8275e975e1585af56544fe9d87d4e0c5428f8df84480e2cb3ddfb082c5d3 "$root/qemu/test.py" | sha256sum --strict -c -

export QEMU_BENCH_REAL
QEMU_BENCH_REAL=$(command -v qemu-system-aarch64)
# Preserve every byte of the downloaded artifact (including start.sh).
# Intercept only the real disposable VM invocation's resource flags;
# leave the startup script's real KVM probe unchanged.
cat > "$root/bin/qemu-system-aarch64" <<'WRAPPER'
#!/bin/bash
set -euo pipefail
args=("$@")
vm=false
if [[ -n ${QGA_SOCKET:-} ]]; then
    for arg in "${args[@]}"; do
        [[ "$arg" != "unix:$QGA_SOCKET.qmp,server=on,wait=off" ]] || vm=true
    done
fi
if [[ "$vm" == true ]]; then
    cpu=0 mem=0
    for ((i=0;i<${#args[@]}-1;i++)); do
        case "${args[i]}" in
            -smp) [[ "${args[i+1]}" == 2 ]]; args[i+1]=4; cpu=$((cpu+1));;
            -m) [[ "${args[i+1]}" == 4096 ]]; args[i+1]=6144; mem=$((mem+1));;
        esac
    done
    [[ "$cpu" == 1 && "$mem" == 1 ]]
    echo 'BENCHMARK effective QEMU resources: 4 vCPU, 6144 MiB' >&2
fi
exec "$QEMU_BENCH_REAL" "${args[@]}"
WRAPPER
chmod 0755 "$root/bin/qemu-system-aarch64"
export PATH="$root/bin:$PATH"
cd "$root/out/qemu"
sha256sum --strict -c SHA256SUMS
if [[ "$mode" == ota ]]; then
    export TUXPHONE_OTA_DISK="$PWD/ota-feed.ext4"
fi
time python3 ../../qemu/test.py
sha256sum --strict -c SHA256SUMS
