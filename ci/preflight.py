"""Check tracked Python and shell source before running expensive image jobs."""
from pathlib import Path
import subprocess

paths = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
for raw in paths:
    if not raw:
        continue
    path = Path(raw.decode())
    if not path.is_file():
        continue
    suffix = path.suffix
    if suffix in (".py", ".sh", ".chroot") or suffix == "":
        contents = path.read_bytes()
        first = contents.splitlines()[0] if contents else b""
        if suffix == ".py" or (first.startswith(b"#!") and b"python" in first):
            compile(contents, str(path), "exec")
        elif suffix in (".sh", ".chroot") or (
            first.startswith(b"#!") and (b"/sh" in first or b"bash" in first)
        ):
            shell = "sh" if first == b"#!/bin/sh" else "bash"
            subprocess.run([shell, "-n", str(path)], check=True)
print("Tracked Python and shell syntax: PASS")
