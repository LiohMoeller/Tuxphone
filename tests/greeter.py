"""Exercise the installed mobile views in a disposable offscreen process."""
import json
import math
import os
from pathlib import Path
import secrets
import struct
import sys
import tempfile
import time
import zlib

os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                  QT_QUICK_CONTROLS_STYLE="org.kde.breeze")
root = Path('/usr/lib/tuxphone')
sys.path.insert(0, str(root))
import regional
import avatars
from welcome import RoundAvatarProvider
from PySide6.QtCore import QObject, Signal, Slot, QUrl, QEventLoop, QTimer, QSize
from PySide6.QtGui import QGuiApplication, QImage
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


def rgba_png(path, width, height, pixel):
    # Write PNG colour type 6 explicitly. An opaque alpha-channel PNG is
    # precisely what the older KDE user manager can leave in the owner cache.
    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data +
                struct.pack(">I", zlib.crc32(name + data) & 0xffffffff))
    rows = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width))
                    for y in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" +
                     chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def opaque_pixel(width, height):
    # Only the central square matches the expected photo colour; any
    # letterboxing, distortion or off-centre crop reveals an outside band.
    side = min(width, height)
    left, top = (width-side)//2, (height-side)//2
    return lambda x, y: ((220,50,120,255) if left <= x < left+side and top <= y < top+side
                         else (20,30,100,255))


def assert_cover(image):
    assert image.size() == QSize(128,128)
    # All four cardinal directions lie inside the circle but outside the
    # former 78% inset. Testing only the bounding box missed this regression.
    for x, y in ((64,6),(121,64),(64,121),(6,64),(64,64)):
        assert image.pixelColor(x,y).getRgb() == (220,50,120,255), (x,y,image.pixelColor(x,y).getRgb())
    for x, y in ((0,0),(127,0),(0,127),(127,127)):
        assert image.pixelColor(x,y).alpha() == 0, (x,y)


app = QGuiApplication([])
# Synthetic pictures are only in the disposable guest, never a real account.
fixture_dir = tempfile.TemporaryDirectory()
fixture = Path(fixture_dir.name)
for width, height in ((160,160),(320,160),(160,320)):
    path = fixture / f"photo-{width}-{height}.png"
    rgba_png(path,width,height,opaque_pixel(width,height))
    assert QImage(str(path)).hasAlphaChannel()
    # Exercise the exact returning-account path, also used for old KDE PNGs.
    provider = RoundAvatarProvider({},QUrl.fromLocalFile(str(path)))
    assert_cover(provider.requestImage("account",QSize(),QSize(128,128)))
    assert provider.requestImage("../not-an-avatar",QSize(),QSize(128,128)).isNull()
mascot = fixture / "transparent.png"
rgba_png(mascot,128,128,lambda x,y: (30,200,70,255) if 36 <= x < 92 and 36 <= y < 92 else (0,0,0,0))
provider = RoundAvatarProvider({"mascot":mascot})
rendered = provider.requestImage("mascot",QSize(),QSize(128,128))
assert rendered.pixelColor(64,64).getRgb() == (30,200,70,255)
assert rendered.pixelColor(20,64).alpha() == 0
assert rendered.pixelColor(0,0).alpha() == 0
print("Opaque alpha PNGs fill all four circular edges; centred landscape/portrait crop and transparent artwork verified.",flush=True)

