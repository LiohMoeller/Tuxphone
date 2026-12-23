#!/usr/bin/python3
"""User-only Restic orchestration. No shell, no root, no in-place restores."""
import datetime as dt
import fcntl
import gettext
import json
import os
import platform
from pathlib import Path, PurePosixPath
import re
import socket
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit, urlunsplit

RESTIC = "/usr/bin/restic"
RCLONE = "/usr/bin/rclone"
SYSTEMCTL = "/usr/bin/systemctl"
FLATPAK = "/usr/bin/flatpak"
CURL = "/usr/bin/curl"
BUSCTL = "/usr/bin/busctl"
XDG_USER_DIR = "/usr/bin/xdg-user-dir"
PHONE = Path(__file__).resolve().parent.name == "tuxphone"
PRODUCT = "Tuxphone" if PHONE else "TuxOS"
PREFIX = "tuxphone-backup" if PHONE else "tuxos-backup"
TAG = "tuxphone-home" if PHONE else "tuxos-home"
RETRY_TIMER = PREFIX + "-retry.timer"
RETENTION = {0, 7, 14, 30, 90}
MANIFEST = Path(".local/state/tuxos-backup/flatpaks.json")
APP_REF = re.compile(r"app/[A-Za-z0-9][A-Za-z0-9._-]{2,254}/[A-Za-z0-9_]+/[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
REMOTE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
HOME = Path.home()
ROOT = HOME / ".config" / PREFIX
RECOVERY = HOME / (PRODUCT + "-Recovered")
TIMERS = {name: PREFIX + "-" + name + ".timer" for name in ("daily", "weekly")}
ID = re.compile(r"[0-9a-f]{64}\Z")


class Error(Exception):
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def directory():
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if ROOT.is_symlink() or ROOT.resolve() != ROOT or ROOT.stat().st_uid != os.getuid():
        raise Error("storage")
    ROOT.chmod(0o700)


def read(name, default=None):
    try:
        path = ROOT / name
        if path.is_symlink() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
            raise Error("storage")
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def write(name, data):
    directory()
    with tempfile.NamedTemporaryFile(dir=ROOT, mode="w", encoding="utf-8", delete=False) as f:
        path = Path(f.name)
        try:
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
            path.replace(ROOT / name)
        finally:
            path.unlink(missing_ok=True)


def lock():
    directory()
    fd = os.open(ROOT / "operation.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise Error("busy") from None
    return os.fdopen(fd, "r+")


def clean_env():
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("RESTIC_", "RCLONE_"))}
    env["LC_ALL"] = "C"
    return env


