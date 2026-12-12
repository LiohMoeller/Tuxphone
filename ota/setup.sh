#!/bin/bash
# Only run on a trusted personal Linux workstation.
set -euo pipefail
umask 077
repo=LiohMoeller/Tuxphone
export GH_HOST=github.com
backup="${XDG_CONFIG_HOME:-$HOME/.config}/tuxphone/signing.tar.gpg"
gh auth status -h github.com >/dev/null
if [[ $(gh api repos/$repo --jq '.permissions.admin') != true ]]; then
  echo 'Bitte mit einem GitHub-Konto mit Adminrechten für Tuxphone anmelden.' >&2
  exit 1
fi
names=$(gh api --paginate "repos/$repo/actions/secrets" --jq '.secrets[].name')
if grep -Fxq 'TUXPHONE_SIGNING_V1' <<<"$names"; then
  echo 'Schlüssel vorhanden. Kein Überschreiben.' >&2
  exit 1
fi
if [[ -t 0 ]]; then GPG_TTY=$(tty); export GPG_TTY; fi
tmp=$(mktemp -d /dev/shm/tuxphone.XXXXXXXX)
export GNUPGHOME=$tmp/gnupg
mkdir "$GNUPGHOME"
trap 'gpgconf --kill gpg-agent || true; rm -rf "$tmp"' EXIT
if [[ -e "$backup" ]]; then
  gpg --output "$tmp/bundle" --decrypt "$backup"
else
  tags=$(gh api --paginate "repos/$repo/releases" --jq '.[].tag_name')
  if grep -q '^ota-' <<<"$tags"; then echo 'Bitte die vorhandene Sicherung wiederherstellen.' >&2; exit 1; fi
  mkdir -p "$(dirname "$backup")"
  cd "$tmp"
  openssl req -new -newkey rsa:3072 -nodes -x509 -sha256 -days 3650 \
    -subj '/CN=Tuxphone Image Signing/' -keyout mkosi.key -out mkosi.crt
  for soc in sdm845 sdm670 sc7280; do
    gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key "Tuxphone Updates $soc" ed25519 sign 0
    gpg --export-secret-keys "Tuxphone Updates $soc" >"$soc.private"
    gpg --export "Tuxphone Updates $soc" >"$soc.public"
    test -s "$soc.private" && test -s "$soc.public" || exit 1
    gpg --show-keys --fingerprint "$soc.public"
  done
  tar -cf bundle mkosi.key mkosi.crt *.private *.public
  echo 'Wähle ein starkes Passwort. Zur Kontrolle wird es erneut abgefragt.'
  gpg --no-symkey-cache --symmetric --cipher-algo AES256 -o backup bundle
  gpg --no-symkey-cache --decrypt backup | cmp - bundle
  install -m600 backup "$backup"
fi
echo "Verschlüsselte Sicherung: $backup"
base64 -w0 "$tmp/bundle" | gh secret set TUXPHONE_SIGNING_V1 -R "$repo"
gh workflow run preview.yml -R "$repo" --ref main
