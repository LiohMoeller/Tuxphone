#!/bin/sh
# Mandatory native QA only, after installing a genuine signed OTA in a disposable guest.
# Arguments: owner, pending signed version, phone|desktop.
set -eu
owner=$1 version=$2 form=$3
case "$owner:$form" in user:phone|astronaut:desktop) ;; *) exit 2;; esac
case "$version" in *[!0-9]*|'') exit 2;; esac
test "${#version}" = 14
test "$(id -u)" = 0
uid=$(id -u "$owner")
home=$(getent passwd "$owner" | cut -d: -f6)
runtime="/run/user/$uid"
test -S "$runtime/bus"
shellpid=$(pgrep -u "$owner" -x plasmashell | head -1)
test -n "$shellpid"
wayland=$(tr '\000' '\n' <"/proc/$shellpid/environ" | sed -n 's/^WAYLAND_DISPLAY=//p' | head -1)
test -n "$wayland"
test -S "$runtime/$wayland"
pgrep -u "$owner" -x kwin_wayland >/dev/null
. /usr/lib/os-release
test "$VERSION_ID" != "$version"
test "$(printf '%s\n%s\n' "$VERSION_ID" "$version" | sort | tail -1)" = "$version"
as_user() {
    runuser -u "$owner" -- env HOME="$home" XDG_RUNTIME_DIR="$runtime" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" WAYLAND_DISPLAY="$wayland" "$@"
}
dbus_call() { as_user busctl --user --timeout=30s call "$@"; }
name_pid() {
    dbus_call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetConnectionUnixProcessID s "$1" |
        awk '$1=="u" {print $2}'
}
no_name() {
    test "$(dbus_call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus NameHasOwner s "$1")" = "b false"
}
# Verify the actual seat owner and Wayland login before querying sysupdated.
# A runuser child of the root QGA service is not in the active local session;
# v263's Describe uses org.freedesktop.sysupdate1.check, which correctly
# rejects that context without authentication. Use exactly the owner's
# existing user manager, like the real Tuxupdate window and updatectl path.
session=$(loginctl show-seat seat0 --property=ActiveSession --value)
test -n "$session"
properties=$(loginctl show-session "$session" --property=User --property=Active \
    --property=Remote --property=Class --property=Seat --property=Type)
for expected in "User=$uid" Active=yes Remote=no Class=user Seat=seat0 Type=wayland; do
    printf '%s\n' "$properties" | grep -Fxq "$expected"
done
echo "TUXUPDATE_NATIVE_ACTIVE_WAYLAND uid=$uid session=$session"
dpms_mode() {
    as_user timeout 30s /usr/bin/python3 -I - <<'NATIVE_DPMS'
# TUXUPDATE_NATIVE_INJECT_DPMS_PROBE
NATIVE_DPMS
}
assert_seat_unlocked() {
    phase=$1
    locked=$(dbus_call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive) || return 1
    hint=$(loginctl show-session "$session" --property=LockedHint --value) || return 1
    echo "TUXUPDATE_NATIVE_LOCK_STATE phase=$phase saver=$locked logind=$hint"
    test "$(loginctl show-seat seat0 --property=ActiveSession --value)" = "$session" || return 1
    test "$locked" = "b false" || return 1
    test "$hint" = "no" || return 1
    inhibitors=$(as_user busctl --user --timeout=30s get-property \
        org.kde.Solid.PowerManagement.PolicyAgent /org/kde/Solid/PowerManagement/PolicyAgent \
        org.kde.Solid.PowerManagement.PolicyAgent ActiveInhibitions) || return 1
    printf '%s\n' "$inhibitors" | grep -Eq '"(sleep:)?idle" "Tuxphone-QA-keyboard" "Native-keyboard-QA" "block" [0-9]+( |$)' || return 1
    dpms_status=$(dpms_mode) || return 1
    echo "TUXUPDATE_NATIVE_DISPLAY_STATE phase=$phase $dpms_status"
    test "$dpms_status" = "dpms mode: on" || return 1
    echo "TUXUPDATE_NATIVE_UNLOCKED_INHIBITED $phase"
}
assert_seat_unlocked before-signed-probe
# Actual systemd-sysupdated authoritative state, not a manufactured UI or mock bus.
systemd-run --quiet --wait --pipe --collect --user --machine="$owner@.host" \
    --unit="tuxupdate-native-probe-$(date +%s%N).service" --property=Type=exec \
    /usr/bin/python3 -I - "$version" "$uid" <<'PY'
