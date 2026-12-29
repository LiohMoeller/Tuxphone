#!/usr/bin/python3
"""Run on a disposable real session bus with Debian's native KConfig tools.

The notification/KDED service fixtures run actual D-Bus methods and signals.
Only the eventual browser launch is intercepted; no network or payment occurs.
"""
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

ROOT = Path(__file__).resolve().parents[1]
NOTIFICATIONS = "org.freedesktop.Notifications"
KDED = "org.kde.kded6"
TODAY = dt.date.today()
OLD = (TODAY - dt.timedelta(days=60)).isoformat()


class Kded(dbus.service.Object):
    def __init__(self, bus):
        super().__init__(dbus.service.BusName(KDED, bus=bus), "/kded")
        self.autoload = False
        self.modules = ["networkmanagement"]

    @dbus.service.method(KDED, in_signature="s", out_signature="b")
    def isModuleAutoloaded(self, name):
        assert name == "donationmessage"
        return self.autoload

    @dbus.service.method(KDED, in_signature="", out_signature="as")
    def loadedModules(self):
        return self.modules


class Server(dbus.service.Object):
    def __init__(self, bus):
        super().__init__(dbus.service.BusName(NOTIFICATIONS, bus=bus),
                         "/org/freedesktop/Notifications")
        self.calls = []
        self.closes = []
        self.delay_next = 0

    @dbus.service.method(NOTIFICATIONS, in_signature="", out_signature="as")
    def GetCapabilities(self):
        return ["actions"]

    @dbus.service.method(NOTIFICATIONS, in_signature="susssasa{sv}i", out_signature="u")
    def Notify(self, app, replaces, icon, summary, body, actions, hints, timeout):
        self.calls.append((str(app), int(replaces), str(icon), str(summary), str(body),
                           list(map(str, actions)), dict(hints), int(timeout)))
        delay, self.delay_next = self.delay_next, 0
        if delay:
            time.sleep(delay)
        return len(self.calls)

    @dbus.service.method(NOTIFICATIONS, in_signature="u", out_signature="")
    def CloseNotification(self, id_):
        self.closes.append(int(id_))
        self.NotificationClosed(id_, 3)

    @dbus.service.signal(NOTIFICATIONS, signature="uu")
    def NotificationClosed(self, id_, reason):
        pass

    @dbus.service.signal(NOTIFICATIONS, signature="us")
    def ActionInvoked(self, id_, key):
        pass

    @dbus.service.signal(NOTIFICATIONS, signature="us")
    def ActivationToken(self, id_, token):
        pass


