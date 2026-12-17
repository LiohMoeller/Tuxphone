"""Dispatch exactly one approved workflow. No lookup by latest run or POST retries."""
import json
import re
import subprocess
from dataclasses import dataclass


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,17}", value),
            "Invalid Actions run ID")
    return value


@dataclass(frozen=True)
class Target:
    repo: str
    workflow: str
    workflow_id: int
    branch: str
    fixed_inputs: tuple[tuple[str, str], ...]


PHONE = Target("LiohMoeller/Tuxphone", ".github/workflows/preview.yml", 450930854,
               "main", (("mode", "full"), ("validation_run_id", ""), ("retest_run_id", "")))
APPROVED = (PHONE,)


def gh(path, args_extra=(), **kwargs):
    return subprocess.run(["gh", "api", "--hostname", "github.com",
                           "-H", "X-GitHub-Api-Version: 2026-03-10", path, *args_extra],
                          check=True, **kwargs)


def dispatch(repo, workflow, branch, **inputs):
    source = run_id(inputs.get("run_id"))
    matches = [t for t in APPROVED if t.repo == repo and t.branch == branch and
               workflow in (t.workflow, t.workflow.split("/")[-1], t.workflow_id, str(t.workflow_id))
               and inputs == dict(t.fixed_inputs, run_id=source)]
    require(len(matches) == 1, "Unapproved dispatch target or inputs")
    endpoint = f"repos/{repo}/actions/workflows/{matches[0].workflow_id}/dispatches"
    payload = json.dumps({"ref": branch, "inputs": inputs}).encode()
    response = gh(endpoint, input=payload, stdout=subprocess.PIPE,
                  args_extra=["--method", "POST", "--input", "-"])
    # GitHub API 2026-03-10 returns the ID in a 200 response. Ambiguous
    # responses (including legacy 204) must never result in a second POST.
    result = json.loads(response.stdout)
    publish = run_id(str(result["workflow_run_id"]))
    require(publish != source and
            result["html_url"] == f"https://github.com/{repo}/actions/runs/{publish}" and
            result["run_url"] == f"https://api.github.com/repos/{repo}/actions/runs/{publish}",
            "Unexpected dispatch response")
    print("Dispatched", result["html_url"], flush=True)
    return publish
