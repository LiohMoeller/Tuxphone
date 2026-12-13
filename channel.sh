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
for part in 10-usr-verity-sig 11-usr-verity 12-usr 20-uki; do
  file=$lib/sysupdate.d/$part.transfer
  git -C work/base show "HEAD:$file" |
    sed -e "s|^Path=https://.*|Path=$TUXPHONE_FEED/|" \
        -e '/^\[Transfer\]/a Verify=yes' -e 's/^MatchPattern=%M-/MatchPattern=tp-/' >"work/base/$file"
  grep -Fqx "Path=$TUXPHONE_FEED/" "work/base/$file"
done
