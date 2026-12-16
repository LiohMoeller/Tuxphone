"""Conservative release planning and exact QEMU image source identity."""
import argparse
import hashlib
import os
import subprocess


def git(*args):
    return subprocess.check_output(["git", *args])


def category(path):
    # Unknown paths are system changes, never a reason to skip validations.
    if path.startswith(("docs/", "website/", "pages/")) or path.startswith("README"):
        return "docs"
    if (path == "qemu/test.py" or path.startswith(("tests/", "mobile/test_", "tools/test-"))
            or path.startswith("ci/test_")):
        return "test"
    return "system"


def classify(paths):
    if not paths:
        return "full"
    paths = [p for p in paths if category(p) != "docs"]
    if not paths:
        return "docs"
    # QEMU changes need both VM tests but not phone images during development.
    if all(category(p) == "test" or p.startswith("qemu/") for p in paths):
        return "qemu"
    # The current repository shares most hardware configuration in prepare.sh.
    # Only positively identified platform-specific tools are targeted.
    if set(paths) == {"tools/check-sargo.py"}:
        return "sdm670"
    if set(paths) == {"tools/check-enchilada.sh"}:
        return "sdm845-sc7280"
    return "full"


def fingerprint(ref, pin, mode):
    # Git trees include file modes, paths and Git blob IDs. Ignore *only*
    # explicit documentation/test files, never build inputs or workflows.
    # Preview and OTA have separate identities and cannot be interchanged.
    digest = hashlib.sha256(f"recipe={pin}\nmode={mode}\n".encode())
    for record in git("ls-tree", "-r", "-z", ref).split(b"\0"):
        if record:
            path = os.fsdecode(record.split(b"\t", 1)[1])
            if category(path) == "system":
                digest.update(record + b"\0")
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("classify")
    plan.add_argument("before")
    plan.add_argument("after")
    identity = sub.add_parser("fingerprint")
    identity.add_argument("ref")
    identity.add_argument("pin")
    identity.add_argument("mode", choices=("preview", "ota"))
    args = parser.parse_args()
    if args.command == "fingerprint":
        print(fingerprint(args.ref, args.pin, args.mode))
    else:
        try:
            # --no-renames includes the old AND new names. A force-push or
            # missing base falls back to full validation.
            paths = git("diff", "--no-renames", "--name-only", "-z", args.before, args.after)
            print(classify([os.fsdecode(p) for p in paths.split(b"\0") if p]))
        except subprocess.CalledProcessError:
            print("full")


if __name__ == "__main__":
    main()