for user, light, w, h in [('', False, 320, 568), ('', False, 360, 640), ('', True, 412, 915),
                          ('test', False, 320, 568), ('test', False, 360, 640), ('test', True, 412, 915),
                          ('test', False, 800, 400)]:
    login = Login()
    catalogue = avatars.catalogue() if not user else {}
    pictures = [dict(id=key, url="image://round-avatar/" + key) for key in catalogue]
    assert user or pictures
    expected_avatar = pictures[0]["id"] if not user and light else ""
    secret = ''.join(secrets.choice('0123456789') for _ in range(6))
    engine = QQmlApplicationEngine()
    # Use real packaged first-run avatars; returning-user tests load the
    # old alpha-channel owner image at every supported handset viewport.
    provider = RoundAvatarProvider(catalogue,QUrl.fromLocalFile(str(fixture / "photo-320-160.png")) if user else QUrl())
    engine.addImageProvider("round-avatar", provider)
    if pictures:
        rendered = provider.requestImage(pictures[0]["id"], QSize(), QSize(128,128))
        assert not rendered.isNull() and rendered.size() == QSize(128,128)
        assert rendered.pixelColor(0,0).alpha() == 0
        assert rendered.pixelColor(127,127).alpha() == 0
        assert provider.requestImage("../not-an-avatar", QSize(), QSize(128,128)).isNull()
    for key, value in dict(accountName=user, accountRealName="Astrunaut Example Long Profile Name" if user else "",
                           accountAvatar="image://round-avatar/account" if user else "", supportedAvatars=pictures, login=login, lightMode=light, testing=True,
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
        diameter = json.loads(window.snapshot())['setupAvatarDiameter']
        expected = 7 * window.property('unit')
        state = json.loads(window.snapshot())
        assert math.isclose(diameter, expected), state
        assert state["setupAvatarSquare"] and state["loginAvatarSquare"]
        assert state["setupAvatarColor"] == state["setupAvatarThemeHighlight"], state
        assert math.isclose(state["setupAvatarFrameExtent"], expected + 2 * state["avatarFramePadding"])
        assert math.isclose(state["setupAvatarFrameExtent"], state["loginAvatarFrameExtent"])
        # Translated labels can wrap, but the native portrait itself never resizes.
        for language in ("de_DE", "en_US", "fr_FR", "it_IT", "es_ES", "nl_NL", "pt_BR", "ja_JP"):
            window.setProperty("language", language)
            app.processEvents()
            localized = json.loads(window.snapshot())
            assert math.isclose(localized["setupAvatarDiameter"], expected), (language, localized)
        window.setProperty("language", "de_CH")
        app.processEvents()
        window.openPictureChooser()
        state = wait_snapshot(window, lambda s: s['avatarOpen'] and s['avatarPickerFits'] and s['avatarChoices'],
                              "Picture dialog did not open fully")
        assert state['setupAvatarDiameter'] == diameter
        assert window.findChild(QObject, 'setupInput').property('visible')
        window.selectAvatar(pictures[0]["id"])
        app.processEvents()
        assert window.property('selectedAvatar') == pictures[0]["id"]
        state = wait_snapshot(window, lambda s: not s['avatarOpen'], "Picture dialog did not close")
        assert state['setupAvatarDiameter'] == diameter
        assert state["setupAvatarColor"] == state["setupAvatarThemeHighlight"], state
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
        snapshot = wait_snapshot(window,lambda s:s["avatarLoaded"],"Returning owner avatar did not appear")
        assert snapshot['profileStacked']
        assert snapshot['avatarSize'] >= (3 if h > w else 2)
        expected = 7 * window.property('unit')
        assert math.isclose(snapshot['loginAvatarDiameter'], expected)
        assert math.isclose(snapshot['loginAvatarDiameter'], snapshot['setupAvatarDiameter'])
        assert snapshot["setupAvatarSquare"] and snapshot["loginAvatarSquare"]
        assert math.isclose(snapshot["loginAvatarFrameExtent"], expected + 2 * snapshot["avatarFramePadding"])
        assert math.isclose(snapshot["setupAvatarFrameExtent"], snapshot["loginAvatarFrameExtent"])
        assert not window.findChild(QObject, "loginPortrait").property("interactive")
        for language in ("de_DE", "en_US", "fr_FR", "it_IT", "es_ES", "nl_NL", "pt_BR", "ja_JP"):
            window.setProperty("language", language)
            app.processEvents()
            localized = json.loads(window.snapshot())
            assert localized["profileStacked"] and math.isclose(localized["loginAvatarDiameter"], expected), (language, localized)
            assert len(localized["buttons"]) == 12 and all(0 < n < 1 for xy in localized["buttons"].values() for n in xy)
        window.setProperty("language", "de_CH")
        app.processEvents()
    print(f'Native profile avatar frame: {w}×{h}, {snapshot["loginAvatarDiameter"]:.2f} logical px, frame {snapshot["loginAvatarFrameExtent"]:.2f} ({"login" if user else "setup"})', flush=True)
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
