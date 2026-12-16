#!/bin/bash
# Load the exact official Debian ARM64 OCI image from its publication source.
# Update the revision and all pinned digests together from docker-library/official-images.
set -euo pipefail
revision=657d5664bd8e7d6833fa48225b8110774cc17666
manifest=dafdbdb8adfc7e0a3532ed94b46da63019d91205720263dc292fe9a27f85a1d0
config=f0cf42e12a6f29ee785ea0d2fe01ed5a9c75907792341063a8ff3cf2736778e6
layer=f2d0466274a27fafe53b0ab31eac3d74e9c4c21ed2c12e050bfaffdc8a143a68
base="https://raw.githubusercontent.com/debuerreotype/docker-debian-artifacts/$revision/forky/oci"
[[ $(uname -m) == aarch64 ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/oci/blobs/sha256"
cd "$tmp/oci"
fetch() {
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 4 --retry-all-errors --connect-timeout 15 --max-time 300 \
    "$base/$1" --output "$2"
}
# The SHA-named entries upstream are symlinks. Fetch their real targets.
fetch blobs/image-manifest.json "blobs/sha256/$manifest"
fetch blobs/image-config.json "blobs/sha256/$config"
fetch blobs/rootfs.tar.gz "blobs/sha256/$layer"
printf '%s  %s\n' "$manifest" "blobs/sha256/$manifest" \
  "$config" "blobs/sha256/$config" "$layer" "blobs/sha256/$layer" | sha256sum -c -
fetch index.json index.json
fetch manifest.json manifest.json
fetch oci-layout oci-layout
# Verify the small metadata files against the same pinned Git tree.
sha256sum -c - <<'CHECKSUMS'
f311df4ec5a08e112b61abc006dc49aa1eac0af5e201abfe7339a59b67b99e90  index.json
a3dd98b2aee9494120855f0eb4373f112abb4a9f21e32c12095c94578b623606  manifest.json
561356159fc692da9a55978e206a495b7835abcc4778fa9d13138a0530304878  oci-layout
CHECKSUMS
tar -cf "$tmp/builder.tar" index.json manifest.json oci-layout blobs
docker load --input "$tmp/builder.tar"
[[ $(docker image inspect --format '{{.Os}}/{{.Architecture}}' arm64v8/debian:forky) == linux/arm64 ]]
docker tag arm64v8/debian:forky tuxphone-builder:forky
echo "Loaded verified Debian Forky ARM64 OCI image at $revision"
