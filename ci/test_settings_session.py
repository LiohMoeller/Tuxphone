"""Regression for the native Folio QA session environment, not the host shell."""
import ast
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class SettingsSessionTests(unittest.TestCase):
    def test_exact_plasma_menu_environment(self):
        source=Path(__file__).resolve().parents[1]/"qemu/test.py"
        tree=ast.parse(source.read_text())
        code=next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node,ast.Assign)
                  and any(isinstance(target,ast.Name) and target.id=="SETTINGS_SESSION_ENV"
                          for target in node.targets))
        live={
            "HOME":"/home/user", "XDG_RUNTIME_DIR":"/run/user/1000",
            "XDG_DATA_DIRS":"/usr/lib/tuxphone/desktop-data:/usr/share",
            "XDG_CONFIG_DIRS":"/etc/xdg:/usr/lib/tuxphone/settings-policy",
            "XDG_MENU_PREFIX":"plasma-", "XDG_CURRENT_DESKTOP":"KDE",
            "PLASMA_PLATFORM":"phone:handset", "XDG_CACHE_HOME":"/home/user/custom-cache",
            "LANG":"de_CH.UTF-8", "SECRET_UNRELATED":"never-copy",
        }
        with tempfile.TemporaryDirectory() as tmp:
            environ=Path(tmp)/"environ"
            def save(values):
                environ.write_bytes(b"\0".join(os.fsencode(k+"="+v) for k,v in values.items())+b"\0")
            save(live)
            with patch("sys.argv",["-c",str(environ),"kbuildsycoca6","--noincremental"]),patch("os.execvp") as run:
                exec(compile(code,"SETTINGS_SESSION_ENV","exec"),{})
                executable, command=run.call_args.args
                self.assertEqual(executable,"runuser")
                self.assertEqual(command[:5],["runuser","-u","user","--","env"])
                self.assertIn("XDG_MENU_PREFIX=plasma-",command)
                self.assertIn("XDG_CACHE_HOME=/home/user/custom-cache",command)
                self.assertIn("XDG_DATA_DIRS="+live["XDG_DATA_DIRS"],command)
                self.assertEqual(command[-2:],["kbuildsycoca6","--noincremental"])
                self.assertNotIn("SECRET_UNRELATED=never-copy",command)
                self.assertIn(("-u","XDG_DATA_HOME"),list(zip(command,command[1:])))
            live.pop("XDG_MENU_PREFIX")
            save(live)
            with patch("sys.argv",["-c",str(environ),"kbuildsycoca6"]),patch("os.execvp") as run:
                with self.assertRaisesRegex(SystemExit,"XDG_MENU_PREFIX"):
                    exec(compile(code,"SETTINGS_SESSION_ENV","exec"),{})
                run.assert_not_called()


if __name__=="__main__":
    unittest.main()
