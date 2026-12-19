#!/usr/bin/python3
"""Compare the installed dpkg database with a fresh authenticated Sid index."""
import fnmatch
import subprocess
import sys
from pathlib import Path


def read(cmd):
    return subprocess.check_output(cmd, text=True)


def audit(index, installed, allowed):
    sid = {tuple(line.split()) for line in index}
    versions = set()
    bad = []
    for line in installed:
        if not line.startswith("installed "):
            continue
        state, pkg, version, arch, source, srcver = line.split()
        if source == "systemd":
            versions.add(srcver)
        if (pkg, version, arch) in sid:
            origin = "sid-match"
        elif source != "systemd" and any(fnmatch.fnmatchcase(pkg, pat) for pat in allowed):
            origin = "exception"
        else:
            origin = "unknown"
            bad.append(pkg)
        print(pkg, version, arch, source, srcver, origin, sep="\t")
    if bad or len(versions) != 1:
        raise SystemExit(f"Unexpected packages: {bad}, systemd source versions: {versions}")


if __name__ == "__main__":
    index, policy = map(Path, sys.argv[1:])
    for path in [Path("/etc/apt/sources.list"), *Path("/etc/apt/sources.list.d").glob("*")]:
        if path.suffix not in (".list", ".sources") or not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.split("#")[0].strip()
            if line.startswith(("deb ", "deb-src ", "URIs:", "Suites:")):
                fields = line.split()
                if not line.startswith("Suites:") and not any(
                    u.rstrip("/") in ("http://deb.debian.org/debian", "https://deb.debian.org/debian")
                    for u in fields
                ):
                    raise SystemExit(f"Unexpected APT mirror: {line}")
                if not line.startswith("URIs:") and "sid" not in fields:
                    raise SystemExit(f"Unexpected APT suite: {line}")
    allowed = []
    for row in policy.read_text().splitlines():
        if not row or row.startswith("#"):
            continue
        names, url, reason, removal = row.split("|")
        if not url.startswith("https://") or not reason or not removal or "*" in names.split():
            raise SystemExit("Invalid exception: " + row)
        allowed.extend(names.split())
    fmt = " ".join("${" + f + "}" for f in
                   ("db:Status-Status", "Package", "Version", "Architecture",
                    "source:Package", "source:Version"))
    rows = read(["dpkg-query", "-W", "-f=" + fmt + "\\n"])
    audit(index.read_text().splitlines(), rows.splitlines(), allowed)
    if read(["dpkg", "--audit"]).strip():
        raise SystemExit("Incomplete dpkg transaction")
    subprocess.run(["apt-get", "-s", "check"], check=True, stdout=sys.stderr)
    for exe in ("/usr/bin/updatectl", "/usr/lib/systemd/systemd-sysupdated",
                "/usr/lib/systemd/systemd-sysupdate", "/usr/lib/systemd/systemd-pull"):
        subprocess.run([exe, "--version"], check=True, stdout=sys.stderr)
