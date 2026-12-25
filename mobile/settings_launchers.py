#!/usr/bin/env python3
"""Phone-only XDG application menu visibility, without removing KDE packages."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile

# Debian ships systemsettings.desktop and kdesystemsettings.desktop today.
# Keep known upstream aliases covered if the package changes its filenames.
DESKTOP_IDS = frozenset({
    "systemsettings.desktop", "kdesystemsettings.desktop", "systemsettings6.desktop",
    "org.kde.systemsettings.desktop", "org.kde.systemsettings6.desktop",
})
DESKTOP_COMMANDS = frozenset({"systemsettings", "systemsettings6", "kdesystemsettings"})
MOBILE_ID = "org.kde.mobile.plasmasettings.desktop"


def entry(text: str) -> dict[str, str]:
    """Only read the desktop-entry group; actions may have different Exec."""
    result: dict[str, str] = {}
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


def is_desktop_launcher(name: str, text: str) -> bool:
    if name == MOBILE_ID:
        return False
    if name in DESKTOP_IDS:
        return True
    # Never match individual KCMs that call systemsettings with a module,
    # or TryExec alone. Only the desktop application's own invocation.
    try:
        args = shlex.split(entry(text).get("Exec", ""))
    except ValueError:
        return False
    return bool(args and Path(args[0]).name in DESKTOP_COMMANDS
                and all(arg in {"%f", "%F", "%u", "%U"} for arg in args[1:]))


def no_display(text: str, *, valid_override: bool = False) -> str:
    """Retain all metadata, translations and actions; change menu visibility only."""
    lines = text.splitlines(keepends=True)
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == "[Desktop Entry]")
    except StopIteration:
        raise ValueError("Desktop entry has no primary group")
    stop = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    found = False
    for i in range(start + 1, stop):
        if lines[i].startswith("NoDisplay="):
            found = True
            lines[i] = "NoDisplay=true\n"
        if valid_override and lines[i].startswith("Hidden="):
            # KService 6.32 discards Hidden entries before replacing their
            # lower-priority counterparts; ensure the override stays valid.
            lines[i] = "Hidden=false\n"
    if not found:
        if not lines[start].endswith(("\n", "\r")):
            lines[start] += "\n"
        lines.insert(start + 1, "NoDisplay=true\n")
    return "".join(lines)


def install_overrides(source: Path, destination: Path) -> list[str]:
    """Ship valid, complete NoDisplay overrides in immutable XDG_DATA_DIRS."""
    destination.mkdir(parents=True, exist_ok=True)
    masked = []
    for desktop in sorted(source.glob("*.desktop")):
        text = desktop.read_text(encoding="utf-8")
        if is_desktop_launcher(desktop.name, text):
            fields = entry(text)
            if fields.get("Type") != "Application" or not fields.get("Exec") or not fields.get("Name"):
                # The desktop package may also provide a deliberately hidden
                # alias; it is already hidden and must not become visible.
                if fields.get("Hidden") == "true":
                    continue
                raise ValueError(f"Invalid upstream launcher: {desktop.name}")
            result = no_display(text, valid_override=True)
            (destination / desktop.name).write_text(result, encoding="utf-8")
            masked.append(desktop.name)
    if not masked:
        raise ValueError("Could not find the desktop System Settings launcher")
    return masked


def atomic_write(path: Path, text: str, mode: int) -> None:
    # Write only this launcher; never follow a symlink or modify its target.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".tuxphone-settings-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def migrate_user_overrides(applications: Path) -> bool:
    """Repair only existing desktop Settings launchers in the user's XDG home."""
    changed = False
    for path in sorted(applications.glob("**/*.desktop")):
        try:
            # Do not rewrite arbitrary link targets. A launcher link is
            # preserved as a backup if it must be replaced by a private copy.
            link = path.is_symlink()
            text = path.read_text(encoding="utf-8")
            values = entry(text)
            if not is_desktop_launcher(path.name, text):
                continue
            if values.get("NoDisplay") == "true" or values.get("Hidden") == "true":
                continue
            if link:
                backup = path.with_name(path.name + ".tuxphone-original")
                if not backup.exists() and not backup.is_symlink():
                    backup.symlink_to(os.readlink(path))
                elif not backup.is_symlink() or os.readlink(backup) != os.readlink(path):
                    raise OSError(f"Cannot preserve existing launcher link {path.name}")
                mode = 0o644
            else:
                mode = stat.S_IMODE(path.stat().st_mode)
            atomic_write(path, no_display(text), mode)
            print("Hid existing desktop Settings launcher:", path.name, flush=True)
            changed = True
        except (OSError, UnicodeError, ValueError) as exc:
            # A broken or unrelated launcher must not prevent phone login.
            print(f"Settings launcher migration: {path.name}: {exc}", file=sys.stderr)
    return changed


def session() -> None:
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
    changed = migrate_user_overrides(data / "applications")
    # A new immutable image can retain older KSycoca caches in encrypted home.
    # Read all entries once per image and after a conflicting user override;
    # normal subsequent logins keep KDE's own incremental cache handling.
    marker = cache / "tuxphone/settings-menu-v2"
    fingerprint = hashlib.sha256(Path("/usr/lib/os-release").read_bytes()
                                 + os.environ.get("XDG_DATA_DIRS", "").encode()).hexdigest()
    if changed or not marker.is_file() or marker.read_text() != fingerprint:
        subprocess.run(["kbuildsycoca6", "--noincremental"], check=True)
        marker.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(marker, fingerprint, 0o600)
        print("Rebuilt KDE application menu for the installed image", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["install"]:
        masked = install_overrides(Path("/usr/share/applications"),
                                   Path("/usr/lib/tuxphone/desktop-data/applications"))
        print("Hidden desktop System Settings launchers with valid NoDisplay entries:", ", ".join(masked))
    elif sys.argv[1:] == ["session"]:
        session()
    else:
        raise SystemExit("Usage: settings_launchers.py install|session")
