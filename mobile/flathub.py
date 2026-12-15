"""Seed the user's Flatpak installation without fetching remote metadata."""
import os
from pathlib import Path
import pwd


def main():
    if os.getuid() == 0 or pwd.getpwuid(os.getuid()).pw_name == "_greetd":
        return
    state = Path(os.environ.get("XDG_STATE_HOME") or ".")
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    marker = state / "tuxphone/flathub-initialized"
    if marker.is_file():
        return

    import gi
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak, GLib

    marker.parent.mkdir(parents=True, exist_ok=True)
    installation = Flatpak.Installation.new_user(None)
    if not any(r.get_name() == "flathub" for r in installation.list_remotes(None)):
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

    marker.touch(exist_ok=False)
    print("Verified Flathub in the user installation")


if __name__ == "__main__":
    main()
