#!/usr/bin/python3 -I
"""Read-only predicate for the passwordless forward-update Polkit rule."""
import re
import pwd
import subprocess
import sys
from pathlib import Path

VERSION = re.compile(r"[0-9]{14}", re.ASCII)

def allowed(candidate, os_release):
    entries = re.findall(r'^IMAGE_VERSION=(?:"([0-9]{14})"|([0-9]{14}))$', os_release, re.M)
    if len(entries) != 1 or VERSION.fullmatch(candidate) is None:
        return False
    installed = entries[0][0] or entries[0][1]
    return candidate > installed

def local_owner(pid, owner_uid, read, query):
    """Only the owner's user-manager processes with a local active seat.

    User-managed services do not necessarily have their own logind session.
    A remote login scope, another user's process, or a logged-out owner never
    matches. Use kernel-maintained cgroups and logind, not caller environment.
    """
    if re.fullmatch(r"[1-9][0-9]{0,9}", pid) is None:
        return False
    try:
        uidline = next(line for line in read(f"/proc/{pid}/status").splitlines()
                       if line.startswith("Uid:"))
        if uidline.split()[1:5] != [str(owner_uid)] * 4:
            return False
        prefix = f"0::/user.slice/user-{owner_uid}.slice/user@{owner_uid}.service/"
        if not any(line.startswith(prefix) for line in read(f"/proc/{pid}/cgroup").splitlines()):
            return False
        session = query("show-seat", "seat0", "--property=ActiveSession", "--value").strip()
        if re.fullmatch(r"[A-Za-z0-9_-]+", session) is None:
            return False
        properties = dict(line.split("=", 1) for line in query(
            "show-session", session, "--property=User", "--property=Active",
            "--property=Remote", "--property=Class", "--property=Seat").splitlines())
        return properties == {"User": str(owner_uid), "Active": "yes",
                              "Remote": "no", "Class": "user", "Seat": "seat0"}
    except (OSError, UnicodeError, StopIteration, ValueError, KeyError, subprocess.SubprocessError):
        return False


def loginctl(*args):
    return subprocess.run(["/usr/bin/loginctl", *args], check=True, timeout=3,
                          capture_output=True, text=True).stdout


if __name__ == "__main__":
    # /usr is verified and immutable. Do not trust user configuration or env.
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--local-owner":
            if local_owner(sys.argv[2], pwd.getpwnam("user").pw_uid,
                           lambda path: Path(path).read_text(), loginctl):
                print("allow")
        elif len(sys.argv) == 2 and allowed(sys.argv[1], Path("/usr/lib/os-release").read_text()):
            print("allow")
    except (OSError, UnicodeError, KeyError):
        pass
