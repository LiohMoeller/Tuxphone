import datetime as dt
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import donation


class DonationTests(unittest.TestCase):
    def setUp(self):
        self.today = dt.date(2026, 12, 24)
        self.old = (self.today - dt.timedelta(days=60)).isoformat()

    def test_grace_and_monthly(self):
        first = dt.date(2026, 11, 3)
        state = {"first_seen": first.isoformat()}
        self.assertFalse(donation.eligible(first + dt.timedelta(days=13), state))
        self.assertTrue(donation.eligible(first + dt.timedelta(days=14), state))
        state["last_shown"] = self.today.isoformat()
        self.assertFalse(donation.eligible(self.today + dt.timedelta(days=29), state))
        self.assertTrue(donation.eligible(self.today + dt.timedelta(days=30), state))
        state["opt_out"] = True
        self.assertFalse(donation.eligible(self.today + dt.timedelta(days=3000), state))

    def test_current_history_unchanged_and_obsolete_keys_ignored(self):
        current = {"first_seen": self.old, "last_shown": self.today.isoformat(), "opt_out": True}
        self.assertEqual(donation.normalized_state(self.today, current), current)
        self.assertFalse(donation.eligible(self.today, current))
        current = {"first_seen": self.old, "last_shown": self.today.isoformat(), "last_year": 2026}
        self.assertEqual(donation.normalized_state(self.today, current), current)
        self.assertFalse(donation.eligible(self.today, current))
        legacy_only = {"last_year": 2026}
        fresh = donation.normalized_state(self.today, legacy_only)
        self.assertEqual(fresh, {"last_year": 2026, "first_seen": self.today.isoformat()})
        self.assertFalse(donation.eligible(self.today, fresh))
        # Historical annual keys do not postpone or suppress a due current reminder.
        due = {"first_seen": self.old, "last_year": 2026}
        self.assertEqual(donation.normalized_state(self.today, due), due)
        self.assertTrue(donation.eligible(self.today, due))
        self.assertEqual(legacy_only, {"last_year": 2026})

    def test_fresh_install_bad_clock_or_dates(self):
        fresh = donation.normalized_state(self.today, {})
        self.assertEqual(fresh["first_seen"], self.today.isoformat())
        self.assertFalse(donation.eligible(self.today, fresh))
        self.assertFalse(donation.eligible(dt.date(2020, 12, 1), fresh))
        for stamp in ("2027-01-01", "bad"):
            state = {"first_seen": self.old, "last_shown": stamp}
            repaired = donation.normalized_state(self.today, state)
            self.assertFalse(donation.eligible(self.today, repaired))
            self.assertEqual(repaired["last_shown"], self.today.isoformat())
        for first in ("2027-01-01", "bad", "2023-01-01"):
            self.assertEqual(donation.normalized_state(self.today, {"first_seen": first}),
                             {"first_seen": self.today.isoformat()})

    def test_state_persistence_and_invalid_state(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "donation.json"
            self.assertEqual(donation.load_state(p), {})
            state = {"first_seen": self.old, "last_shown": self.today.isoformat(), "opt_out": True}
            donation.save_state(p, state)
            self.assertEqual(donation.load_state(p), state)
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(Path(root).iterdir()), [p])
            for data in ("broken", '[]', '{"opt_out": "true"}'):
                p.write_text(data)
                with self.assertRaises(ValueError):
                    donation.load_state(p)
                self.assertEqual(p.read_text(), data)

    def test_locales(self):
        rows = json.loads(Path(__file__).with_name("languages.json").read_text())
        supported = set()
        for row in rows:
            expected = row["id"].split("_")[0]
            lang = donation.language({"LANGUAGE": row["locale"]})
            self.assertEqual(lang, expected)
            self.assertEqual(len(donation.MESSAGES[lang]), 4)
            self.assertTrue(all(donation.MESSAGES[lang]))
            self.assertTrue(donation.URL.format(lang).endswith(f"/{lang}/#support"))
            supported.add(lang)
        self.assertEqual(supported, set(donation.MESSAGES))
        self.assertEqual(donation.language({"LANGUAGE": "xx:fr_CH", "LANG": "en_US"}), "fr")
        self.assertEqual(donation.language({"LANG": "C.UTF-8"}), "en")

    def test_own_prompt_requires_real_policy_and_unloaded_kded_module(self):
        daemon = Mock()
        bus = Mock()
        bus.get_object.return_value = daemon
        daemon.loadedModules.return_value = ["other"]
        daemon.isModuleAutoloaded.return_value = False
        with patch.object(donation, "read_kconfig", return_value="false"):
            self.assertTrue(donation.kde_suppressed(bus))
            daemon.loadedModules.return_value = ["other", "donationmessage"]
            self.assertFalse(donation.kde_suppressed(bus))
            daemon.loadedModules.return_value = ["other"]
            daemon.isModuleAutoloaded.return_value = True
            self.assertFalse(donation.kde_suppressed(bus))
            bus.name_has_owner.return_value = False
            self.assertFalse(donation.kde_suppressed(bus))
        with patch.object(donation, "read_kconfig", return_value="true"):
            self.assertFalse(donation.kde_suppressed(bus))

    def test_explicit_support_click_uses_localized_public_url(self):
        with patch.object(subprocess, "run") as start:
            donation.open_support("de", "wayland-token")
            start.assert_called_once_with(
                ["systemd-run", "--user", "--collect", "--quiet",
                 "--setenv=XDG_ACTIVATION_TOKEN=wayland-token", "/usr/bin/xdg-open",
                 "https://tuxphone.spacefun.ch/de/#support"],
                check=True, timeout=15,
            )

    def test_policy_changes_only_the_automatic_kde_prompt(self):
        policy = Path(__file__).with_name("donation-kded5rc").read_text()
        effective = [line for line in policy.splitlines() if line and not line.startswith("#")]
        self.assertEqual(effective, ["[Module-donationmessage]", "autoload[$i]=false"])


if __name__ == "__main__":
    unittest.main()
