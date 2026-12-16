"""Register Flathub and warm its AppStream catalog in the user session."""
import os
from pathlib import Path
import pwd
import subprocess


RETRY = 75


def wifi_is_primary():
    result = subprocess.run([
        '/usr/bin/busctl', '--system', '--timeout=5s', 'get-property',
        'org.freedesktop.NetworkManager', '/org/freedesktop/NetworkManager',
        'org.freedesktop.NetworkManager', 'PrimaryConnectionType',
    ], capture_output=True, text=True)
    return result.returncode == 0 and result.stdout.strip() == 's "802-11-wireless"'


def main():
    if os.getuid() == 0 or pwd.getpwuid(os.getuid()).pw_name == "_greetd":
        return
    state = Path(os.environ.get("XDG_STATE_HOME") or ".")
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    marker = state / "tuxphone/flathub-initialized"
    catalog_marker = marker.with_name("flathub-appstream-initialized")
    registered = marker.is_file()
    if registered and catalog_marker.is_file():
        return

    import gi
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak, GLib

    marker.parent.mkdir(parents=True, exist_ok=True)
    installation = Flatpak.Installation.new_user(None)
    saved = next((r for r in installation.list_remotes(None) if r.get_name() == "flathub"), None)
    if saved is None:
        if registered:
            return  # Respect a remote removed after initial setup.
        data = Path("/usr/share/tuxphone/flathub.flatpakrepo").read_bytes()
        remote = Flatpak.Remote.new_from_file("flathub", GLib.Bytes.new(data))
        remote.set_gpg_verify(True)
        # if_needed also protects a source concurrently added by Discover.
        if not installation.add_remote(remote, True, None):
            raise RuntimeError("Could not add the user Flathub remote")
        # Reopen the installation to check persisted settings, not cached data.
        saved = Flatpak.Installation.new_user(None).get_remote_by_name("flathub", None)
        if not saved.get_gpg_verify() or saved.get_url() != remote.get_url():
            raise RuntimeError("Flathub URL or GPG verification did not persist")

    if not registered:
        marker.touch()
        print("Verified Flathub in the user installation", flush=True)

    if saved.get_disabled() or not saved.get_gpg_verify():
        return
    if not wifi_is_primary():
        return RETRY

    try:
        subprocess.run([
            "/usr/bin/flatpak", "--user", "update", "--appstream", "flathub",
        ], stdin=subprocess.DEVNULL, check=True, timeout=180)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print(f"Flathub catalog download will be retried: {error}", flush=True)
        return RETRY

    catalog_marker.touch()
    print("Initial Flathub catalog downloaded", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
