"""Summarize real Actions job/step wall times, excluding skipped jobs."""
import datetime
import json
import subprocess
import sys


def seconds(start, end):
    if not start or not end:
        return 0
    return max(0, (datetime.datetime.fromisoformat(end.replace("Z", "+00:00"))
                   - datetime.datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds())


def report(run, jobs):
    print(f"## CI timing — run {run}")
    print("\n| Job | Result | Minutes |\n|---|---|---:|")
    total = 0
    for job in jobs:
        if not job.get("steps") or not job.get("completed_at"):
            continue
        minutes = seconds(job["started_at"], job["completed_at"]) / 60
        total += minutes
        print(f"| {job['name']} | {job['conclusion']} | {minutes:.1f} |")
        for step in job["steps"]:
            if step["conclusion"] != "skipped":
                duration = seconds(step.get("started_at"), step.get("completed_at")) / 60
                if duration >= 0.1:
                    print(f"| ↳ {step['name']} | {step['conclusion']} | {duration:.1f} |")
    print(f"\nTotal observed job-minutes: **{total:.1f}** (not billing-weighted).")


if __name__ == "__main__":
    repo, run = sys.argv[1:]
    if not run.isdecimal():
        raise SystemExit("Expected a numeric run ID")
    jobs = json.loads(subprocess.check_output([
        "gh", "api", f"repos/{repo}/actions/runs/{run}/jobs?per_page=100"
    ]))["jobs"]
    report(run, jobs)
