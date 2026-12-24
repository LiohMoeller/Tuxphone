"""Offline integration test using a temporary Git repository and fake GitHub API."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import shutil
import re
from unittest.mock import patch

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
            assert friendly.index("<details>") < friendly.index("## Français")
            # Mirror the shipping installer's exact split contract.
            blocks = re.split(r"^## (Deutsch|English)\s*$", friendly, flags=re.M)
            for lang, heading, phrase in (("Deutsch", "Änderungen", "Dein Tuxphone"),
                                           ("English", "Changes", "Make Tuxphone")):
                local = blocks[blocks.index(lang) + 1]
                pane = re.split(r"^### (?:Änderungen|Changes)\s*$", local, flags=re.M | re.I)[1]
                assert phrase in pane and heading not in pane.splitlines()[0]
                assert not re.search(r"^## ", pane, flags=re.M) and "<details>" not in pane
            run("git", "tag", draft_tag)
            run("git", "commit", "--allow-empty", "-m", "Later maintenance")
            later = notes["render_preview"](repo, "oneplus6-preview-13-1", "HEAD", tags+[draft_tag])
            assert "Make Tuxphone your own" not in later and "Dein Tuxphone wird persönlicher" not in later
            assert "This preview includes the available updates" in later
            assert "Later maintenance" in later
        finally:
            os.chdir(here)


if __name__ == "__main__":
    test_notes()
