#!/bin/bash
# Read-only host preflight. Never invokes fastboot.
set -euo pipefail
cd "${1:?Pass the extracted sdm845 artifact directory}"
shopt -s nullglob
images=(Tuxphone_*.img.xz)
[[ ${#images[@]} == 1 && ${images[0]} =~ ^Tuxphone_[0-9]{14}\.img\.xz$ ]]
stem=${images[0]%.img.xz}
for suffix in img usr.raw usr-verity.raw usr-verity-sig.raw efi; do
  file=$stem.$suffix.xz
  test -s "$file"
  grep -Fxq "$(sha256sum "$file")" SHA256SUMS
  xz -t "$file"
done
python3 - "${images[0]}" <<'PY'
import lzma, struct, sys
with lzma.open(sys.argv[1]) as f:
    magic,major,minor,hs,cs,bs,blocks,chunks,checksum=struct.unpack('<I4H4I',f.read(28))
    if magic!=0xed26ff3a or major!=1 or hs<28 or cs<12 or bs!=4096 or not chunks:
        sys.exit("Invalid Android sparse header")
    f.read(hs-28)
    header=f.read(cs)
    kind,_,count,size=struct.unpack('<2H2I',header[:12])
    if kind!=0xcac1 or count<2 or size!=cs+count*bs:
        sys.exit("Missing initial GPT data")
    f.read(bs)
    if f.read(8)!=b'EFI PART':
        sys.exit("Missing GPT header")
    print("Expanded size in bytes:",bs*blocks)
PY
echo 'Checksums and headers checked. This does not authenticate the image or identify the device.'