import dbus,json,os,sys
version,uid=sys.argv[1],int(sys.argv[2])
assert uid != 0 and os.getresuid() == (uid,uid,uid),os.getresuid()
prefix=f"0::/user.slice/user-{uid}.slice/user@{uid}.service/"
assert any(line.startswith(prefix) for line in open("/proc/self/cgroup")), "Probe is not in the owner's user manager"
print("TUXUPDATE_NATIVE_PROBE_IDENTITY",uid,os.getpid(),flush=True)
b=dbus.SystemBus()
svc="org.freedesktop.sysupdate1"
manager=dbus.Interface(b.get_object(svc,"/org/freedesktop/sysupdate1"),svc+".Manager")
target=dbus.Interface(b.get_object(svc,"/org/freedesktop/sysupdate1/target/host"),svc+".Target")
assert not any(str(j[1]) in ("acquire","install","update","vacuum") for j in manager.ListJobs(timeout=120))
assert str(target.GetVersion(timeout=120))==version
state=json.loads(str(target.Describe(version,dbus.UInt64(1),timeout=120)))
assert state["version"]==version and state["installed"] is True,state
for key in ("partial","pending","incomplete","obsolete"):
    assert state[key] is False,state
print("TUXUPDATE_NATIVE_SIGNED_PENDING",version)
PY
# Verify the actual session notification daemon. No mock service takes its name.
server_owner=$(dbus_call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetNameOwner s org.freedesktop.Notifications | awk '$1=="s" {gsub(/"/,"",$2); print $2}')
case "$server_owner" in :[0-9]*.[0-9]*) ;; *) exit 1;; esac
serverpid=$(name_pid "$server_owner")
test -n "$serverpid"
test "$(cat "/proc/$serverpid/comm")" = plasmashell
test "$serverpid" = "$shellpid"
echo "TUXUPDATE_NATIVE_NOTIFICATION_SERVER plasmashell pid=$serverpid"
restore_check=false
restore_retry=false
if as_user systemctl --user is-active --quiet tuxupdate-check.timer; then restore_check=true; fi
if as_user systemctl --user is-active --quiet tuxupdate-retry.timer; then restore_retry=true; fi
as_user systemctl --user stop tuxupdate-check.timer tuxupdate-retry.timer tuxupdate-check.service tuxupdate-retry.service
! pgrep -u "$owner" -x tuxupdate
folder=$(mktemp -d /run/tuxupdate-native-qa.XXXXXXXX)
chmod 755 "$folder"
log="$folder/notifications.log"
monitor=
sysmonitor=
unit=
plugin=
phase=setup
config=
cleanup() {
    result=$?
    trap - EXIT
    if test "$result" != 0; then
        if test -n "$config"; then
            grep -E '^notifiedRebootVersion=' "$config/Spacefun/Tuxupdate.conf" >&2 || echo "TUXUPDATE_NATIVE_ACK_MISSING_BEFORE_STOP" >&2
        fi
        dbus_call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus NameHasOwner s "ch.spacefun.Tuxupdate.RestartVisible.v$version" >&2 || :
    fi
    if test -n "$unit"; then as_user systemctl --user stop "$unit" || result=1; fi
    if test -n "$plugin"; then
        dbus_call org.kde.KWin /Scripting org.kde.kwin.Scripting unloadScript s "$plugin" >/dev/null || result=1
    fi
    if test -n "$monitor"; then kill "$monitor" 2>/dev/null || :; wait "$monitor" 2>/dev/null || :; fi
    if test -n "$sysmonitor"; then kill "$sysmonitor" 2>/dev/null || :; wait "$sysmonitor" 2>/dev/null || :; fi
    if "$restore_check"; then as_user systemctl --user start tuxupdate-check.timer || result=1; fi
    if "$restore_retry"; then as_user systemctl --user start tuxupdate-retry.timer || result=1; fi
    if test "$result" != 0; then
        echo "Native restart-notification QA failed ($form) phase=$phase" >&2
        echo "TUXUPDATE_NATIVE_FAILURE_NOTIFY_COUNT $(notify_count)" >&2 || :
        report_notify_evidence >&2 || :
        assert_seat_unlocked failure >&2 || :
        tail -n 160 "$log" >&2 || :
        journalctl -b --no-pager _UID="$uid" -g 'TUXUPDATE_NATIVE_' -n 80 >&2 || :
        journalctl -b --no-pager _UID="$uid" _COMM=tuxupdate -n 80 >&2 || :
    fi
    rm -rf "$folder"
    exit "$result"
}
trap cleanup EXIT
# Listen before the first window starts; NameLost confirms bus-monitor handshake.
as_user dbus-monitor --session \
    "type='method_call',interface='org.freedesktop.Notifications',member='Notify'" \
    "type='method_return',sender='$server_owner'" \
    "type='error',sender='$server_owner'" >"$log" 2>&1 &