def run_child(env, server, action=None, parallel=False, deadline_seconds=15):
    previous = len(server.calls)
    p = subprocess.Popen(["/usr/bin/python3", "-I", str(ROOT / "mobile/donation.py")],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    loop = GLib.MainLoop()
    second = None
    fired = False

    def tick():
        nonlocal fired, second
        if p.poll() is not None:
            loop.quit()
            return False
        if len(server.calls) > previous and not fired:
            if action is None:
                p.kill()
                loop.quit()
                return False
            if parallel and second is None:
                second = subprocess.Popen(["/usr/bin/python3", "-I", str(ROOT / "mobile/donation.py")],
                                          env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                return True
            if second is not None and second.poll() is None:
                return True
            fired = True
            id_ = len(server.calls)
            # Ignore signals for unrelated notifications.
            server.ActionInvoked(id_ + 1000, "support")
            if action == "closed":
                server.NotificationClosed(id_, 2)
            else:
                server.ActivationToken(id_, "fixture-token")
                server.ActionInvoked(id_, action)
        return True

    def timeout():
        p.kill()
        loop.quit()
        return False

    GLib.timeout_add(30, tick)
    deadline = GLib.timeout_add_seconds(deadline_seconds, timeout)
    loop.run()
    GLib.source_remove(deadline)
    stdout, stderr = p.communicate(timeout=3)
    assert p.returncode == 0, (p.returncode, stdout, stderr)
    if second is not None:
        assert second.wait(timeout=2) == 0
    assert len(server.calls) - previous == (1 if action else 0), server.calls[previous:]
    return server.calls[-1] if action else None


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    daemon = Kded(bus)
    server = Server(bus)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        conf = work / "config"
        system = work / "policy"
        state_root = work / "state"
        bin_dir = work / "bin"
        for directory in (conf, system, state_root, bin_dir):
            directory.mkdir()
        shutil.copyfile(ROOT / "mobile/donation-kded5rc", system / "kded5rc")
        user_config = conf / "kded5rc"
        prior = "[Module-donationmessage]\nautoload=true\n[Module-networkmanagement]\nautoload=true\n"
        user_config.write_text(prior)
        link = work / "opened.json"
        launcher = bin_dir / "systemd-run"
        launcher.write_text("#!/usr/bin/python3\nimport json,os,sys\n"
                            "open(os.environ['DONATION_QA_LINK'],'w').write(json.dumps(sys.argv[1:]))\n")
        launcher.chmod(0o755)
        env = dict(os.environ, HOME=str(work), XDG_CONFIG_HOME=str(conf), XDG_CONFIG_DIRS=str(system),
                   XDG_STATE_HOME=str(state_root), PATH=str(bin_dir)+":/usr/bin:/bin",
                   DONATION_QA_LINK=str(link), LANGUAGE="de_CH")
        def read(file, group, key, default):
            return subprocess.check_output(["kreadconfig6", "--file", file, "--group", group,
                                            "--key", key, "--default", default],
                                           env=env, text=True).strip()
        # Actual KDE immutable config precedence, effective even for an old
        # writable user file; do not overwrite unrelated settings or the file.
        assert read("kded5rc", "Module-donationmessage", "autoload", "true") == "false"
        assert read("kded5rc", "Module-networkmanagement", "autoload", "false") == "true"
        p = state_root / "tuxphone" / "donation.json"
        plasma = state_root / "plasmashellstaterc"
        run_child(env, server)
        assert json.loads(p.read_text())["first_seen"] == TODAY.isoformat()
        assert not link.exists()
        # Old KDE date keys are ignored, not deleted or imported. A missing
        # current Tuxphone state begins the normal fresh grace period.
        p.unlink()
        prior_plasma = f"[General]\nSystemInstallDate={OLD}\n[ShowDonationMessage]\nyearLastSuppressedOrDonated={TODAY.year}\n"
        plasma.write_text(prior_plasma)
        run_child(env, server)
        assert json.loads(p.read_text()) == {"first_seen": TODAY.isoformat()}
        assert plasma.read_text() == prior_plasma
        assert not link.exists()
        # Existing current valid history and explicit opt-out are preserved.
        current = {"first_seen": OLD, "last_shown": TODAY.isoformat(), "opt_out": True}
        p.write_text(json.dumps(current))
        prior_state = p.read_bytes()
        run_child(env, server)
        assert p.read_bytes() == prior_state
        # If the native KDE module is unexpectedly running, a due current
        # reminder must never display a second simultaneous notification.
        def due():
            p.write_text(json.dumps({"first_seen": OLD}))
        due()
        daemon.modules.append("donationmessage")
        run_child(env, server)
        assert "last_shown" not in json.loads(p.read_text())
        daemon.modules.pop()
        daemon.autoload = True
        run_child(env, server)
        assert "last_shown" not in json.loads(p.read_text())
        daemon.autoload = False
        labels = {
            "de": ("Tuxphone unterstützen", "Unterstützen", "Nicht mehr anzeigen"),
            "en": ("Support Tuxphone", "Support us", "Don't ask again"),
            "fr": ("Soutenir Tuxphone", "Soutenir", "Ne plus afficher"),
            "it": ("Sostieni Tuxphone", "Sostieni", "Non mostrare più"),
            "es": ("Apoya Tuxphone", "Apoyar", "No mostrar más"),
            "nl": ("Steun Tuxphone", "Steunen", "Niet meer tonen"),
            "pt": ("Apoie o Tuxphone", "Apoiar", "Não mostrar mais"),
            "ja": ("Tuxphone を支援する", "支援する", "今後表示しない"),
        }
        # Exercise a real delayed reply beyond dbus-python's default 25s.
        # The service must keep waiting, record its acknowledged delivery,
        # and preserve its duplicate guard without reissuing Notify.
        due()
        server.delay_next = 30
        start = time.monotonic()
        run_child(env, server, "closed", deadline_seconds=60)
        assert time.monotonic() - start >= 30
        assert json.loads(p.read_text())["last_shown"] == TODAY.isoformat()
        run_child(env, server)
        print("Slow native Notify reply acknowledged once; duplicate guard passed.")

        for lang, (title, support, never) in labels.items():
            due()
            link.unlink(missing_ok=True)
            env["LANGUAGE"] = lang
            call = run_child(env, server, "support", parallel=lang == "de")
            app, replaces, icon, summary, body, actions, hints, timeout = call
            assert (app, replaces, icon, summary, timeout) == ("Tuxphone", 0, "tuxphone", title, 0)
            assert "Tuxphone" in body and "KDE" not in body
            assert actions == ["default", support, "support", support, "never", never]
            assert str(hints["desktop-entry"]) == "ch.spacefun.tuxphone-donation"
            assert json.loads(link.read_text()) == [
                "--user", "--collect", "--quiet", "--setenv=XDG_ACTIVATION_TOKEN=fixture-token",
                "/usr/bin/xdg-open", f"https://tuxphone.spacefun.ch/{lang}/#support",
            ]
            assert json.loads(p.read_text())["last_shown"] == TODAY.isoformat()
            link.unlink()
            run_child(env, server)  # immediate restart cannot spam
            assert not link.exists()
        due()
        run_child(env, server, "default")
        assert json.loads(link.read_text())[-1].endswith("/ja/#support")
        link.unlink()
        due()
        run_child(env, server, "never")
        assert json.loads(p.read_text())["opt_out"] is True
        assert not link.exists()
        run_child(env, server)
        due()
        run_child(env, server, "closed")
        assert json.loads(p.read_text())["last_shown"] == TODAY.isoformat()
        assert not link.exists()
        run_child(env, server)
        assert user_config.read_text() == prior
        assert plasma.read_text() == prior_plasma
        assert read("kded5rc", "Module-networkmanagement", "autoload", "false") == "true"
        print("Native KConfig old-user precedence, all 8 localized Notify payloads, real session D-Bus actions, opt-out, monthly guard, and duplicate lock passed.")


if __name__ == "__main__":
    main()
