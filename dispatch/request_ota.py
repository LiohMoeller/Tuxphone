"""Owner-only OTA promotion broker. The only mutating call is dispatch()."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from github_dispatch import PHONE, dispatch, gh, require, run_id
from verify_assets import api, feed, release_info, staged, verify_release

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
from promote_retested import MODES, PHONES, artifact, job, trusted_run

OWNER = 1267594
REPOSITORY = 1493714087


def request():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    issue = event["issue"]
    require(os.environ["GITHUB_REPOSITORY"] == PHONE.repo and
            os.environ["GITHUB_REF"] == "refs/heads/main" and
            os.environ["GITHUB_EVENT_NAME"] == "issues" and
            os.environ["GITHUB_RUN_ATTEMPT"] == "1" and
            os.environ["GITHUB_ACTOR_ID"] == str(OWNER) and
            event["action"] == "opened" and event["repository"]["id"] == REPOSITORY and
            event["sender"]["id"] == issue["user"]["id"] == OWNER and
            "pull_request" not in issue, "Unauthorised event")
    match = re.fullmatch(r"ota publish ([1-9][0-9]{0,17}) ([0-9a-f]{40})", issue["title"])
    require(match and not issue["body"], "Expected an exact run ID and commit only")
    live = api(f"issues/{issue['number']}")
    require(live["id"] == issue["id"] and live["state"] == "open" and
            live["user"]["id"] == OWNER and live["title"] == issue["title"] and
            not live["body"] and not live["locked"], "Request changed or closed")
    return match.groups()


def records(source, key):
    page = api(f"actions/runs/{source}/{key}?per_page=100")
    require(page["total_count"] == len(page[key]), f"Incomplete {key} list")
    return page[key]


def source_info(source, sha):
    run = api(f"actions/runs/{run_id(source)}")
    trusted_run(run, source)
    require(run["repository"]["id"] == run["head_repository"]["id"] == REPOSITORY and
            run["workflow_id"] == PHONE.workflow_id and run["head_sha"] == sha and
            run["conclusion"] == "success", "Source build failed or differs from request")
    jobs = records(source, "jobs")
    job(jobs, "preflight / checks")
    job(jobs, "upstream")
    job(jobs, "release", steps=("Publish the verified phone and QEMU images",))
    artifacts = records(source, "artifacts")
    names = ["resolved-recipe-pin"]
    for mode, image in MODES.items():
        job(jobs, f"qemu-{mode} / vm", steps=("Build and audit QEMU image",
            "Boot a throwaway snapshot and check graphics and login services"))
        names.append(image)
    for soc, name in PHONES.items():
        job(jobs, name, steps=("Build, sign and audit phone image",
                               "Verify and stage flash and OTA artifacts"))
        names.extend(f"Tuxphone-Plasma-{soc}-OTA-{kind}" for kind in ("assets", "flash"))
    chosen = {name: artifact(artifacts, name) for name in names}
    for item in chosen.values():
        origin = item["workflow_run"]
        require(str(origin["id"]) == source and origin["head_sha"] == sha and
                origin["head_branch"] == "main" and item["size_in_bytes"] > 0 and
                origin["repository_id"] == origin["head_repository_id"] == REPOSITORY,
                "Artifact origin mismatch")
    return run, chosen


def log(job_id):
    # Capture raw logs privately. Never replay terminal controls to the runner.
    return gh(f"repos/{PHONE.repo}/actions/jobs/{job_id}/logs",
              args_extra=["--allow-escape-sequences"],
              stdout=subprocess.PIPE).stdout.decode("utf-8-sig")


def promotion_source(jobs):
    matches = [j for j in jobs if j["name"] == "promotion" and j["conclusion"] == "success"]
    if not matches:
        return None
    ids = re.findall(r"^\S+ +SOURCE: ([0-9]+)\s*$", log(matches[0]["id"]), re.M)
    require(len(matches) == len(ids) == 1, "Ambiguous promotion history")
    return ids[0]


def history(run):
    # Include scheduled self-promotions and legacy manual runs without inputs
    # in REST metadata. Never infer the published source from the head SHA.
    path = f"actions/workflows/{PHONE.workflow_id}/runs?branch=main&per_page=100"
    # A Monday build may have started before the requested source.
    for state in ("requested", "waiting", "pending", "queued", "in_progress"):
        active = api(f"{path}&status={state}")
        require(active["total_count"] == len(active["workflow_runs"]), "Incomplete active runs")
        for other in active["workflow_runs"]:
            require(other["event"] not in ("schedule", "workflow_dispatch"),
                    f"Active preview run {other['id']}")
    for page in range(1, 11):
        data = api(f"{path}&created=%3E%3D{run['created_at']}&page={page}")
        for other in data["workflow_runs"]:
            if other["event"] not in ("schedule", "workflow_dispatch"):
                continue
            require(other["status"] == "completed", f"Active preview run {other['id']}")
            if other["conclusion"] == "success":
                jobs = records(str(other["id"]), "jobs")
                require(promotion_source(jobs) != str(run["id"]),
                        f"Already published by run {other['id']}")
        if page * 100 >= data["total_count"]:
            return
    raise ValueError("Incomplete promotion history")


def snapshot(source, sha):
    run, chosen = source_info(source, sha)
    history(run)
    tag, assets = release_info(run)
    identity = {name: [a["id"], a["digest"]] for name, a in chosen.items()}
    stamp = hashlib.sha256(json.dumps([tag, assets, identity], sort_keys=True).encode()).hexdigest()
    return stamp, tag, assets, chosen


def verify_channels(channels, *, after=False):
    # Consume every result before dispatch or success. Each feed has its own scratch space.
    with ThreadPoolExecutor(max_workers=len(PHONES)) as pool:
        list(pool.map(lambda soc: feed(soc, channels[soc], after=after), PHONES))


def check():
    source, sha = request()
    stamp, tag, assets, chosen = snapshot(source, sha)
    verify_release(tag, assets)

    def verify_platform(soc):
        channel = staged(soc, chosen[f"Tuxphone-Plasma-{soc}-OTA-assets"])
        feed(soc, channel)
        return soc, channel

    with ThreadPoolExecutor(max_workers=len(PHONES)) as pool:
        channels = dict(pool.map(verify_platform, PHONES))
    return dict(source=source, sha=sha, stamp=stamp, channels=channels)


def send(proof):
    source, sha = request()
    require((source, sha) == (proof["source"], proof["sha"]), "Request changed")
    verify_channels(proof["channels"])
    require(snapshot(source, sha)[0] == proof["stamp"], "Build or release changed")
    require(api("git/ref/heads/main")["object"]["sha"] == os.environ["GITHUB_SHA"],
            "main moved during approval")
    return dispatch(PHONE.repo, PHONE.workflow, PHONE.branch, run_id=source,
                    mode="full", validation_run_id="", retest_run_id="")


def poll(publish):
    # The returned ID may briefly precede read visibility. Only retry GETs.
    path = f"actions/runs/{run_id(publish)}"
    for attempt in range(3):
        try:
            return api(path), records(publish, "jobs")
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            time.sleep(5)


def monitor(publish, proof):
    deadline = time.monotonic() + 3600
    while True:
        run, jobs = poll(publish)
        require(str(run["id"]) == publish and run["event"] == "workflow_dispatch" and
                run["path"] == PHONE.workflow and run["workflow_id"] == PHONE.workflow_id and
                run["repository"]["id"] == run["head_repository"]["id"] == REPOSITORY and
                run["head_branch"] == PHONE.branch and run["head_sha"] == os.environ["GITHUB_SHA"]
                and run["run_attempt"] == 1, "Unexpected publish identity")
        print(publish, run["status"], {j["name"]: j["conclusion"] or j["status"]
              for j in jobs if j["name"].startswith(("publish", "promotion"))}, flush=True)
        if run["status"] == "completed":
            break
        require(time.monotonic() < deadline, "Publish timeout")
        time.sleep(20)
    require(run["conclusion"] == "success" and all(
        j["conclusion"] in ("skipped", "success") for j in jobs), "Publish failed")
    job(jobs, "promotion")
    require(promotion_source(jobs) == proof["source"], "Wrong promotion source")
    for soc in PHONES:
        job(jobs, f"publish ({soc})", steps=("Publish to the Plasma Mobile test channel",))
    source_info(proof["source"], proof["sha"])
    verify_channels(proof["channels"], after=True)
    print(f"Verified source {proof['source']} {proof['sha']} via {publish} on all three feeds")


def output(key, value):
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"{key}={value}", file=out)


if __name__ == "__main__":
    phase = sys.argv[1]
    if phase == "check":
        output("proof", json.dumps(check(), separators=(",", ":")))
    elif phase == "dispatch":
        output("publish", send(json.loads(os.environ["PROOF"])))
    elif phase == "verify":
        monitor(os.environ["PUBLISH"], json.loads(os.environ["PROOF"]))
    else:
        sys.exit("Unknown phase")
