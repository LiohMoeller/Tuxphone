"""Defer automatic daily publication/adoption while release work is active."""
import datetime as dt
import json
import os
import subprocess
import sys

PR_WINDOW = dt.timedelta(days=3)
ACTIVE_STATES = ("queued", "in_progress", "requested", "waiting", "pending")
PREVIEW = ".github/workflows/preview.yml"
BROKER = ".github/workflows/ota-request.yml"
QUALIFICATION = ".github/workflows/plasma-test.yml"


def pages(repo, path):
    return json.loads(subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{repo}/{path}"],
        text=True, timeout=60))


def blockers(repo, current, now, fetch=pages):
    active = []
    stale = []
    prs = fetch(repo, "pulls?state=open&base=main&per_page=100")
    if not isinstance(prs, list) or not prs:
        raise ValueError("Missing pull-request listing")
    for page in prs:
        if not isinstance(page, list):
            raise ValueError("Invalid pull-request page")
        for pr in page:
            updated = dt.datetime.fromisoformat(pr["updated_at"].replace("Z", "+00:00"))
            if now - updated <= PR_WINDOW:
                active.append(f"open PR #{pr['number']} (updated {pr['updated_at']})")
            else:
                stale.append(f"PR #{pr['number']} (updated {pr['updated_at']})")
    for status in ACTIVE_STATES:
        result = fetch(repo, f"actions/runs?status={status}&per_page=100")
        runs = [run for page in result for run in page["workflow_runs"]]
        if not result or len(runs) != result[0]["total_count"]:
            raise ValueError("Incomplete Actions run listing")
        for run in runs:
            if run["id"] == current:
                continue
            path = run["path"].split("@", 1)[0]
            if ((path in (PREVIEW, BROKER) and run["head_branch"] == "main")
                    or (path == QUALIFICATION and run["event"] == "pull_request")):
                active.append(f"{path} run {run['id']} ({status})")
    return active, stale


def main():
    try:
        active, stale = blockers(os.environ["GITHUB_REPOSITORY"],
                                 int(os.environ["GITHUB_RUN_ID"]),
                                 dt.datetime.now(dt.timezone.utc))
        for item in stale:
            print(f"::notice::Inactive open {item}; fresh activity or an active qualification run will defer the daily release.", file=sys.stderr)
        if active:
            print("::notice::Daily release/adoption deferred: " + "; ".join(active), file=sys.stderr)
        print("true" if not active else "false")
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print(f"::warning::Cannot establish exclusive daily release window; deferring: {error}", file=sys.stderr)
        print("false")


if __name__ == "__main__":
    main()
