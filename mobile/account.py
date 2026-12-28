"""Socket-activated, one local account, no user-controlled shell commands."""
import json
import os
from pathlib import Path
import pwd
import grp
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regional
import avatars

OWNER = Path('/var/lib/tuxphone/owner')
LOCALES = {item['id']: item['locale'] for item in json.loads(Path(__file__).with_name('languages.json').read_text())}

# Tuxphone has a single owner. Allocate its encrypted Btrfs home once and
# keep real space on the outer ext4 for systemd-homed metadata. Existing
# signed records are never rewritten by this creation-only policy.
HOME_MIN_SIZE = 2 * 1024**3
HOME_RESERVE = 1024**3 + 1024**2


def home_storage_policy(available):
    reserve = max((available + 19) // 20, HOME_RESERVE)
    size = (available - reserve) // 4096 * 4096
    if size < HOME_MIN_SIZE:
        return None
    return {'diskSize': size, 'autoResizeMode': 'off',
            'rebalanceWeight': 0, 'storage': 'luks', 'fileSystemType': 'btrfs',
            'luksDiscard': False, 'luksOfflineDiscard': True}


def create(user, pin, language=None, real_name=None, avatar=""):
    if user != 'user':
        return 'name'
    if not isinstance(real_name, str) or not 2 <= len(real_name.strip()) <= 80 or any(ord(c) < 32 for c in real_name):
        return 'name'
    real_name = ' '.join(real_name.split())
    if not isinstance(pin, str) or not re.fullmatch('[0-9]{4,16}', pin):
        return 'pin'
    if language is not None and (not isinstance(language, str) or language not in LOCALES):
        return 'failed'
    if OWNER.exists() or not os.path.ismount('/home') or any(Path('/home').glob('*.home')):
        return 'closed'
    try:
        picture = avatars.resolve_picture(avatar)
    except ValueError:
        return 'avatar'

    for lookup in (pwd.getpwnam, grp.getgrnam):
        try:
            lookup(user)
            return 'name'
        except KeyError:
            pass
    if Path('/home', user).exists():
        return 'name'
    import dbus
    bus = dbus.SystemBus()
    manager = dbus.Interface(bus.get_object('org.freedesktop.home1',
                             '/org/freedesktop/home1'), 'org.freedesktop.home1.Manager')
    if manager.ListHomes() or any(1000 <= u.pw_uid < 60000 for u in pwd.getpwall()):
        return 'closed'
    hashed = subprocess.run(['/usr/bin/mkpasswd', '--method=yescrypt', '--stdin'],
                            input=pin + '\n', text=True, capture_output=True, check=True).stdout.strip()
    if not hashed.startswith('$y$'):
        return 'failed'
    fs = os.statvfs('/home')
    policy = home_storage_policy(fs.f_bavail * fs.f_frsize)
    if policy is None:
        return 'failed'
    record = {**policy, 'userName': user, 'realName': real_name,
              'memberOf': ['sudo', 'netdev', 'dialout'], 'enforcePasswordPolicy': False,
              'privileged': {'hashedPassword': [hashed]}, 'secret': {'password': [pin]}}
    if language is not None:
        record['preferredLanguage'] = LOCALES[language]
    if picture is None:
        manager.CreateHome(json.dumps(record), timeout=150)
    else:
        from dbus.types import UnixFd
        fd = avatars.open_picture(picture)
        try:
            manager.CreateHomeEx(json.dumps(record), {'avatar': UnixFd(fd)},
                                 dbus.UInt64(0), timeout=150)
        finally:
            os.close(fd)
    tmp = OWNER.with_suffix('.new')
    tmp.write_text(user + '\n')
    tmp.chmod(0o644)
    tmp.replace(OWNER)
    regional.save(language or 'de_DE')
    if picture is not None:
        # Homed owns the signed avatar blob. Set the native Plasma lock screen's
        # AccountsService icon from that blob, without writing into either cache.
        # A secondary cache failure must never strand a successfully created home.
        try:
            accounts = dbus.Interface(bus.get_object('org.freedesktop.Accounts',
                          '/org/freedesktop/Accounts'), 'org.freedesktop.Accounts')
            path = accounts.FindUserByName(user, timeout=5)
            profile = dbus.Interface(bus.get_object('org.freedesktop.Accounts', path),
                                     'org.freedesktop.Accounts.User')
            profile.SetIconFile('/var/cache/systemd/home/user/avatar', timeout=5)
        except Exception as exc:
            print('Initial avatar icon sync:', type(exc).__name__, file=sys.stderr)
    return 'ok'


if __name__ == '__main__':
    try:
        # PID 1 restricts the socket to the greeter and serialises requests.
        data = json.loads(sys.stdin.buffer.readline(2048))
        result = create(data['user'], data['pin'], data.get('language'), data.get('realName'), data.get('avatar', ''))
    except Exception as exc:
        print('Provisioning failed:', type(exc).__name__, file=sys.stderr)
        result = 'failed'
    print(result)
