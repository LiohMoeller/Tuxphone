"""Offline regressions. Network processes and dispatch are never run."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from threading import Barrier

import github_dispatch as github
import request_ota as ota
import verify_assets as assets

SHA = "a" * 40
TARGET = github.PHONE
INPUTS = dict(run_id="123", mode="full", validation_run_id="", retest_run_id="")
PROOF = dict(source="123", sha=SHA, stamp="match", channels=dict.fromkeys(ota.PHONES))


def run(number=123, **kwargs):
    repo = {"id": ota.REPOSITORY, "full_name": TARGET.repo}
    data = dict(id=number, event="workflow_dispatch", status="completed", conclusion="success",
                head_repository=repo, repository=repo, head_branch="main", head_sha=SHA,
                run_attempt=1, path=TARGET.workflow, workflow_id=TARGET.workflow_id,
                created_at="2026-12-17T19:14:10Z")
    return {**data, **kwargs}


def actual_publish_step():
    # Take the fixture label independently from the workflow's actual publishing
    # command, not from the verifier's expected label. Renaming that step must
    # therefore fail the offline monitor test until its expectation is updated.
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/preview.yml").read_text()
    publish = re.search(r"(?ms)^  publish:\n(.*?)(?=^  [\w-]+:\n|\Z)", workflow)
    if not publish:
        raise AssertionError("Preview publish job is missing")
    blocks = re.split(r"(?m)^      - ", publish.group(1))
    steps = [block.splitlines()[0] for block in blocks
             if re.search(r"(?m)^\s*bash ota/publish-plasma\.sh\b", block)]
    if len(steps) != 1 or not steps[0].startswith("name: "):
        raise AssertionError("Expected one named Preview publishing step")
    return steps[0].removeprefix("name: ")


def job(name):
    return dict(name=name, id=3, status="completed", conclusion="success",
                steps=[dict(name=actual_publish_step(), conclusion="success")])


class Transport(unittest.TestCase):
    def setUp(self):
        cmd = patch.object(subprocess, "run")
        self.cmd = cmd.start()
        self.addCleanup(cmd.stop)

    def call(self, workflow=TARGET.workflow, branch="main", repo=TARGET.repo, **changes):
        return github.dispatch(repo, workflow, branch, **{**INPUTS, **changes})

    def test_dispatch(self):
        self.cmd.return_value.stdout = json.dumps(dict(workflow_run_id=456,
            html_url=f"https://github.com/{TARGET.repo}/actions/runs/456",
            run_url=f"https://api.github.com/repos/{TARGET.repo}/actions/runs/456"))
        for workflow in ("preview.yml", TARGET.workflow, TARGET.workflow_id):
            self.assertEqual(self.call(workflow), "456")
            args, kwargs = self.cmd.call_args
            self.assertIn(f"repos/{TARGET.repo}/actions/workflows/450930854/dispatches", args[0])
            self.assertIn("POST", args[0])
            self.assertEqual(json.loads(kwargs["input"]), {"ref": "main", "inputs": INPUTS})

    def test_no_permission_or_ambiguous_response_never_retried(self):
        self.cmd.side_effect = subprocess.CalledProcessError(1, "gh", stderr="HTTP 403")
        with self.assertRaises(subprocess.CalledProcessError):
            self.call()
        self.cmd.assert_called_once()
        self.cmd.side_effect = None
        self.cmd.return_value.stdout = b""
        with self.assertRaises(ValueError):
            self.call()
        self.assertEqual(self.cmd.call_count, 2)

    def test_mismatched_url(self):
        self.cmd.return_value.stdout = json.dumps(dict(workflow_run_id=456,
            html_url=f"https://github.com/{TARGET.repo}/actions/runs/457",
            run_url=f"https://api.github.com/repos/{TARGET.repo}/actions/runs/456"))
        with self.assertRaisesRegex(ValueError, "Unexpected dispatch response"):
            self.call()
        self.cmd.assert_called_once()

    def test_allowlist(self):
        for bad in [dict(run_id=x) for x in ("", "01", "1\n", 1, "-1", "1;echo")] + [
                dict(workflow="qemu.yml"), dict(branch="test"), dict(repo="other/Tuxphone"),
                dict(mode="qemu"), dict(validation_run_id="2"), dict(retest_run_id="2"),
                dict(extra="x")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.call(**bad)
        self.cmd.assert_not_called()


class Gate(unittest.TestCase):
    def setUp(self):
        for name, value in (("api", run()), ("records", []), ("log", "timestamp   SOURCE: 123\n"),
                            ("feed", None), ("dispatch", "456")):
            mock = patch.object(ota, name, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)
        env = patch.dict(os.environ, GITHUB_SHA=SHA)
        env.start()
        self.addCleanup(env.stop)

    def test_source_rejected(self):
        for change in [dict(conclusion="failure"), dict(head_branch="dev"), dict(head_sha="b"*40),
                       dict(id=124), dict(head_repository={"full_name": "fork/Tuxphone"}),
                       dict(status="in_progress"), dict(run_attempt=2)]:
            self.api.return_value = run(**change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                ota.source_info("123", SHA)
        self.records.assert_not_called()

    def test_missing_release(self):
        self.records.return_value = [job("preflight / checks"), job("upstream")]
        with self.assertRaisesRegex(ValueError, "release"):
            ota.source_info("123", SHA)

    def test_manual_and_monday_active(self):
        for event in ("workflow_dispatch", "schedule"):
            self.api.return_value = dict(total_count=1, workflow_runs=[run(456, event=event,
                                                                         status="in_progress")])
            with self.assertRaisesRegex(ValueError, "Active"):
                ota.history(run())

    def test_completed_exact_source(self):
        self.api.side_effect = lambda p: (dict(total_count=0, workflow_runs=[]) if "status=" in p
                                         else dict(total_count=1, workflow_runs=[run(456)]))
        self.records.return_value = [job("promotion")]
        with self.assertRaisesRegex(ValueError, "Already published"):
            ota.history(run())
        self.log.return_value = "timestamp   SOURCE: 124\n"
        ota.history(run())

    @patch.object(ota.time, "sleep")
    def test_dispatch_visibility_delay(self, sleep):
        self.api.side_effect = [subprocess.CalledProcessError(1, "gh"), run(456)]
        self.assertEqual(ota.poll("456")[0]["id"], 456)
        sleep.assert_called_once()
        self.dispatch.assert_not_called()

    def test_duplicates(self):
        self.api.return_value = {"object": {"sha": SHA}}
        with patch.object(ota, "request", return_value=("123", SHA)), \
             patch.object(ota, "snapshot", side_effect=[("match",), ValueError("Already published")]):
            self.assertEqual(ota.send(PROOF), "456")
            with self.assertRaisesRegex(ValueError, "Already"):
                ota.send(PROOF)
        self.dispatch.assert_called_once()

    def test_parallel_feeds_fail_closed_before_post(self):
        barrier = Barrier(len(ota.PHONES), timeout=5)

        def check_feed(soc, expected, *, after):
            barrier.wait()
            if soc == "sdm670":
                raise ValueError("feed mismatch")

        self.feed.side_effect = check_feed
        with patch.object(ota, "request", return_value=("123", SHA)):
            with self.assertRaisesRegex(ValueError, "feed mismatch"):
                ota.send(PROOF)
        self.dispatch.assert_not_called()

    @patch.object(ota, "request", return_value=("123", SHA))
    @patch.object(ota, "snapshot")
    @patch.object(ota, "verify_release")
    @patch.object(ota, "staged")
    def test_parallel_stage_preserves_platform(self, staged, verify, snapshot, request):
        barrier = Barrier(len(ota.PHONES), timeout=5)
        chosen = {f"Tuxphone-Plasma-{s}-OTA-assets": s for s in ota.PHONES}
        snapshot.return_value = ("match", "tag", {}, chosen)

        def stage(soc, item):
            barrier.wait()
            self.assertEqual(item, soc)
            return soc

        staged.side_effect = stage
        self.assertEqual(ota.check()["channels"], {s: s for s in ota.PHONES})
        self.assertCountEqual([args.args for args in self.feed.call_args_list],
                              [(s, s) for s in ota.PHONES])

    def test_changed_artifact(self):
        with patch.object(ota, "request", return_value=("123", SHA)), \
             patch.object(ota, "snapshot", return_value=("other",)):
            with self.assertRaisesRegex(ValueError, "changed"):
                ota.send(PROOF)
        self.dispatch.assert_not_called()

    def test_owner_and_exact_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "event"
            user = {"id": ota.OWNER}
            issue = dict(id=7, number=1, title=f"ota publish 123 {SHA}", user=user,
                         body=None, state="open", locked=False)
            event = dict(repository={"id": ota.REPOSITORY}, sender=user, issue=issue, action="opened")
            path.write_text(json.dumps(event))
            self.api.return_value = issue.copy()
            with patch.dict(os.environ, GITHUB_EVENT_PATH=str(path), GITHUB_ACTOR_ID=str(ota.OWNER),
                            GITHUB_EVENT_NAME="issues", GITHUB_REPOSITORY=TARGET.repo,
                            GITHUB_REF="refs/heads/main", GITHUB_RUN_ATTEMPT="1"):
                self.assertEqual(ota.request(), ("123", SHA))
                for change in (dict(sender={"id": 2}), dict(action="edited"),
                               dict(issue={**issue, "title": issue["title"]+"\nother"})):
                    path.write_text(json.dumps({**event, **change}))
                    with self.assertRaises(ValueError):
                        ota.request()

    def test_chip_failure_or_wrong_source(self):
        self.api.return_value = run(456)
        jobs = [job("promotion")] + [job(f"publish ({soc})") for soc in ota.PHONES]
        self.records.return_value = jobs
        for chip in jobs[1:]:
            with patch.dict(chip, conclusion="failure"), self.assertRaises(ValueError):
                ota.monitor("456", PROOF)
        self.log.return_value = "timestamp   SOURCE: 124\n"
        with self.assertRaisesRegex(ValueError, "Wrong promotion"):
            ota.monitor("456", PROOF)
        self.feed.assert_not_called()

    @patch.object(ota, "source_info")
    def test_monitor_all_feeds(self, source):
        self.api.return_value = run(456)
        self.records.return_value = [job("promotion")] + [job(f"publish ({s})") for s in ota.PHONES]
        ota.monitor("456", PROOF)
        source.assert_called_once_with(PROOF["source"], PROOF["sha"])
        self.assertCountEqual([call.args for call in self.feed.call_args_list],
                              [(soc, PROOF["channels"][soc]) for soc in ota.PHONES])
        self.assertTrue(all(call.kwargs == {"after": True} for call in self.feed.call_args_list))
        self.dispatch.assert_not_called()
        self.feed.side_effect = ValueError("feed mismatch")
        with self.assertRaisesRegex(ValueError, "feed mismatch"):
            ota.monitor("456", PROOF)


    @patch.object(ota, "source_info")
    def test_monitor_rejects_missing_or_failed_publish_step(self, source):
        self.api.return_value = run(456)
        jobs = [job("promotion")] + [job(f"publish ({soc})") for soc in ota.PHONES]
        self.records.return_value = jobs
        for chip in jobs[1:]:
            for change in (dict(name="Publish to the Plasma Mobile test channel"),
                           dict(conclusion="failure"), dict(conclusion="skipped")):
                with self.subTest(chip=chip["name"], change=change), \
                        patch.dict(chip["steps"][0], change), \
                        self.assertRaisesRegex(ValueError, "Missing successful step"):
                    ota.monitor("456", PROOF)
        source.assert_not_called()
        self.feed.assert_not_called()
        self.dispatch.assert_not_called()


class Assets(unittest.TestCase):
    @patch.object(assets, "gh")
    def test_corrupt_zip(self, gh):
        gh.side_effect = lambda *args, **kwargs: kwargs["stdout"].write(b"wrong ZIP")
        with self.assertRaisesRegex(ValueError, "artifact digest"):
            assets.staged("sdm845", dict(id=1, digest="sha256:" + "0"*64))

    def test_signature(self):
        # Public, pinned SDM845 metadata from Preview 238. No private key or OTA payload.
        fixture = FIXTURE
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in fixture.items():
                (root / name).write_bytes(base64.b64decode(value))
            self.assertEqual(assets.signed(root, "sdm845")["version"], "20261217191618")
            sig = root / "SHA256SUMS.gpg"
            sig.write_bytes(b"invalid")
            with self.assertRaises(subprocess.CalledProcessError):
                assets.signed(root, "sdm845")
            sig.unlink()
            with self.assertRaises(subprocess.CalledProcessError):
                assets.signed(root, "sdm845")

    @patch.object(assets, "download")
    @patch.object(assets, "signed")
    def test_changed_or_old_feed(self, signed, download):
        expected = dict(version="2", files={"payload": "0"*64})
        signed.return_value = expected
        with self.assertRaisesRegex(ValueError, "already published"):
            assets.feed("sdm845", expected)
        download.side_effect = lambda tag, name, path: path.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "Feed verification failed"):
            assets.feed("sdm845", expected, after=True)

    @patch.object(assets, "download")
    def test_release_reassembly(self, download):
        data = {"start-qemu.sh": b"demo", "flash-oneplus6.sh": b"demo"}
        for name, index, sums in assets.RELEASE:
            data[index] = f"{name}.part-00\n{name}.part-01\n".encode()
            data[sums] = f"{hashlib.sha256(b'ab').hexdigest()}  {name}\n".encode()
            data[name+".part-00"] = b"a"
            data[name+".part-01"] = b"b"
        download.side_effect = lambda tag, name, path: path.write_bytes(data[name])
        digests = {n: "sha256:"+hashlib.sha256(b).hexdigest() for n,b in data.items()}
        assets.verify_release("example", digests)
        data["Tuxphone-SC7280.img.xz.part-01"] = b"c"
        with self.assertRaises(ValueError):
            assets.verify_release("example", digests)

    def test_monday_preserved(self):
        text = (assets.ROOT / ".github/workflows/preview.yml").read_text()
        for rule in ("cron: '27 3 * * 1'", "github.event.schedule == '27 3 * * 1'",
                     "needs.upstream.outputs.mode == 'full'", "TZ=Europe/Zurich date +%u",
                     '[[ "$SOURCE" == "$GITHUB_RUN_ID" ]]', "needs.release.result == 'success'"):
            self.assertIn(rule, text)


FIXTURE = {
    "public.gpg": (
        "mDMEax7LAhYJKwYBBAHaRw8BAQdAwfZMoQ5hyf65q0vP1B0dm97l3IO6kCPS6V2a5snKnpe0HlR1eHBob25lIFBsYX"
        "NtYSBVcGRhdGVzIHNkbTg0NYiTBBMWCgA7FiEE1InXeHTjuNKm42I73J6Wl4uw0P0FAmseywICGwMFCwkIBwICIgIG"
        "FQoJCAsCBBYCAwECHgcCF4AACgkQ3J6Wl4uw0P1d3wD/SB00LSojqqDXbB2z3IRCjgZoTGYzXVTu1hFNzjX/G04BAK"
        "ojZCQKMaqvYF9vXes8m5e4Zpo53RR9WE7/4Uuy1Z0E"
    ),
    "SHA256SUMS": (
        "ZjMwNWNlYjY1YmVhYTI5MGQxM2MwYTVmMjYyMzQ2Y2UxZGRlNTkxYzIzZTc0YmMyMjZiNDljMjhkNGFhZGQ0ZCAgVH"
        "V4cGhvbmVfMjAyNjEyMTcxOTE2MTgudXNyLnJhdy54egphMGQ0MDlhMjA2Yjk2NWM1NWExMjI3ZWQ2NTI3NzEzMTZm"
        "NDk5NTk0YWE4ZjNiZGU2YjRhMTFjZmRmYjM4ODA1ICBUdXhwaG9uZV8yMDI2MTIxNzE5MTYxOC51c3ItdmVyaXR5Ln"
        "Jhdy54egoxZWM0NmY4NTMwMmQ5MWZhZGE3NzA0NzZlMDllM2E2NGRiMDYwMzk5MTQ0ZTE2OGY2NWQyYzlhOWE1NmQ0"
        "ZjQxICBUdXhwaG9uZV8yMDI2MTIxNzE5MTYxOC51c3ItdmVyaXR5LXNpZy5yYXcueHoKN2UxZGY2MDg3NWZmMzIyZT"
        "dmNzE3MGM5NjdiMzlhMWFlNGYzZjcwYTAwOWJhYmEzMDhkMzk4YjExYWM3YzQ5YSAgVHV4cGhvbmVfMjAyNjEyMTcx"
        "OTE2MTguZWZpLnh6Cg=="
    ),
    "SHA256SUMS.gpg": (
        "iHUEABYKAB0WIQTUidd4dOO40qbjYjvcnpaXi7DQ/QUCayQ3TAAKCRDcnpaXi7DQ/S9vAP9u3Lv+WoGEunT7X+37Li"
        "mIL/HRN8Y/rSVu6pzfFkegogEAxskK3GMLHFedvKBh31rrfFcVEv/zsS9nHeKCGi7QMws="
    ),
}
