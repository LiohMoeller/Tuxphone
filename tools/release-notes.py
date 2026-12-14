"""Build installer-compatible notes from published Preview tags and Git history."""
import json
import os
import re
import subprocess
import sys
import textwrap


def run(*args, data=None):
    return subprocess.run(args, input=data, text=True, check=True,
                          stdout=subprocess.PIPE).stdout


def version(tag):
    match = re.fullmatch(r"oneplus6-preview-(\d+)-(\d+)", tag)
    return tuple(map(int, match.groups())) if match else None


def published(repo):
    lines = run("gh", "api", f"repos/{repo}/releases?per_page=100", "--paginate",
                "--jq", ".[] | select(.draft == false) | .tag_name")
    return sorted(filter(version, lines.splitlines()), key=version)


def render(repo, tag, head, tags):
    previous = max((t for t in tags if version(t) < version(tag)),
                   key=version, default=None)
    span = f"{previous}..{head}" if previous else head
    fmt = "%h%x00%s%x00%(trailers:key=Release-DE,valueonly,separator=%x20)%x00%(trailers:key=Release-EN,valueonly,separator=%x20)"
    history = run("git", "log", "-z", "--no-merges", "--format=" + fmt, span)
    fields = iter(history.removesuffix("\0").split("\0") if history else [])
    rows = []
    for sha, subject, de, en in zip(fields, fields, fields, fields, strict=True):
        subject = re.sub(r"\[(skip ci|ci skip)\]", "", subject, flags=re.I).strip()
        rows.append((sha, de.strip() or subject, en.strip() or subject))

    url = f"https://github.com/{repo}"
    link = f"{url}/compare/{previous}...{tag}" if previous else f"{url}/commits/{tag}"
    for count in range(min(len(rows), 150), -1, -1):
        sections = [f"[GitHub · {previous or 'Git'} → {tag}]({link})"]
        for index, language, title, notes, warning, empty, more in [
            (1, "Deutsch", "Änderungen", "Hinweise",
             "Preview. Sichere deine Daten vor dem Flashen. Prüfe die SHA-256-Prüfsummen und folge der Installationsanleitung im README. Das QEMU-Image ist nur für QEMU bestimmt.",
             "Keine neuen Commits.", "Weitere Commits auf GitHub"),
            (2, "English", "Changes", "Notes",
             "Preview. Back up your data before flashing. Verify the SHA-256 checksums and follow the installation instructions in the README. Use the QEMU image only in QEMU.",
             "No new commits.", "More commits on GitHub"),
        ]:
            bullets = [f"- {' '.join(row[index].split())} ({row[0]})"
                       for row in rows[:count]]
            if len(rows) > count:
                bullets.append(f"- {more} ({len(rows) - count})")
            changes = "\n".join(bullets) or "- " + empty
            sections.append(f"## {language}\n\n### {title}\n\n{changes}\n\n### {notes}\n\n{warning}")
        body = "\n\n".join(sections)
        if len(body.encode()) < 120000:
            return body


def refresh(repo, tag, tags):
    if tag not in tags or tag == tags[0]:
        return
    source = run("git", "show", f"{tag}:.github/workflows/preview.yml")
    marker = 'cat >"$RUNNER_TEMP/release-notes.md" <<\'NOTES\'\n'
    if marker not in source:
        return
    old = textwrap.dedent(source.split(marker, 1)[1].split("\n          NOTES\n", 1)[0])
    body = render(repo, tag, tag, tags)
    endpoint = f"repos/{repo}/releases"
    release = json.loads(run("gh", "api", f"{endpoint}/tags/{tag}"))
    if release["draft"] or (release["body"] or "").replace("\r\n", "\n").strip() != old.strip():
        print("Preserving existing notes for", tag)
        return
    path = f"{endpoint}/{release['id']}"
    run("gh", "api", "--method", "PATCH", path, "--input", "-",
        data=json.dumps({"body": body}))
    saved = json.loads(run("gh", "api", path))
    if saved["body"].replace("\r\n", "\n").strip() != body.strip():
        raise RuntimeError("Release verification failed")
    print("Verified", tag, body)


if __name__ == "__main__":
    repository = os.environ["GITHUB_REPOSITORY"]
    releases = published(repository)
    if sys.argv[1] == "--refresh":
        for target in releases:
            if target in sys.argv[2:] or str(version(target)[0]) in sys.argv[2:]:
                refresh(repository, target, releases)
    else:
        print(render(repository, sys.argv[1], sys.argv[2], releases))
