"""Exercise the installed mobile views in a disposable offscreen process."""
import json
import os
from pathlib import Path
import secrets
import sys
import time

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                  QT_QUICK_CONTROLS_STYLE="org.kde.breeze")
root = Path('/usr/lib/tuxphone')
sys.path.insert(0, str(root))
import regional
import avatars
from welcome import RoundAvatarProvider
from PySide6.QtCore import QObject, Signal, Slot, QUrl, QEventLoop, QTimer, QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQml import QQmlApplicationEngine


class Login(QObject):
    finished = Signal(str, str)
    submitted = False

    @Slot(str, result=bool)
    def applyLayout(self, key):
        return key == 'ch'

    @Slot(str, str, bool, str, str, str, str)
    def submit(self, name, pin, first, language, real, layout, avatar):
        self.submitted = (name == ('test' if user else 'user') and pin == secret and first == (not user)
                          and language == 'de_CH' and layout == 'ch' and avatar == expected_avatar)


def wait_snapshot(window, predicate, message, timeout=12):
    deadline = time.monotonic() + timeout
    while True:
        app.processEvents()
        state = json.loads(window.snapshot())
        if predicate(state):
            return state
        if time.monotonic() >= deadline:
            raise AssertionError((message, window.width(), window.height(), state))
        loop = QEventLoop()
        QTimer.singleShot(100, loop.quit)
        loop.exec()


app = QGuiApplication([])
for user, light, w, h in [('', False, 360, 640), ('', True, 412, 915), ('test', False, 360, 640), ('test', True, 412, 915),
                          ('test', False, 800, 400)]:
    login = Login()
    catalogue = avatars.catalogue() if not user else {}
    pictures = [dict(id=key, url="image://round-avatar/" + key) for key in catalogue]
    assert user or pictures
    expected_avatar = pictures[0]["id"] if not user and light else ""
    secret = ''.join(secrets.choice('0123456789') for _ in range(6))
    engine = QQmlApplicationEngine()
    provider = RoundAvatarProvider(catalogue)
    engine.addImageProvider("round-avatar", provider)
    if pictures:
        rendered = provider.requestImage(pictures[0]["id"], QSize(), QSize(128,128))
        assert not rendered.isNull() and rendered.size() == QSize(128,128)
        assert rendered.pixelColor(0,0).alpha() == 0
        assert rendered.pixelColor(127,127).alpha() == 0
        assert provider.requestImage("../not-an-avatar", QSize(), QSize(128,128)).isNull()
    for key, value in dict(accountName=user, accountRealName="Astrunaut Example Long Profile Name" if user else "",
                           accountAvatar="", supportedAvatars=pictures, login=login, lightMode=light, testing=True,
                           initialLanguage='de_CH', initialKeyboard='ch',
                           supportedLanguages=regional.LANGUAGES,
                           supportedKeyboards=regional.KEYBOARDS,
                           keyboardForLanguage=regional.KEYBOARD_DEFAULTS,
                           messages=json.loads((root / 'messages.json').read_text())).items():
        engine.rootContext().setContextProperty(key, value)
    engine.load(QUrl.fromLocalFile(str(root / 'Welcome.qml')))
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    window.showNormal()
    window.resize(w, h)
    app.processEvents()
    assert window.property('light') == light
    if not user:
        window.advance()
        app.processEvents()
        window.openPictureChooser()
        state = wait_snapshot(window, lambda s: s['avatarOpen'] and s['avatarPickerFits'] and s['avatarChoices'],
                              "Picture dialog did not open fully")
        assert window.findChild(QObject, 'setupInput').property('visible')
        window.selectAvatar(pictures[0]["id"])
        app.processEvents()
        assert window.property('selectedAvatar') == pictures[0]["id"]
        wait_snapshot(window, lambda s: not s['avatarOpen'], "Picture dialog did not close")
        window.openPictureChooser()
        wait_snapshot(window, lambda s: s['avatarOpen'] and s['avatarPickerFits'] and s['avatarChoices'],
                      "Picture dialog did not reopen fully")
        window.selectAvatar(expected_avatar)
        app.processEvents()
        assert window.property('selectedAvatar') == expected_avatar
        window.setProperty('value', 'Test')
        window.advance()
        window.setProperty('value', secret)
        window.advance()
        window.setProperty('value', str((int(secret[0])+1)%10) + secret[1:])
        window.advance()
        assert window.property('step') == 2 and window.property('error')
        assert not login.submitted and not window.property('value')
    app.processEvents()
    snapshot = json.loads(window.snapshot())
    if user:
        assert snapshot['profileStacked']
        assert snapshot['avatarSize'] >= (3 if h > w else 2)
    keys = snapshot['buttons']
    assert len(keys) == 12 and all(0 < n < 1 for xy in keys.values() for n in xy)
    for step in ([4] if user else [2, 3]):
        assert window.property('step') == step
        window.setProperty('value', secret)
        assert not window.findChild(QObject, 'setupInput').property('text')
        window.advance()
    assert login.submitted and window.property('busy')
    if user:
        # Both pre-session and locked-session labels use the same catalog.
        assert json.loads(window.snapshot())['pinLabel'] == 'PIN eingeben'
        # Let the keypad's fade animation finish before checking visibility.
        loop = QEventLoop()
        QTimer.singleShot(750, loop.quit)
        loop.exec()
        pending = json.loads(window.snapshot())
        assert pending['busy'] and pending['keypadVisible'] and not pending['empty']
        login.submitted = False
        window.advance()
        assert not login.submitted
        login.finished.emit('auth', user)
        app.processEvents()
        loop = QEventLoop()
        QTimer.singleShot(500, loop.quit)
        loop.exec()
        failed = json.loads(window.snapshot())
        assert failed['pinLabel'] == 'Falsche PIN'
        assert failed['pinMessageVisible'] and failed['profileStacked']
        assert failed['failed'] and failed['empty'] and failed['keypadVisible'] and not failed['busy']
        window.setProperty('value', secret)
        window.advance()
        assert login.submitted
        login.finished.emit('auth', user)
        assert not window.property('value')
    else:
        assert not window.property('value')
    window.close()
    del window, engine
