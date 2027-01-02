#!/bin/sh
# Mandatory native QA only, after installing a genuine signed OTA in a disposable guest.
# Arguments: owner, pending signed version, phone|desktop.
set -eu
owner=$1 version=$2 form=$3
case "$owner:$form" in user:phone|astronaut:desktop) ;; *) exit 2;; esac
case "$version" in *[!0-9]*|'') exit 2;; esac
test "${#version}" = 14
test "$(id -u)" = 0
test "$(cat /usr/lib/tuxphone/tuxupdate-native-qa-diagnostic)" = "073b16a58bdbbb15df068475044dce00ee09af8e 2f8e3d5ce5eac3623ddad8682b2d9259ffb3de84acb349dc7dd3ba18c6957bc8"
echo "TUXUPDATE_NATIVE_DIAGNOSTIC_ONLY 073b16a58bdbbb15df068475044dce00ee09af8e"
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
serverpid=$(name_pid org.freedesktop.Notifications)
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
cleanup() {
    result=$?
    trap - EXIT
    if test -n "$unit"; then as_user systemctl --user stop "$unit" || result=1; fi
    if test -n "$plugin"; then
        dbus_call org.kde.KWin /Scripting org.kde.kwin.Scripting unloadScript s "$plugin" >/dev/null || result=1
    fi
    if test -n "$monitor"; then kill "$monitor" 2>/dev/null || :; wait "$monitor" 2>/dev/null || :; fi
    if test -n "$sysmonitor"; then kill "$sysmonitor" 2>/dev/null || :; wait "$sysmonitor" 2>/dev/null || :; fi
    if "$restore_check"; then as_user systemctl --user start tuxupdate-check.timer || result=1; fi
    if "$restore_retry"; then as_user systemctl --user start tuxupdate-retry.timer || result=1; fi
    if test "$result" != 0; then
        echo "Native restart-notification QA failed ($form)" >&2
        tail -n 160 "$log" >&2 || :
        journalctl -b --no-pager _UID="$uid" -g 'TUXUPDATE_NATIVE_' -n 80 >&2 || :
        journalctl -b --no-pager _UID="$uid" _COMM=tuxupdate \
            -g 'TUXUPDATE_NATIVE_DIAG|xdg_toplevel.*configure|xdg_surface.*configure' >&2 || :
        journalctl -b --no-pager _UID="$uid" _COMM=tuxupdate -n 80 >&2 || :
    fi
    rm -rf "$folder"
    exit "$result"
}
trap cleanup EXIT
# Listen before the first window starts; NameLost confirms bus-monitor handshake.
as_user dbus-monitor --session "type='method_call',interface='org.freedesktop.Notifications',member='Notify'" >"$log" 2>&1 &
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
blocks=re.split(r"(?m)^method call ",s)
print(sum("interface=org.freedesktop.Notifications; member=Notify" in b
          and 'string "Tuxupdate"' in b
          and 'string "system-software-update"' in b
          and 'string "desktop-entry"' in b
          and 'string "ch.spacefun.tuxupdate"' in b for b in blocks))
PY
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
    token=$(date +%s%N)
    unit="tuxupdate-native-qa-$mode-$token.service"
    marker="TUXUPDATE_NATIVE_${mode}_$token"
    register_window_policy "$mode" "$marker"
    if test "$form" = phone; then platform=phone:handset; else platform=desktop; fi
    as_user systemd-run --user --unit="$unit" --collect --property=Type=exec \
        --setenv="XDG_CONFIG_HOME=$config" --setenv="WAYLAND_DISPLAY=$wayland" \
        --setenv="QT_QPA_PLATFORM=wayland" --setenv="PLASMA_PLATFORM=$platform" \
        --setenv=LC_ALL=C.UTF-8 --setenv=LANG=C.UTF-8 --setenv=WAYLAND_DEBUG=client /usr/bin/tuxupdate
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
baseline=$(notify_count)
new_config foreground
start_app foreground
wait_ack
echo "TUXUPDATE_NATIVE_DIAG_FOREGROUND_NOTIFY_COUNT baseline=$baseline actual=$(notify_count)"
journalctl -b --no-pager _UID="$uid" _COMM=tuxupdate -g "TUXUPDATE_NATIVE_DIAG|xdg_toplevel.*configure|xdg_surface.*configure"
test "$(name_pid ch.spacefun.Tuxupdate.RestartVisible.v"$version")" = "$pid"
# Allow genuine notification delivery time even at a slow emulated session.
sleep 3
test "$(notify_count)" = "$baseline"
echo "TUXUPDATE_NATIVE_FOREGROUND $form $version PASS"
stop_app
new_config background
start_app background
wait_ack
no_name "ch.spacefun.Tuxupdate.RestartVisible.v$version"
test "$(notify_count)" = "$((baseline+1))"
echo "TUXUPDATE_NATIVE_BACKGROUND $form $version PASS"
stop_app
# Observe the actual system D-Bus calls by this new process. Its final
# ListJobs after Describe proves the reconciliation advanced to its final
# native-state guard, so no duplicate is not merely startup delay.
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
sleep 3
as_user systemctl --user is-active --quiet "$unit"
no_name "ch.spacefun.Tuxupdate.RestartVisible.v$version"
test "$(notify_count)" = "$((baseline+1))"
grep -Fxq "notifiedRebootVersion=$version" "$config/Spacefun/Tuxupdate.conf"
echo "TUXUPDATE_NATIVE_DUPLICATE $form $version PASS"
stop_app
