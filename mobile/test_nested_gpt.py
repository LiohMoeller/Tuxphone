import ctypes
import importlib.util
import os
import subprocess
from pathlib import Path
import struct
import tempfile
import unittest
import uuid
import zlib

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


audit = module("audit_nested_gpt", "tools/audit_nested_gpt.py")
fixture = module("nested_gpt", "qemu/nested_gpt.py")


def cpio(files):
    data = bytearray()
    for name, payload in list(files.items()) + [("TRAILER!!!", b"")]:
        path = name.encode()+b"\0"
        fields = [0, 0o100644, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(path), 0]
        data += b"070701" + "".join(f"{n:08x}" for n in fields).encode() + path
        data += b"\0" * (-len(data) % 4)
        data += payload
        data += b"\0" * (-len(data) % 4)
    return bytes(data)


def compress(data):
    z = ctypes.CDLL("libzstd.so.1")
    z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
    z.ZSTD_compressBound.restype = ctypes.c_size_t
    z.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    z.ZSTD_compress.restype = ctypes.c_size_t
    result = ctypes.create_string_buffer(z.ZSTD_compressBound(len(data)))
    size = z.ZSTD_compress(result, len(result), data, len(data), 1)
    assert size <= len(result)
    return result.raw[:size]


def uki(initrd):
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 70, 1)
    struct.pack_into("<H", data, 84, 0)
    data[88:96] = b".initrd\0"
    struct.pack_into("<IIII", data, 96, len(initrd), 0, len(initrd), 512)
    return data+initrd


class NestedGPTTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.rules = {audit.RULES+name:b"\n".join(lines)+b"\n"
                      for name, lines in audit.REQUIRED.items()}

    def test_root_rules_and_stale_local_rule(self):
        for name, content in self.rules.items():
            (self.path / Path(name).name).write_bytes(content)
        audit.audit_root(self.path)
        retired = self.path / audit.RETIRED
        retired.write_text("old")
        with self.assertRaisesRegex(ValueError, "Retired.*workaround"):
            audit.audit_root(self.path)
        retired.unlink()
        (self.path / audit.SYSTEMD).write_text("wrong")
        with self.assertRaisesRegex(ValueError, "Missing upstream"):
            audit.audit_root(self.path)

    def test_build_hook_retires_only_exact_packaged_rule(self):
        # Run the actual hook against a disposable filesystem and stub only
        # dpkg-query's package ownership, never host /usr or package state.
        hook = ROOT / "mobile/retire-nested-gpt.chroot"
        rulepath = self.path / "rules"
        rulepath.mkdir()
        for name, content in self.rules.items():
            (rulepath / Path(name).name).write_bytes(content)
        prepare = (ROOT / "prepare.sh").read_text()
        self.assertIn("for hooks in mkosi.postinst.d mkosi.initrd.conf/mkosi.postinst.d; do", prepare)
        self.assertIn('install -Dm755 "$mobile/retire-nested-gpt.chroot" "$hooks/099-tuxphone-nested-gpt.chroot"', prepare)
        script = hook.read_text().replace("rules=/usr/lib/udev/rules.d", "rules=" + str(rulepath))
        executable = self.path / "dpkg-query"
        executable.write_text('#!/bin/sh\nprintf "%s: %s\\n" "$QA_OWNER" "$2"\n')
        executable.chmod(0o755)
        env = dict(os.environ, PATH=str(self.path)+":"+os.environ["PATH"],
                   QA_OWNER="bengalos-hw-support-qcom-initramfs")
        old = rulepath / audit.RETIRED
        unrelated = rulepath / "90-other-phone.rules"
        unrelated.write_text("unrelated hardware policy")
        previous = ('# Existing BengalOS rule for issue 42667\n'
                    'SUBSYSTEM=="block", ENV{ID_CDROM}!="1", ENV{ID_PART_GPT_AUTO_ROOT_DISK_NEEDS_LOOP}=="1", '
                    'ENV{SYSTEMD_WANTS}+="systemd-loop@.service"\n')

        def run(custom_env=env):
            return subprocess.run(["sh", "-c", script], env=custom_env,
                                  capture_output=True, text=True)

        self.assertEqual(run().returncode, 0)  # SDM845/QEMU without old package
        old.write_text(previous)
        self.assertEqual(run().returncode, 0)
        self.assertFalse(old.exists())
        self.assertEqual(unrelated.read_text(), "unrelated hardware policy")
        self.assertEqual(run().returncode, 0)  # idempotent for fresh image
        old.write_text(previous)
        upstream = rulepath / audit.SYSTEMD
        real = upstream.read_bytes()
        upstream.write_bytes(b"wrong upstream")
        self.assertNotEqual(run().returncode, 0)
        self.assertEqual(old.read_text(), previous)
        upstream.write_bytes(real)
        self.assertNotEqual(run(dict(env, QA_OWNER="different-package")).returncode, 0)
        self.assertEqual(old.read_text(), previous)
        old.write_text(previous + 'OTHER_RULE="do not remove"\n')
        self.assertNotEqual(run().returncode, 0)
        self.assertTrue(old.exists())
        old.unlink()
        old.symlink_to(unrelated)
        self.assertNotEqual(run().returncode, 0)
        self.assertTrue(old.is_symlink())
        self.assertEqual(unrelated.read_text(), "unrelated hardware policy")

    def test_actual_uki_layout_and_all_appended_archives(self):
        primary = compress(cpio(self.rules))
        appended = cpio({"usr/share/example": b"data"})
        file = self.path / "test.efi"
        file.write_bytes(uki(primary + appended))
        audit.audit_uki(file)
        file.write_bytes(uki(appended + primary))
        audit.audit_uki(file)
        # A workaround hidden in the appended raw CPIO must not be missed.
        file.write_bytes(uki(primary + cpio({audit.RULES+audit.RETIRED:b"old"})))
        with self.assertRaisesRegex(ValueError, "Retired.*workaround"):
            audit.audit_uki(file)
        file.write_bytes(uki(primary + cpio(self.rules)))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.audit_uki(file)
        file.write_bytes(uki(compress(cpio({})) + appended))
        with self.assertRaisesRegex(ValueError, "Missing upstream"):
            audit.audit_uki(file)
        file.write_bytes(uki(primary + b"bad archive"))
        with self.assertRaisesRegex(ValueError, "Unknown UKI"):
            audit.audit_uki(file)

    def test_uki_spinner_required_and_wrong_theme_rejected(self):
        files = dict(self.rules)
        files["etc/plymouth/plymouthd.conf"] = b"[Daemon]\nTheme=spinner\n"
        files[audit.SPINNER_DIR + "spinner.plymouth"] = b"[Plymouth Theme]\nModuleName=two-step\n"
        for name in audit.SPINNER_FILES:
            if name.endswith(".png"):
                files[name] = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 144, 144)
        file = self.path / "test.efi"
        def verify(contents):
            file.write_bytes(uki(compress(cpio(contents))))
            audit.audit_uki(file, require_spinner=True)
        verify(files)
        for theme in (b"bengalos", b"phosh", b"ceratopsian"):
            wrong = files | {"etc/plymouth/plymouthd.conf": b"[Daemon]\nTheme=" + theme + b"\n"}
            with self.assertRaisesRegex(ValueError, "does not select"):
                verify(wrong)
        missing = dict(files)
        missing.pop(audit.SPINNER_DIR + "throbber-0001.png")
        with self.assertRaisesRegex(ValueError, "Missing Tuxphone spinner"):
            verify(missing)
        with self.assertRaisesRegex(ValueError, "Unexpected Tuxphone spinner frame"):
            verify(files | {audit.SPINNER_DIR + "animation-0001.png": b"broken"})
        file.write_bytes(uki(compress(cpio(files)) + cpio({"etc/plymouth/plymouthd.conf": b"[Daemon]\nTheme=bengalos\n"})))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.audit_uki(file, require_spinner=True)

    def test_nested_gpt_fixture_checksums(self):
        disk=self.path/"fixture.raw"
        fixture.create(disk)
        with disk.open("rb") as stream:
            for offset, sector, size in ((0,512,64*fixture.MiB),
                                         (fixture.MiB,4096,32*fixture.MiB)):
                total=size//sector
                for lba in (1,total-1):
                    stream.seek(offset+lba*sector)
                    header=bytearray(stream.read(sector))
                    assert header[:8] == b"EFI PART"
                    wanted=struct.unpack_from("<I",header,16)[0]
                    struct.pack_into("<I",header,16,0)
                    self.assertEqual(zlib.crc32(header[:92]), wanted)
                    table_lba,n,entrysize,crc=struct.unpack_from("<QIII",header,72)
                    stream.seek(offset+table_lba*sector)
                    table=stream.read(n*entrysize)
                    self.assertEqual(zlib.crc32(table),crc)
                    if offset==0:
                        self.assertEqual(str(uuid.UUID(bytes_le=table[16:32])), fixture.OUTER_UUID)
                    else:
                        self.assertEqual(str(uuid.UUID(bytes_le=table[:16])), fixture.ESP_TYPE)
                        self.assertEqual(str(uuid.UUID(bytes_le=table[128:144])), fixture.ROOT_TYPE)


if __name__ == "__main__":
    unittest.main()
