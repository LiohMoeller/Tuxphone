#!/bin/sh
# Guest-side QA on the actual Plasma session. Never click the live support URL.
set -eu
stage() { printf 'Donation QA (%s): %s\n' "$phase" "$1"; }
stage "checking native KDE policy and session timer"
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
if printf '%s\n' "$modules" | grep -Fq '"donationmessage"'; then
    echo "Unexpected KDE donation module is loaded" >&2
    exit 1
fi
systemctl --user is-active tuxphone-donation.timer
systemctl --user show -p Wants --value graphical-session.target | tr ' ' '\n' | grep -Fx tuxphone-donation.timer
stage "KDED policy and active timer verified"
wait_idle() {
    # Type=simple start returns before Python and native KConfig have finished.
    # Under TCG even the first-login state-only path can exceed 30 seconds.
    for i in $(seq 1 120); do
        case "$(systemctl --user show -p ActiveState --value tuxphone-donation.service)" in
            inactive)
                test "$(systemctl --user show -p Result --value tuxphone-donation.service)" = success
                stage "donation service completed successfully"
                return;;
            failed)
                systemctl --user status tuxphone-donation.service >&2 || true
                return 1;;
        esac
        sleep 1
    done
    systemctl --user status tuxphone-donation.service >&2 || true
    echo "Donation service still active after bounded completion wait" >&2
    return 1
}
case "$phase" in
    login)
        stage "checking first-login state"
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
        stage "checking preserved current reminder state and unrelated KDE configuration"
        grep -Fx 'autoload=true' "${XDG_CONFIG_HOME:-$HOME/.config}/kded5rc"
        grep -Fx 'Keep=yes' "${XDG_CONFIG_HOME:-$HOME/.config}/kded5rc"
        # The timer was verified active above. Stop it before deliberately
        # making the reminder due, so it cannot race the monitor below.
        systemctl --user stop tuxphone-donation.timer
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
assert str(s.get("last_year")) == str(today.year), s
# For this disposable VM, make the next reminder due to exercise the
# actual native notification path without changing the system clock.
s["last_shown"] = (today-datetime.timedelta(days=31)).isoformat()
p.write_text(json.dumps(s))
PY
        stage "current reminder state preserved; observing native notification"
        log=$(mktemp)
        dbus-monitor --session "type='method_call',interface='org.freedesktop.Notifications',member='Notify'" >"$log" 2>&1 &
        monitor=$!
        cleanup() {
            status=$?
            trap - EXIT
            kill "$monitor" 2>/dev/null || true
            if test "$status" -ne 0; then
                echo "Native notification monitor output:" >&2
                tail -n 80 "$log" >&2 || true
            fi
            rm -f "$log"
            if ! systemctl --user stop tuxphone-donation.service; then status=1; fi
            exit "$status"
        }
        trap cleanup EXIT
        # dbus-monitor receives NameLost after successfully entering monitor
        # mode; wait for that native handshake, not an arbitrary sleep.
        monitor_ready=false
        for i in $(seq 1 30); do
            if grep -Fq 'member=NameLost' "$log"; then monitor_ready=true; break; fi
            kill -0 "$monitor"
            sleep 1
        done
        test "$monitor_ready" = true
        systemctl --user start tuxphone-donation.service
        # Type=simple start returns before Python imports or the KDE D-Bus
        # checks. TCG may schedule those well after the former 30s bound.
        # Never retry or synthesize Notify: this is one real service start.
        notification_ready=false
        for i in $(seq 1 120); do
            if grep -Fq 'string "Soutenir Tuxphone"' "$log" && grep -Fq 'string "Ne plus afficher"' "$log"; then
                notification_ready=true; break
            fi
            kill -0 "$monitor"
            case "$(systemctl --user show -p ActiveState --value tuxphone-donation.service)" in
                inactive|failed)
                    echo "Donation service ended before native notification" >&2
                    systemctl --user status tuxphone-donation.service >&2 || true
                    exit 1;;
            esac
            sleep 1
        done
        if test "$notification_ready" != true; then
            systemctl --user status tuxphone-donation.service >&2 || true
            echo "Native donation notification not received within 120s" >&2
            exit 1
        fi
        grep -F 'string "Tuxphone"' "$log"
        grep -F 'string "tuxphone"' "$log"
        grep -F 'string "Soutenir Tuxphone"' "$log"
        grep -F 'string "support"' "$log"
        grep -F 'string "never"' "$log"
        grep -F 'string "Ne plus afficher"' "$log"
        grep -F 'string "ch.spacefun.tuxphone-donation"' "$log"
        stage "localized native notification and actions verified"
        # Notify can be visible on the bus before Plasma replies with its ID.
        # Require the real successful acknowledgement and persisted state.
        shown_pattern='"last_shown"[[:space:]]*:[[:space:]]*"'"$(date +%F)"'"'
        for i in $(seq 1 120); do
            if grep -Eq "$shown_pattern" "$state"; then break; fi
            case "$(systemctl --user show -p ActiveState --value tuxphone-donation.service)" in
                inactive|failed)
                    echo "Donation service ended without confirmed delivery" >&2
                    systemctl --user status tuxphone-donation.service >&2 || true
                    exit 1;;
            esac
            sleep 1
        done
        grep -E "$shown_pattern" "$state"
        stage "checking monthly duplicate guard"
        systemctl --user stop tuxphone-donation.service
        systemctl --user start tuxphone-donation.service
        wait_idle
        test "$(grep -Fc 'string "Soutenir Tuxphone"' "$log")" = 1
        systemctl --user start tuxphone-donation.timer
        stage "duplicate guard verified and timer restored"
        ;;
    *) exit 1;;
esac
echo "Native KDED disabled only donationmessage; Tuxphone session timer and $phase checks passed."
