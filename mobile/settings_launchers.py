#!/usr/bin/env python3
"""Hide only canonical desktop System Settings launchers in the immutable build."""
from pathlib import Path
import stat
import sys

DESKTOP_IDS = frozenset({
    "systemsettings.desktop", "kdesystemsettings.desktop", "systemsettings6.desktop",
    "org.kde.systemsettings.desktop", "org.kde.systemsettings6.desktop",
})
MOBILE_ID = "org.kde.mobile.plasmasettings.desktop"


def entry(text: str) -> dict[str, str]:
    result = {}
    active = False
    for line in text.splitlines():
        if line.startswith("["):
            if active:
                break
            active = line.strip() == "[Desktop Entry]"
        elif active:
            key, sep, value = line.partition("=")
            if sep:
                result[key] = value
    return result


def hidden(text: str) -> str:
    """Preserve the package-provided file except Hidden in its primary group."""
    lines = text.splitlines(keepends=True)
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == "[Desktop Entry]")
    except StopIteration:
        raise ValueError("Desktop entry has no primary group")
    stop = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    fields = entry(text)
    if fields.get("Hidden") == "true":
        return text
    if fields.get("Type") != "Application" or not fields.get("Name") or not fields.get("Exec"):
        raise ValueError("Invalid canonical System Settings launcher")
    positions = [i for i in range(start + 1, stop) if lines[i].startswith("Hidden=")]
    if len(positions) > 1:
        raise ValueError("Duplicate primary Hidden entries")
    if positions:
        i = positions[0]
        newline = "\r\n" if lines[i].endswith("\r\n") else "\n" if lines[i].endswith("\n") else ""
        lines[i] = "Hidden=true" + newline
    else:
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        if not lines[start].endswith("\n"):
            lines[start] += newline
        lines.insert(start + 1, "Hidden=true" + newline)
    return "".join(lines)


def install_hidden(source: Path) -> list[str]:
    """Edit canonical package entries in the image tree only; no user path."""
    source = source.resolve()
    found = []
    for name in sorted(DESKTOP_IDS):
        path = source / name
        if not path.exists() and not path.is_symlink():
            continue
        target = path.resolve(strict=True)
        # Do not follow a link out of the canonical desktop-entry directory or
        # into a mobile KCM. The package may alias its own desktop launchers.
        if target.parent != source or target.name not in DESKTOP_IDS or not stat.S_ISREG(target.stat().st_mode):
            raise ValueError(f"Unexpected canonical desktop launcher: {path}")
        original = target.read_bytes().decode("utf-8")
        updated = hidden(original)
        if updated != original:
            target.write_bytes(updated.encode("utf-8"))
        found.append(name)
    if not found:
        raise ValueError("Could not find a canonical desktop System Settings launcher")
    return found


if __name__ == "__main__":
    if sys.argv[1:] != ["install"]:
        raise SystemExit("Expected install")
    print("Desktop System Settings hidden in immutable image:",
          ", ".join(install_hidden(Path("/usr/share/applications"))))
