#!/bin/bash
# Sourced inside the temporary build container.
set -euo pipefail
umask 077
case "$1" in sdm845|sdm670|sc7280) ;; *) exit 2;; esac
TUXPHONE_RELEASE_KEYS=$(mktemp -d)
export TUXPHONE_RELEASE_KEYS GNUPGHOME=$TUXPHONE_RELEASE_KEYS/gnupg
mkdir "$GNUPGHOME"
base64 -d </run/signing | tar -xf - -C "$TUXPHONE_RELEASE_KEYS" mkosi.key mkosi.crt "$1.private" "$1.public"
export TUXPHONE_KEYRING=$TUXPHONE_RELEASE_KEYS/$1.public
case "${2:-legacy}" in
  legacy) tag=ota-$1 ;;
  plasma) tag=ota-plasma-$1 ;;
  *) exit 2 ;;
esac
export TUXPHONE_FEED=https://github.com/LiohMoeller/Tuxphone/releases/download/$tag
gpg --batch --import "$TUXPHONE_RELEASE_KEYS/$1.private"
TUXPHONE_SIGNER=$(gpg --batch --show-keys --with-colons "$TUXPHONE_KEYRING" | awk -F: '$1=="fpr"{print $10;exit}')
[[ $TUXPHONE_SIGNER =~ ^[0-9A-F]{40}$ ]]
export TUXPHONE_SIGNER
gpg --batch --list-secret-keys "$TUXPHONE_SIGNER" >/dev/null
openssl x509 -checkend 2592000 -noout -in "$TUXPHONE_RELEASE_KEYS/mkosi.crt"
umask 022
