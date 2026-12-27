"""Validate the actual guest readiness script and embedded source, not a copy."""
import ast
from pathlib import Path
import re
import subprocess
import unittest


class GuestReadinessTests(unittest.TestCase):
    def test_actual_embedded_python_compiles(self):
        source = Path(__file__).resolve().parents[1] / "qemu/test.py"
        tree = ast.parse(source.read_text())
        check = next(ast.literal_eval(node.value) for node in tree.body
                     if isinstance(node, ast.Assign) and any(
                         isinstance(target, ast.Name) and target.id == "CHECK"
                         for target in node.targets))
        subprocess.run(["sh", "-n"], input=check, text=True, check=True)
        embedded = re.findall(r"python3[^\n]*<<'(\w+)'\n(.*?)\n\1(?:\n|$)", check, re.S)
        self.assertTrue(embedded, "Expected native readiness Python block")
        for delimiter, code in embedded:
            compile(code, delimiter, "exec")
        self.assertIn('Hidden=true', check)
        self.assertIn('tuxphone-visible', check)
        self.assertIn('mountpoint -q /home', check)


if __name__ == "__main__":
    unittest.main()
