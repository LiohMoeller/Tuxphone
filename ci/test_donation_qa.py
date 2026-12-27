"""Keep donation OTA QA bounded and fail closed with progress diagnostics."""
import importlib.util
from pathlib import Path
import unittest
import subprocess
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
            self.assertEqual(check.call_args.kwargs["timeout"],720)
            self.assertIn("--property=RuntimeMaxSec=600s",command)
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
            self.assertEqual(check.call_args.kwargs["timeout"],540)
            self.assertIn("--property=RuntimeMaxSec=420s",check.call_args.args[1])
            report.assert_called_once()

    def test_ota_timer_stops_before_forced_reminder(self):
        script=(Path(__file__).resolve().parents[1]/"tests/donation-session.sh").read_text()
        ota=script[script.index("    ota)"):script.index("    *) exit 1")]
        self.assertLess(ota.index("systemctl --user stop tuxphone-donation.timer"),ota.index('s["last_shown"] ='))
        self.assertLess(ota.index('test "$(grep -Fc'),ota.index("systemctl --user start tuxphone-donation.timer"))


    def run_observer(self, outcome):
        script=(Path(__file__).resolve().parents[1]/"tests/donation-session.sh").read_text()
        observer=script[script.index("        monitor_ready=false"):script.index('        stage "localized native notification')]
        # Exercise the actual shell observer with deterministic delayed bus
        # output. No product service, GUI, or real time delays in this test.
        setup=r'''
log=$(mktemp)
trap 'kill "$monitor" 2>/dev/null || true; rm -f "$log"' EXIT
/bin/sleep 10 & monitor=$!
poll=0
starts=0
sleep() {
    poll=$((poll+1))
    if test "$poll" = 2; then echo 'member=NameLost' >>"$log"; fi
    if test "$poll" = 45 && test "$1" = 1 && test "$OUTCOME" = delayed; then
        printf 'string "%s"\n' Tuxphone tuxphone 'Soutenir Tuxphone' support never 'Ne plus afficher' ch.spacefun.tuxphone-donation >>"$log"
    fi
}
systemctl() {
    case "$2" in
        start)
            grep -Fq 'member=NameLost' "$log"
            starts=$((starts+1))
            test "$starts" = 1
            echo "one genuine service start";;
        show)
            if test "$OUTCOME" = exited; then echo inactive; else echo active; fi;;
        status) echo "status diagnostic" >&2;;
        *) return 1;;
    esac
}
'''
        return subprocess.run(["/bin/sh", "-ec", "OUTCOME="+outcome+"\n"+setup+observer],
                              capture_output=True,text=True,timeout=20)

    def test_slow_native_notification_is_observed_without_restart(self):
        result=self.run_observer("delayed")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.count("one genuine service start"),1)
        self.assertIn('string "Soutenir Tuxphone"',result.stdout)
        self.assertIn('string "Ne plus afficher"',result.stdout)

    def test_exited_service_and_missing_notify_still_fail_closed(self):
        for outcome,message in (("exited","Donation service ended before native notification"),
                                ("missing","Native donation notification not received within 120s")):
            with self.subTest(outcome=outcome):
                result=self.run_observer(outcome)
                self.assertNotEqual(result.returncode,0)
                self.assertIn(message,result.stderr)
                self.assertEqual(result.stdout.count("one genuine service start"),1)


    def test_wait_idle_allows_real_slow_completion_but_rejects_failure(self):
        script=(Path(__file__).resolve().parents[1]/"tests/donation-session.sh").read_text()
        wait_idle=script[script.index("wait_idle() {"):script.index('case "$phase" in')]
        setup=r'''
poll=0
sleep() { poll=$((poll+1)); }
stage() { echo "$1"; }
systemctl() {
    if test "$2" = status; then echo "status diagnostic" >&2; return 1; fi
    case "$4" in
        ActiveState)
            if test "$OUTCOME" = exited; then echo failed
            elif test "$OUTCOME" = completed && test "$poll" -ge 45; then echo inactive
            else echo active; fi;;
        Result) echo success;;
        *) return 1;;
    esac
}
'''
        for outcome in ("completed","exited","missing"):
            with self.subTest(outcome=outcome):
                result=subprocess.run(["/bin/sh","-ec", "OUTCOME="+outcome+"\n"+setup+wait_idle+"\nwait_idle"],
                                      capture_output=True,text=True,timeout=10)
                if outcome=="completed":
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn("completed successfully",result.stdout)
                else:
                    self.assertNotEqual(result.returncode,0)


if __name__=="__main__":
    unittest.main()
