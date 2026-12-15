"""Shared locale and keyboard policy. Only the socket handler writes system state."""
import configparser
import json
import os
from pathlib import Path
import pwd
import socket
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).parent
STATE = Path('/var/lib/tuxphone')
SOCKET = '/run/tuxphone-locale'
LANGUAGES = json.loads((ROOT / 'languages.json').read_text())
LOCALES = {row['id']: row['locale'] for row in LANGUAGES}
KEYBOARDS = json.loads((ROOT / 'keyboards.json').read_text())
VIRTUAL = {row['value']: row['virtual'] for row in KEYBOARDS}
KEYBOARD_DEFAULTS = {row['virtual']: row['value'] for row in KEYBOARDS}
# Swiss Italian uses the available Italian layout; all other language variants
# have an exact keyboard mapping in the supported keyboard catalog.
KEYBOARD_DEFAULTS['it_CH'] = KEYBOARD_DEFAULTS['it_IT']


def default_keyboard(language):
    return KEYBOARD_DEFAULTS.get(language, KEYBOARD_DEFAULTS.get('de_DE', 'ch'))


def language_id(language, region=''):
    code = language.split(':')[0].split('.')[0].replace('-', '_')
    region = region.split('.')[0]
    if not code:
        code = region
    if code in LOCALES:
        return code
    if region in LOCALES and region.startswith(code + '_'):
        return region
    return next((key for key in LOCALES if key.startswith(code + '_')), None)


def stored():
    try:
        value = (STATE / 'locale').read_text().strip()
        if value in LOCALES:
            return value
    except OSError:
        pass
    return 'de_DE'


def save(code):
    if code not in LOCALES:
        raise ValueError('unknown locale')
    target = STATE / 'locale'
    with tempfile.NamedTemporaryFile(dir=STATE, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write((code + '\n').encode('ascii'))
            out.flush()
            os.fchmod(out.fileno(), 0o644)
            os.fsync(out.fileno())
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)


def receive(peer):
    peer.settimeout(2)
    _, uid, _ = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    owner = (STATE / 'owner').read_text().strip()
    if uid == 0 or pwd.getpwnam(owner).pw_uid != uid:
        return
    # One SOCK_SEQPACKET datagram, including any excess bytes in the bound.
    data = peer.recv(6)
    if len(data) != 5 or data not in {key.encode() for key in LOCALES}:
        return
    save(data.decode('ascii'))
    peer.sendall(b'OK')


def keyboard_files(key):
    layout, _, variant = key.partition(':')
    return {'kxkbrc': f'[Layout]\nUse=true\nLayoutList={layout}\nVariantList={variant}\n',
            'plasmakeyboardrc': f'[General]\nenabledLocales={VIRTUAL[key]}\n'}


def activate(key):
    if key not in VIRTUAL:
        return False
    layout, _, variant = key.partition(':')
    try:
        for file, group, name, value in (
                ('kxkbrc', 'Layout', 'Use', 'true'),
                ('kxkbrc', 'Layout', 'VariantList', variant),
                ('kxkbrc', 'Layout', 'LayoutList', layout),
                ('plasmakeyboardrc', 'General', 'enabledLocales', VIRTUAL[key])):
            subprocess.run(['kwriteconfig6', '--notify', '--file', file, '--group', group,
                            '--key', name, value], check=True, timeout=5)
        subprocess.run(['dbus-send', '--session', '--type=signal', '/Layouts',
                        'org.kde.keyboard.reloadConfig'], timeout=5, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def read_config(path):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read(path)
    return cfg


def current(cfg):
    data = read_config(cfg / 'plasma-localerc')
    region = data.get('Formats', 'LANG', fallback='')
    languages = data.get('Translations', 'LANGUAGE', fallback='')
    return region, languages, language_id(languages, region)


def sync(cfg):
    code = current(cfg)[2]
    if not code:
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
        client.settimeout(5)
        client.connect(SOCKET)
        client.sendall(code.encode('ascii'))
        if client.recv(2) != b'OK':
            raise OSError('locale rejected')


def seed(cfg, state, preferred, keyboard):
    state.mkdir(parents=True, exist_ok=True)
    marker = state / 'regional-v2'
    if marker.exists():
        return
    files = {}
    if not (state / 'locale-initialized').exists() and preferred in LOCALES:
        files['plasma-localerc'] = (f'[Formats]\nLANG={LOCALES[preferred]}\n\n'
                                    f'[Translations]\nLANGUAGE={preferred}\n')
    if (cfg / 'kxkbrc').exists():
        old = read_config(cfg / 'kxkbrc')
        layout = old.get('Layout', 'LayoutList', fallback='').split(',')[0]
        variant = old.get('Layout', 'VariantList', fallback='').split(',')[0]
        keyboard = (layout + ':' + variant).rstrip(':')
    if keyboard in VIRTUAL:
        files.update(keyboard_files(keyboard))
    for name, data in files.items():
        try:
            with (cfg / name).open('x') as out:
                out.write(data)
        except FileExistsError:
            pass
    marker.touch()


if __name__ == '__main__':
    action = sys.argv[1]
    if action == 'receive':
        with socket.socket(fileno=0) as peer:
            try:
                receive(peer)
            except (OSError, KeyError, ValueError):
                pass
    else:
        cfg = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
        if action == 'seed':
            preferred = language_id(os.environ.get('LANG', '')) or stored()
            seed(cfg, Path.home() / '.local/state/tuxphone', preferred,
                 os.environ.get('TUXPHONE_KEYBOARD_LAYOUT', 'ch'))
        elif action == 'messages':
            print(LOCALES.get(current(cfg)[2], ''))
        elif action == 'sync':
            sync(cfg)
