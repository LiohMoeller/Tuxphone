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

OWNER = Path('/var/lib/tuxphone/owner')
LOCALES = {item['id']: item['locale'] for item in json.loads(Path(__file__).with_name('languages.json').read_text())}


def create(user, pin, language=None, real_name=None):
    if not isinstance(user, str) or not re.fullmatch('[a-z][a-z0-9]{1,23}', user):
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
    for lookup in (pwd.getpwnam, grp.getgrnam):
        try:
            lookup(user)
            return 'name'
        except KeyError:
            pass
    if Path('/home', user).exists():
        return 'name'
    import dbus
    manager = dbus.Interface(dbus.SystemBus().get_object('org.freedesktop.home1',
                             '/org/freedesktop/home1'), 'org.freedesktop.home1.Manager')
    if manager.ListHomes() or any(1000 <= u.pw_uid < 60000 for u in pwd.getpwall()):
        return 'closed'
    hashed = subprocess.run(['/usr/bin/mkpasswd', '--method=yescrypt', '--stdin'],
                            input=pin + '\n', text=True, capture_output=True, check=True).stdout.strip()
    if not hashed.startswith('$y$'):
        return 'failed'
    # Leave space on the outer ext4 even when homed allocates all LUKS blocks.
    fs = os.statvfs('/home')
    available = fs.f_bavail * fs.f_frsize
    # Keep 1 GiB available plus 1 MiB for outer filesystem metadata.
    reserve = 1024**3 + 1024**2
    if available < reserve + 1024**3:
        return 'failed'
    record = {'diskSize': (available - reserve) // 4096 * 4096,
              'autoResizeMode': 'off', 'rebalanceWeight': False,
              'userName': user, 'realName': real_name, 'storage': 'luks', 'fileSystemType': 'ext4',
              'memberOf': ['sudo', 'netdev', 'dialout'], 'enforcePasswordPolicy': False,
              'privileged': {'hashedPassword': [hashed]}, 'secret': {'password': [pin]}}
    if language is not None:
        record['preferredLanguage'] = LOCALES[language]
    manager.CreateHome(json.dumps(record), timeout=150)
    tmp = OWNER.with_suffix('.new')
    tmp.write_text(user + '\n')
    tmp.chmod(0o644)
    tmp.replace(OWNER)
    regional.save(language or 'de_DE')
    return 'ok'


if __name__ == '__main__':
    try:
        # PID 1 restricts the socket to the greeter and serialises requests.
        data = json.loads(sys.stdin.buffer.readline(2048))
        result = create(data['user'], data['pin'], data.get('language'), data.get('realName'))
    except Exception as exc:
        print('Provisioning failed:', type(exc).__name__, file=sys.stderr)
        result = 'failed'
    print(result)
