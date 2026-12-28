"""Offline integration test using a temporary Git repository and fake GitHub API."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import shutil
import re
import subprocess
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
notes = runpy.run_path(str(Path(__file__).with_name("release-notes.py")))
run = notes["run"]
base = "oneplus6-preview-9-1"
tag = "oneplus6-preview-11-2"
repo = "owner/project"
state = {"body": "Original", "draft": False, "id": 3}
writes = []


def fake(*args, data=None):
    if args[0] == "git":
        return run(*args)
    if "--paginate" in args:
        assert ".draft == false" in args[-1]
        return f"{tag}\nother-10\n{base}\n"
    if "PATCH" in args:
        payload = json.loads(data)
        assert list(payload) == ["body"]
        writes.append(payload)
        state.update(payload)
    return json.dumps(state)


def check_parser(body):
    parser = os.environ.get("TUXPHONE_INSTALLER_I18N")
    if parser:
        subprocess.run(["node", ROOT / "test-release-notes-parser.cjs", parser],
                       input=body, text=True, check=True)


def test_notes():
    here = os.getcwd()
    templates = Path(__file__).resolve().with_name("release-notes-text.json")
    entry = Path(__file__).resolve().with_name("release-notes.d") / "2026-12-24-personal-and-backup.json"
    with tempfile.TemporaryDirectory() as tmp, patch.dict(notes["refresh"].__globals__, run=fake):
        try:
            os.chdir(tmp)
            run("git", "init", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.org")
            path = Path(".github/workflows/preview.yml")
            path.parent.mkdir(parents=True)
            path.write_text("          cat >\"$RUNNER_TEMP/release-notes.md\" <<'NOTES'\n          Original\n          NOTES\n")
            run("git", "add", ".")
            run("git", "commit", "-m", "Old feature")
            run("git", "tag", base)
            run("git", "commit", "--allow-empty", "-m", "Direct change [skip ci]")
            run("git", "commit", "--allow-empty", "-m", "Subject", "-m",
                "Release-DE: Neue Tastatur\nRelease-EN: New keyboard")
            run("git", "tag", tag)
            run("git", "commit", "--allow-empty", "-m", "Later change")
            tags = notes["published"](repo)
            assert tags == [base, tag]
            body = notes["render"](repo, tag, tag, tags)
            assert body.count("- Direct change (") == 1
            assert all(s not in body for s in ("Old feature", "skip ci", "Later change"))
            assert all(s not in body for s in ("Neue Tastatur", "Hinweise", "QEMU"))
            assert "### Changes\n\n- New keyboard" in body
            assert "No new commits" in notes["render"](repo, tag, base, tags)
            assert "Old feature" in notes["render"](repo, base, base, [])
            notes["refresh"](repo, tag, tags)
            assert state["body"] == body
            state["body"] = "Manual edit"
            notes["refresh"](repo, tag, tags)
            assert len(writes) == 1 and state["body"] == "Manual edit"

            # Actual public generator: one new entry, complete translations,
            # no unrelated languages in older installer's DE/EN panes.
            dest = Path("tools/release-notes.d")
            dest.mkdir(parents=True)
            shutil.copy(templates, "tools/release-notes-text.json")
            shutil.copy(entry, dest / entry.name)
            run("git", "add", ".")
            run("git", "commit", "-m", "Friendly localized release notes")
            draft_tag = "oneplus6-preview-12-1"
            friendly = notes["render_preview"](repo, draft_tag, "HEAD", tags)
            assert all(f"## {label}" in friendly for label in
                       ("Deutsch", "English", "Français", "Italiano", "Español", "Nederlands", "Português (Brasil)", "日本語"))
            assert "Dein Tuxphone wird persönlicher" in friendly
            assert "Make Tuxphone your own" in friendly
            assert "Flashing erases all data" in friendly
            assert "Beim Flashen werden alle Daten" in friendly
            assert friendly.index("<details>") < friendly.index("## Deutsch")
            expected_order = ["Deutsch", "English", "Français", "Italiano", "Español",
                              "Nederlands", "Português (Brasil)", "日本語"]
            assert re.findall(r"^## (.+)$", friendly, re.M) == expected_order
            navigation = friendly.splitlines()[0]
            assert re.findall(r"\[([^\]]+)\]\(", navigation) == expected_order
            # Test the actual alpha.25 parser, which recognizes all eight
            # sections regardless of order; no compatibility-breaking edit
            # to any previously published Preview.
            check_parser(friendly)
            parser = os.environ.get("TUXPHONE_INSTALLER_I18N")
            if parser:
                stale = "**Sid migration test only.** Do not use as an OTA.\n\n" + friendly
                result = subprocess.run(
                    ["node", ROOT / "test-release-notes-parser.cjs", parser],
                    input=stale, text=True, capture_output=True,
                )
                assert result.returncode != 0
                assert "release notes must start with localized navigation" in result.stderr
            run("git", "tag", draft_tag)
            run("git", "commit", "--allow-empty", "-m", "Later maintenance")
            later = notes["render_preview"](repo, "oneplus6-preview-13-1", "HEAD", tags+[draft_tag])
            assert "Make Tuxphone your own" not in later and "Dein Tuxphone wird persönlicher" not in later
            assert "No additional user-facing changes are listed" in later
            assert "This preview includes the available updates" not in later
            check_parser(later)
            assert "Later maintenance" in later
        finally:
            os.chdir(here)


def test_policy():
    here = os.getcwd()
    example = json.loads((ROOT / "release-notes.d/2026-12-24-personal-and-backup.json").read_text())
    template = ROOT / "release-notes-text.json"

    def commit(msg):
        run("git", "add", ".")
        run("git", "commit", "-m", msg)

    def reject(call, phrase):
        try:
            call()
        except ValueError as exc:
            assert phrase in str(exc), str(exc)
        else:
            raise AssertionError("Release notes gate accepted: " + phrase)

    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            run("git", "init", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.org")
            Path("mobile").mkdir()
            Path("mobile/greeter.qml").write_text("original")
            Path("prepare.sh").write_text("pin=" + "a" * 40 + "\n# other code\n")
            folder = Path("tools/release-notes.d")
            folder.mkdir(parents=True)
            shutil.copy(template, "tools/release-notes-text.json")
            commit("Published base")
            run("git", "tag", base)

            def candidate(entry=None):
                run("git", "reset", "--hard", base)
                Path("mobile/greeter.qml").write_text("new visible UI")
                if entry is not None:
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / "new.json").write_text(json.dumps(entry))
                commit("Candidate")

            def check():
                notes["check_range"](base, "HEAD")

            candidate()
            reject(check, "Missing eight-language")
            reject(lambda: notes["render_preview"](repo, tag, "HEAD", [base]), "Missing eight-language")
            candidate({k: v for k, v in example.items() if k != "ja"})
            reject(check, "Incomplete translations")
            candidate({**example, "ja": []})
            reject(check, "Invalid ja")
            candidate({**example, "ja": example["ja"][:-1]})
            reject(check, "Mismatched translated")
            candidate({"technical_only": "No", "paths": ["mobile/greeter.qml"]})
            reject(check, "specific technical-only reason")
            candidate({"technical_only": "Internal refactor, no observable behavior changes", "paths": ["mobile/other.qml"]})
            reject(check, "cover exactly")
            candidate({"technical_only": "Internal refactor, no observable behavior changes", "paths": ["mobile/greeter.qml"]})
            check()
            neutral = notes["render_preview"](repo, tag, "HEAD", [base])
            assert "No additional user-facing changes are listed" in neutral
            assert "This preview includes the available updates" not in neutral
            assert "Internal refactor" not in neutral
            check_parser(neutral)
            candidate(example)
            check()
            localized = notes["render_preview"](repo, tag, "HEAD", [base])
            assert "Make Tuxphone your own" in localized
            check_parser(localized)
            run("git", "tag", tag)
            (folder / "new.json").write_text(json.dumps(example | {"en": ["Changed old note"]}))
            commit("Alter previous note")
            reject(lambda: notes["check_range"](tag, "HEAD"), "immutable")

            # A valid note in an unrelated earlier commit cannot cover a later
            # user-visible direct main change in the exact release interval.
            run("git", "reset", "--hard", tag)
            Path("mobile/greeter.qml").write_text("another user-visible change")
            commit("Forgot the note")
            reject(lambda: notes["check_release"](base, "HEAD"), "Missing eight-language")
            # Tested automatic upstream pin adoption has no blanket exemption
            # for other code in prepare.sh.
            run("git", "reset", "--hard", base)
            Path("prepare.sh").write_text("pin=" + "b" * 40 + "\n# other code\n")
            commit("Adopt tested recipe")
            check()
            Path("prepare.sh").write_text("pin=" + "c" * 40 + "\n# changed code\n")
            commit("Changed actual build")
            reject(check, "Missing eight-language")
        finally:
            os.chdir(here)


if __name__ == "__main__":
    test_notes()
    test_policy()
    print("Release notes policy and generation passed")
