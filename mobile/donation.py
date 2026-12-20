#!/usr/bin/python3
"""Optional monthly Tuxphone donation notification, using the desktop D-Bus API."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

URL = "https://tuxphone.spacefun.ch/{}/#support"
INTERVAL_DAYS = 30
MESSAGES = {
  "de": [
    "Tuxphone unterstützen",
    "Tuxphone braucht deine Unterstützung. Spenden ermöglichen Entwicklung, Hardwaretests und Updates.",
    "Jetzt spenden",
    "Nein danke"
  ],
  "en": [
    "Support Tuxphone",
    "Tuxphone needs your support. Donations fund development, hardware testing and updates.",
    "Donate now",
    "No thanks"
  ],
  "fr": [
    "Soutenir Tuxphone",
    "Tuxphone a besoin de votre soutien. Vos dons financent le développement, les tests matériels et les mises à jour.",
    "Faire un don",
    "Non merci"
  ],
  "it": [
    "Sostieni Tuxphone",
    "Tuxphone ha bisogno del tuo sostegno. Le donazioni finanziano sviluppo, test hardware e aggiornamenti.",
    "Dona ora",
    "No, grazie"
  ],
  "es": [
    "Apoya Tuxphone",
    "Tuxphone necesita tu apoyo. Las donaciones financian el desarrollo, las pruebas de hardware y las actualizaciones.",
    "Donar ahora",
    "No, gracias"
  ],
  "nl": [
    "Steun Tuxphone",
    "Tuxphone heeft je steun nodig. Donaties financieren ontwikkeling, hardwaretests en updates.",
    "Doneer nu",
    "Nee, bedankt"
  ],
  "pt": [
    "Apoie o Tuxphone",
    "O Tuxphone precisa do seu apoio. As doações financiam o desenvolvimento, os testes de hardware e as atualizações.",
    "Doe agora",
    "Não, obrigado"
  ],
  "ja": [
    "Tuxphone を支援する",
    "Tuxphone には皆様の支援が必要です。寄付は開発、実機テスト、アップデートに役立ちます。",
    "寄付する",
    "今回はしない"
  ]
}

def language(env):
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for item in env.get(key, "").split(":"):
            lang = item.split(".")[0].replace("-", "_").split("_")[0].lower()
            if lang in MESSAGES:
                return lang
    return "en"

def messages(env):
    return MESSAGES[language(env)]

def parse_date(value):
    try:
        return dt.date.fromisoformat(value)
    except (ValueError, TypeError):
        return None

def eligible(today, first_seen, last_shown):
    return (today.year >= 2024
            and 14 <= (today - first_seen).days
            and (last_shown is None or
                 INTERVAL_DAYS <= (today - last_shown).days))

def load_state(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}

def save_state(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value) + "\n")
    tmp.replace(path)

def main():
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    today = dt.date.today()
    if today.year < 2024:
        return
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    path = root / "tuxphone" / "donation.json"
    state = load_state(path)
    first = parse_date(state.get("first_seen"))
    if not first or first > today:
        # Use Plasma's existing installation date if available (also on OTA).
        result = subprocess.run(
            ["kreadconfig6", "--file", str(root / "plasmashellstaterc"),
             "--group", "General", "--key", "SystemInstallDate"],
            capture_output=True, text=True, check=False)
        first = parse_date(result.stdout.strip()) or today
        if first > today or first.year < 2024:
            first = today
        state["first_seen"] = first.isoformat()
        save_state(path, state)
    last = parse_date(state.get("last_shown"))
    # Migrate any annual reminder state conservatively and handle clock changes.
    if (last is None and state.get("last_year") == today.year) or (last and last > today):
        last = today
        state["last_shown"] = today.isoformat()
        state.pop("last_year", None)
        save_state(path, state)
    if not eligible(today, first, last):
        return
    # If the user explicitly re-enables the KDE module, avoid duplicate prompts.
    config = subprocess.run(["kreadconfig6", "--file", "kded5rc", "--group",
                             "Module-donationmessage", "--key", "autoload",
                             "--default", "false"], capture_output=True, text=True)
    if config.returncode != 0 or config.stdout.strip().lower() != "false":
        return
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    api = dbus.Interface(bus.get_object("org.freedesktop.Notifications",
                         "/org/freedesktop/Notifications"),
                         "org.freedesktop.Notifications")
    if "actions" not in api.GetCapabilities():
        return
    loop = GLib.MainLoop()
    notification_id = None

    def action(id_, key):
        if id_ != notification_id:
            return
        if key in ("donate", "default"):
            subprocess.run(["systemd-run", "--user", "--collect", "--quiet",
                            "/usr/bin/xdg-open", URL.format(language(os.environ))], check=False)
        try:
            api.CloseNotification(dbus.UInt32(id_))
        finally:
            loop.quit()

    def closed(id_, reason):
        if id_ == notification_id:
            loop.quit()

    for name, handler in (("ActionInvoked", action), ("NotificationClosed", closed)):
        bus.add_signal_receiver(handler, signal_name=name,
            dbus_interface="org.freedesktop.Notifications",
            bus_name="org.freedesktop.Notifications",
            path="/org/freedesktop/Notifications")
    title, body, donate, dismiss = messages(os.environ)
    notification_id = api.Notify("Tuxphone", dbus.UInt32(0), "help-donate",
        title, body, ["default", donate, "donate", donate, "dismiss", dismiss],
        dbus.Dictionary({"urgency": dbus.Byte(1)}, signature="sv"), dbus.Int32(0))
    state["last_shown"] = today.isoformat()
    state.pop("last_year", None)
    save_state(path, state)
    # Keep action handling alive without holding the graphical session indefinitely.
    def expire():
        try:
            api.CloseNotification(dbus.UInt32(notification_id))
        finally:
            loop.quit()
        return False
    GLib.timeout_add_seconds(12 * 60 * 60, expire)
    loop.run()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Tuxphone donation notice unavailable: {exc}", file=sys.stderr)
        sys.exit(1)
