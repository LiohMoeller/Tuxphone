"""The fresh single-owner provisioning record uses only the agreed storage policy."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import account


class HomeStorageTests(unittest.TestCase):
    def test_fixed_size_and_reserve(self):
        seed = 2 * 1024**3
        minimum_reserve = 1024**3 + 1024**2
        self.assertIsNone(account.home_storage_policy(seed + minimum_reserve - 1))
        self.assertEqual(account.home_storage_policy(seed + minimum_reserve)['diskSize'], seed)
        for available in (seed + minimum_reserve, 8 * 1024**3, 24 * 1024**3,
                          93 * 1024**3, 93 * 1024**3 + 1234, 512 * 1024**3):
            with self.subTest(available=available):
                expected_reserve = max((available + 19) // 20, minimum_reserve)
                size = (available - expected_reserve) // 4096 * 4096
                self.assertEqual(account.home_storage_policy(available), {
                    'diskSize': size, 'storage': 'luks', 'fileSystemType': 'btrfs',
                    'autoResizeMode': 'off', 'rebalanceWeight': 0,
                    'luksDiscard': False, 'luksOfflineDiscard': True,
                })
                self.assertGreaterEqual(available - size, expected_reserve)
                self.assertLess(available - size, expected_reserve + 4096)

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
                 patch.object(account.os, 'statvfs', return_value=SimpleNamespace(f_bavail=64*1024**3//4096, f_frsize=4096)), \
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
