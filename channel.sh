#!/bin/bash
# Use a separate signed GitHub release feed per platform.
set -euo pipefail
cd "$(dirname "$0")"
: "${TUXPHONE_FEED:?Supply an HTTPS base URL without a trailing slash}"
: "${TUXPHONE_KEYRING:?Supply an exported public OpenPGP keyring}"
[[ $TUXPHONE_FEED =~ ^https://[a-zA-Z0-9.-]+(/[a-zA-Z0-9_-]+)*$ ]]
gpg --batch --show-keys --with-colons "$TUXPHONE_KEYRING" | grep '^pub:' >/dev/null
lib=mkosi.conf.d/mkosi.profiles/image-immutable/mkosi.extra/usr/lib
dest=work/base/$lib
test -d "$dest/sysupdate.d"
install -m644 "$TUXPHONE_KEYRING" work/base/mkosi.conf.d/mkosi.extra/usr/lib/systemd/import-pubring.pgp
# Keep the remote address in verified /usr. Only the disposable QEMU
# installation uses a loopback test server.
install -d "$dest/tuxupdate"
feed=$TUXPHONE_FEED
if [[ "$feed" == https://tuxphone-test.invalid/feed ]]; then feed=http://127.0.0.1:8080; fi
printf '%s\n' "$feed" > "$dest/tuxupdate/feed"
chmod 644 "$dest/tuxupdate/feed"
source_url='provider:[/run/tuxupdate-provider.sock]/feed'
for part in 10-usr-verity-sig 11-usr-verity 12-usr 20-uki; do
  file=$lib/sysupdate.d/$part.transfer
  git -C work/base show "HEAD:$file" |
    sed -e "s|^Path=https://.*|Path=$source_url|" \
        -e '/^\[Transfer\]/a Verify=yes' -e 's/^MatchPattern=%M-/MatchPattern=tp-/' >"work/base/$file"
  grep -Fqx "Path=$source_url" "work/base/$file"
  # systemd-boot changes the UKI +tries filename after a boot.
  # The inherited recipe matches +@l but not _arm64+@l-@d after
  # a successful boot attempt. That makes a fully installed update
  # look incomplete to upstream updatectl check.
  if [[ $part == 20-uki ]]; then
    python3 - "work/base/$file" <<'PATTERN'
from pathlib import Path
import sys
p = Path(sys.argv[1])
data = p.read_text()
lines = data.splitlines(keepends=True)
# Require the exact pinned upstream architecture-aware templates, regardless
# of their position within the multiline MatchPattern declaration.
tokens = [line.strip().split()[0].removeprefix("MatchPattern=")
          for line in lines if line.strip() and not line.lstrip().startswith("#")]
expected = ("%M_@v_%a+@l.efi", "%M_@v_%a.efi")
if any(tokens.count(pattern) != 1 for pattern in expected):
    raise SystemExit("Unexpected upstream UKI boot-assessment patterns")
new_pattern = "%M_@v_%a+@l-@d.efi"
if new_pattern in tokens:
    raise SystemExit("UKI boot-assessment pattern already present")
i = next(i for i, line in enumerate(lines)
         if line.strip() and not line.lstrip().startswith("#")
         and line.strip().split()[0].removeprefix("MatchPattern=") == expected[0])
if not lines[i].rstrip().endswith(chr(92)):
    raise SystemExit("Unexpected upstream UKI MatchPattern continuation")
lines.insert(i + 1, "             " + new_pattern + " " + chr(92) + "\n")
p.write_text("".join(lines))
PATTERN
    grep -Fq '%M_@v_%a+@l-@d.efi' "work/base/$file"
  fi
done
