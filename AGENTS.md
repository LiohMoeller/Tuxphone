# Tuxphone OTA requests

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