def execute(args, *, env=None, data=None, timeout=None):
    # Never print command output, arguments or secrets to journal/UI. All
    # passwords travel through a private stdin pipe or child process environment.
    try:
        result = subprocess.run(args, input=data, text=True, capture_output=True,
                                env=env or clean_env(), timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        raise Error("operation") from None
    if result.returncode:
        if "wrong password" in result.stderr.lower() or "no key found" in result.stderr.lower():
            raise Error("password")
        if result.returncode == 3 and "backup" in args:
            raise Error("incomplete")
        raise Error("operation")
    return result.stdout


def field(value, minimum=1, maximum=4096):
    if (not isinstance(value, str) or not minimum <= len(value) <= maximum
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise Error("invalid")
    return value


def dav_url(server, user):
    server = field(server, maximum=1024).strip().rstrip("/")
    parts = urlsplit(server)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.fragment or parts.query
            or "/remote.php/" in parts.path):
        raise Error("nextcloud_url")
    # The server may be installed in a subdirectory.
    path = parts.path.rstrip("/") + "/remote.php/dav/files/" + quote(user, safe="") + "/"
    return urlunsplit(("https", parts.netloc, path, "", ""))


def options(data, current=None):
    current = current or {}
    result = {}
    for key, default in (("excludeDownloads", False), ("unmeteredOnly", True)):
        value = data.get(key, current.get(key, default))
        if not isinstance(value, bool):
            raise Error("invalid")
        result[key] = value
    days = data.get("retentionDays", current.get("retentionDays", 0))
    if type(days) is not int or days not in RETENTION:
        raise Error("invalid")
    result["retentionDays"] = days
    return result


def configure_data(data):
    preferences = options(data)
    password = field(data.get("password"), minimum=8)
    if data.get("kind") == "local":
        if PHONE:
            raise Error("invalid")
        path = Path(field(data.get("local"))).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise Error("storage")
        path = path.resolve()
        if path == Path("/") or path.is_relative_to(HOME) or HOME.is_relative_to(path):
            raise Error("storage")
        return {"kind": "local", "local": str(path), "password": password, **preferences}
    if data.get("kind") != "nextcloud":
        raise Error("invalid")
    user = field(data.get("username"), maximum=256)
    token = field(data.get("token"))
    server = field(data.get("server"), maximum=1024).strip().rstrip("/")
    url = dav_url(server, user)
    folder = field(data.get("folder"), maximum=80)
    if folder in (".", "..") or not re.fullmatch(r"[\w .-]+", folder):
        raise Error("invalid")
    obscured = execute([RCLONE, "obscure", "-"], data=token, timeout=20).strip()
    if not obscured:
        raise Error("operation")
    return {"kind": "nextcloud", "server": server, "url": url, "username": user,
            "folder": folder, "token": obscured, "password": password, **preferences}


def repo_environment(config):
    env = clean_env()
    env["RESTIC_PASSWORD"] = config["password"]
    if config["kind"] == "local":
        if PHONE:
            raise Error("invalid")
        path = Path(config["local"])
        if not path.is_dir() or path.resolve() != path:
            raise Error("storage")
        return str(path), env
    if config["kind"] != "nextcloud":
        raise Error("storage")
    # Restic packs need only standard HTTPS WebDAV operations. Nextcloud's
    # vendor-specific modification-time PATCH and chunk protocol are unnecessary
    # here and may be rejected by compatible WebDAV reverse proxies.
    env.update(RCLONE_CONFIG="/dev/null", RCLONE_CONFIG_TUXOS_TYPE="webdav",
               RCLONE_CONFIG_TUXOS_VENDOR="other",
               RCLONE_CONFIG_TUXOS_URL=config["url"], RCLONE_CONFIG_TUXOS_USER=config["username"],
               RCLONE_CONFIG_TUXOS_PASS=config["token"])
    return "rclone:tuxos:" + config["folder"], env


def check_https(url):
    # Test the actual configured server, not a public connectivity probe.
    # A 401/403/405 still proves a TLS connection; Restic authenticates afterward.
    try:
        execute([CURL, "--head", "--silent", "--output", "/dev/null",
                 "--proto", "=https", "--connect-timeout", "5", "--max-time", "12",
                 "--", url], timeout=15)
    except Error:
        raise Error("network") from None


def unmetered():
    # NetworkManager's global Metered property: NO=2, GUESS_NO=4.
    # Unknown is not treated as unmetered, and local backups never call this.
    try:
        value = execute([BUSCTL, "--system", "get-property", "org.freedesktop.NetworkManager",
                         "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager",
                         "Metered"], timeout=5).strip()
        return value in ("u 2", "u 4")
    except Error:
        return False


def restic(config, *args, timeout=None):
    if config["kind"] == "nextcloud":
        check_https(config["url"])
    repo, env = repo_environment(config)
    return execute([RESTIC, "--repo", repo, *args], env=env, timeout=timeout)


def public_status():
    config = read("config.json")
    status = read("status.json", {})
    result = {"configured": bool(config), "schedule": "off", "running": False,
              "lastBackup": status.get("lastBackup", ""), "lastError": status.get("lastError", ""),
              "pending": bool(read("pending.json")), "excludeDownloads": False, "unmeteredOnly": True,
              "retentionDays": 0}
    if config:
        result.update({k: config[k] for k in ("kind", "server", "username", "folder", "local",
                                               "excludeDownloads", "unmeteredOnly", "retentionDays") if k in config})
        for schedule, unit in TIMERS.items():
            r = subprocess.run([SYSTEMCTL, "--user", "is-enabled", unit],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            if r.returncode == 0:
                result["schedule"] = schedule
        r = subprocess.run([SYSTEMCTL, "--user", "show", "-p", "ActiveState", "--value", PREFIX + ".service", PREFIX + "-manual.service",
                            PREFIX + "-retry.service"],
                           text=True, capture_output=True, timeout=10)
        result["running"] = r.returncode == 0 and any(state in ("active", "activating", "reloading") for state in r.stdout.splitlines())
    return result


def configure(data):
    config = configure_data(data)
    mode = data.get("mode")
    if mode == "new":
        restic(config, "init", timeout=180)
    elif mode != "existing":
        raise Error("invalid")
    # Existing mode authenticates and opens the current repository only.
    restic(config, "snapshots", "--json", timeout=180)
    # Preserve configuration on failed attempts; never remove remote data.
    if read("config.json"):
        set_schedule("off")
    write("config.json", config)
    write("status.json", {})
    return public_status()


def require_config():
    config = read("config.json")
    if not config:
        raise Error("not_configured")
    return config


def set_schedule(schedule):
    if schedule not in {"off", *TIMERS}:
        raise Error("invalid")
    if schedule != "off":
        require_config()
    for name, unit in TIMERS.items():
        if name != schedule:
            execute([SYSTEMCTL, "--user", "disable", "--now", unit], timeout=30)
    if schedule in TIMERS:
        execute([SYSTEMCTL, "--user", "enable", "--now", TIMERS[schedule], RETRY_TIMER], timeout=30)
    else:
        execute([SYSTEMCTL, "--user", "disable", "--now", RETRY_TIMER], timeout=30)
        (ROOT / "pending.json").unlink(missing_ok=True)
    return public_status()


def set_options(data):
    config = require_config()
    config.update(options(data, config))
    write("config.json", config)
    return public_status()


def pattern(path):
    # Restic uses shell-like path patterns; escape paths literally, including
    # filenames with square brackets, stars, question marks and backslashes.
    return re.sub(r"([\\*?\[\]])", r"\\\1", str(path))


def inside_home(path):
    if not path.is_absolute() or not path.is_relative_to(HOME) or path == HOME:
        return False
    return ".." not in path.parts


def download_folder():
    try:
        path = Path(execute([XDG_USER_DIR, "DOWNLOAD"], timeout=5).strip())
    except Error:
        path = HOME / "Downloads"
    return path if inside_home(path) else None


def excluded(config):
    paths = [ROOT, RECOVERY, HOME / ".identity", HOME / ".identity-blob",
             HOME / ".cache", HOME / ".local/share/Trash"]
    # Exclude installed app binaries/runtimes and their content-addressed store,
    # not the user's Flatpak application data (~/.var/app) or permissions.
    for data_home in {HOME / ".local/share", Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")}:
        if inside_home(data_home):
            paths.extend(data_home / "flatpak" / name for name in
                         ("app", "runtime", "repo", "exports", "appstream", ".removed", "oci"))
    if config.get("excludeDownloads", False):
        folder = download_folder()
        if folder is not None:
            paths.append(folder)
    return paths


def safe_remote_url(url):
    try:
        u = urlsplit(url)
        if u.scheme == "https" and u.hostname and not (u.username or u.password or u.query or u.fragment):
            return url.rstrip("/")
    except (ValueError, TypeError):
        pass
    return ""


def flatpak_remotes():
    records = execute([FLATPAK, "remotes", "--user", "--columns=name:f,url:f,options:f"], timeout=30)
    remotes = {}
    for line in records.splitlines():
        fields = line.split("\t")
        if len(fields) != 3:
            continue
        name, url, flags = fields
        if REMOTE_NAME.fullmatch(name) and "no-gpg-verify" not in flags and safe_remote_url(url):
            remotes[name] = safe_remote_url(url)
    return remotes


def flatpak_inventory():
    if not Path(FLATPAK).is_file():
        return []
    remotes = flatpak_remotes()
    listing = execute([FLATPAK, "list", "--user", "--app",
                       "--columns=application:f,arch:f,branch:f,origin:f"], timeout=30)
    result = []
    for line in listing.splitlines():
        fields = line.split("\t")
        if len(fields) != 4:
            continue
        app, arch, branch, origin = fields
        ref = f"app/{app}/{arch}/{branch}"
        if APP_REF.fullmatch(ref) and REMOTE_NAME.fullmatch(origin):
            result.append({"ref":ref, "remote":origin, "url":remotes.get(origin, "")})
    return result[:1000]


def record_apps():
    target = HOME / MANIFEST
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if target.parent.resolve() != target.parent or target.parent.stat().st_uid != os.getuid():
        raise Error("storage")
    try:
        apps = flatpak_inventory()
        complete = True
    except Error:
        apps, complete = [], False
    with tempfile.NamedTemporaryFile(dir=target.parent, mode="w", encoding="utf-8", delete=False) as f:
        path = Path(f.name)
        try:
            os.fchmod(f.fileno(), 0o600)
            json.dump({"version":1, "complete":complete, "apps":apps}, f)
            f.flush()
            os.fsync(f.fileno())
            path.replace(target)
        finally:
            path.unlink(missing_ok=True)


def save_backup(defer=False):
    config = require_config()
    previous = read("status.json", {})
    flags = [f"--exclude={pattern(p)}" for p in excluded(config)]
    try:
        if config["kind"] == "nextcloud" and config.get("unmeteredOnly", True) and not unmetered():
            raise Error("metered")
        try:
            record_apps()
        except (OSError, Error):
            # Never let unavailable optional app inventory prevent data backup,
            # or include a stale inventory from a previous successful backup.
            flags.append(f"--exclude={pattern(HOME / MANIFEST)}")
        restic(config, "backup", "--quiet", "--one-file-system", "--exclude-caches",
               "--tag", TAG, *flags, str(HOME))
    except Error as exc:
        write("status.json", dict(previous, lastError=str(exc), lastAttempt=now()))
        if defer and str(exc) in ("network", "metered"):
            write("pending.json", {"waiting":str(exc)})
        raise
    (ROOT / "pending.json").unlink(missing_ok=True)
    status = {"lastBackup": now(), "lastAttempt": now(), "lastError": ""}
    write("status.json", status)
    # Retention is opt-in (unlimited by default), applies only after a successful
    # backup, and only to this current device/home and product's own tag.
    days = config.get("retentionDays", 0)
    if type(days) is int and days in RETENTION and days:
        try:
            restic(config, "forget", "--keep-within", f"{days}d", "--keep-last", "1",
                   "--host", socket.gethostname(), "--path", str(HOME), "--tag", TAG,
                   "--group-by", "host,paths,tags", "--prune")
        except Error:
            # The data backup still succeeded; cleanup can retry after a later
            # successful backup. Never represent this as a failed backup.
            write("status.json", dict(status, lastError="retention"))


def snapshots():
    config = require_config()
    items = json.loads(restic(config, "snapshots", "--json", timeout=180) or "[]") or []
    return {"snapshots": sorted([{"id": item["id"], "time": item["time"],
                                  "host": item.get("hostname", ""), "paths": item.get("paths", [])}
                                 for item in items if ID.fullmatch(item.get("id", ""))],
                                key=lambda item: item["time"], reverse=True)}


def snapshot_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Error("invalid")
    return value


def snapshot_path(value):
    if not isinstance(value, str) or not value.startswith("/") or "\x00" in value:
        raise Error("invalid")
    path = PurePosixPath(value)
    if ".." in path.parts or str(path) != value:
        raise Error("invalid")
    return value


def listing(data):
    selected = snapshot_id(data.get("id"))
    folder = snapshot_path(data.get("path"))
    config = require_config()
    files = []
    for line in restic(config, "ls", "--json", selected, folder, timeout=180).splitlines():
        item = json.loads(line)
        path = item.get("path")
        if not path or path == folder or str(PurePosixPath(path).parent) != folder:
            continue
        # Display only actual snapshot entries, not the metadata header.
        kind = item.get("type", "")
        if kind not in ("file", "dir", "symlink"):
            continue
        files.append(dict(path=path, name=PurePosixPath(path).name, directory=kind=="dir"))
    return {"entries": sorted(files, key=lambda e: (not e["directory"], e["name"].casefold())),
            "path": folder, "parent": str(PurePosixPath(folder).parent)}


def snapshot_apps(config, selected):
    # Old backups do not have a manifest. Do not use restored files as code,
    # and never allow an untrusted snapshot to provide a remote or flags.
    records = json.loads(restic(config, "snapshots", "--json", selected, timeout=180))
    item = next((i for i in records if i.get("id") == selected), None)
    if not item or len(item.get("paths", [])) != 1:
        return []
    root = snapshot_path(item["paths"][0])
    try:
        raw = restic(config, "dump", selected, str(PurePosixPath(root) / MANIFEST), timeout=60)
    except Error:
        return []
    if len(raw) > 1024 * 1024:
        return []
    try:
        manifest = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or not manifest.get("complete"):
        return []
    apps = manifest.get("apps", [])
    if not isinstance(apps, list):
        return []
    result = []
    for app in apps[:1000]:
        if not isinstance(app, dict):
            continue
        ref, remote, url = (app.get(key, "") for key in ("ref", "remote", "url"))
        if (isinstance(ref, str) and isinstance(remote, str) and isinstance(url, str)
                and APP_REF.fullmatch(ref) and REMOTE_NAME.fullmatch(remote)):
            result.append({"ref":ref, "remote":remote, "url":safe_remote_url(url)})
    return result


def reinstall_apps(apps):
    installed, failed, present = 0, [], 0
    try:
        remotes = flatpak_remotes()
        current = {app["ref"] for app in flatpak_inventory()}
    except Error:
        return {"appsInstalled":0, "appsPresent":0, "appsMissing":[app["ref"] for app in apps]}
    availability = {}
    for app in apps:
        ref = app["ref"]
        if ref in current:
            present += 1
            continue
        if (ref.split("/")[2] != platform.machine()
                or not app["url"] or remotes.get(app["remote"]) != app["url"]):
            failed.append(ref)
            continue
        url=app["url"]
        if url not in availability:
            try:
                check_https(url)
                availability[url]=True
            except Error:
                availability[url]=False
        if not availability[url]:
            failed.append(ref)
            continue
        try:
            execute([FLATPAK, "install", "--user", "--noninteractive", "--assumeyes",
                     "--", app["remote"], ref], timeout=1800)
            installed += 1
            current.add(ref)
        except Error:
            failed.append(ref)
    return {"appsInstalled":installed, "appsPresent":present, "appsMissing":failed}


def restore(data):
    selected = snapshot_id(data.get("id"))
    if "paths" in data:
        values = data["paths"]
        if "path" in data or not isinstance(values, list) or not 1 <= len(values) <= 1000:
            raise Error("invalid")
        paths = list(dict.fromkeys(snapshot_path(value) for value in values))
        if "/" in paths:
            raise Error("invalid")
    else:
        paths = [snapshot_path(data.get("path", "/"))]
    config = require_config()
    install_apps = data.get("installApps", False)
    if not isinstance(install_apps, bool) or (install_apps and paths != ["/"]):
        raise Error("invalid")
    apps = snapshot_apps(config, selected) if install_apps else []
    RECOVERY.mkdir(mode=0o700, exist_ok=True)
    if RECOVERY.is_symlink() or RECOVERY.resolve() != RECOVERY or RECOVERY.stat().st_uid != os.getuid():
        raise Error("storage")
    # Every restoration gets a fresh destination. Never use --delete,
    # never overwrite the active home, never follow an existing recovery symlink.
    target = Path(tempfile.mkdtemp(prefix=dt.datetime.now().strftime("%Y%m%d-"), dir=RECOVERY))
    args = ["restore", selected, "--target", str(target), "--overwrite", "never", "--verify"]
    if paths != ["/"]:
        args += ["--include=" + pattern(path) for path in paths]
    restic(config, *args)
    result = {"target": str(target)}
    if install_apps:
        result.update(reinstall_apps(apps))
    return result


def request(data):
    action = data.get("action")
    if action == "status":
        return public_status()
    if action == "start":
        require_config()
        execute([SYSTEMCTL, "--user", "start", "--no-block", PREFIX + "-manual.service"], timeout=30)
        return dict(public_status(), running=True)
    with lock():
        if action == "configure":
            return configure(data)
        if action == "schedule":
            return set_schedule(data.get("schedule"))
        if action == "options":
            return set_options(data)
        if action == "apps":
            return {"appCount": len(snapshot_apps(require_config(),snapshot_id(data.get("id"))))}
        if action == "snapshots":
            return snapshots()
        if action == "list":
            return listing(data)
        if action == "restore":
            return restore(data)
        if action == "backup":
            save_backup(data.get("defer") is True)
            return public_status()
    raise Error("invalid")


def main():
    os.umask(0o077)
    if os.getuid() == 0:
        return 1
    try:
        mode = sys.argv[1:]
        if mode == ["--retry"] and not read("pending.json"):
            return 0
        data = ({"action": "backup", "defer": mode in (["--automatic"], ["--retry"])}
                if mode in (["--automatic"], ["--retry"], ["--manual"])
                else json.loads(sys.stdin.buffer.readline(65536)))
        result = request(data)
        print(json.dumps(dict(ok=True, **result), ensure_ascii=False))
        return 0
    except Error as exc:
        if sys.argv[1:] in (["--automatic"], ["--retry"]) and str(exc) in ("metered", "network", "busy"):
            # A scheduled job waits without repeated notifications, and retries
            # only when explicitly enabled by the user's schedule.
            return 0
        if sys.argv[1:] in (["--automatic"], ["--retry"]):
            try:
                tr = gettext.translation("kcm_tuxos_backup", fallback=True).gettext
                subprocess.run(["/usr/bin/notify-send", PRODUCT, tr("Automatic backup failed. Open Backup in System Settings for details.")],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print('{"ok": false, "error": "operation"}')
        return 1


if __name__ == "__main__":
    sys.exit(main())
