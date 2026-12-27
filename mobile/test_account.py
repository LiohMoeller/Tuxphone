"""The fresh single-owner provisioning record uses only the agreed storage policy."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import account


class HomeStorageTests(unittest.TestCase):
    def test_seed_and_reserve(self):
        seed = 2 * 1024**3
        reserve = 1024**3 + 1024**2
        self.assertIsNone(account.home_storage_policy(seed + reserve - 1))
        exact = account.home_storage_policy(seed + reserve)
        huge = account.home_storage_policy(64 * 1024**3)
        self.assertEqual(exact, huge)
        self.assertEqual(exact, {
            'diskSize': seed, 'storage': 'luks', 'fileSystemType': 'btrfs',
            'autoResizeMode': 'shrink-and-grow', 'rebalanceWeight': 100,
            'luksDiscard': False, 'luksOfflineDiscard': True,
        })

    def test_real_create_home_call_uses_policy_and_single_owner_lock(self):
        bus = MagicMock()
        manager = bus.Interface.return_value
        manager.ListHomes.return_value = []
        with tempfile.TemporaryDirectory() as directory:
            owner = Path(directory) / 'owner'
            with patch.object(account, 'OWNER', owner), \
                 patch.object(account.os.path, 'ismount', return_value=True), \
                 patch.object(account.Path, 'glob', return_value=[]), \
                 patch.object(account.pwd, 'getpwnam', side_effect=KeyError), \
                 patch.object(account.grp, 'getgrnam', side_effect=KeyError), \
                 patch.object(account.pwd, 'getpwall', return_value=[]), \
                 patch.object(account.subprocess, 'run', return_value=SimpleNamespace(stdout='$y$fixture')), \
                 patch.object(account.os, 'statvfs', return_value=SimpleNamespace(f_bavail=64*1024**2, f_frsize=4096)), \
                 patch.object(account.regional, 'save'), patch.dict('sys.modules', {'dbus': bus}):
                self.assertEqual(account.create('user', '1234', 'de_CH', 'Test Owner'), 'ok')
                manager.CreateHome.assert_called_once()
                record = json.loads(manager.CreateHome.call_args.args[0])
                self.assertEqual({key: record[key] for key in account.home_storage_policy(64*1024**3)},
                                 account.home_storage_policy(64*1024**3))
                self.assertEqual(record['memberOf'], ['sudo', 'netdev', 'dialout'])
                self.assertEqual(owner.read_text(), 'user\n')
                self.assertEqual(account.create('user', '1234', 'de_CH', 'Test Owner'), 'closed')
                self.assertEqual(account.create('other', '1234', 'de_CH', 'Test Owner'), 'name')
                manager.CreateHome.assert_called_once()


if __name__ == '__main__':
    unittest.main()
