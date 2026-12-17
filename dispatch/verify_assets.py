"""Read-only verification of Preview release, signed Actions artifacts and public OTA."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from github_dispatch import PHONE, gh, require

ROOT = Path(__file__).resolve().parents[1]
META = ("public.gpg", "SHA256SUMS", "SHA256SUMS.gpg")
SUFFIXES = ("usr.raw", "usr-verity.raw", "usr-verity-sig.raw", "efi")
RELEASE = (
    ("Tuxphone-OnePlus6.img.xz", "parts.txt", "SHA256SUMS"),
    ("Tuxphone-Pixel3a.img.xz", "Pixel3a-parts.txt", "Pixel3a-SHA256SUMS"),
    ("Tuxphone-SC7280.img.xz", "SC7280-parts.txt", "SC7280-SHA256SUMS"),
    ("Tuxphone-qemu-arm64.tar", "qemu-parts.txt", "qemu-archive.sha256"),
)


def api(path):
    return json.loads(gh(f"repos/{PHONE.repo}/{path}", stdout=subprocess.PIPE).stdout)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(tag, name, dest):
    url = f"https://github.com/{PHONE.repo}/releases/download/{tag}/{name}"
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "3",
                    "--retry-all-errors", "--max-time", "900", "-o", dest, url], check=True)


def release_info(source):
    tag = f"oneplus6-preview-{source['run_number']}-{source['run_attempt']}"
    info = api(f"releases/tags/{tag}")
    require(info["tag_name"] == tag and not info["draft"] and info["published_at"]
            and info["target_commitish"] == source["head_sha"]
            and api(f"git/ref/tags/{tag}")["object"]["sha"] == source["head_sha"],
            "Preview tag or release does not match source")
    assets = {a["name"]: a["digest"] for a in info["assets"] if a["state"] == "uploaded"
              and a["size"] > 0 and re.fullmatch(r"sha256:[0-9a-f]{64}", a.get("digest") or "")}
    require(len(assets) == len(info["assets"]), "Missing or ambiguous release digests")
    return tag, assets


def verify_release(tag, assets):
    with tempfile.TemporaryDirectory() as tmp:
        def fetch(name, path):
            expected = assets[name]
            download(tag, name, path)
            require("sha256:" + digest(path) == expected, f"Release asset changed: {name}")
            return path

        def verify_image(entry):
            image, index, sums = entry
            # Reuse a single file per worker. Parts must be hashed in order.
            path = Path(tmp) / image
            parts = fetch(index, path).read_text().splitlines()
            require(parts and parts == [f"{image}.part-{i:02}" for i in range(len(parts))]
                    and sorted(n for n in assets if n.startswith(image + ".part-")) == parts,
                    f"Invalid part list for {image}")
            manifest = fetch(sums, path).read_bytes()
            h = hashlib.sha256()
            for part in parts:
                with fetch(part, path).open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        h.update(chunk)
            require(manifest == f"{h.hexdigest()}  {image}\n".encode(), f"Bad SHA256: {image}")

        with ThreadPoolExecutor(max_workers=len(RELEASE)) as pool:
            list(pool.map(verify_image, RELEASE))
        for name in ("start-qemu.sh", "flash-oneplus6.sh"):
            fetch(name, Path(tmp) / name)  # Never execute release downloads.


def signed(directory, soc):
    subprocess.run(["bash", ROOT / "ota/verify-platform.sh", soc], cwd=directory, check=True)
    subprocess.run(["gpgv", "--keyring", directory / "public.gpg",
                    "SHA256SUMS.gpg", "SHA256SUMS"], cwd=directory, check=True)
    manifest = (directory / "SHA256SUMS").read_text()
    match = re.match(r"[a-f0-9]{64}  Tuxphone_([0-9]{14})\.", manifest)
    require(match, f"{soc}: stopped or unrecognised feed")
    version = match[1]
    names = [f"Tuxphone_{version}.{suffix}.xz" for suffix in SUFFIXES]
    pattern = "".join(r"[0-9a-f]{64}  " + re.escape(n) + "\n" for n in names)
    require(re.fullmatch(pattern, manifest), f"Invalid {soc} file set")
    return dict(version=version, files=dict(zip(names, [s[:64] for s in manifest.splitlines()])),
                metadata={name: digest(directory / name) for name in META})


def staged(soc, artifact):
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        path = directory / "ota.zip"
        with path.open("wb") as out:
            gh(f"repos/{PHONE.repo}/actions/artifacts/{artifact['id']}/zip",
               args_extra=["--allow-escape-sequences"], stdout=out)
        require("sha256:" + digest(path) == artifact["digest"], f"Wrong {soc} artifact digest")
        with zipfile.ZipFile(path) as archive:
            require(len(archive.namelist()) == 7 and
                    all(archive.getinfo(n).file_size <= 65536 for n in META), "Unexpected archive")
            for name in META:
                (directory / name).write_bytes(archive.read(name))
            proof = signed(directory, soc)
            for name, expected in proof["files"].items():
                with archive.open(name) as stream:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == expected,
                            f"Wrong artifact payload: {name}")
        return proof


def feed(soc, expected, *, after=False):
    tag = f"ota-plasma-{soc}"
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        for name in META:
            download(tag, name, directory / name)
        current = signed(directory, soc)
        if not after:
            require(current["version"] < expected["version"], f"{soc} already published or newer")
            return
        require(current == expected, f"Wrong public manifest on {soc}")
        payload = directory / "payload"
        for name, checksum in expected["files"].items():
            download(tag, name, payload)
            require(digest(payload) == checksum, f"Feed verification failed: {name}")
            print(soc, name, checksum)
        # Detect a concurrent switch or withdrawal during large downloads.
        for name in META:
            download(tag, name, directory / name)
            require(digest(directory / name) == expected["metadata"][name], "Feed changed")
