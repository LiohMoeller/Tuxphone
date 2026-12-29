"""Regression checks for the release pipeline's trust boundaries."""
from pathlib import Path
import unittest

import yaml


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/preview.yml"
        cls.workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        cls.jobs = cls.workflow["jobs"]

    def test_parallel_builds(self):
        for job in ("phone", "qemu-preview", "qemu-ota"):
            self.assertEqual(self.jobs[job]["needs"], "upstream")
        condition = self.jobs["phone"]["if"]
        self.assertIn("needs.upstream.result == 'success'", condition)
        self.assertIn('"full"', condition)
        self.assertNotIn("needs.qemu", condition)

    def test_builds_use_verified_local_container(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/qemu.yml"
        qemu = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        for job, name in ((self.jobs["phone"], "Build, sign and audit phone image"),
                          (qemu["jobs"]["vm"], "Build and audit QEMU image")):
            script = next(step["run"] for step in job["steps"] if step.get("name") == name)
            self.assertIn("bash ci/load-builder.sh", script)
            self.assertIn("docker run --pull=never", script)
            self.assertIn("tuxphone-builder:forky", script)
            self.assertNotIn("/src debian:forky", script)

    def test_release_waits_for_every_build_and_test(self):
        release = self.jobs["release"]
        self.assertEqual(set(release["needs"]), {"upstream", "phone", "qemu-preview", "qemu-ota"})
        for job in release["needs"]:
            self.assertIn(f"needs.{job}.result == 'success'", release["if"])
        self.assertIn("needs.upstream.outputs.mode == 'full'", release["if"])

    def test_regular_full_preview_and_explicit_opt_out(self):
        inputs = self.workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["mode"]["default"], "full")
        for field in ("run_id", "validation_run_id", "retest_run_id"):
            self.assertEqual(inputs[field]["required"], "false")
            self.assertFalse(inputs[field].get("default"))
        release = self.jobs["release"]["if"]
        self.assertIn("github.ref == 'refs/heads/main'", release)
        self.assertIn("!contains(github.event.head_commit.message, '[test-image-only]')", release)
        self.assertNotIn("github.event_name == 'push'", self.jobs["promotion"]["if"])

    def test_weekly_or_manual_promotion(self):
        promotion = self.jobs["promotion"]
        self.assertEqual(set(promotion["needs"]), {"upstream", "phone", "qemu-preview", "qemu-ota", "release"})
        condition = promotion["if"]
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.run_id != ''", condition)
        self.assertIn("github.event_name == 'schedule' && github.event.schedule == '27 3 * * 1'", condition)
        self.assertIn("github.ref == 'refs/heads/main'", condition)
        self.assertIn("vars.TUXPHONE_SID_MIGRATION_VALIDATED == 'true'", condition)
        for job in promotion["needs"]:
            self.assertIn(f"needs.{job}.result == 'success'", condition)
        script = next(step["run"] for step in promotion["steps"] if step.get("id") == "validate")
        self.assertIn('[[ "$(TZ=Europe/Zurich date +%u)" == 1 ]]', script)
        self.assertIn('[[ "$head" == "$GITHUB_SHA" ]]', script)
        self.assertIn('.conclusion == "success"', script)
        self.assertIn("length==5", script)
        self.assertIn('python3 ci/promote_retested.py "$SOURCE" "$VALIDATION"', script)
        self.assertIn("preflight / checks", script)

    def test_publish_requires_validated_source(self):
        publish = self.jobs["publish"]
        self.assertEqual(publish["needs"], "promotion")
        self.assertIn("needs.promotion.result == 'success'", publish["if"])
        artifact = publish["steps"][1]["with"]
        self.assertEqual(artifact["run-id"], "${{ needs.promotion.outputs.source }}")
        script = publish["steps"][2]["run"]
        self.assertIn('[[ "$(TZ=Europe/Zurich date +%u)" == 1 ]]', script)
        self.assertIn('[[ "$head" == "$GITHUB_SHA" ]]', script)
        self.assertIn("ota/publish-plasma.sh", script)

    def test_daily_guard_never_waives_release_gates(self):
        release = self.jobs["release"]
        self.assertIn("prior_btrfs_passed == 'true'", release["if"])
        window = next(step for step in release["steps"] if step.get("id") == "daily-window")
        self.assertIn("47 2 * * *", window["env"]["DAILY"])
        self.assertIn("ci/daily_release_guard.py", window["run"])
        publish = next(step for step in release["steps"] if step.get("id") == "publish-flash")
        self.assertEqual(publish["if"], "steps.daily-window.outputs.allowed == 'true'")
        self.assertEqual(publish["run"].count("if ! daily_window; then"), 2)
        self.assertIn("steps.publish-flash.outputs.published", release["outputs"]["daily_allowed"])
        adopt = self.jobs["adopt-upstream"]
        self.assertIn("needs.release.outputs.daily_allowed == 'true'", adopt["if"])
        script = adopt["steps"][-1]["run"]
        self.assertIn("ci/daily_release_guard.py", script)
        self.assertLess(script.index("ci/daily_release_guard.py"), script.rindex("git/ref/heads/main"))
        self.assertNotIn("--force", script)


if __name__ == "__main__":
    unittest.main()
