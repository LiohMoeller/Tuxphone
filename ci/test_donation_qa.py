"""Keep donation OTA QA bounded and fail closed with progress diagnostics."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("qemu_checks",Path(__file__).resolve().parents[1]/"qemu/test.py")
qemu=importlib.util.module_from_spec(spec)
spec.loader.exec_module(qemu)


class DonationQATests(unittest.TestCase):
    def test_ota_timeout_is_failure_with_guest_diagnostics(self):
        with patch.object(qemu.socket,"socket"),patch.object(qemu,"guest_check",side_effect=RuntimeError("deadline")) as check,patch.object(qemu,"report") as report:
            with self.assertRaisesRegex(RuntimeError,"deadline"):
                qemu.check_donation("/disposable/guest.sock","ota")
            command=check.call_args.args[1]
            self.assertEqual(check.call_args.kwargs["timeout"],420)
            self.assertIn("--property=RuntimeMaxSec=300s",command)
            self.assertIn("--unit=tuxphone-donation-qa-ota",command)
            self.assertIn(">/run/tuxphone-qa/donation-ota.log 2>&1",command)
            self.assertIn('exit "$status"',command)
            report.assert_called_once()
            self.assertIn("/run/tuxphone-qa/donation-ota.log",report.call_args.args[1])
            self.assertIn("_SYSTEMD_USER_UNIT=tuxphone-donation.service",report.call_args.args[1])

    def test_failed_guest_assertion_cannot_pass(self):
        with patch.object(qemu.socket,"socket"),patch.object(qemu,"guest_check",return_value=False) as check,patch.object(qemu,"report") as report:
            with self.assertRaisesRegex(SystemExit,"Donation notification or native KDE policy failed"):
                qemu.check_donation("/disposable/guest.sock","login")
            self.assertEqual(check.call_args.kwargs["timeout"],180)
            self.assertIn("--property=RuntimeMaxSec=120s",check.call_args.args[1])
            report.assert_called_once()

    def test_ota_timer_stops_before_forced_reminder(self):
        script=(Path(__file__).resolve().parents[1]/"tests/donation-session.sh").read_text()
        ota=script[script.index("    ota)"):script.index("    *) exit 1")]
        self.assertLess(ota.index("systemctl --user stop tuxphone-donation.timer"),ota.index('s["last_shown"] ='))
        self.assertLess(ota.index('test "$(grep -Fc'),ota.index("systemctl --user start tuxphone-donation.timer"))


if __name__=="__main__":
    unittest.main()
