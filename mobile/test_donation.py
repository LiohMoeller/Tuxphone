import datetime as dt
import json
from pathlib import Path
import unittest

import donation


class DonationTests(unittest.TestCase):
    def test_grace_period(self):
        start = dt.date(2026, 11, 3)
        self.assertFalse(donation.eligible(start + dt.timedelta(days=13), start, None))
        self.assertTrue(donation.eligible(start + dt.timedelta(days=14), start, None))

    def test_monthly_not_annual(self):
        first = dt.date(2026, 9, 1)
        last = dt.date(2026, 12, 20)
        self.assertFalse(donation.eligible(last + dt.timedelta(days=29), first, last))
        self.assertTrue(donation.eligible(last + dt.timedelta(days=30), first, last))
        self.assertTrue(donation.eligible(dt.date(2027, 7, 1), first, last))

    def test_clock(self):
        self.assertFalse(donation.eligible(dt.date(2026, 1, 1), dt.date(2026, 1, 2), None))
        self.assertFalse(donation.eligible(dt.date(2026, 1, 1), dt.date(2025, 1, 1), dt.date(2026, 1, 2)))

    def test_all_supported_locales(self):
        rows = json.loads(Path(__file__).with_name("languages.json").read_text())
        supported = set()
        for row in rows:
            expected = row["id"].split("_")[0]
            lang = donation.language({"LANGUAGE": row["locale"]})
            self.assertEqual(lang, expected)
            supported.add(lang)
            self.assertEqual(len(donation.messages({"LANGUAGE": row["locale"]})), 4)
            self.assertTrue(all(donation.MESSAGES[lang]))
            self.assertTrue(donation.URL.format(lang).endswith(f"/{lang}/#support"))
        self.assertEqual(supported, set(donation.MESSAGES))

    def test_language_fallback(self):
        self.assertEqual(donation.language({"LANGUAGE": "xx:fr_CH", "LANG": "en_US"}), "fr")
        self.assertEqual(donation.language({"LANG": "C.UTF-8"}), "en")


if __name__ == "__main__":
    unittest.main()