monitor=$!
for n in $(seq 1 120); do
    grep -q 'member=NameLost' "$log" && break
    kill -0 "$monitor"
    sleep 1
done
grep -q 'member=NameLost' "$log"
notify_count() {
    # All genuine Tuxupdate Notify calls; never filter translated titles.
    python3 -I - "$log" <<'PY'
from pathlib import Path
import re,sys
s=Path(sys.argv[1]).read_text(errors="replace")
blocks=re.split(r"(?m)^(?:method call|method return|error|signal) ",s)
print(sum("interface=org.freedesktop.Notifications; member=Notify" in b
          and 'string "Tuxupdate"' in b
          and 'string "system-software-update"' in b
          and 'string "desktop-entry"' in b
          and 'string "ch.spacefun.tuxupdate"' in b for b in blocks))
PY
}
report_notify_evidence() {
    python3 -I - "$log" "$server_owner" <<'PYREPLY'
from pathlib import Path
import re,sys
blocks=re.split(r"(?m)(?=^(?:method call|method return|error|signal) )",Path(sys.argv[1]).read_text(errors="replace"))
for call in blocks:
    if not call.startswith("method call ") or not all(x in call for x in (
        "interface=org.freedesktop.Notifications; member=Notify", 'string "Tuxupdate"',
        'string "system-software-update"', 'string "desktop-entry"', 'string "ch.spacefun.tuxupdate"')):
        continue
    header=call.splitlines()[0]
    sender=re.search(r"\bsender=(:[\d.]+)\b",header)
    serial=re.search(r"\bserial=(\d+)\b",header)
    if not sender or not serial:
        print("TUXUPDATE_NATIVE_NOTIFY_UNPARSED",header)
        continue
    found=[]
    for reply in blocks:
        if not reply.startswith(("method return ","error ")) or not reply.splitlines():
            continue
        h=reply.splitlines()[0]
        if (f"sender={sys.argv[2]} " in h and
            re.search(r"\bdestination="+re.escape(sender[1])+r"\b",h) and
            re.search(r"\breply_serial="+serial[1]+r"\b",h)):
            found.append(reply.rstrip())
    print("TUXUPDATE_NATIVE_NOTIFY_CALL",header)
    print("\n".join(found) if found else "TUXUPDATE_NATIVE_NOTIFY_REPLY_NOT_OBSERVED")
PYREPLY
}
# KWin scripts drive and independently observe real windows, not Qt mock properties.
load_script() {
    plugin=$1
    id=$(dbus_call org.kde.KWin /Scripting org.kde.kwin.Scripting loadScript ss "$folder/focus.js" "$plugin" |
        awk '$1=="i" {print $2}')
    test -n "$id"
    test "$id" -ge 0
    dbus_call org.kde.KWin "/Scripting/Script$id" org.kde.kwin.Script run >/dev/null
}
unload_script() {
    dbus_call org.kde.KWin /Scripting org.kde.kwin.Scripting unloadScript s "$plugin" >/dev/null
    plugin=
}
marker_present() {
    journalctl -b --no-pager _UID="$uid" -o cat |
        grep -Fq "$1"
}
wait_marker() {
    for n in $(seq 1 120); do
        marker_present "$1" && return
        sleep 1
    done
    return 1
}
register_window_policy() {
    mode=$1 marker=$2
    cat >"$folder/focus.js" <<JS
function policy(w) {
    if (!w || w.caption !== "Tuxupdate") return;
    if ("$mode" === "foreground") {
        w.minimized = false;
        workspace.activeWindow = w;
    } else {
        w.minimized = true;
    }
    print("$marker POLICY " + w.pid + " " + (w.minimized ? "minimized" : "visible") + " " +
        (workspace.activeWindow === w ? "active" : "inactive"));
}
workspace.windowAdded.connect(policy);
workspace.windowList().forEach(policy);
JS
    chmod 644 "$folder/focus.js"
    load_script "tuxupdate-native-qa-$marker"
}
observe_window() {
    mode=$1 pid=$2 marker=$3
    # A fresh independent compositor query must identify the expected PID exactly.
    cat >"$folder/focus.js" <<JS
var matches = workspace.windowList().filter(function(w) {
    return w.pid === $pid && w.caption === "Tuxupdate";
});
if (matches.length === 1) {
    let w=matches[0];
    let active=(workspace.activeWindow === w);
    print("$marker FOCUS " + w.pid + " " + (w.minimized ? "minimized" : "visible") + " " +
        (active ? "active" : "inactive"));
}
JS
    chmod 644 "$folder/focus.js"
    load_script "tuxupdate-native-qa-read-$marker"
    if test "$mode" = foreground; then
        wait_marker "$marker FOCUS $pid visible active"
    else
        wait_marker "$marker FOCUS $pid minimized inactive"
    fi
    unload_script
}
new_config() {
    config="$folder/$1"
    install -d -m700 -o "$owner" -g "$(id -g "$owner")" "$config" "$config/Spacefun"
    printf '[General]\nautoCheck=false\nautoDownload=false\nnotificationsEnabled=true\n' > "$config/Spacefun/Tuxupdate.conf"
    chown "$owner:$(id -g "$owner")" "$config/Spacefun/Tuxupdate.conf"
    chmod 600 "$config/Spacefun/Tuxupdate.conf"
}
start_app() {
    mode=$1
    assert_seat_unlocked "$mode-start"
    token=$(date +%s%N)
    unit="tuxupdate-native-qa-$mode-$token.service"
    marker="TUXUPDATE_NATIVE_${mode}_$token"
    register_window_policy "$mode" "$marker"
    if test "$form" = phone; then platform=phone:handset; else platform=desktop; fi
    as_user systemd-run --user --unit="$unit" --collect --property=Type=exec \
        --setenv="XDG_CONFIG_HOME=$config" --setenv="WAYLAND_DISPLAY=$wayland" \
        --setenv="QT_QPA_PLATFORM=wayland" --setenv="PLASMA_PLATFORM=$platform" \
        --setenv=LC_ALL=C.UTF-8 --setenv=LANG=C.UTF-8 /usr/bin/tuxupdate
    pid=$(as_user systemctl --user show -p MainPID --value "$unit")
    test "$pid" -gt 0
    test "$(readlink "/proc/$pid/exe")" = /usr/bin/tuxupdate
    # Verify policy callback ran for the actual process. Later query checks
    # final state independently, even if activation initially needed to settle.
    if test "$mode" = foreground; then
        wait_marker "$marker POLICY $pid visible"
    else
        wait_marker "$marker POLICY $pid minimized"
    fi
    unload_script
    observe_window "$mode" "$pid" "$marker"
}
stop_app() {
    as_user systemctl --user stop "$unit"
    unit=
    no_name "ch.spacefun.Tuxupdate.RestartVisible.v$version"
}
wait_ack() {
    for n in $(seq 1 180); do
        if grep -Fxq "notifiedRebootVersion=$version" "$config/Spacefun/Tuxupdate.conf"; then return; fi
        as_user systemctl --user is-active --quiet "$unit"
        sleep 1
    done
    return 1
}
wait_notify_count() {
    expected=$1
    for n in $(seq 1 60); do
        actual=$(notify_count)
        test "$actual" -le "$expected" || return 1
        if test "$actual" -eq "$expected"; then return; fi
        as_user systemctl --user is-active --quiet "$unit"
        sleep 1
    done
    return 1
}
baseline=$(notify_count)
phase=foreground-start
new_config foreground
start_app foreground
phase=foreground-ack
wait_ack
phase=foreground-visible-owner
test "$(name_pid ch.spacefun.Tuxupdate.RestartVisible.v"$version")" = "$pid"
# Allow genuine notification delivery time even at a slow emulated session.
sleep 3
phase=foreground-notify-count
test "$(notify_count)" = "$baseline"
phase=foreground-compositor
observe_window foreground "$pid" "${marker}_foreground_complete"
assert_seat_unlocked foreground-complete
test "$(notify_count)" = "$baseline"
echo "TUXUPDATE_NATIVE_FOREGROUND $form $version PASS"
stop_app
phase=background-start
new_config background
start_app background
phase=background-ack
wait_ack
phase=background-visible-owner
no_name "ch.spacefun.Tuxupdate.RestartVisible.v$version"
phase=background-notify-count
wait_notify_count "$((baseline+1))"
phase=background-compositor
observe_window background "$pid" "${marker}_background_complete"
assert_seat_unlocked background-complete
test "$(notify_count)" = "$((baseline+1))"
echo "TUXUPDATE_NATIVE_BACKGROUND $form $version PASS"
stop_app
# Observe the actual system D-Bus calls by this new process. Its final
# ListJobs after Describe proves the reconciliation advanced to its final
# native-state guard, so no duplicate is not merely startup delay.
phase=duplicate-start
syslog="$folder/system.log"
dbus-monitor --system \
    "type='method_call',interface='org.freedesktop.sysupdate1.Target',member='Describe'" \
    "type='method_call',interface='org.freedesktop.sysupdate1.Manager',member='ListJobs'" >"$syslog" 2>&1 &
