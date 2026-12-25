#!/bin/sh
# Guest-side QA on the actual Plasma session. Never click the live support URL.
set -eu
test "$(id -un)" = user
test "$HOME" = /home/user
case ":${XDG_CONFIG_DIRS:-}:" in
    *:/usr/lib/tuxphone/settings-policy:*) ;;
    *) echo "Missing immutable policy in user manager"; exit 1;;
esac
state="${XDG_STATE_HOME:-$HOME/.local/state}/tuxphone/donation.json"
test -n "$(find /usr/lib/aarch64-linux-gnu/qt6/plugins -type f -name donationmessage.so -print -quit)"
test "$(kreadconfig6 --file kded5rc --group Module-donationmessage --key autoload --default true)" = false
for i in $(seq 1 30); do
    if native=$(busctl --user call org.kde.kded6 /kded org.kde.kded6 isModuleAutoloaded s donationmessage); then break; fi
    sleep 1
done
test "${native:-}" = 'b false'
modules=$(busctl --user call org.kde.kded6 /kded org.kde.kded6 loadedModules)
! printf '%s\n' "$modules" | grep -Fq '"donationmessage"'
systemctl --user is-active tuxphone-donation.timer
systemctl --user show -p Wants --value graphical-session.target | tr ' ' '\n' | grep -Fx tuxphone-donation.timer
wait_idle() {
    for i in $(seq 1 30); do
        if test "$(systemctl --user show -p ActiveState --value tuxphone-donation.service)" = inactive; then return; fi
        sleep 1
    done
    systemctl --user status tuxphone-donation.service
    return 1
}
case "$phase" in
    login)
        systemctl --user start tuxphone-donation.service
        wait_idle
        python3 - "$state" <<'PY'
import datetime, json, sys
from pathlib import Path
s = json.loads(Path(sys.argv[1]).read_text())
assert s["first_seen"] == datetime.date.today().isoformat(), s
assert "last_shown" not in s and not s.get("opt_out"), s
PY
        ;;
    ota)
        grep -Fx 'autoload=true' "${XDG_CONFIG_HOME:-$HOME/.config}/kded5rc"
        grep -Fx 'Keep=yes' "${XDG_CONFIG_HOME:-$HOME/.config}/kded5rc"
        systemctl --user start tuxphone-donation.service
        wait_idle
        python3 - "$state" <<'PY'
import datetime, json, sys
from pathlib import Path
p = Path(sys.argv[1])
s = json.loads(p.read_text())
today = datetime.date.today()
assert (today-datetime.date.fromisoformat(s["first_seen"])).days >= 59, s
assert s["last_shown"] == today.isoformat(), s
assert not s.get("opt_out"), s
# For this disposable VM, make the next reminder due to exercise the
# actual native notification path without changing the system clock.
s["last_shown"] = (today-datetime.timedelta(days=31)).isoformat()
p.write_text(json.dumps(s))
PY
        systemctl --user stop tuxphone-donation.timer
        log=$(mktemp)
        dbus-monitor --session "type='method_call',interface='org.freedesktop.Notifications',member='Notify'" >"$log" 2>&1 &
        monitor=$!
        trap 'kill "$monitor" 2>/dev/null || true; rm -f "$log"; systemctl --user stop tuxphone-donation.service' EXIT
        sleep 2
        systemctl --user start tuxphone-donation.service
        for i in $(seq 1 30); do
            if grep -Fq 'string "Soutenir Tuxphone"' "$log" && grep -Fq 'string "Ne plus afficher"' "$log"; then break; fi
            sleep 1
        done
        grep -F 'string "Tuxphone"' "$log"
        grep -F 'string "tuxphone"' "$log"
        grep -F 'string "Soutenir Tuxphone"' "$log"
        grep -F 'string "support"' "$log"
        grep -F 'string "never"' "$log"
        grep -F 'string "Ne plus afficher"' "$log"
        grep -F 'string "ch.spacefun.tuxphone-donation"' "$log"
        for i in $(seq 1 15); do
            if grep -Fq "$(date +%F)" "$state"; then break; fi
            sleep 1
        done
        grep -F "$(date +%F)" "$state"
        systemctl --user stop tuxphone-donation.service
        systemctl --user start tuxphone-donation.service
        wait_idle
        test "$(grep -Fc 'string "Soutenir Tuxphone"' "$log")" = 1
        systemctl --user start tuxphone-donation.timer
        ;;
    *) exit 1;;
esac
echo "Native KDED disabled only donationmessage; Tuxphone session timer and $phase checks passed."
