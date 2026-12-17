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
from greeter_power import PowerKey
from PySide6.QtCore import QObject, Signal, Slot, QUrl, QProcess, QTimer, QEvent, Qt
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


class GreeterIdle(QObject):
    """Use KWin seat activity, including wake events consumed by the compositor."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.power_key = PowerKey()
        QGuiApplication.instance().installEventFilter(self)
        self.monitor = QProcess(self)
        self.monitor.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.monitor.readyReadStandardOutput.connect(self.read_events)
        self.retry = QTimer(self)
        self.retry.setInterval(60000)
        self.retry.timeout.connect(self.suspend)
        self.request = QProcess(self)
        self.request.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        self.request.finished.connect(self.completed)
        self.monitor.finished.connect(lambda *_: self.retry.stop())
        self.monitor.start('/usr/bin/swayidle', [
            '-w', 'timeout', '60', 'echo off', 'resume', 'echo activity',
            'timeout', '300', 'echo suspend', 'resume', 'echo activity', 'after-resume', 'echo on',
        ])

    def eligible(self):
        return self.window.property('step') == 4 and not self.window.property('busy')

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.ApplicationDeactivate:
            self.power_key.reset()
        if kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if event.key() not in (Qt.Key.Key_PowerOff, Qt.Key.Key_Sleep):
            return False
        if event.isAutoRepeat():
            return True
        if kind == QEvent.Type.KeyPress:
            self.retry.stop()
            self.power_key.press(self.eligible())
        else:
            # The compositor consumes the key press when it wakes a dark display.
            # An unmatched release must neither turn it off again nor suspend.
            action = self.power_key.release(self.eligible())
            if action:
                self.blank()
                if action == 'suspend' or event.key() == Qt.Key.Key_Sleep:
                    self.suspend()
        return True

    def blank(self):
        self.window.setProperty('value', '')
        QProcess.startDetached('/usr/bin/kscreen-doctor', ['--dpms', 'off'])

    def read_events(self):
        while self.monitor.canReadLine():
            self.event_received(bytes(self.monitor.readLine()).strip())

    def event_received(self, event):
        if event == b'activity':
            # KWin handles the actual wake event. Do not send a late DPMS-on
            # request that could undo a deliberate power-key display-off.
            self.retry.stop()
        elif event == b'on':
            self.retry.stop()
            self.power_key.reset()
            QProcess.startDetached('/usr/bin/kscreen-doctor', ['--dpms', 'on'])
        elif self.eligible():
            if event == b'off':
                self.blank()
            elif event == b'suspend':
                self.retry.start()
                self.suspend()

    def suspend(self):
        if not self.eligible():
            self.retry.stop()
            return
        if self.request.state() == QProcess.ProcessState.NotRunning:
            # Unprivileged, non-interactive logind request. Never override a
            # sleep inhibitor. Retry while idle if SSH or an update blocked it.
            self.request.start('/usr/bin/busctl', [
                '--system', '--allow-interactive-authorization=no', 'call',
                'org.freedesktop.login1', '/org/freedesktop/login1',
                'org.freedesktop.login1.Manager', 'Suspend', 'b', 'false',
            ])

    def completed(self, code, status):
        if code == 0:
            self.retry.stop()

    def stop(self):
        QGuiApplication.instance().removeEventFilter(self)
        self.retry.stop()
        self.monitor.terminate()
        if not self.monitor.waitForFinished(1000):
            self.monitor.kill()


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
            tmp.write_text(window.snapshot())
            tmp.replace(state)
        timer = QTimer()
        timer.timeout.connect(snapshot)
        timer.start(200)
    idle = GreeterIdle(window)
    app.aboutToQuit.connect(idle.stop)
    window.frameSwapped.connect(ready)
    raise SystemExit(app.exec())
