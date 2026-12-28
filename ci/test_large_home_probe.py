"""Fail-closed large-disk diagnostic harness, with tiny disposable fixture files."""
import ast
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

FILE = Path(__file__).resolve().parents[1] / "qemu/test.py"
NAMES = {"large_home_retest", "large_home_boot_dir", "validate_large_home_samples"}
tree = ast.parse(FILE.read_text())
selected = []
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in NAMES:
        selected.append(node)
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        if node.targets[0].id == "GIB" or node.targets[0].id.startswith("LARGE_HOME_"):
            selected.append(node)
namespace = dict(os=os, Path=Path, tempfile=tempfile, shutil=shutil, subprocess=subprocess,
                 contextmanager=contextmanager, hashlib=hashlib, json=json, print=Mock())
exec(compile(ast.Module(selected, type_ignores=[]), str(FILE), "exec"), namespace)
GIB = namespace["GIB"]


class LargeHomeTests(unittest.TestCase):
    def test_only_explicit_trusted_fresh_retest(self):
        with tempfile.TemporaryDirectory() as d:
            event = Path(d) / "event.json"
            base = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                        GITHUB_EVENT_PATH=str(event))
            accepted = dict(mode="qemu", retest_run_id="52172841080",
                            run_id="", validation_run_id="")
            event.write_text(json.dumps(dict(inputs=accepted)))
            with patch.dict(os.environ, base, clear=True):
                self.assertTrue(namespace["large_home_retest"]())
                self.assertFalse(namespace["large_home_retest"]("52226490405"))
            event.write_text(json.dumps(dict(inputs={**accepted, "retest_run_id": "52226490405"})))
            with patch.dict(os.environ, base, clear=True):
                self.assertTrue(namespace["large_home_retest"]())
                self.assertTrue(namespace["large_home_retest"]("52226490405"))
                self.assertFalse(namespace["large_home_retest"]("52172841080"))
            for extra in (dict(TUXPHONE_OTA_DISK="/tmp/feed"), dict(GITHUB_EVENT_NAME="push"),
                          dict(GITHUB_REF="refs/heads/qa")):
                with patch.dict(os.environ, {**base, **extra}, clear=True):
                    self.assertFalse(namespace["large_home_retest"]())
            for change in (dict(run_id="123"), dict(validation_run_id="123"),
                           dict(retest_run_id="212"), dict(mode="full")):
                event.write_text(json.dumps(dict(inputs={**accepted, **change})))
                with patch.dict(os.environ, base, clear=True):
                    self.assertFalse(namespace["large_home_retest"]())

    @contextmanager
    def files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            source = root / "Tuxphone-qemu-arm64.qcow2"
            source.write_bytes(b"tiny simulated input")
            (root / "start.sh").write_bytes(b"#!/bin/sh\n")
            (root / "version.txt").write_text("1\n")
            (root / "SHA256SUMS").write_text("".join(
                f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                for p in (source, root / "start.sh", root / "version.txt")))
            previous = Path.cwd()
            os.chdir(root)
            try:
                yield root, source
            finally:
                os.chdir(previous)

    def test_sparse_overlay_and_source_manifest_reverified(self):
        with self.files() as (root, source):
            actual_run = subprocess.run
            run_calls = []

            def run(args, **kw):
                run_calls.append(args)
                if args[0] == "qemu-img":
                    self.assertEqual(args[:8], ["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b", str(source)])
                    self.assertEqual(args[-1], str(110 * GIB))
                    Path(args[-2]).write_bytes(b"overlay")
                    return SimpleNamespace(returncode=0)
                return actual_run(args, **kw)

            info = dict(format="qcow2", **{"full-backing-filename": str(source),
                        "backing-filename-format": "qcow2", "virtual-size": 110*GIB, "actual-size": 4096})
            with patch.object(subprocess, "run", side_effect=run), \
                 patch.object(subprocess, "check_output", return_value=json.dumps(info)), \
                 patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=20*GIB)):
                with namespace["large_home_boot_dir"](True) as (directory, env):
                    self.assertNotEqual(root, directory)
                    self.assertEqual(env, dict(TMPDIR=str(directory)))
                    self.assertEqual((directory / source.name).read_bytes(), b"overlay")
                    self.assertEqual(source.read_bytes(), b"tiny simulated input")
                self.assertFalse(directory.exists())
                self.assertEqual(run_calls.count(["sha256sum", "-c", "SHA256SUMS"]), 2)

    def test_mutated_original_cannot_pass_postcheck(self):
        with self.files() as (root, source):
            actual_run = subprocess.run
            def run(args, **kw):
                if args[0] == "qemu-img":
                    Path(args[-2]).write_bytes(b"overlay")
                    return SimpleNamespace(returncode=0)
                return actual_run(args, **kw)
            info = dict(format="qcow2", **{"full-backing-filename": str(source),
                        "backing-filename-format": "qcow2", "virtual-size": 110*GIB, "actual-size": 4096})
            with patch.object(subprocess, "run", side_effect=run), \
                 patch.object(subprocess, "check_output", return_value=json.dumps(info)), \
                 patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=20*GIB)):
                with self.assertRaises(subprocess.CalledProcessError):
                    with namespace["large_home_boot_dir"](True):
                        source.write_bytes(b"changed fixture")

    def test_low_host_capacity_fails_before_overlay(self):
        with self.files(), patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=2*GIB)):
            with self.assertRaisesRegex(RuntimeError, "Host lacks"):
                with namespace["large_home_boot_dir"](True):
                    self.fail("No overlay should be opened")

    def test_native_sample_two_distinct_mount_epochs(self):
        def sample(i, mounted, outer=15*GIB, inner=77*GIB, total=93*GIB):
            return dict(second=i, mounted=mounted, outer_total=total, outer_free=outer,
                        inner_free=inner if mounted else None)
        valid = [sample(0, False), sample(2, True, outer=864*1024), sample(60, True),
                 sample(62, False), sample(64, True, outer=864*1024), sample(96, True)]
        namespace["validate_large_home_samples"](valid)
        for bad in (valid[1:], [*valid[:3], sample(70, True)],
                    [*valid[:4], sample(64, True, inner=0)],
                    [sample(0, False, total=89*GIB), *valid[1:]]):
            with self.assertRaises(AssertionError):
                namespace["validate_large_home_samples"](bad)


if __name__ == "__main__":
    unittest.main()
