"""Regression fixtures for the actual scoped keyboard QA idle guard."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import os
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("qemu_checks", Path(__file__).resolve().parents[1] / "qemu/test.py")
qemu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qemu)


class IdleGuardTests(unittest.TestCase):
    def simulate(self, observations):
        observe = Mock(side_effect=observations)
        refresh = Mock()
        durations = []
        def bounded(check, message, duration):
            durations.append(duration)
            if not check():
                raise SystemExit(message)
        return observe, refresh, durations, bounded

    def test_native_acknowledgement_needs_no_refresh(self):
        observe, refresh, durations, wait = self.simulate([(True, True), (True, True)])
        qemu.await_keyboard_idle_inhibition(observe, refresh, wait)
        refresh.assert_not_called()
        self.assertEqual(durations, [180, 120])

    def test_ready_but_missing_acknowledgement_reacquires_exactly_once(self):
        observe, refresh, durations, wait = self.simulate([(True, False), (True, False), (True, False), (True, True)])
        qemu.await_keyboard_idle_inhibition(observe, refresh, wait)
        refresh.assert_called_once()
        self.assertEqual(durations, [180, 120, 120])

    def test_unready_or_persistently_missing_fails_closed(self):
        for values, calls in (([(False, False)], 0),
                              ([(True, False), (True, False), (False, False)], 0),
                              ([(True, False), (True, False), (True, False), (True, False)], 1)):
            with self.subTest(values=values):
                observe, refresh, _, wait = self.simulate(values)
                with self.assertRaises(SystemExit):
                    qemu.await_keyboard_idle_inhibition(observe, refresh, wait)
                self.assertEqual(refresh.call_count, calls)

    def test_capture_requires_exact_property_token(self):
        line = 'a(ssssu) 1 "idle" "Tuxphone-QA-keyboard" "Native-keyboard-QA" "block" 3'
        self.assertTrue(qemu.keyboard_idle_observed(line))
        for wrong in (line.replace('"idle"', '"sleep"'), line.replace('Native-keyboard-QA', 'other'),
                      line.replace('"block"', '"delay"'), line.replace('Tuxphone-QA-keyboard', 'Tuxphone-QA-keyboard-other')):
            self.assertFalse(qemu.keyboard_idle_observed(wrong))

    def test_guard_releases_and_reacquires_only_its_own_unit(self):
        scripts = []
        def guest(agent, script, **kwargs):
            scripts.append(script)
            kwargs["output"]["out-data"] = ""
            subprocess.run(["sh", "-n"], input=script, text=True, check=True)
            return True
        with patch.object(qemu.socket, "socket"), patch.object(qemu, "guest_check", side_effect=guest):
            with qemu.keyboard_idle_guard("/fake") as refresh:
                refresh()
                with self.assertRaisesRegex(SystemExit, "already used"):
                    refresh()
        starts = [x for x in scripts if "systemd-run" in x]
        stops = [x for x in scripts if "systemctl stop" in x]
        self.assertEqual(len(starts), 2)
        self.assertEqual(len(stops), 2)
        self.assertIn("--unit=tuxphone-qa-keyboard-idle ", starts[0])
        self.assertIn("--unit=tuxphone-qa-keyboard-idle-retry ", starts[1])
        self.assertIn("systemctl stop tuxphone-qa-keyboard-idle\n", stops[0])
        self.assertIn("systemctl stop tuxphone-qa-keyboard-idle-retry\n", stops[1])
        for start in starts:
            self.assertIn("--what=idle --mode=block --who=Tuxphone-QA-keyboard", start)
        self.assertTrue(all("ListInhibitors" in stop and "|| exit 1" in stop for stop in stops))
        self.assertLess(scripts.index(stops[0]), scripts.index(starts[1]))

    def test_property_probe_captures_bus_error_and_never_accepts_system_list(self):
        token = '"idle" "Tuxphone-QA-keyboard" "Native-keyboard-QA" "block"'
        fixtures = iter([
            (False, "", "NoReply"),
            (True, 'a(ssssuu) 1 ' + token + ' 0 123\na(ssssu) 0\n', ""),
            (True, 'a(ssssuu) 1 ' + token + ' 0 123\na(ssssu) 1 ' + token + ' 3\n', ""),
        ])
        def guest(agent, script, **kwargs):
            subprocess.run(["sh", "-n"], input=script, text=True, check=True)
            self.assertIn("GetConnectionUnixProcessID", script)
            self.assertIn("KDE handles power events", script)
            ok, out, err = next(fixtures)
            kwargs["output"].update({"out-data": out, "err-data": err, "exitcode": int(not ok)})
            return ok
        def check(observe, refresh):
            self.assertEqual(observe(), (False, False))
            self.assertEqual(observe(), (True, False))
            self.assertEqual(observe(), (True, True))
        with patch.object(qemu.socket, "socket"), patch.object(qemu, "guest_check", side_effect=guest), patch.object(qemu, "await_keyboard_idle_inhibition", side_effect=check):
            qemu.verify_keyboard_idle_inhibition("/fake", Mock())

    def test_real_guard_shell_with_logind_list_fixture(self):
        # Exercise the generated commands in a disposable fake logind/systemd
        # fixture; native CI still verifies actual session and logind state.
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            state.write_text("a(ssssuu) 0\n")
            prefix = r'''
busctl() { cat "$QA_STATE"; }
systemd-run() { printf '%s\n' 'a(ssssuu) 1 "idle" "Tuxphone-QA-keyboard" "Native-keyboard-QA" "block" 0 123' >"$QA_STATE"; }
systemctl() { printf '%s\n' 'a(ssssuu) 0' >"$QA_STATE"; }
sleep() { :; }
'''
            def guest(agent, script, **kwargs):
                result = subprocess.run(["bash", "-ec", prefix + script], text=True, capture_output=True,
                                        env=dict(os.environ, QA_STATE=str(state)))
                kwargs["output"].update({"out-data": result.stdout, "err-data": result.stderr, "exitcode": result.returncode})
                return result.returncode == 0
            with patch.object(qemu.socket, "socket"), patch.object(qemu, "guest_check", side_effect=guest):
                with qemu.keyboard_idle_guard("/fake") as refresh:
                    self.assertIn("Native-keyboard-QA", state.read_text())
                    refresh()
                    self.assertIn("Native-keyboard-QA", state.read_text())
                self.assertEqual(state.read_text(), "a(ssssuu) 0\n")

    def test_initial_list_error_cannot_start_or_remove_any_unit(self):
        with patch.object(qemu.socket, "socket"), patch.object(qemu, "guest_check", return_value=False) as check:
            with self.assertRaises(SystemExit):
                with qemu.keyboard_idle_guard("/fake"):
                    self.fail("Cannot enter without proven absence")
            check.assert_called_once()
            self.assertIn("ListInhibitors", check.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
