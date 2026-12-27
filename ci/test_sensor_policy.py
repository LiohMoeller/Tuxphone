"""OnePlus 6 sensor-policy regression, optionally against exact extracted Debian packages.

Set TUXPHONE_SENSOR_PACKAGES_ROOT to a directory with hexagonrpcd, juicer
and iio package roots. No proprietary firmware or real phone is required.
"""
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "prepare.sh").read_text()
OLD = "/usr/share/qcom/sdm845/OnePlus/oneplus6"
PERSIST = "/var/lib/droid-juicer/sensors"


def block(path, source=SOURCE):
    match = re.search(r'cat >"\$device/' + re.escape(path) +
                      r'" <<\'(\w+)\'\n(.*?)\n\1\n', source, re.S)
    if not match:
        raise AssertionError(f"missing generated {path}")
    return match.group(2)


UNIT = "mkosi.extra/usr/lib/systemd/system/hexagonrpcd.service.d/90-tuxphone.conf"
IIO = "mkosi.extra/usr/lib/systemd/system/iio-sensor-proxy.service.d/90-tuxphone.conf"
RULE = "mkosi.extra/usr/lib/udev/rules.d/81-libssc-oneplus-enchilada.rules"
CHECK = "mkosi.postinst.d/096-tuxphone-sensors.chroot"


def assert_policy(source):
    assert 'device=mkosi.profiles/device-sdm845\n' in source
    assert 'qcom/sdm845-oneplus-enchilada.dtb' in source
    assert len(re.findall(r'^ACTION.*ENV\{IIO_SENSOR_PROXY_TYPE\}\+="ssc-accel"', source, re.M)) == 1
    unit, rule = block(UNIT, source), block(RULE, source)
    assert 'ExecStart=' not in unit
    assert OLD not in unit
    assert 'After=droid-juicer.service' in unit
    assert f'RequiresMountsFor={PERSIST}' in unit
    assert 'ConditionPathExists=/dev/fastrpc-sdsp' in unit
    assert f'ConditionPathIsDirectory={PERSIST}/sensors/registry' in unit
    assert f'ConditionPathIsDirectory={PERSIST}/dsp/sdsp' in unit
    assert 'KERNEL=="fastrpc-sdsp"' in rule and 'SUBSYSTEM=="misc"' in rule
    assert 'ACTION!="remove"' in rule
    assert 'ssc-proximity' not in rule and 'fastrpc-*' not in rule
    assert 'ENV{ACCEL_MOUNT_MATRIX}="-1, 0, 0; 0, -1, 0; 0, 0, -1"' in rule
    assert 'ENV{SYSTEMD_WANTS}+="hexagonrpcd.service"' in rule
    assert 'Wants=hexagonrpcd.service' in block(IIO, source)
    assert 'After=hexagonrpcd.service' in block(IIO, source)


def unit_conditions(root):
    for condition, path in re.findall(r'^(ConditionPath\w+)=(/.*)$',
                                      block(UNIT), re.M):
        target = root / path.lstrip("/")
        if condition == "ConditionPathIsDirectory" and not target.is_dir():
            return False
        if condition == "ConditionPathExists" and not target.exists():
            return False
    return True


