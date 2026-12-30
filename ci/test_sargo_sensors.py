import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "mobile/sargo-sensors"
UNITS = SOURCE / "extra/usr/lib/systemd/system"
SPEC = importlib.util.spec_from_file_location("audit_sargo_sensors", ROOT / "tools/audit_sargo_sensors.py")
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class SargoSensors(unittest.TestCase):
    def test_profile_isolation_and_signed_usr_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            for target in ("sdm845", "sc7280", "qemu"):
                profile = p / ("device-" + target)
                result = subprocess.run(["sh", SOURCE / "install.sh", profile])
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(profile.exists())
            profile = p / "device-sdm670"
            subprocess.run(["sh", SOURCE / "install.sh", profile], check=True)
            usr = profile / "mkosi.extra/usr"
            AUDIT.audit_sargo_sensors(usr, True)
            with self.assertRaises(ValueError):
                AUDIT.audit_sargo_sensors(usr, False)
            self.assertTrue((profile / "mkosi.postinst.d/096-tuxphone-sargo-sensors.chroot").stat().st_mode & 0o111)
            (usr / "lib/udev/rules.d/81-libssc-google-sargo.rules").unlink()
            with self.assertRaises(ValueError):
                AUDIT.audit_sargo_sensors(usr, True)
            AUDIT.audit_sargo_sensors(p, False)

    def test_actual_stop_condition_and_marker_fail_closed(self):
        stop = (UNITS / "hexagonrpcd-suspend.service.d/90-tuxphone-sargo.conf").read_text()
        resume = (UNITS / "hexagonrpcd-resume.service.d/90-tuxphone-sargo.conf").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            marker = p / "was-active"
            mock = p / "systemctl"
            mock.write_text('#!/bin/sh\n[ "$1" = show ] || exit 2\n[ "$STATE" != bus-failure ] || exit 1\nprintf "%s\\n" "$STATE"\n')
            mock.chmod(0o755)
            def run(key, state):
                import os
                line = next(line for line in stop.splitlines() if line.startswith(key + "="))
                cmd = line.split("'", 1)[1].rsplit("'", 1)[0].replace("$$", "$")
                cmd = cmd.replace("/usr/bin/systemctl", str(mock)).replace("/run/tuxphone-sargo-sensors/was-active", str(marker))
                return subprocess.run(["/bin/sh", "-ec", cmd], env={**os.environ, "STATE": state}).returncode
            for state in ("inactive", "failed", "active", "activating", "deactivating", "reloading", "refreshing", "unknown", "bus-failure"):
                marker.touch()
                expected = 1 if state in ("inactive", "failed") else 255 if state in ("unknown", "bus-failure") else 0
                self.assertEqual(run("ExecCondition", state), expected, state)
                self.assertFalse(marker.exists(), state)
            for state in ("active", "unknown", "bus-failure"):
                self.assertNotEqual(run("ExecStartPost", state), 0)
                self.assertFalse(marker.exists())
            self.assertEqual(run("ExecStartPost", "inactive"), 0)
            self.assertTrue(marker.exists())
        self.assertIn("ConditionPathExists=/run/tuxphone-sargo-sensors/was-active", resume)
        self.assertIn("ExecStartPre=/usr/bin/rm -f /run/tuxphone-sargo-sensors/was-active", resume)

    def test_runtime_firmware_board_and_sleep_graph_contract(self):
        for name in ("hexagonrpcd.service", "hexagonrpcd-resume.service"):
            config = (UNITS / (name + ".d/90-tuxphone-sargo.conf")).read_text()
            for guard in ("ConditionFirmware=device-tree-compatible(google,sargo)",
                          "ConditionPathExists=/dev/fastrpc-adsp-secure",
                          "ConditionFileNotEmpty=/var/lib/firmware/qcom/sdm670/sargo/adsp.mdt",
                          "ConditionDirectoryNotEmpty=/var/lib/droid-juicer/sensors/sensors/registry"):
                self.assertIn(guard, config)
        suspend = (UNITS / "systemd-suspend.service.d/90-tuxphone-sargo.conf").read_text()
        self.assertIn("Requires=hexagonrpcd-suspend.service", suspend)
        self.assertIn("After=hexagonrpcd-suspend.service", suspend)
        self.assertIn("Wants=hexagonrpcd-resume.service", (UNITS / "suspend.target.d/90-tuxphone-sargo.conf").read_text())
        self.assertIn("After=systemd-suspend.service", (UNITS / "hexagonrpcd-resume.service.d/90-tuxphone-sargo.conf").read_text())
        rule = (SOURCE / "extra/usr/lib/udev/rules.d/81-libssc-google-sargo.rules").read_text()
        self.assertIn('KERNEL=="fastrpc-adsp-secure"', rule)
        self.assertIn('ENV{SYSTEMD_WANTS}+="hexagonrpcd.service"', rule)
        self.assertIn('ENV{ACCEL_MOUNT_MATRIX}="-1, 0, 0; 0, -1, 0; 0, 0, -1"', rule)
        self.assertIn('ENV{IIO_SENSOR_PROXY_TYPE}+="ssc-accel"', rule)
