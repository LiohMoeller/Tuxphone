#!/bin/bash
# Run in a fresh ARM64 builder. Never read the phone release key bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -m)" = aarch64
./prepare.sh
out=$PWD/out/qemu
mkdir -p "$out"
install -Dm644 qemu/mkosi.conf work/base/mkosi.conf.d/mkosi.profiles/device-qemu/mkosi.conf
install -m644 qemu/start.sh "$out/start.sh"
cd work/base
version=$(date -u +%Y%m%d%H%M%S)
./bengalos-builder.py --version "$version" preview
mkosi -C preview --hostname tuxphone --profile image-immutable,device-qemu,tuxphone build
python3 - "$out/upstream.txt" <<'PYTHON'
import json, glob, sys
paths = glob.glob('preview/mkosi.output/*.manifest')
with open(sys.argv[1], 'w') as out:
    if paths:
        for pkg in json.load(open(paths[0]))['packages']:
            print(pkg['name'], pkg['version'], file=out)
    else:
        print(open('../../mobile/profile').read(), file=out)
PYTHON
raw="$PWD/preview/mkosi.output/Tuxphone_${version}.raw"
test -s "$raw"
cd "$out"
# Leave room for /home and the writable root created by systemd-repart.
disk=Tuxphone-qemu-arm64.qcow2
qemu-img convert -c -f raw -O qcow2 "$raw" "$disk"
qemu-img resize -f qcow2 "$disk" 40G
qemu-img check -f qcow2 "$disk"
printf '%s\n' "$version" >version.txt
sha256sum "$disk" start.sh upstream.txt version.txt > SHA256SUMS
chmod 644 "$disk" SHA256SUMS version.txt upstream.txt
