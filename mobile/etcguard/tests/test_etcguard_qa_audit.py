import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

class QaPackageAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[3]/'ci/audit-packages.py'
        spec=importlib.util.spec_from_file_location('audit_packages',path)
        cls.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
    def run_audit(self,version='1',qa=None,arch='all',source='tuxphone-etcguard-qa',allowed=()):
        index=['systemd 263 arm64']
        installed=['installed systemd 263 arm64 systemd 263',
                   f'installed tuxphone-etcguard-qa {version} {arch} {source} {version}']
        with patch('builtins.print'):
            self.module.audit(index,installed,allowed,qa_version=qa)
    def test_normal_and_fresh_reject_even_generic_allowlist(self):
        with self.assertRaises(SystemExit):
            self.run_audit(allowed=('tuxphone-etcguard-qa',))
    def test_exact_versions(self):
        self.run_audit(qa='1')
        self.run_audit(version='2',qa='2')
    def test_mismatches(self):
        for params in ({'qa':'2'},{'qa':'1','arch':'arm64'},{'qa':'1','source':'systemd'}):
            with self.subTest(params=params),self.assertRaises(SystemExit):
                self.run_audit(**params)
    def test_missing_fixture(self):
        with patch('builtins.print'),self.assertRaises(SystemExit):
            self.module.audit(['systemd 263 arm64'],['installed systemd 263 arm64 systemd 263'],[],qa_version='1')
