"""Unprivileged Qt Quick greeter for the single Plasma Mobile session."""
import json
import os
from pathlib import Path
import resource
import pwd
import re
import socket
import struct
import threading
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import regional
import avatars
from PySide6.QtCore import QObject, Signal, Slot, QUrl, QProcess, QEvent, Qt, QSize, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QImageReader, QPainter, QPainterPath
from PySide6.QtQuick import QQuickWindow, QQuickImageProvider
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

    @Slot(str, str, bool, str, str, str, str)
    def submit(self, user, pin, first, language, real_name, keyboard_layout, avatar):
        threading.Thread(target=self.work, args=(user, pin, first, language, real_name, keyboard_layout, avatar), daemon=True).start()

    def work(self, user, pin, first, language, real_name, keyboard_layout, avatar):
        try:
            if first:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(170)
                    client.connect('/run/tuxphone-account')
                    client.sendall(json.dumps(dict(user=user, pin=pin, language=language, realName=real_name, avatar=avatar)).encode() + b'\n')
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


def profile(name):
    if not re.fullmatch(r'[a-z][a-z0-9]{1,23}', name):
        return '', QUrl()
    try:
        real = pwd.getpwnam(name).pw_gecos
    except KeyError:
        real = ""
    avatar = Path('/var/cache/systemd/home') / name / 'avatar'
    return real, QUrl.fromLocalFile(str(avatar)) if os.access(avatar, os.R_OK) else QUrl()


class RoundAvatarProvider(QQuickImageProvider):
    """Render circles in software as well as on the mobile compositor.

    The provider accepts only IDs of the already validated packaged catalogue
    or the single known owner avatar. Never interpret an ID as a file path.
    The original files and the homed picture remain unchanged.
    """
    def __init__(self, pictures, owner_avatar=QUrl()):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.pictures = {**pictures}
        if owner_avatar.isLocalFile():
            self.pictures["account"] = Path(owner_avatar.toLocalFile())

    def requestImage(self, avatar_id, size, requested_size):
        path = self.pictures.get(avatar_id)
        if path is None:
            return QImage()
        extent = max(64, min(512, max(requested_size.width(), requested_size.height(), 128)))
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        original = reader.size()
        if not original.isValid() or max(original.width(), original.height()) > 8192:
            return QImage()
        try:
            if path.stat().st_size > 32 * 1024 * 1024:
                return QImage()
        except OSError:
            return QImage()
        if original.isValid():
            reader.setScaledSize(original.scaled(QSize(extent, extent), Qt.AspectRatioMode.KeepAspectRatio))
        picture = reader.read()
        if picture.isNull():
            return QImage()
        result = QImage(extent, extent, QImage.Format.Format_ARGB32_Premultiplied)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        circle = QPainterPath()
        circle.addEllipse(QRectF(0, 0, extent, extent))
        painter.setClipPath(circle)
        # Transparent mascot images fit within the circle; opaque photos are
        # cropped centrally to fill it instead of being distorted.
        fit = picture.hasAlphaChannel()
        if fit:
            inner = extent * 0.78
            scale = min(inner / picture.width(), inner / picture.height())
        else:
            scale = max(extent / picture.width(), extent / picture.height())
        w,h = picture.width()*scale,picture.height()*scale
        painter.drawImage(QRectF((extent-w)/2, (extent-h)/2, w, h), picture)
        painter.end()
        if size is not None:
            size.setWidth(extent)
            size.setHeight(extent)
        return result


class GreeterPower(QObject):
    """Run KDE's native power manager in the isolated PIN-login session."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.daemon = QProcess(self)
        self.daemon.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        self.daemon.errorOccurred.connect(lambda error: print("Greeter PowerDevil:", error, flush=True))
        self.daemon.start('/usr/lib/tuxphone/powerdevil')
        # Only clear an unfinished PIN on inactivity. PowerDevil owns DPMS
        # and suspend; this monitor never changes power state.
        self.monitor = QProcess(self)
        self.monitor.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.monitor.readyReadStandardOutput.connect(self.clear_idle_pin)
        self.monitor.start('/usr/bin/swayidle', ['-w', 'timeout', '60', 'echo clear'])
        QGuiApplication.instance().installEventFilter(self)

    def clear_idle_pin(self):
        while self.monitor.canReadLine():
            self.monitor.readLine()
            if self.window.property('step') == 4 and not self.window.property('busy'):
                self.window.setProperty('value', '')

    def eventFilter(self, obj, event):
        # KWin consumes the wake press when DPMS is off. Global desktop
        # shortcuts are intentionally disabled before authentication, so
        # forward only the awake power press to KDE's native DPMS command.
        if (event.type() == QEvent.Type.KeyPress
                # Wayland uses XKB keycodes (Linux KEY_POWER 116 + 8).
                # Some input layouts do not assign the XF86PowerOff keysym.
                and (event.key() == Qt.Key.Key_PowerOff or event.nativeScanCode() == 124)
                and self.window.property('step') == 4):
            if not event.isAutoRepeat() and not self.window.property('busy'):
                self.window.setProperty('value', '')
                started, _ = QProcess.startDetached('/usr/bin/kscreen-doctor', ['--dpms', 'off'])
                print("Greeter power key: DPMS off requested, started =", started, flush=True)
            return True
        return super().eventFilter(obj, event)

    def stop(self):
        QGuiApplication.instance().removeEventFilter(self)
        for process in (self.monitor, self.daemon):
            if process.state() != QProcess.ProcessState.NotRunning:
                process.terminate()
                if not process.waitForFinished(1000):
                    process.kill()
                    process.waitForFinished(1000)


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    app = QGuiApplication([])
    login = Login()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('login', login)
    engine.rootContext().setContextProperty('supportedLanguages', LANGUAGES)
    name = owner()
    real, avatar = profile(name)
    engine.rootContext().setContextProperty('accountName', name)
    engine.rootContext().setContextProperty('accountRealName', real)
    pictures = avatars.catalogue() if not name else {}
    engine.addImageProvider('round-avatar', RoundAvatarProvider(pictures, avatar))
    engine.rootContext().setContextProperty('accountAvatar', QUrl('image://round-avatar/account') if avatar.isLocalFile() else QUrl())
    engine.rootContext().setContextProperty('lightMode', os.environ.get('TUXPHONE_PALETTE') == 'light')
    context = engine.rootContext()
    context.setContextProperty('supportedAvatars', [dict(id=key, url='image://round-avatar/' + key)
                                                  for key in pictures])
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
    if owner():
        power = GreeterPower(window)
        app.aboutToQuit.connect(power.stop)
    window.frameSwapped.connect(ready)
    raise SystemExit(app.exec())
