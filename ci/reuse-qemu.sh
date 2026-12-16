#!/bin/bash
# A reuse failure is a cache miss, never a bypass of validation.
set -euo pipefail
mode=$1
pin=$2
name=$3
[[ "$mode" == preview || "$mode" == ota ]]
[[ "$pin" =~ ^[0-9a-f]{40}$ ]]
[[ "$name" == Tuxphone-qemu-arm64 || "$name" == Tuxphone-qemu-ota-arm64 ]]
[[ "$GITHUB_REF" == refs/heads/main ]] || exit 1
expected=$(python3 ci/plan.py fingerprint HEAD "$pin" "$mode")
since=$(date -u -d '24 hours ago' +'%Y-%m-%dT%H:%M:%SZ')
# Only immutable artifacts from this exact repository, trusted main pushes,
# and a successful image-build step; a failed *test* is allowed.
runs=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs?branch=main&event=push&per_page=30&status=completed" |
  jq -r --arg repo "$GITHUB_REPOSITORY" --arg since "$since" '
    .workflow_runs[] | select(.head_repository.full_name == $repo and
      .path == ".github/workflows/preview.yml" and .created_at >= $since) |
    [.id, .head_sha] | @tsv')
while IFS=$'\t' read -r id sha; do
  [[ "$id" =~ ^[0-9]+$ && "$sha" =~ ^[a-f0-9]{40}$ ]] || continue
  git cat-file -e "$sha^{commit}" 2>/dev/null || continue
  [[ $(python3 ci/plan.py fingerprint "$sha" "$pin" "$mode") == "$expected" ]] || continue
  # The source was a push, not a daily upstream-revision override.
  [[ $(git show "$sha:prepare.sh" | sed -n 's/^pin=//p') == "$pin" ]] || continue
  if ! gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/jobs?per_page=100" |
    jq -e --arg job "qemu-$mode / vm" '
      any(.jobs[]; .name == $job and any(.steps[]?;
        .name == "Build and audit QEMU image" and .conclusion == "success"))' >/dev/null; then
    continue
  fi
  if ! gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/artifacts?per_page=100" |
    jq -e --arg name "$name" 'any(.artifacts[]; .name == $name and .expired == false)' >/dev/null; then
    continue
  fi
  rm -rf out/qemu
  mkdir -p out/qemu
  if gh run download "$id" -R "$GITHUB_REPOSITORY" -n "$name" -D out/qemu &&
      (cd out/qemu && sha256sum -c SHA256SUMS &&
        test -s Tuxphone-qemu-arm64.qcow2 && test -s start.sh && test -s version.txt &&
        if [[ "$mode" == ota ]]; then test -s ota-feed.ext4 && test -s ota-version.txt; fi); then
    printf 'Reused %s image from run %s, source %s, fingerprint %s\n' "$mode" "$id" "$sha" "$expected"
    echo "source-run=$id" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  rm -rf out/qemu
done <<< "$runs"
exit 1
