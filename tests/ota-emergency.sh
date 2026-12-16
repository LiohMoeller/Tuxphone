#!/bin/bash
# Local release fixture. Never contact GitHub or use production signing keys.
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
cp ota/{emergency-stop,publish-plasma}.sh "$root"
cd "$root"
export GNUPGHOME=$root/keys PATH=$root:$PATH FEED=$root/feed
mkdir -m700 keys feed
gpg --batch --passphrase '' --quick-gen-key "OTA CI <test@example.invalid>" ed25519 sign 0
gpg --export >public.gpg
gpg --export-secret-keys >private
sha256sum public.gpg >pinned
echo 'sha256sum -c "$FEED/../pinned"' >verify-platform.sh
cat > gh <<'MOCK'
#!/bin/bash
set -eu
[[ $1 == release ]]
op=$2; shift 5
case $op in
  view) ls "$FEED";;
  download)
    dest=.; files=()
    while (($#)); do
      case $1 in -D) dest=$2;; -p) files+=("$2");; *) exit 2;; esac
      shift 2
    done
    for f in "${files[@]}"; do cp "$FEED/$f" "$dest/"; done;;
  upload)
    if [[ $1 == --clobber ]]; then shift; fi
    cp "$@" "$FEED/";;
  *) exit 2;;
esac
MOCK
cat >curl <<'MOCK'
#!/bin/bash
set -eu
cp "$FEED/$(basename "${@: -3:1}")" "${@: -1}"
MOCK
chmod +x gh curl
for v in 20260101000000 20260102000000 20260103000000; do
  mkdir "$v"
  (cd "$v"; cp ../public.gpg .
   for f in "Tuxphone_$v".{usr.raw,usr-verity.raw,usr-verity-sig.raw,efi}.xz; do
     echo "$f" >"$f"; sha256sum "$f" >>SHA256SUMS
   done
   gpg --batch --detach-sign -o SHA256SUMS.gpg SHA256SUMS)
done
for soc in sdm845 sdm670 sc7280; do
  export FEED=$root/$soc
  mkdir "$FEED"
  cp 20260102000000/* "$FEED/"
  cp private "$soc.private"
  BUNDLE=$(tar -cf - "$soc.private" | base64 -w0)
  export BUNDLE
  if [[ ${TEST_SYSUPDATE:-} == 1 ]]; then
    if [[ $soc == sdm845 ]]; then
      python3 -m http.server 8090 --bind 127.0.0.1 --directory "$root" &
      server=$!
      trap 'kill "$server" || true; rm -rf "$root"' EXIT
      for i in {1..50}; do python3 -c 'import socket; socket.create_connection(("127.0.0.1",8090)).close()' 2>/dev/null && break; sleep .1; done
    fi
    tool=/usr/lib/systemd/systemd-sysupdate
    "$tool" --version
    install -Dm644 public.gpg /etc/systemd/import-pubring.pgp
    mkdir -p defs target
    cat >defs/ota.transfer <<EOF
[Transfer]
Verify=yes
[Source]
Type=url-file
Path=http://127.0.0.1:8090/$soc/
MatchPattern=Tuxphone_@v.usr.raw.xz
[Target]
Type=regular-file
Path=$root/target
MatchPattern=Tuxphone_@v.usr.raw
EOF
    "$tool" --definitions="$root/defs" list >before
    grep -q 20260102000000 before
  fi
  bash emergency-stop.sh "$soc"
  if [[ ${TEST_SYSUPDATE:-} == 1 ]]; then
    "$tool" --definitions="$root/defs" list >after
    if grep -q 20260102000000 after; then exit 1; fi
  fi
  bash emergency-stop.sh "$soc"
  grep -q "  OTA-STOP-$soc-20260102000000$" "$FEED/SHA256SUMS"
  cmp "$FEED/withdrawn-20260102000000.sha256" 20260102000000/SHA256SUMS
  for pair in schedule:20260103000000 workflow_dispatch:20260102000000 workflow_dispatch:20260101000000; do
    if GITHUB_EVENT_NAME=${pair%:*} bash publish-plasma.sh "${pair#*:}" "$soc" >rejected.log 2>&1; then exit 1; fi
  done
  archive=$FEED/withdrawn-20260102000000.sha256
  echo bad >>"$archive"
  if GITHUB_EVENT_NAME=workflow_dispatch bash publish-plasma.sh 20260103000000 "$soc" >rejected.log 2>&1; then exit 1; fi
  cp 20260102000000/SHA256SUMS "$archive"
  GITHUB_EVENT_NAME=workflow_dispatch bash publish-plasma.sh 20260103000000 "$soc"
  cmp "$FEED/SHA256SUMS" 20260103000000/SHA256SUMS
  GITHUB_EVENT_NAME=workflow_dispatch bash publish-plasma.sh 20260103000000 "$soc"
done
