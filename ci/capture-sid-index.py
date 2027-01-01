#!/usr/bin/python3
"""Capture the signed Debian Sid indexes mkosi actually used for image installation."""
import hashlib
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
import os
import re
import subprocess
from tempfile import TemporaryDirectory

COMPONENTS = ("main", "contrib", "non-free-firmware")
BASE = "deb.debian.org_debian_dists_sid_"
KEYRING = "/usr/share/keyrings/debian-archive-keyring.gpg"
SUFFIXES = ("", ".lz4", ".xz", ".gz", ".zst", ".bz2")

def release_hashes(cleartext, now):
    fields = {}
    sha256 = {}
    in_hashes = False
    for line in cleartext.splitlines():
        if line[:1].isspace():
            if in_hashes:
                digest, size, path = line.split()
                if not re.fullmatch(r"[a-f0-9]{64}", digest) or not size.isdecimal() or path in sha256:
                    raise ValueError("Invalid signed Release SHA256 entry")
                sha256[path] = (digest, int(size))
            continue
        key, sep, value = line.partition(":")
        if not sep or key in fields:
            raise ValueError("Malformed signed Debian Release")
        fields[key] = value.strip()
        in_hashes = key == "SHA256"
    if (fields.get("Origin"), fields.get("Suite"), fields.get("Codename")) != ("Debian", "unstable", "sid"):
        raise ValueError("Not an official Debian Sid Release")
    date = parsedate_to_datetime(fields["Date"])
    expiry = parsedate_to_datetime(fields["Valid-Until"])
    if not date <= now + timedelta(minutes=10) or not date < expiry or not now < expiry:
        raise ValueError("Debian Sid Release is expired or not yet valid")
    return sha256

def package_rows(data, expected, arch):
    digest, size = expected
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Package index does not match signed Debian Release SHA256/size")
    rows = set()
    for stanza in data.decode("utf-8").split("\n\n"):
        if not stanza.strip():
            continue
        fields = {}
        for line in stanza.splitlines():
            if line[:1].isspace():
                continue
            name, sep, value = line.partition(":")
            if not sep:
                raise ValueError("Malformed authenticated Debian package stanza")
            if name in ("Package", "Version", "Architecture"):
                if name in fields:
                    raise ValueError("Duplicate authenticated Debian package field")
                fields[name] = value.strip()
        pkg, ver, package_arch = (fields[k] for k in ("Package", "Version", "Architecture"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", pkg) or not re.fullmatch(r"\S+", ver) or package_arch not in (arch, "all"):
            raise ValueError("Unexpected authenticated Debian package tuple")
        rows.add((pkg, ver, package_arch))
    if not rows:
        raise ValueError("Empty authenticated Debian package index")
    return rows

def capture(lists, arch, now):
    if not re.fullmatch(r"[a-z0-9]+", arch):
        raise ValueError("Invalid Debian architecture")
    release = lists / (BASE + "InRelease")
    if not release.is_file() or release.is_symlink():
        raise ValueError("Missing actual mkosi Sid InRelease")
    # The actual mkosi Forky tools image uses APT's Sequoia verifier (sqv),
    # not the builder container's gpgv. Require a successful signature check
    # with the Debian archive keyring before reading the authenticated output.
    # Use a separate output file: sqv can also print signer fingerprints.
    with TemporaryDirectory() as temporary:
        verified = Path(temporary) / "InRelease.verified"
        subprocess.run(["sqv", "--keyring", KEYRING, "--output", str(verified),
                        "--cleartext", str(release)], check=True)
        hashes = release_hashes(verified.read_text(encoding="utf-8"), now)
    result = set()
    for component in COMPONENTS:
        name = f"{component}/binary-{arch}/Packages"
        stem = BASE + name.replace("/", "_")
        candidates = [lists / (stem + s) for s in SUFFIXES
                      if (lists / (stem + s)).is_file()]
        if len(candidates) != 1 or candidates[0].is_symlink():
            raise ValueError(f"Missing or ambiguous actual mkosi Debian list: {name}")
        # APT may locally recompress indexes. Verify the uncompressed bytes,
        # whose digest and size are covered by the signed Release.
        data = subprocess.check_output(["/usr/lib/apt/apt-helper", "cat-file", str(candidates[0])])
        result.update(package_rows(data, hashes[name], arch))
    return result

if __name__ == "__main__":
    root = Path(os.environ["BUILDROOT"])
    if root != Path("/buildroot"):
        raise ValueError("Requires mkosi offline image root")
    dest = root / "usr/lib/tuxphone/sid-index"
    if not dest.is_file() or dest.is_symlink():
        raise ValueError("Missing original build audit index")
    rows = capture(Path("/var/lib/apt/lists"), os.environ["DISTRIBUTION_ARCHITECTURE"], datetime.now(timezone.utc))
    temporary = dest.with_suffix(".verified")
    with temporary.open("x", encoding="utf-8") as output:
        for row in sorted(rows):
            output.write(" ".join(row) + "\n")
    os.replace(temporary, dest)
    print("Verified exact mkosi Debian Sid package index:", len(rows), "tuples")
