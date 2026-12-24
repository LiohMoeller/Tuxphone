"""Build installer-compatible notes from published Preview tags and Git history."""
import hashlib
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
    fmt = "%h%x00%s%x00%(trailers:key=Release-EN,valueonly,separator=%x20)"
    history = run("git", "log", "-z", "--no-merges", "--format=" + fmt, span)
    fields = iter(history.removesuffix("\0").split("\0") if history else [])
    rows = []
    for sha, subject, en in zip( fields, fields, fields, strict=True):
        subject = re.sub(r"\[(skip ci|ci skip)\]", "", subject, flags=re.I).strip()
        rows.append((sha, " ".join((en.strip() or subject).split())))

    url = f"https://github.com/{repo}"
    link = f"{url}/compare/{previous}...{tag}" if previous else f"{url}/commits/{tag}"
    for count in range(min(len(rows), 150), -1, -1):
        bullets = [f"- {title} ({sha})" for sha, title in rows[:count]]
        if len(rows) > count:
            bullets.append(f"- More commits on GitHub ({len(rows) - count})")
        changes = "\n".join(bullets) or "- No new commits."
        body = (f"[GitHub · {previous or 'Git'} → {tag}]({link})\n\n"
                f"### Changes\n\n{changes}\n\n### Notes\n\n"
                "This is a preview. Back up your data before flashing. "
                "Installing Tuxphone will erase all data on your phone.")
        if len(body.encode()) < 120000:
            return body



# The public notes are written for people, not as a list of commit messages.
# Keep the old render() for the narrowly scoped legacy refresh workflow.
LANGUAGES = ("fr", "it", "es", "nl", "pt", "ja", "de", "en")
NOTE_DIR = "tools/release-notes.d/"


def user_changes(previous, head):
    if previous:
        paths = run("git", "diff", "--name-only", "--diff-filter=A",
                    previous, head, "--", NOTE_DIR)
    else:
        paths = run("git", "ls-tree", "-r", "--name-only", head, "--", NOTE_DIR)
    combined = {lang: [] for lang in LANGUAGES}
    for path in sorted(paths.splitlines()):
        if not re.fullmatch(r"tools/release-notes\.d/[A-Za-z0-9_.-]+\.json", path):
            continue
        entry = json.loads(run("git", "show", f"{head}:{path}"))
        if set(entry) != set(LANGUAGES):
            raise ValueError(f"Incomplete translations in {path}")
        for lang in LANGUAGES:
            lines = entry[lang]
            if not isinstance(lines, list) or not lines or any(
                    not isinstance(line, str) or not line.strip() or "\n" in line
                    for line in lines):
                raise ValueError(f"Invalid {lang} release notes in {path}")
            combined[lang].extend(lines)
    return combined


def render_preview(repo, tag, head, tags):
    previous = max((t for t in tags if version(t) < version(tag)),
                   key=version, default=None)
    data = json.loads(run("git", "show", f"{head}:tools/release-notes-text.json"))
    if tuple(data) != LANGUAGES or any(len(row) != 7 for row in data.values()):
        raise ValueError("Incomplete public release-note language templates")
    changes = user_changes(previous, head)
    # Preserve the German and English headings the existing installer parses.
    # Place other languages and technical details before those two sections,
    # so older installers never display an unrelated language in their pane.
    sections = []
    for lang in LANGUAGES:
        title, heading, update, fallback, ota, flash, thanks = data[lang]
        details = "\n".join(f"- {line}" for line in changes[lang]) or fallback
        sections.append(f"## {title}\n\n### {heading}\n\n{details}\n\n"
                        f"### {update}\n\n{ota}\n\n{flash}\n\n{thanks}")
    human = "\n\n".join(sections)
    raw = render(repo, tag, head, tags)
    link, tail = raw.split("\n\n### Changes\n\n", 1)
    technical = tail.split("\n\n### Notes\n\n", 1)[0].splitlines()
    # GitHub has a body-size limit. Always preserve the human sections and
    # the compare link; trim only the optional commit list if necessary.
    navigation = " · ".join(f"[{data[lang][0]}](#{data[lang][0].lower().replace(' ', '-').replace('(', '').replace(')', '')})" for lang in LANGUAGES)
    prefix = navigation + "\n\n" + link + "\n\n<details>\n<summary>Technical changes · Git history</summary>\n\n"
    suffix = "\n\n</details>\n\n" + human
    while technical and len((prefix + "\n".join(technical) + suffix).encode()) >= 120000:
        technical.pop()
    body = prefix + "\n".join(technical) + suffix
    if len(body.encode()) >= 120000:
        raise ValueError("Public release notes exceed maximum body size")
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
    current = (release["body"] or "").replace("\r\n", "\n").strip()
    # Only replace the exact bilingual description previously generated for 76.2.
    generated = (tag == "oneplus6-preview-76-2" and
                 hashlib.sha256(current.encode()).hexdigest() ==
                 "b7e2ad6b52ebb2db91b648aa74419f235e5db89d3644951ad9c57b637bfb5b8a")
    if release["draft"] or (current != old.strip() and not generated):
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
        print(render_preview(repository, sys.argv[1], sys.argv[2], releases))
