#!/usr/bin/python3
"""Optional, local Tuxphone donation reminder; no tracking or network checks."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

URL = "https://tuxphone.spacefun.ch/{}/#support"
DESKTOP_ENTRY = "ch.spacefun.tuxphone-donation"
INTERVAL_DAYS = 30
GRACE_DAYS = 14
MESSAGES = {
    "de": ("Tuxphone unterstützen",
           "Wenn dir Tuxphone gefällt, freuen wir uns über deine Unterstützung. Spenden helfen bei Entwicklung, Hardwaretests und Updates.",
           "Unterstützen", "Nicht mehr anzeigen"),
    "en": ("Support Tuxphone",
           "If you enjoy Tuxphone, we’d love your support. Donations help with development, device testing and updates.",
           "Support us", "Don't ask again"),
    "fr": ("Soutenir Tuxphone",
           "Si tu apprécies Tuxphone, ton soutien est bienvenu. Les dons aident au développement, aux tests matériels et aux mises à jour.",
           "Soutenir", "Ne plus afficher"),
    "it": ("Sostieni Tuxphone",
           "Se ti piace Tuxphone, il tuo sostegno è prezioso. Le donazioni aiutano lo sviluppo, i test sui dispositivi e gli aggiornamenti.",
           "Sostieni", "Non mostrare più"),
    "es": ("Apoya Tuxphone",
           "Si disfrutas de Tuxphone, agradecemos tu apoyo. Las donaciones ayudan al desarrollo, las pruebas de dispositivos y las actualizaciones.",
           "Apoyar", "No mostrar más"),
    "nl": ("Steun Tuxphone",
           "Als je Tuxphone fijn vindt, waarderen we je steun. Donaties helpen bij ontwikkeling, het testen van toestellen en updates.",
           "Steunen", "Niet meer tonen"),
    "pt": ("Apoie o Tuxphone",
           "Se você gosta do Tuxphone, seu apoio é muito bem-vindo. As doações ajudam no desenvolvimento, nos testes de aparelhos e nas atualizações.",
           "Apoiar", "Não mostrar mais"),
    "ja": ("Tuxphone を支援する",
           "Tuxphone を気に入っていただけたら、ぜひご支援ください。寄付は開発、実機テスト、アップデートに役立ちます。",
           "支援する", "今後表示しない"),
}


def language(env):
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for item in env.get(key, "").split(":"):
            lang = item.split(".")[0].replace("-", "_").split("_")[0].lower()
            if lang in MESSAGES:
                return lang
    return "en"


def parse_date(value):
    try:
        return dt.date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def eligible(today, state):
    first = parse_date(state.get("first_seen"))
    last = parse_date(state.get("last_shown"))
    return (
        today.year >= 2024 and state.get("opt_out") is not True
        and first is not None and (today - first).days >= GRACE_DAYS
        and (last is None or (today - last).days >= INTERVAL_DAYS)
    )


def migrated_state(today, state, install_date=None, kde_suppressed_year=None):
    """Carry only dates forward; never change KDE's state or automatic settings."""
    result = state.copy()
    first = parse_date(result.get("first_seen"))
    if first is None or first > today or first.year < 2024:
        first = parse_date(install_date)
        if first is None or first > today or first.year < 2024:
            first = today
        result["first_seen"] = first.isoformat()
    last = parse_date(result.get("last_shown"))
    # The older Tuxphone draft used an annual state. If an existing user
    # already dismissed/donated via KDE this year, do not ask again immediately.
    year = str(today.year)
    if ("last_shown" in result and last is None) or (last and last > today) or (
        last is None and (str(result.get("last_year")) == year or str(kde_suppressed_year) == year)
    ):
        result["last_shown"] = today.isoformat()
    result.pop("last_year", None)
    return result


def load_state(path):
    try:
        result = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    # If a user's saved opt-out or dates cannot be read, do not silently reset
    # them and show a new notification.
    if not isinstance(result, dict) or (
        "opt_out" in result and not isinstance(result["opt_out"], bool)
    ):
        raise ValueError("Invalid Tuxphone donation state")
    return result


def save_state(path, value):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, prefix=".donation-", delete=False
    ) as tmp:
        name = Path(tmp.name)
        try:
            json.dump(value, tmp)
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    try:
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


