#!/bin/bash
# Pinned first-party parser from the qualified Installer alpha.25 release source.
# Never execute a moving branch or install an unrelated package.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 3 --max-time 60 \
  https://raw.githubusercontent.com/LiohMoeller/Tuxphone-Installer/92db7848dd4360f0444707ad11036551eed8da88/tuxphone/i18n.js \
  -o "$tmp/i18n.js"
(cd "$tmp" && printf '%s  i18n.js\n' '34dcc1012603bb17273b159b278a79fd65b676576b98a14e13391278e76ccbf1' | sha256sum -c -)
if [[ ${1:?Supply --test or the generated release body} == --test ]]; then
  TUXPHONE_INSTALLER_I18N="$tmp/i18n.js" python3 "$root/tools/test-release-notes.py"
else
  node "$root/tools/test-release-notes-parser.cjs" "$tmp/i18n.js" "$1"
fi
