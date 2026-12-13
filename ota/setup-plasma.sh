#!/bin/bash
# Run on the owner's Linux workstation. The private keys stay in the encrypted
# backup and the dedicated GitHub Actions secret.
set -euo pipefail
umask 077
repo=LiohMoeller/Tuxphone
secret=TUXPHONE_PLASMA_OTA_SIGNING_V1
backup="${XDG_CONFIG_HOME:-$HOME/.config}/tuxphone/plasma-sdm845-signing.tar.gpg"
gh auth status -h github.com >/dev/null
names=$(gh api --paginate "repos/$repo/actions/secrets" --jq '.secrets[].name')
if grep -Fxq "$secret" <<<"$names"; then
  echo 'Plasma OTA signing secret already exists.'
  exit 0
fi

if [[ -t 0 ]]; then GPG_TTY=$(tty); export GPG_TTY; fi
tmp=$(mktemp -d /dev/shm/tuxphone-plasma.XXXXXXXX)
export GNUPGHOME=$tmp/gnupg
mkdir "$GNUPGHOME"
trap 'gpgconf --kill gpg-agent || true; rm -rf "$tmp"' EXIT
if [[ -e "$backup" ]]; then
  gpg --output "$tmp/bundle" --decrypt "$backup"
else
  if gh release view ota-plasma-sdm845 -R "$repo" >/dev/null 2>&1; then
    echo 'Restore the existing Plasma OTA key backup first.' >&2
    exit 1
  fi
  mkdir -p "$(dirname "$backup")"
  cd "$tmp"
  openssl req -new -newkey rsa:3072 -nodes -x509 -sha256 -days 3650 \
    -subj '/CN=Tuxphone Plasma Image Signing/' -keyout mkosi.key -out mkosi.crt
  uid='Tuxphone Plasma Updates sdm845'
  gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key "$uid" ed25519 sign 0
  gpg --export-secret-keys "$uid" >sdm845.private
  gpg --export "$uid" >sdm845.public
  test -s sdm845.private && test -s sdm845.public
  gpg --show-keys --fingerprint sdm845.public
  tar -cf bundle mkosi.key mkosi.crt sdm845.private sdm845.public
  gpg --no-symkey-cache --symmetric --cipher-algo AES256 -o encrypted bundle
  gpg --no-symkey-cache --decrypt encrypted | cmp - bundle
  install -m600 encrypted "$backup"
fi
echo "Encrypted key backup saved to $backup"
base64 -w0 "$tmp/bundle" | gh secret set "$secret" -R "$repo"
