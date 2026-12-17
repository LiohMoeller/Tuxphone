"""Offline regression tests for cross-run promotion (no API writes)."""
import copy
import os
import unittest
from unittest.mock import patch

import promote_retested as gate

SOURCE, VALIDATION = "123", "456"
SHA, TEST_SHA = "a"*40, "b"*40
PIN, FP, DIGEST = "c"*40, "d"*64, "sha256:"+"e"*64


def run(run_id, sha, conclusion, date):
    return dict(id=int(run_id), head_repository={"full_name": gate.REPO},
                head_branch="main", path=gate.WORKFLOW, event="push", status="completed",
                run_attempt=1, conclusion=conclusion, head_sha=sha, created_at=date)


def job(name, steps=(), conclusion="success"):
    return dict(name=name, status="completed", conclusion=conclusion,
                steps=[dict(name=s, conclusion="success") for s in steps])


def artifact(name, number):
    return dict(name=name, id=number, expired=False, digest=DIGEST)


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.source = run(SOURCE, SHA, "failure", "2026-01-01")
        self.validation = run(VALIDATION, TEST_SHA, "success", "2026-01-02")
        self.source_jobs = [job("preflight / checks"), job("upstream")]
        self.validation_jobs = copy.deepcopy(self.source_jobs)
        self.assets = [artifact("resolved-recipe-pin", 500)]
        self.proofs = [artifact("resolved-recipe-pin", 501)]
        self.provenance = {}
        for soc, name in gate.PHONES.items():
            self.source_jobs.append(job(name, ("Build, sign and audit phone image",
                                               "Verify and stage flash and OTA artifacts")))
            for kind in ("assets", "flash"):
                self.assets.append(artifact(f"Tuxphone-Plasma-{soc}-OTA-{kind}", len(self.assets)+1))
        for mode, name in gate.MODES.items():
            self.source_jobs.append(job(f"qemu-{mode} / vm", ("Build and audit QEMU image",), "failure"))
            self.validation_jobs.append(job(f"qemu-{mode} / vm",
                ("Find exact QEMU artifact for test-only validation",
                 "Boot a throwaway snapshot and check graphics and login services",
                 "Record successful reused-image validation")))
            image = artifact(name, len(self.assets)+1)
            self.assets.append(image)
            self.proofs.append(artifact(f"qemu-validation-{mode}", len(self.proofs)+100))
            self.provenance[mode] = dict(source_run=SOURCE, validation_run=VALIDATION,
                validation_sha=TEST_SHA, validation_attempt="1", pin=PIN, mode=mode,
                fingerprint=FP, artifact_id=str(image["id"]), artifact_digest=DIGEST,
                manifest_sha256="f"*64)

    def check(self, fingerprint=None, pin=None, resolved=None):
        results = {
            f"actions/runs/{SOURCE}": self.source, f"actions/runs/{VALIDATION}": self.validation,
            f"actions/runs/{SOURCE}/jobs?per_page=100": {"jobs": self.source_jobs},
            f"actions/runs/{VALIDATION}/jobs?per_page=100": {"jobs": self.validation_jobs},
            f"actions/runs/{SOURCE}/artifacts?per_page=100": {"artifacts": self.assets},
            f"actions/runs/{VALIDATION}/artifacts?per_page=100": {"artifacts": self.proofs},
        }
        with patch.dict(os.environ, GITHUB_REPOSITORY=gate.REPO, GITHUB_REF="refs/heads/main",
                        GITHUB_EVENT_NAME="workflow_dispatch"), \
             patch.object(gate, "api", side_effect=results.__getitem__), \
             patch.object(gate.subprocess, "run"), \
             patch.object(gate, "fingerprint", side_effect=fingerprint or (lambda *_: FP)), \
             patch.object(gate, "get_pin", side_effect=pin or (lambda *_: PIN)), \
             patch.object(gate, "resolved_pin", side_effect=resolved or (lambda *_: PIN)), \
             patch.object(gate, "load_proof", side_effect=lambda _, mode: self.provenance[mode]):
            gate.verify(SOURCE, VALIDATION)

    def test_success_after_failed_source_tests(self):
        self.check()

    def test_wrong_source(self):
        self.provenance["ota"]["source_run"] = "999"
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_artifact(self):
        self.provenance["preview"]["artifact_digest"] = "sha256:"+"0"*64
        with self.assertRaises(ValueError):
            self.check()

    def test_changed_system(self):
        with self.assertRaises(ValueError):
            self.check(fingerprint=lambda sha, *_: FP if sha == SHA else "0"*64)

    def test_changed_recipe(self):
        with self.assertRaises(ValueError):
            self.check(pin=lambda sha: PIN if sha == SHA else "0"*40)

    def test_scheduled_source(self):
        self.source["event"] = "schedule"
        self.check()

    def test_daily_override(self):
        self.source["event"] = "schedule"
        with self.assertRaises(ValueError):
            self.check(resolved=lambda run_id: "0"*40 if run_id == SOURCE else PIN)

    def test_expired_assets(self):
        self.assets[0]["expired"] = True
        with self.assertRaises(ValueError):
            self.check()

    def test_failed_phone(self):
        self.source_jobs[2]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            self.check()

    def test_failed_retest(self):
        self.validation_jobs[-1]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_proof(self):
        self.proofs.pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_foreign_branch(self):
        self.validation["head_branch"] = "other"
        with self.assertRaises(ValueError):
            self.check()

    def test_replaced_attempt(self):
        self.source["run_attempt"] = 2
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_test_step(self):
        self.validation_jobs[-1]["steps"].pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_duplicate_artifact(self):
        self.assets.append(copy.deepcopy(self.assets[0]))
        with self.assertRaises(ValueError):
            self.check()


if __name__ == "__main__":
    unittest.main()
