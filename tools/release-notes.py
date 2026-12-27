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
LANGUAGES = ("de", "en", "fr", "it", "es", "nl", "pt", "ja")
NOTE_DIR = "tools/release-notes.d/"


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate release-note key: {key}")
        result[key] = value
    return result


def entry_at(head, path):
    entry = json.loads(run("git", "show", f"{head}:{path}"),
                       object_pairs_hook=_unique_pairs)
    if not isinstance(entry, dict):
        raise ValueError(f"Invalid release notes in {path}")
    if set(entry) == {"technical_only", "paths"}:
        reason, paths = entry["technical_only"], entry["paths"]
        if not isinstance(reason, str) or len(reason.strip()) < 20 or "\n" in reason:
            raise ValueError(f"Give a specific technical-only reason in {path}")
        if (not isinstance(paths, list) or not paths or
                any(not isinstance(p, str) or not p for p in paths) or
                sorted(set(paths)) != sorted(paths)):
            raise ValueError(f"List the exact technical-only system paths in {path}")
        return entry
    if set(entry) != set(LANGUAGES):
        raise ValueError(f"Incomplete translations in {path}")
    for lang in LANGUAGES:
        lines = entry[lang]
        if not isinstance(lines, list) or not lines or any(
                not isinstance(line, str) or not line.strip() or "\n" in line or "\r" in line for line in lines):
            raise ValueError(f"Invalid {lang} release notes in {path}")
    if len({len(entry[lang]) for lang in LANGUAGES}) != 1:
        raise ValueError(f"Mismatched translated release-note bullets in {path}")
    return entry


def changed_paths(previous, head, *extra):
    return [p for p in run("git", "diff", "--no-renames", "--name-only", "-z",
                           *extra, previous, head).split("\0") if p]


def note_path(path):
    return bool(re.fullmatch(r"tools/release-notes\.d/[A-Za-z0-9_.-]+\.json", path))


def new_entries(previous, head):
    if previous:
        changed = changed_paths(previous, head)
        invalid = [p for p in changed if p.startswith(NOTE_DIR) and p.endswith(".json") and not note_path(p)]
        if invalid:
            raise ValueError("Invalid release note fragment name: " + ", ".join(invalid))
        altered = [p for p in changed_paths(previous, head, "--diff-filter=MDRCTUXB")
                   if note_path(p)]
        if altered:
            raise ValueError("Previously committed release notes are immutable: " + ", ".join(altered))
        paths = changed_paths(previous, head, "--diff-filter=A")
    else:
        paths = run("git", "ls-tree", "-r", "--name-only", head, "--", NOTE_DIR).splitlines()
    return [(path, entry_at(head, path)) for path in sorted(paths) if note_path(path)]


def affected_system_paths(previous, head):
    paths = []
    for path in changed_paths(previous, head):
        if (path.startswith(("mobile/test_", "ota/test_")) or
                path.startswith(("mobile/tests/", "ota/tests/"))):
            continue
        if (path.startswith(("mobile/", "ota/")) or path in {
                "prepare.sh", "build.sh", "channel.sh", "devices.tsv",
                "ci/sysupdated", "ci/sid-index", "tools/build-update-app.sh"}):
            paths.append(path)
    # The signed upstream recipe adoption changes one tested pin, independently
    # of user-facing work. Recognize only that exact one-line metadata change.
    if "prepare.sh" in paths:
        old = run("git", "show", f"{previous}:prepare.sh")
        new = run("git", "show", f"{head}:prepare.sh")
        pattern = r"^pin=[0-9a-f]{40}$"
        if (len(re.findall(pattern, old, re.M)) == len(re.findall(pattern, new, re.M)) == 1
                and re.sub(pattern, "pin=TESTED", old, flags=re.M) ==
                    re.sub(pattern, "pin=TESTED", new, flags=re.M)):
            paths.remove("prepare.sh")
    return sorted(paths)


def check_range(previous, head):
    entries = new_entries(previous, head)
    relevant = affected_system_paths(previous, head)
    explanations = [(path, entry) for path, entry in entries if "technical_only" in entry]
    notes = [entry for _, entry in entries if "technical_only" not in entry]
    if explanations:
        if notes or len(explanations) != 1 or not relevant:
            raise ValueError("Use either actual translated notes or one exact technical-only classification")
        path, entry = explanations[0]
        if sorted(entry["paths"]) != relevant:
            raise ValueError(f"Technical-only classification must cover exactly {relevant}: {path}")
        print(f"Technical-only review: {entry['technical_only']} ({', '.join(relevant)})",
              file=sys.stderr)
    elif relevant and not notes:
        raise ValueError("Missing eight-language release notes or reviewed technical-only classification for: "
                         + ", ".join(relevant))


def check_release(previous, head):
    if not previous:
        return
    run("git", "merge-base", "--is-ancestor", previous, head)
    # Each first-parent change on main must have been reviewed. A note from
    # another PR cannot cover a missing fragment in a later direct push.
    for commit in run("git", "rev-list", "--first-parent", "--reverse",
                      f"{previous}..{head}").splitlines():
        check_range(commit + "^", commit)
    # Reject fragment edits/deletions across the complete exact release interval.
    new_entries(previous, head)


def user_changes(previous, head):
    combined = {lang: [] for lang in LANGUAGES}
    for _, entry in new_entries(previous, head):
        if "technical_only" not in entry:
            for lang in LANGUAGES:
                combined[lang].extend(entry[lang])
    return combined


def render_preview(repo, tag, head, tags):
    previous = max((t for t in tags if version(t) < version(tag)),
                   key=version, default=None)
    data = json.loads(run("git", "show", f"{head}:tools/release-notes-text.json"))
    if tuple(data) != LANGUAGES or any(len(row) != 7 for row in data.values()):
        raise ValueError("Incomplete public release-note language templates")
    check_release(previous, head)
    changes = user_changes(previous, head)
    # German and English come first, followed by the remaining six locales.
    # Installer alpha.25 recognizes every heading independently; earlier
    # published notes are left intact for the legacy binary's two-language parser.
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
    if sys.argv[1] == "--check-range":
        check_range(sys.argv[2], sys.argv[3])
        sys.exit(0)
    repository = os.environ["GITHUB_REPOSITORY"]
    releases = published(repository)
    if sys.argv[1] == "--check-release":
        if not releases:
            raise ValueError("No preceding public Preview tag available")
        check_release(releases[-1], sys.argv[2])
    elif sys.argv[1] == "--refresh":
        for target in releases:
            if target in sys.argv[2:] or str(version(target)[0]) in sys.argv[2:]:
                refresh(repository, target, releases)
    else:
        print(render_preview(repository, sys.argv[1], sys.argv[2], releases))
