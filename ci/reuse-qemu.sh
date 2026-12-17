#!/bin/bash
# A reuse failure is a cache miss, never a bypass of validation.
set -euo pipefail
mode=$1
pin=$2
name=$3
source_run=${4:-}
[[ "$mode" == preview || "$mode" == ota ]]
[[ "$pin" =~ ^[0-9a-f]{40}$ ]]
[[ "$name" == Tuxphone-qemu-arm64 || "$name" == Tuxphone-qemu-ota-arm64 ]]
[[ "$GITHUB_REF" == refs/heads/main ]] || exit 1
expected=$(python3 ci/plan.py fingerprint HEAD "$pin" "$mode")
since=$(date -u -d '24 hours ago' +'%Y-%m-%dT%H:%M:%SZ')
# Only immutable artifacts from this exact repository, trusted main pushes,
# and a successful image-build step; a failed *test* is allowed.
if [[ -n "$source_run" ]]; then
  [[ "$source_run" =~ ^[1-9][0-9]{0,17}$ ]]
  runs=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$source_run" |
    jq -er --arg repo "$GITHUB_REPOSITORY" '
      select(.head_repository.full_name == $repo and .head_branch == "main" and
        .path == ".github/workflows/preview.yml" and .status == "completed" and
        .run_attempt == 1 and (.event == "push" or .event == "workflow_dispatch" or .event == "schedule")) |
      [.id, .head_sha] | @tsv')
else
runs=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs?branch=main&event=push&per_page=30&status=completed" |
  jq -r --arg repo "$GITHUB_REPOSITORY" --arg since "$since" '
    .workflow_runs[] | select(.head_repository.full_name == $repo and
      .path == ".github/workflows/preview.yml" and .created_at >= $since) |
    [.id, .head_sha] | @tsv')
fi
while IFS=$'\t' read -r id sha; do
  [[ "$id" =~ ^[0-9]+$ && "$sha" =~ ^[a-f0-9]{40}$ ]] || continue
  git cat-file -e "$sha^{commit}" 2>/dev/null || continue
  [[ $(python3 ci/plan.py fingerprint "$sha" "$pin" "$mode") == "$expected" ]] || continue
  # A scheduled daily override must not be confused with its committed pin.
  [[ $(git show "$sha:prepare.sh" | sed -n 's/^pin=//p') == "$pin" ]] || continue
  if [[ -n "$source_run" ]]; then
    pin_dir=$(mktemp -d)
    if ! gh run download "$id" -R "$GITHUB_REPOSITORY" -n resolved-recipe-pin -D "$pin_dir" ||
        [[ ! -f "$pin_dir/resolved-pin.txt" || $(cat "$pin_dir/resolved-pin.txt") != "$pin" ]]; then
      rm -rf "$pin_dir"
      continue
    fi
    rm -rf "$pin_dir"
  fi
  if ! gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/jobs?per_page=100" |
    jq -e --arg job "qemu-$mode / vm" '
      any(.jobs[]; .name == $job and any(.steps[]?;
        .name == "Build and audit QEMU image" and .conclusion == "success"))' >/dev/null; then
    continue
  fi
  if ! artifact=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/artifacts?per_page=100" |
    jq -er --arg name "$name" '[.artifacts[] | select(.name == $name and .expired == false)] |
      select(length == 1) | .[0] | select(.digest | test("^sha256:[0-9a-f]{64}$")) |
      [.id, .digest] | @tsv'); then
    continue
  fi
  IFS=$'\t' read -r artifact_id digest <<< "$artifact"
  [[ "$artifact_id" =~ ^[0-9]+$ ]] || continue
  rm -rf out/qemu
  mkdir -p out/qemu
  if gh run download "$id" -R "$GITHUB_REPOSITORY" -n "$name" -D out/qemu &&
      (cd out/qemu && sha256sum -c SHA256SUMS &&
        test -s Tuxphone-qemu-arm64.qcow2 && test -s start.sh && test -s version.txt &&
        if [[ "$mode" == ota ]]; then test -s ota-feed.ext4 && test -s ota-version.txt; fi); then
    printf 'Reused %s image from run %s, source %s, fingerprint %s\n' "$mode" "$id" "$sha" "$expected"
    echo "source-run=$id" >> "$GITHUB_OUTPUT"
    echo "artifact-id=$artifact_id" >> "$GITHUB_OUTPUT"
    echo "artifact-digest=$digest" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  rm -rf out/qemu
done <<< "$runs"
exit 1
