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
    # Let APT interpret both one-line and deb822 entries, including disabled ones.
    # mkosi configures sid-debug. No debug package is accepted by the Sid index.
    roots = tuple(f"{proto}://deb.debian.org/{archive}/dists/{suite}/"
                  for proto in ("https", "http")
                  for archive, suite in (("debian", "sid"), ("debian-debug", "sid-debug")))
    targets = read(["apt-get", "indextargets", "--no-release-info", "--format", "$(URI)"])
    for uri in targets.splitlines():
        if not uri.startswith(roots):
            raise SystemExit("Unexpected APT index: " + uri)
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
    report = read(["dpkg", "--audit"]).strip()
    if report:
        raise SystemExit("Incomplete dpkg transaction: " + report)
    subprocess.run(["apt-get", "-s", "check"], check=True, stdout=sys.stderr)
    for exe in ("/usr/bin/updatectl", "/usr/lib/systemd/systemd-sysupdated",
                "/usr/lib/systemd/systemd-sysupdate", "/usr/lib/systemd/systemd-pull"):
        subprocess.run([exe, "--version"], check=True, stdout=sys.stderr)
