#!/bin/bash
# Resolve the latest versions directly from the upstream signed ARM64 index.
set -euo pipefail
key=$(realpath "${1:?archive keyring}")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
base=https://vibeos.top/apt/dists/forky
curl -fsSL --retry 3 "$base/InRelease" -o InRelease
gpg --homedir "$tmp" --no-default-keyring --keyring "$key" --batch --output Release --decrypt InRelease
grep -qx 'Origin: VibeOS' Release
grep -qx 'Codename: forky' Release
for component in main system; do
  path=$component/binary-arm64/Packages
  digest=$(awk -v p="$path" 'length($1)==64 && $3==p {print $1}' Release)
  [[ $digest =~ ^[0-9a-f]{64}$ ]]
  curl -fsSL --retry 3 "$base/$path" -o "$component"
  echo "$digest  $component" | sha256sum --check --status
done
for pkg in vibeos vibeos-session vibeos-software vibeos-launcher gnome-shell-extension-vibeos vibeos-daemons vibeos-parallax-solar-system; do
  latest=
  while read -r version; do
    if [[ -z $latest ]] || dpkg --compare-versions "$version" gt "$latest"; then latest=$version; fi
  done < <(awk -v p="$pkg" '/^Package: /{name=$2} /^Version: / && name==p {print $2}' main system)
  [[ $latest =~ ^[0-9][a-zA-Z0-9:.+~-]*$ ]] || exit 1
  echo "$pkg $latest"
done
