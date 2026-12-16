"""Register a user Flathub remote once and warm its catalog on Wi-Fi.

The two legacy marker names are an on-disk compatibility contract for OTA.
A registered profile with a missing remote is an intentional removal, not
an error. An AppStream marker is also evidence of prior registration.
"""
import fcntl
import os
from pathlib import Path
import pwd
import stat
import subprocess
import tempfile
import time


RETRY = 75
REPO_FILE = Path("/usr/share/tuxphone/flathub.flatpakrepo")
REGISTERED = "flathub-initialized"
CATALOG = "flathub-appstream-initialized"


def wifi_is_primary():
    try:
        result = subprocess.run([
            "/usr/bin/busctl", "--system", "--timeout=5s", "get-property",
            "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
            "org.freedesktop.NetworkManager", "PrimaryConnectionType",
        ], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == 's "802-11-wireless"'


def download_catalog():
    command = ["/usr/bin/flatpak", "--user", "update", "--appstream", "flathub"]
    # Do not start on a cellular route, and cancel promptly if Wi-Fi is
    # lost. The kernel can change routes between checks; this is a bounded
    # best effort, not a per-packet network policy.
    deadline = time.monotonic() + 180
    with subprocess.Popen(command, stdin=subprocess.DEVNULL) as process:
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, 180)
                try:
                    code = process.wait(timeout=min(5, remaining))
                except subprocess.TimeoutExpired:
                    if not wifi_is_primary():
                        raise RuntimeError("Wi-Fi is no longer the primary connection")
                    continue
                if code:
                    raise subprocess.CalledProcessError(code, command)
                return
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def state_directory():
    state = Path(os.environ.get("XDG_STATE_HOME") or ".")
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    return state / "tuxphone"


def marked(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise OSError(f"Invalid Flathub state marker: {path}")
    return True


def mark(path):
    # Write in the same directory and atomically replace; fsync the directory
    # as well as the file so a restart/power loss cannot see a partial marker.
    if marked(path):
        return
    fd, name = tempfile.mkstemp(prefix=".flathub-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as marker:
            marker.flush()
            os.fsync(marker.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        Path(name).unlink(missing_ok=True)


def initialize(directory, flatpak, glib):
    registered_path = directory / REGISTERED
    catalog_path = directory / CATALOG
    registered = marked(registered_path)
    catalog = marked(catalog_path)
    if catalog:
        # Recover a missing registration marker without resurrecting a remote.
        mark(registered_path)
        return 0

    def remotes():
        return flatpak.Installation.new_user(None).list_remotes(None)

    def find(remotes):
        return next((r for r in remotes if r.get_name() == "flathub"), None)

    current = remotes()
    saved = find(current)
    if saved is None and registered:
        print("Flathub was removed; leaving it removed", flush=True)
        return 0

    expected = flatpak.Remote.new_from_file("flathub", glib.Bytes.new(REPO_FILE.read_bytes()))
    expected.set_gpg_verify(True)

    if saved is None:
        # A differently named Flathub configured by the user is also valid.
        if any(r.get_url() == expected.get_url() for r in current):
            mark(registered_path)
            return 0
        installation = flatpak.Installation.new_user(None)
        # if_needed delegates the actual atomic remote creation to libflatpak.
        # Never replace a remote or manually write OSTree's config file.
        if not installation.add_remote(expected, True, None):
            raise RuntimeError("Could not add the user Flathub remote")
        saved = find(remotes())
        if saved is None:
            raise RuntimeError("Could not read back the user Flathub remote")

    # Record that the source has been seen even if the user configured it
    # differently. Never re-enable, re-key, or overwrite an existing source.
    mark(registered_path)
    if (saved.get_disabled() or not saved.get_gpg_verify()
            or saved.get_url() != expected.get_url()):
        print("Respecting existing Flathub configuration", flush=True)
        return 0

    if not wifi_is_primary():
        return RETRY
    # A timed out, interrupted or unsuccessful download must never mark the
    # catalog complete. Libflatpak/OSTree serialize concurrent repo operations.
    download_catalog()
    mark(catalog_path)
    print("Initial Flathub catalog downloaded", flush=True)
    return 0


def run(directory, flatpak, glib):
    try:
        directory.mkdir(parents=True, exist_ok=True)
        # Prevent two service/manual invocations from racing the marker files.
        # Discover uses libflatpak's own repository locks, not this private lock.
        with (directory / "flathub.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return RETRY
            result = initialize(directory, flatpak, glib)
            print(f"Flathub startup outcome: {result}", flush=True)
            return result
    except (OSError, RuntimeError, subprocess.SubprocessError, glib.Error) as error:
        print(f"Flathub initialization will be retried: {error}", flush=True)
        return RETRY


def main():
    if os.getuid() == 0 or pwd.getpwuid(os.getuid()).pw_name == "_greetd":
        return 0
    import gi
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak, GLib
    return run(state_directory(), Flatpak, GLib)


if __name__ == "__main__":
    raise SystemExit(main())
