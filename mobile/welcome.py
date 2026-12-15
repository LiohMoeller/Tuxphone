"""Unprivileged Qt Quick greeter for the single Plasma Mobile session."""
import json
import os
from pathlib import Path
import resource
import socket
import struct
import threading
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import regional
from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQml import QQmlApplicationEngine

LANGUAGES = json.loads(Path(__file__).with_name('languages.json').read_text())
OWNER = Path('/var/lib/tuxphone/owner')


def exchange(stream, kind, **fields):
    message = json.dumps(dict(type=kind, **fields)).encode()
    stream.write(struct.pack('=I', len(message)) + message)
    stream.flush()
    length, = struct.unpack('=I', stream.read(4))
    if length > 65536:
        raise ValueError()
    return json.loads(stream.read(length))


def authenticate(stream, user, pin, language, keyboard_layout):
    response = exchange(stream, 'create_session', username=user)
    sent = False
    while response['type'] == 'auth_message':
        kind = response['auth_message_type']
        if kind == 'secret' and not sent:
            sent = True
            answer = pin
        elif kind in ('info', 'error'):
            answer = None
        else:
            break
        response = exchange(stream, 'post_auth_message_response', response=answer)
    if response['type'] == 'success' and sent:
        env = ['XDG_SESSION_TYPE=wayland', 'XDG_CURRENT_DESKTOP=KDE',
               'XDG_SESSION_DESKTOP=plasma-mobile',
               f'TUXPHONE_KEYBOARD_LAYOUT={keyboard_layout}']
        locales = {item['id']: item['locale'] for item in LANGUAGES}
        if language in locales:
            env.extend([f'LANG={locales[language]}', f'LANGUAGE={language}', f'LC_MESSAGES={locales[language]}'])
        response = exchange(stream, 'start_session', cmd=['/usr/lib/tuxphone/session'], env=env)
        if response['type'] == 'success':
            return True
    exchange(stream, 'cancel_session')
    return False


class Login(QObject):
    finished = Signal(str, str)

    @Slot(str, result=bool)
    def applyLayout(self, key):
        return regional.activate(key)

    @Slot(str, str, bool, str, str, str)
    def submit(self, user, pin, first, language, real_name, keyboard_layout):
        threading.Thread(target=self.work, args=(user, pin, first, language, real_name, keyboard_layout), daemon=True).start()

    def work(self, user, pin, first, language, real_name, keyboard_layout):
        try:
            if first:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(170)
                    client.connect('/run/tuxphone-account')
                    client.sendall(json.dumps(dict(user=user, pin=pin, language=language, realName=real_name)).encode() + b'\n')
                    result = client.makefile('rb').readline(32).decode().strip()
                if result != 'ok':
                    self.finished.emit(result or 'failed', owner())
                    return
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(120)
                client.connect(os.environ['GREETD_SOCK'])
                with client.makefile('rwb') as stream:
                    ok = authenticate(stream, user, pin, language if first else None, keyboard_layout)
            self.finished.emit('ok' if ok else 'auth', user)
        except Exception:
            self.finished.emit('failed', owner())


def owner():
    return OWNER.read_text().strip() if OWNER.is_file() else ''


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    app = QGuiApplication([])
    login = Login()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('login', login)
    engine.rootContext().setContextProperty('supportedLanguages', LANGUAGES)
    engine.rootContext().setContextProperty('accountName', owner())
    engine.rootContext().setContextProperty('lightMode', os.environ.get('TUXPHONE_PALETTE') == 'light')
    context = engine.rootContext()
    context.setContextProperty('supportedKeyboards', regional.KEYBOARDS)
    context.setContextProperty('initialKeyboard', regional.default_keyboard(regional.stored()))
    context.setContextProperty('keyboardForLanguage', regional.KEYBOARD_DEFAULTS)
    context.setContextProperty('initialLanguage', regional.stored())
    context.setContextProperty('messages', json.loads(Path(__file__).with_name('messages.json').read_text()))
    testing = 'VARIANT_ID=qemu' in Path('/usr/lib/os-release').read_text().splitlines()
    context.setContextProperty('testing', testing)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name('Welcome.qml'))))
    if not engine.rootObjects():
        raise SystemExit(1)
    def ready():
        marker = Path(os.environ['XDG_RUNTIME_DIR']) / 'tuxphone-visible'
        marker.touch(mode=0o600)
        print("Welcome screen rendered", flush=True)
        window.frameSwapped.disconnect(ready)

    window = engine.rootObjects()[0]
    if not isinstance(window, QQuickWindow):
        raise SystemExit(1)
    if testing:
        from PySide6.QtCore import QTimer
        state = Path(os.environ['XDG_RUNTIME_DIR']) / 'tuxphone-ui'
        def snapshot():
            tmp = state.with_suffix('.new')
            tmp.write_text(window.property('probe'))
            tmp.replace(state)
        timer = QTimer()
        timer.timeout.connect(snapshot)
        timer.start(200)
    window.frameSwapped.connect(ready)
    raise SystemExit(app.exec())
