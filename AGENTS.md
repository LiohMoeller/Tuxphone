# Tuxphone builds and OTA requests

## Regular builds

For phone system changes on main, use a regular full Preview build.
Leave the commit and merge message free of the test-only marker unless
the owner explicitly requests a test image without a public Preview.
This includes hardware fixes and bundled application updates. A regular
Preview creates public download files after the required checks pass.
It does not update the OTA feeds.

Check for an equivalent full build before starting one. Let the main push
build run when it already covers the change. For an explicitly requested
manual full build, use preview.yml on main with mode=full and all three
ID fields empty. Keep the regular test-only and documentation shortcuts.
Never label an image ready for Publish until both QEMU jobs, all three
phone builds, preflight, upstream and the release job have succeeded
and the matching Preview release exists.

## OTA publication

When the owner explicitly asks to publish a Tuxphone OTA (including “Publish”
in the context of a specific build), follow [the promotion runbook](docs/ota-promotion.md).
Resolve the exact source run and full SHA first. If ambiguous, ask which build.
Never substitute the latest run or start a build to satisfy a publish request.

Check for active or completed promotion of that source first. For an eligible
unpublished full build, use the GitHub connector to open one empty issue titled
`ota publish <source-run-id> <40-character-lowercase-commit>`. Follow the issue
workflow and its returned preview run through all three verified feeds. Do not
claim success from issue creation, a dispatch acknowledgement, or an unrelated
green run. Never replay an uncertain submission. The Monday schedule runs
independently and does not require an issue.
