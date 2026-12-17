#!/usr/bin/python3 -I
"""Read-only predicate for the passwordless forward-update Polkit rule."""
import re
import sys
from pathlib import Path

VERSION = re.compile(r"[0-9]{14}", re.ASCII)

def allowed(candidate, os_release):
    entries = re.findall(r'^IMAGE_VERSION=(?:"([0-9]{14})"|([0-9]{14}))$', os_release, re.M)
    if len(entries) != 1 or VERSION.fullmatch(candidate) is None:
        return False
    installed = entries[0][0] or entries[0][1]
    return candidate > installed

if __name__ == "__main__":
    # /usr is verified and immutable. Do not trust user configuration or env.
    try:
        if len(sys.argv) == 2 and allowed(sys.argv[1], Path("/usr/lib/os-release").read_text()):
            print("allow")
    except (OSError, UnicodeError):
        pass