sysmonitor=$!
for n in $(seq 1 60); do
    grep -q 'member=NameLost' "$syslog" && break
    kill -0 "$sysmonitor"
    sleep 1
done
grep -q 'member=NameLost' "$syslog"
start_app background
post_describe_sender() {
    python3 -I - "$syslog" <<'PYBUS'
from pathlib import Path
import re,sys
seen=set()
for line in Path(sys.argv[1]).read_text(errors="replace").splitlines():
    m=re.search(r"sender=(:[0-9.]+)",line)
    if not m: continue
    sender=m[1]
    if "interface=org.freedesktop.sysupdate1.Target; member=Describe" in line:
        seen.add(sender)
    if "interface=org.freedesktop.sysupdate1.Manager; member=ListJobs" in line and sender in seen:
        print(sender)
PYBUS
}
phase=duplicate-authoritative-state
confirmed=false
for n in $(seq 1 180); do
    for sender in $(post_describe_sender); do
        actual=$(busctl --system call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetConnectionUnixProcessID s "$sender" 2>/dev/null || :)
        if test "$actual" = "u $pid"; then confirmed=true; break; fi
    done
    "$confirmed" && break
    sleep 1
done
"$confirmed"
phase=duplicate-observation
sleep 3
as_user systemctl --user is-active --quiet "$unit"
no_name "ch.spacefun.Tuxupdate.RestartVisible.v$version"
test "$(notify_count)" = "$((baseline+1))"
grep -Fxq "notifiedRebootVersion=$version" "$config/Spacefun/Tuxupdate.conf"
observe_window background "$pid" "${marker}_duplicate_complete"
assert_seat_unlocked duplicate-complete
echo "TUXUPDATE_NATIVE_DUPLICATE $form $version PASS"
stop_app
