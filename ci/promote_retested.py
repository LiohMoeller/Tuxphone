"""Fail-closed OTA promotion gate for successful cross-run QEMU retests."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from plan import fingerprint

WORKFLOW = ".github/workflows/preview.yml"
REPO = "LiohMoeller/Tuxphone"
PHONES = {
    "sdm845": "phone (sdm845, TUXPHONE_PLASMA_OTA_SIGNING_V1)",
    "sdm670": "phone (sdm670, TUXPHONE_SIGNING_V1)",
    "sc7280": "phone (sc7280, TUXPHONE_SIGNING_V1)",
}
MODES = {"preview": "Tuxphone-qemu-arm64", "ota": "Tuxphone-qemu-ota-arm64"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"]))


def trusted_run(run, run_id, validation=False):
    require(str(run["id"]) == run_id and
            run["head_repository"]["full_name"] == REPO and
            run["head_branch"] == "main" and run["path"] == WORKFLOW and
            run["event"] in (("push", "workflow_dispatch") if validation else ("push", "workflow_dispatch", "schedule")) and
            run["status"] == "completed" and run["run_attempt"] == 1 and
            run["conclusion"] in (("success",) if validation else ("success", "failure")) and
            re.fullmatch(r"[0-9a-f]{40}", run["head_sha"]),
            f"Run {run_id} is not an eligible completed main run (attempt 1 required)")


def job(jobs, name, successful=True, steps=()):
    matches = [j for j in jobs if j["name"] == name]
    require(len(matches) == 1, f"Expected exactly one job: {name}")
    value = matches[0]
    require(value["status"] == "completed" and
            value["conclusion"] in (("success",) if successful else ("failure", "success")),
            f"Job did not complete as required: {name}")
    for step in steps:
        require(any(s["name"] == step and s["conclusion"] == "success"
                    for s in value.get("steps", [])), f"Missing successful step {name}: {step}")


def artifact(artifacts, name):
    matches = [a for a in artifacts if a["name"] == name]
    require(len(matches) == 1 and matches[0]["expired"] is False and
            re.fullmatch(r"sha256:[0-9a-f]{64}", matches[0].get("digest") or ""),
            f"Missing, expired or ambiguous artifact: {name}")
    return matches[0]


def validate_proof(proof, source_id, validation_id, validation_sha, pin, mode,
                   expected_fingerprint, image):
    expected = {
        "source_run": source_id, "validation_run": validation_id,
        "validation_sha": validation_sha, "validation_attempt": "1",
        "pin": pin, "mode": mode, "fingerprint": expected_fingerprint,
        "artifact_id": str(image["id"]), "artifact_digest": image["digest"],
    }
    require(all(proof.get(k) == v for k, v in expected.items()) and
            re.fullmatch(r"[0-9a-f]{64}", proof.get("manifest_sha256", "")),
            f"QEMU {mode} proof does not identify the requested source artifact")


def get_pin(sha):
    # Compare the committed pin AND the actual resolved pin (daily overrides).
    prepare = subprocess.check_output(["git", "show", f"{sha}:prepare.sh"], text=True)
    pins = re.findall(r"^pin=([0-9a-f]{40})$", prepare, re.M)
    require(len(pins) == 1, f"Unknown recipe revision at {sha}")
    return pins[0]


def resolved_pin(run_id):
    with tempfile.TemporaryDirectory() as dest:
        subprocess.run(["gh", "run", "download", run_id, "-R", REPO,
                        "-n", "resolved-recipe-pin", "-D", dest], check=True)
        return (Path(dest) / "resolved-pin.txt").read_text().strip()


def load_proof(run_id, mode):
    with tempfile.TemporaryDirectory() as dest:
        subprocess.run(["gh", "run", "download", run_id, "-R", REPO,
                        "-n", f"qemu-validation-{mode}", "-D", dest], check=True)
        return json.loads((Path(dest) / "provenance.json").read_text())


def verify(source_id, validation_id):
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and
            os.environ.get("GITHUB_REF") == "refs/heads/main" and
            os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch",
            "Cross-run publication is manual on main only")
    for run_id in (source_id, validation_id):
        require(re.fullmatch(r"[1-9][0-9]{0,17}", run_id), "Invalid run ID")
    require(source_id != validation_id, "Use normal promotion for a single successful run")
    source, validation = (api(f"actions/runs/{i}") for i in (source_id, validation_id))
    trusted_run(source, source_id)
    trusted_run(validation, validation_id, validation=True)
    require(source["created_at"] < validation["created_at"], "Validation must be later than build")
    # Both commits must still belong to the trusted main history.
    for run in (source, validation):
        subprocess.run(["git", "merge-base", "--is-ancestor", run["head_sha"], "HEAD"], check=True)
    subprocess.run(["git", "merge-base", "--is-ancestor", source["head_sha"],
                    validation["head_sha"]], check=True)
    pin = get_pin(source["head_sha"])
    require(pin == get_pin(validation["head_sha"]), "Recipe revision mismatch")

    source_jobs, validation_jobs = (api(f"actions/runs/{i}/jobs?per_page=100")["jobs"]
                                    for i in (source_id, validation_id))
    source_artifacts, validation_artifacts = (api(f"actions/runs/{i}/artifacts?per_page=100")["artifacts"]
                                              for i in (source_id, validation_id))
    artifact(source_artifacts, "resolved-recipe-pin")
    artifact(validation_artifacts, "resolved-recipe-pin")
    require(pin == resolved_pin(source_id) == resolved_pin(validation_id),
            "Resolved recipe revision mismatch")
    job(source_jobs, "preflight / checks")
    job(source_jobs, "upstream")
    job(validation_jobs, "preflight / checks")
    job(validation_jobs, "upstream")
    for soc, name in PHONES.items():
        job(source_jobs, name, steps=("Build, sign and audit phone image",
                                      "Verify and stage flash and OTA artifacts"))
        artifact(source_artifacts, f"Tuxphone-Plasma-{soc}-OTA-assets")
        artifact(source_artifacts, f"Tuxphone-Plasma-{soc}-OTA-flash")
    for mode, name in MODES.items():
        job(source_jobs, f"qemu-{mode} / vm", successful=False,
            steps=("Build and audit QEMU image",))
        job(validation_jobs, f"qemu-{mode} / vm",
            steps=("Find exact QEMU artifact for test-only validation",
                   "Boot a throwaway snapshot and check graphics and login services",
                   "Record successful reused-image validation"))
        image = artifact(source_artifacts, name)
        artifact(validation_artifacts, f"qemu-validation-{mode}")
        expected = fingerprint(source["head_sha"], pin, mode)
        require(expected == fingerprint(validation["head_sha"], pin, mode),
                f"System build inputs changed for {mode}")
        validate_proof(load_proof(validation_id, mode), source_id, validation_id,
                       validation["head_sha"], pin, mode, expected, image)
    print(f"Approved signed OTA source {source_id}: both QEMU retests passed in {validation_id}")


if __name__ == "__main__":
    try:
        verify(*sys.argv[1:])
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"OTA promotion denied: {exc}")