class SensorPolicyTests(unittest.TestCase):
    def test_scope_and_package_contract(self):
        # All generated sensor files are under the SDM845 profile,
        # including the rule generated after the other-target policy.
        sensor_section = SOURCE.split("# OnePlus 6: Qualcomm sensor DSP support", 1)[1]
        sensor_section = sensor_section.split("sed -i -e 's/ImageId=", 1)[0]
        self.assertEqual(re.findall(r"^device=(.*)$", sensor_section, re.M),
                         ["mkosi.profiles/device-sdm845"])
        assert_policy(SOURCE)
        subprocess.run(["sh", "-n"], input=block(CHECK), text=True, check=True)

    def test_reject_original_path_or_global_driver_or_direct_exec(self):
        for old, new in [
            (PERSIST + "/sensors/registry", OLD + "/sensors/registry"),
            ('KERNEL=="fastrpc-sdsp"', 'KERNEL=="fastrpc-*"'),
            ('+="ssc-accel"', '+="ssc-proximity"'),
            ("Restart=on-failure", "ExecStart=/usr/bin/hexagonrpcd -f /dev/fastrpc-sdsp"),
        ]:
            with self.subTest(old=old), self.assertRaises(AssertionError):
                assert_policy(SOURCE.replace(old, new))

    def test_extraction_and_device_readiness(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for old in ("sensors/registry", "dsp/sdsp"):
                (root / OLD.lstrip("/") / old).mkdir(parents=True)
            (root / "dev").mkdir()
            (root / "dev/fastrpc-sdsp").touch()
            self.assertFalse(unit_conditions(root))
            (root / PERSIST.lstrip("/") / "sensors/registry").mkdir(parents=True)
            self.assertFalse(unit_conditions(root))
            (root / PERSIST.lstrip("/") / "dsp/sdsp").mkdir(parents=True)
            self.assertTrue(unit_conditions(root))
            (root / "dev/fastrpc-sdsp").unlink()
            self.assertFalse(unit_conditions(root))

    @unittest.skipUnless(os.getenv("TUXPHONE_SENSOR_PACKAGES_ROOT"),
                         "set extracted package roots to exercise native package wrapper")
    def test_exact_package_wrapper_and_extraction_contract(self):
        packages = Path(os.environ["TUXPHONE_SENSOR_PACKAGES_ROOT"])
        wrapper = (packages / "hexagonrpcd/usr/bin/hexagonrpcd").read_text()
        unit = (packages / "hexagonrpcd/usr/lib/systemd/system/hexagonrpcd.service").read_text()
        self.assertIn("ExecStart=/usr/bin/hexagonrpcd\n", unit)
        self.assertIn("User=fastrpc\n", unit)
        self.assertIn("DevicePolicy=closed\n", unit)
        self.assertIn("ProtectSystem=strict\n", unit)
        self.assertIn("/dev/fastrpc-sdsp", unit)
        config = tomllib.loads((packages / "juicer/usr/share/droid-juicer/configs/oneplus,enchilada.toml").read_text())
        folders = {
            (item["partition"], entry["name"]):
                str(PurePosixPath(item["destination"]) / entry.get("rename", PurePosixPath(entry["name"]).name))
            for item in config["juicer"]["folders"] for entry in item["folders"]
        }
        self.assertEqual(folders["persist", "sensors/registry/registry"], PERSIST + "/sensors/registry")
        self.assertEqual(folders["dsp", "sdsp"], PERSIST + "/dsp/sdsp")
        self.assertEqual(folders["vendor", "etc/sensors"], PERSIST + "/sensors")
        binary = (packages / "iio/usr/libexec/iio-sensor-proxy").read_bytes()
        rules = (packages / "iio/usr/lib/udev/rules.d/80-iio-sensor-proxy.rules").read_text()
        self.assertIn(b"ssc-accel\0", binary)
        default = next(line for line in rules.splitlines() if 'KERNEL=="fastrpc-sdsp*"' in line)
        self.assertIn("ssc-light ssc-compass", default)
        self.assertNotIn("ssc-accel", default)
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            dt, stub, script = (fixture / name for name in ("compatible", "daemon", "wrapper"))
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            stub.chmod(0o700)
            # Only redirect the hardware input and ELF execution; execute unchanged selection logic.
            script.write_text(wrapper.replace("/proc/device-tree/compatible", str(dt))
                              .replace("/usr/libexec/hexagonrpc/hexagonrpcd", str(stub)))
            for compat, device, dsp in [
                (b"oneplus,enchilada\0qcom,sdm845\0", "fastrpc-sdsp", "sdsp"),
                (b"google,sargo\0qcom,sdm670\0", "fastrpc-adsp-secure", "adsp"),
                (b"qcom,sc7280\0", "fastrpc-adsp", "adsp"),
            ]:
                with self.subTest(compat=compat):
                    dt.write_bytes(compat)
                    actual = subprocess.check_output(["sh", str(script)], text=True,
                                                     env={"PATH": "/usr/bin:/bin"}).splitlines()
                    self.assertEqual(actual, ["-f", "/dev/" + device, "-d", dsp, "-s", "-R", PERSIST + "/"])


if __name__ == "__main__":
    unittest.main()
