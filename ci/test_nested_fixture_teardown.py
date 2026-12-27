"""QMP async nested-GPT fixture teardown regression."""
import importlib.util
from pathlib import Path
from unittest import TestCase, mock

spec = importlib.util.spec_from_file_location("qemu_harness",
    Path(__file__).resolve().parents[1] / "qemu/test.py")
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)
BUSY = {"class": "GenericError", "desc": "Node qa-nested-gpt is in use"}


class NestedFixtureTeardown(TestCase):
    def test_async_del_is_retried_until_real_success(self):
        with mock.patch.object(harness, "call",
                side_effect=[RuntimeError(BUSY), RuntimeError(BUSY), {}]) as call, \
             mock.patch.object(harness.time, "sleep") as sleep:
            harness.delete_fixture_backend("qmp")
        self.assertEqual(call.call_args_list, [
            mock.call("qmp", "blockdev-del", **{"node-name": "qa-nested-gpt"})] * 3)
        self.assertEqual(sleep.call_count, 2)

    def test_unexpected_errors_are_never_accepted(self):
        for error in ({"class": "GenericError", "desc": "Node another is in use"},
                      {"class": "GenericError", "desc": "Node qa-nested-gpt does not exist"},
                      {"class": "DeviceNotFound", "desc": "not found"}):
            with self.subTest(error=error), mock.patch.object(harness, "call",
                    side_effect=RuntimeError(error)) as call:
                with self.assertRaises(RuntimeError):
                    harness.delete_fixture_backend("qmp")
                call.assert_called_once()

    def test_backend_that_never_detaches_fails_closed(self):
        with mock.patch.object(harness, "call", side_effect=RuntimeError(BUSY)) as call, \
             mock.patch.object(harness.time, "monotonic", side_effect=[0, 60]), \
             mock.patch.object(harness.time, "sleep") as sleep:
            with self.assertRaisesRegex(SystemExit, "remained in use"):
                harness.delete_fixture_backend("qmp")
        call.assert_called_once()
        sleep.assert_not_called()
