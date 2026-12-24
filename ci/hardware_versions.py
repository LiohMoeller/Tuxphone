"""Compare actual signed-image hardware packages to the current signed Bengal archive.

Only used to decide whether to build; the image's normal signature, package,
boot and release checks still run. Missing evidence must never cause a skipped build.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SOCS = ("sdm845", "sdm670", "sc7280")
SHARED = ("bengalos-firmware-qcom", "droid-juicer")


def kernel_pattern(soc):
    return re.compile(r"linux-image-[A-Za-z0-9.+~_-]+-" + soc + r"\+")


def add_platform(packages, soc):
    kernels = [name for name in packages if kernel_pattern(soc).fullmatch(name)]
    if len(kernels) != 1:
        raise ValueError(f"{soc}: expected one exact kernel package, got {kernels}")
    names = (*SHARED, f"bengalos-kernel-{soc}", kernels[0])
    result = {name: packages[name] for name in names}
    if any(not v or re.search(r"\s", v) for v in result.values()):
        raise ValueError(f"{soc}: incomplete package versions")
    return result


def installed(paths):
    result = {}
    for soc, path in zip(SOCS, paths, strict=True):
        packages = {}
        for line in Path(path).read_text().splitlines():
            fields = line.split()
            if len(fields) == 2:
                name, version = fields
                if name in packages and packages[name] != version:
                    raise ValueError(f"{soc}: conflicting versions of {name}")
                packages[name] = version
        result[soc] = add_platform(packages, soc)
    return result


def candidate(source):
    # Use the same upstream archive signing key, suite and components as the
    # recipe. Only the known URI is switched to HTTPS for this read-only probe.
    original = Path(source).read_text()
    if not re.search(r"^URIs: https?://deb\.phosh\.mobi/nightly/\s*$", original, re.M):
        raise ValueError("Unexpected Bengal archive")
    if not re.search(r"^Signed-By:\s*\n\s+-----BEGIN PGP PUBLIC KEY BLOCK-----", original, re.M):
        raise ValueError("Missing repository signing key")
    if len(re.findall(r"^URIs:", original, re.M)) != 1:
        raise ValueError("Unexpected additional archive")
    with tempfile.TemporaryDirectory(prefix="tuxphone-archive-") as tmp:
        root = Path(tmp)
        (root / "source.sources").write_text(original.replace("http://deb.phosh.mobi/nightly/", "https://deb.phosh.mobi/nightly/"))
        (root / "lists/partial").mkdir(parents=True)
        (root / "cache/archives/partial").mkdir(parents=True)
        (root / "status").touch()
        options = [
            "-o", f"Dir::Etc::sourcelist={root/'source.sources'}",
            "-o", "Dir::Etc::sourceparts=-",
            "-o", f"Dir::State::lists={root/'lists'}",
            "-o", f"Dir::State::status={root/'status'}",
            "-o", f"Dir::Cache={root/'cache'}",
            "-o", "APT::Architecture=arm64",
            "-o", "APT::Architectures::=arm64",
            "-o", "Acquire::Languages=none",
            "-o", "Acquire::AllowInsecureRepositories=false",
            "-o", "APT::Update::Error-Mode=any",
            "-o", "APT::Get::List-Cleanup=0",
            "-o", "Debug::NoLocking=1",
        ]
        env = dict(os.environ, LC_ALL="C")
        subprocess.run(["/usr/bin/apt-get", *options, "update"],
                       check=True, timeout=120, stdout=subprocess.DEVNULL, env=env)
        def apt(*args):
            return subprocess.check_output(["/usr/bin/apt-cache", *options, *args],
                                           text=True, timeout=30, env=env)
        def version(package):
            match = re.search(r"^  Candidate: (\S+)$", apt("policy", package), re.M)
            if not match or match[1] == "(none)":
                raise ValueError(f"No signed archive candidate for {package}")
            return match[1]
        shared = {p: version(p) for p in SHARED}
        result = {}
        for soc in SOCS:
            meta = f"bengalos-kernel-{soc}"
            dependencies = apt("depends", meta)
            kernels = [name for name in re.findall(r"^\s*Depends: (\S+)$", dependencies, re.M)
                       if kernel_pattern(soc).fullmatch(name)]
            if len(kernels) != 1:
                raise ValueError(f"{soc}: ambiguous kernel metapackage dependency")
            kernel = kernels[0]
            result[soc] = add_platform({**shared, meta: version(meta), kernel: version(kernel)}, soc)
        return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    current = commands.add_parser("candidate")
    current.add_argument("source")
    built = commands.add_parser("installed")
    built.add_argument("manifests", nargs=3)
    args = parser.parse_args()
    versions = candidate(args.source) if args.command == "candidate" else installed(args.manifests)
    print(json.dumps(versions, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