def read_kconfig(file, group, key, default=""):
    result = subprocess.run(
        ["kreadconfig6", "--file", str(file), "--group", group,
         "--key", key, "--default", default],
        capture_output=True, text=True, check=True, timeout=10,
    )
    return result.stdout.strip()


def kde_suppressed(bus):
    """Never duplicate the KDE prompt if the actual daemon/policy is different."""
    if read_kconfig("kded5rc", "Module-donationmessage", "autoload", "true").lower() != "false":
        return False
    if not bus.name_has_owner("org.kde.kded6"):
        return False
    daemon = bus.get_object("org.kde.kded6", "/kded")
    return (not bool(daemon.isModuleAutoloaded("donationmessage", dbus_interface="org.kde.kded6"))
            and "donationmessage" not in daemon.loadedModules(dbus_interface="org.kde.kded6"))


def open_support(lang, activation_token=None):
    # Only an explicit click starts the default browser. A transient user unit
    # survives this notification service finishing when the action is used.
    command = ["systemd-run", "--user", "--collect", "--quiet"]
    if activation_token:
        command.append("--setenv=XDG_ACTIVATION_TOKEN=" + activation_token)
    command.extend(["/usr/bin/xdg-open", URL.format(lang)])
    subprocess.run(command, check=True, timeout=15)


def notify(path, state, today, bus):
    import dbus
    from gi.repository import GLib
    if not bus.name_has_owner("org.freedesktop.Notifications") or not kde_suppressed(bus):
        return
    api = dbus.Interface(bus.get_object("org.freedesktop.Notifications",
                         "/org/freedesktop/Notifications"),
                         "org.freedesktop.Notifications")
    if "actions" not in api.GetCapabilities():
        return
    loop = GLib.MainLoop()
    notification_id = None
    token = None
    done = False
    lang = language(os.environ)

    def close():
        nonlocal done
        if done:
            return False
        done = True
        if notification_id is not None:
            try:
                api.CloseNotification(dbus.UInt32(notification_id))
            finally:
                loop.quit()
        else:
            loop.quit()
        return False

    def activated(id_, activation_token):
        nonlocal token
        if id_ == notification_id:
            token = str(activation_token)

    def action(id_, key):
        if id_ != notification_id or done:
            return
        try:
            if key in ("default", "support"):
                open_support(lang, token)
            elif key == "never":
                state["opt_out"] = True
                save_state(path, state)
        except Exception as exc:
            print(f"Tuxphone donation action failed: {exc}", file=sys.stderr)
        finally:
            close()

    def closed(id_, reason):
        nonlocal done
        if id_ == notification_id:
            done = True
            loop.quit()

    for name, handler in (("ActivationToken", activated), ("ActionInvoked", action),
                          ("NotificationClosed", closed)):
        bus.add_signal_receiver(
            handler, signal_name=name, dbus_interface="org.freedesktop.Notifications",
            bus_name="org.freedesktop.Notifications", path="/org/freedesktop/Notifications",
        )
    title, body, support, never = MESSAGES[lang]
    notification_id = api.Notify(
        "Tuxphone", dbus.UInt32(0), "tuxphone", title, body,
        ["default", support, "support", support, "never", never],
        dbus.Dictionary({"urgency": dbus.Byte(1), "desktop-entry": DESKTOP_ENTRY}, signature="sv"),
        dbus.Int32(0),
    )
    # Persist a successful delivery, regardless of clicking, ignoring, or closing.
    state["last_shown"] = today.isoformat()
    try:
        save_state(path, state)
    except Exception:
        close()
        raise
    GLib.timeout_add_seconds(12 * 60 * 60, close)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, close)
    loop.run()


def main():
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop

    today = dt.date.today()
    if today.year < 2024:
        return
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    path = root / "tuxphone" / "donation.json"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # An explicit launch and the timer must not show two notifications together.
    with (path.parent / "donation.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        state = load_state(path)
        if state.get("opt_out") is True:
            return
        plasma = root / "plasmashellstaterc"
        migrated = migrated_state(
            today, state,
            read_kconfig(plasma, "General", "SystemInstallDate"),
            read_kconfig(plasma, "ShowDonationMessage", "yearLastSuppressedOrDonated"),
        )
        if migrated != state:
            save_state(path, migrated)
        if not eligible(today, migrated):
            return
        DBusGMainLoop(set_as_default=True)
        notify(path, migrated, today, dbus.SessionBus())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Tuxphone donation notice unavailable: {exc}", file=sys.stderr)
        sys.exit(1)
