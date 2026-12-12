#!/bin/bash
set -eu
reviewed=139584dd7b3d419205fc740a26451b8d6788d8ea
tree=7a657b6a788521616ce40b3df96edbc2ef4bb907
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git clone --quiet --filter=blob:none --depth=1 --no-checkout https://github.com/pulpoff/vibeos "$tmp"
if [[ $(git -C "$tmp" rev-parse HEAD:apps/software) != "$tree" ]]; then
  echo "::warning::Store changed upstream. Review https://github.com/pulpoff/vibeos/compare/$reviewed...$(git -C "$tmp" rev-parse HEAD)"
  exit 1
fi
