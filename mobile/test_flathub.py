"""State-transition tests; no GI, Flatpak, network, or root required."""
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import flathub


URL = "https://dl.flathub.org/repo/"


class FakeError(Exception):
    pass


class Remote:
    def __init__(self, name="flathub", url=URL, gpg=True, disabled=False):
        self.name, self.url, self.gpg, self.disabled = name, url, gpg, disabled

    def get_name(self):
        return self.name

    def get_url(self):
        return self.url

    def get_gpg_verify(self):
        return self.gpg

    def get_disabled(self):
        return self.disabled

    def set_gpg_verify(self, value):
        self.gpg = value


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name) / "state" / "tuxphone"
        self.repo = Path(self.tmp.name) / "flathub.flatpakrepo"
        self.repo.write_bytes(b"signed build fixture")
        self.remote_list = []
        self.installation = MagicMock()
        self.installation.list_remotes.side_effect = lambda _: list(self.remote_list)
        self.installation.add_remote.side_effect = self.add
        self.flatpak = SimpleNamespace(
            Installation=SimpleNamespace(new_user=MagicMock(return_value=self.installation)),
            Remote=SimpleNamespace(new_from_file=MagicMock(side_effect=lambda *_: Remote(gpg=False))),
        )
        self.glib = SimpleNamespace(Error=FakeError, Bytes=SimpleNamespace(new=lambda value: value))
        for name, value in (("REPO_FILE", self.repo),):
            context = patch.object(flathub, name, value)
            context.start()
            self.addCleanup(context.stop)
        self.wifi = self.enterContext(patch.object(flathub, "wifi_is_primary", return_value=False))
        self.download = self.enterContext(patch.object(flathub, "download_catalog"))

    def add(self, remote, if_needed, _):
        self.assertTrue(if_needed)
        self.assertTrue(remote.gpg)
        if not any(r.name == remote.name for r in self.remote_list):
            self.remote_list.append(remote)
        return True

    def execute(self, status, registered, catalog, count=None):
        self.assertEqual(flathub.run(self.directory, self.flatpak, self.glib), status)
        self.assertEqual((self.directory / flathub.REGISTERED).is_file(), registered)
        self.assertEqual((self.directory / flathub.CATALOG).is_file(), catalog)
        if count is not None:
            self.assertEqual(self.download.call_count, count)

    def seed(self, registered=True, catalog=False):
        self.directory.mkdir(parents=True, exist_ok=True)
        if registered:
            (self.directory / flathub.REGISTERED).touch()
        if catalog:
            (self.directory / flathub.CATALOG).touch()

    def test_offline_new_and_relogin(self):
        self.execute(75, True, False, 0)
        self.execute(75, True, False, 0)
        self.installation.add_remote.assert_called_once()
        self.assertTrue(self.remote_list[0].gpg)

    def test_wifi_new(self):
        self.wifi.return_value = True
        self.execute(0, True, True, 1)

    def test_mobile_data_then_wifi(self):
        self.execute(75, True, False, 0)
        self.wifi.return_value = True
        self.execute(0, True, True, 1)
        self.installation.add_remote.assert_called_once()

    def test_transient_failure_then_success(self):
        self.wifi.return_value = True
        self.download.side_effect = [subprocess.CalledProcessError(1, "flatpak"), None]
        self.execute(75, True, False, 1)
        self.execute(0, True, True, 2)

    def test_timeout_then_restart(self):
        self.wifi.return_value = True
        self.download.side_effect = [subprocess.TimeoutExpired("flatpak", 180), None]
        self.execute(75, True, False, 1)
        self.execute(0, True, True, 2)

    def test_wifi_lost_then_reconnected(self):
        self.wifi.return_value = True
        self.download.side_effect = [RuntimeError("Wi-Fi lost"), None]
        self.execute(75, True, False, 1)
        self.wifi.return_value = False
        self.execute(75, True, False, 1)
        self.wifi.return_value = True
        self.execute(0, True, True, 2)

    def test_initialized_profile_does_not_download_again(self):
        self.wifi.return_value = True
        self.execute(0, True, True, 1)
        self.wifi.return_value = False
        self.execute(0, True, True, 1)
        self.wifi.return_value = True
        self.execute(0, True, True, 1)

    def test_existing_remote_ota_without_markers(self):
        r = Remote()
        self.remote_list.append(r)
        self.execute(75, True, False, 0)
        self.assertIs(self.remote_list[0], r)
        self.installation.add_remote.assert_not_called()

    def test_existing_disabled(self):
        self.remote_list.append(Remote(disabled=True))
        self.wifi.return_value = True
        self.execute(0, True, False, 0)
        self.execute(0, True, False, 0)
        self.assertTrue(self.remote_list[0].disabled)
        self.installation.add_remote.assert_not_called()

    def test_disable_after_pending(self):
        self.execute(75, True, False, 0)
        self.remote_list[0].disabled = True
        self.wifi.return_value = True
        self.execute(0, True, False, 0)

    def test_unverified_existing(self):
        self.remote_list.append(Remote(gpg=False))
        self.wifi.return_value = True
        self.execute(0, True, False, 0)
        self.assertFalse(self.remote_list[0].gpg)

    def test_custom_url(self):
        self.remote_list.append(Remote(url="https://example.invalid/repo/"))
        self.wifi.return_value = True
        self.execute(0, True, False, 0)
        self.assertEqual(self.remote_list[0].url, "https://example.invalid/repo/")

    def test_alias(self):
        self.remote_list.append(Remote(name="custom-flathub"))
        self.execute(0, True, False, 0)
        self.assertEqual(len(self.remote_list), 1)

    def test_unrelated_remote_preserved(self):
        r = Remote(name="other", url="https://example.invalid/repo/")
        self.remote_list.append(r)
        self.execute(75, True, False, 0)
        self.assertIs(self.remote_list[0], r)

    def test_removed_while_pending(self):
        self.execute(75, True, False, 0)
        self.remote_list.clear()
        self.wifi.return_value = True
        self.execute(0, True, False, 0)
        self.execute(0, True, False, 0)
        self.assertEqual(self.remote_list, [])

    def test_removed_after_catalog(self):
        self.wifi.return_value = True
        self.execute(0, True, True, 1)
        self.remote_list.clear()
        self.execute(0, True, True, 1)
        self.assertEqual(self.remote_list, [])

    def test_catalog_only_is_prior_registration(self):
        self.seed(registered=False, catalog=True)
        self.execute(0, True, True, 0)
        self.installation.add_remote.assert_not_called()

    def test_blocked_state_directory_and_recovery(self):
        self.directory.parent.mkdir()
        self.directory.touch()
        self.execute(75, False, False, 0)
        self.installation.add_remote.assert_not_called()
        self.directory.unlink()
        self.execute(75, True, False, 0)

    def test_invalid_marker(self):
        self.directory.mkdir(parents=True)
        (self.directory / flathub.REGISTERED).mkdir()
        self.execute(75, False, False, 0)
        self.installation.add_remote.assert_not_called()
        (self.directory / flathub.REGISTERED).rmdir()
        self.execute(75, True, False, 0)

    def test_marker_write_failure_then_recovery(self):
        with patch.object(flathub, "mark", side_effect=OSError("disk full")):
            self.execute(75, False, False, 0)
        self.execute(75, True, False, 0)
        self.installation.add_remote.assert_called_once()

    def test_catalog_marker_write_failure(self):
        self.execute(75, True, False, 0)
        self.wifi.return_value = True
        real_mark = flathub.mark
        def write(path):
            if path.name == flathub.CATALOG:
                raise OSError("disk full")
            real_mark(path)
        with patch.object(flathub, "mark", side_effect=write):
            self.execute(75, True, False, 1)
        self.execute(0, True, True, 2)

    def test_flatpak_transient_error(self):
        self.installation.list_remotes.side_effect = FakeError("repo busy")
        self.execute(75, False, False, 0)
        self.installation.list_remotes.side_effect = lambda _: self.remote_list
        self.execute(75, True, False, 0)

    def test_add_false_then_retry(self):
        self.installation.add_remote.side_effect = [False]
        self.execute(75, False, False, 0)
        self.installation.add_remote.side_effect = self.add
        self.execute(75, True, False, 0)

    def test_concurrent_discover_add(self):
        def concurrent_add(remote, if_needed, cancellable):
            self.remote_list.append(Remote(disabled=True))
            return self.add(remote, if_needed, cancellable)
        self.installation.add_remote.side_effect = concurrent_add
        self.wifi.return_value = True
        self.execute(0, True, False, 0)
        self.assertTrue(self.remote_list[0].disabled)
        self.assertEqual(len(self.remote_list), 1)

    def test_concurrent_service_invocation(self):
        self.directory.mkdir(parents=True)
        with (self.directory / "flathub.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.execute(75, False, False, 0)
            self.installation.add_remote.assert_not_called()
        self.execute(75, True, False, 0)

    def test_aborted_download_never_marks_catalog(self):
        self.wifi.return_value = True
        self.download.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            flathub.run(self.directory, self.flatpak, self.glib)
        self.assertFalse((self.directory / flathub.CATALOG).exists())
        self.download.side_effect = None
        self.execute(0, True, True, 2)


class NetworkTests(unittest.TestCase):
    def test_networkmanager_types(self):
        for connection in ("802-11-wireless", "gsm", "cdma", "802-3-ethernet", ""):
            with self.subTest(connection=connection), patch("flathub.subprocess.run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout=f's "{connection}"\n')
                self.assertEqual(flathub.wifi_is_primary(), connection == "802-11-wireless")

    def test_networkmanager_unavailable(self):
        with patch("flathub.subprocess.run", side_effect=subprocess.TimeoutExpired("busctl", 10)):
            self.assertFalse(flathub.wifi_is_primary())
        with patch("flathub.subprocess.run", return_value=SimpleNamespace(returncode=1, stdout='s "802-11-wireless"')):
            self.assertFalse(flathub.wifi_is_primary())

    def test_download_command_and_exit(self):
        with patch("flathub.subprocess.Popen") as popen:
            process = popen.return_value.__enter__.return_value
            process.wait.return_value = 0
            process.poll.return_value = 0
            flathub.download_catalog()
            self.assertEqual(popen.call_args.args[0], ["/usr/bin/flatpak", "--user", "update", "--appstream", "flathub"])

    def test_route_change_cancels_process(self):
        with patch("flathub.subprocess.Popen") as popen, patch("flathub.wifi_is_primary", return_value=False):
            process = popen.return_value.__enter__.return_value
            process.wait.side_effect = [subprocess.TimeoutExpired("flatpak", 5), -9]
            process.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError, "Wi-Fi"):
                flathub.download_catalog()
            process.kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
