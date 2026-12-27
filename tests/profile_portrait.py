"""Native Qt renders the real profile KCM and each shared portrait variant.

No real account or picture is used; all image and KCM state is disposable.
The ARM guest separately exercises the actual Welcome.qml setup and PIN UI.
"""
import os
import faulthandler
faulthandler.dump_traceback_later(30, repeat=True)
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "org.kde.desktop")
from PySide6.QtCore import QObject, Qt, QUrl, QPointF
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest

root = Path(__file__).resolve().parents[1]
print('Loading native profile KCM frame', flush=True)
app = QGuiApplication([])
fixture = TemporaryDirectory()
temp = Path(fixture.name)
module = temp / "imports/org/spacefun/tuxphone"
module.mkdir(parents=True)
for source in (root / "mobile/profile-kcm/portrait").iterdir():
    shutil.copyfile(source, module / source.name)
# A round QA image already clipped for the software scenegraph, just like
# the greeter's existing RoundAvatarProvider, with unmistakable edge colours.
photo = QImage(256, 256, QImage.Format_ARGB32_Premultiplied)
photo.fill(Qt.transparent)
p = QPainter(photo)
p.setRenderHint(QPainter.Antialiasing)
p.setBrush(QColor("#e03978"))
p.setPen(Qt.NoPen)
p.drawEllipse(0, 0, 256, 256)
p.end()
assert photo.save(str(temp / "portrait.png"))
engine = QQmlApplicationEngine()
engine.addImportPath(str(temp / "imports"))
engine.rootContext().setContextProperty("profileUrl", QUrl.fromLocalFile(str(root / "mobile/profile-kcm/ui/main.qml")))
engine.rootContext().setContextProperty("portraitUrl", QUrl.fromLocalFile(str(temp / "portrait.png")))
# Loading Qt/KDE types synchronously through PySide on Sid can deadlock
# the QQmlThread. Use the same asynchronous QML-only fixture pattern as
# backup_help.py; all actual product controls and reference remain real.
fixtureQml = temp / "PortraitFixture.qml"
fixtureQml.write_text("""import QtQuick
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami
import org.spacefun.tuxphone as Tuxphone
Item {
    id: fixture
    objectName: "portraitFixture"
    Rectangle { anchors.fill: parent; color: Kirigami.Theme.backgroundColor }
    Loader {
        anchors.fill: parent
        asynchronous: true
        visible: host.mode === 0
        property QtObject kcm: QtObject {
            signal changed()
            property var users: [{name:"user",realName:"Astronaut",avatar:portraitUrl}]
            property var avatars: [portraitUrl]
            property bool busy: false
            property string error: ""
            property string name: "Profile"
            function avatar(user, value) {}
            function password(user, oldPin, newPin) {}
        }
        function i18nd(domain, message) { return message }
        source: profileUrl
    }
    // The exact native KCM control before the refactor; compare rendered
    // pixels with it, rather than trusting only shared constants.
    QQC.Button {
        objectName: "originalPortrait"
        visible: host.mode === 1
        anchors.centerIn: parent
        text: "Change picture"
        padding: Kirigami.Units.largeSpacing
        implicitWidth: 7 * Kirigami.Units.gridUnit + padding * 2
        implicitHeight: implicitWidth
        contentItem: Kirigami.Avatar {
            implicitWidth: Kirigami.Units.gridUnit * 6
            implicitHeight: implicitWidth
            cache: false
            name: "Astronaut"
            icon.name: "user-identity"
            source: portraitUrl
        }
    }
    Tuxphone.ProfilePortrait {
        objectName: "setupPortrait"
        anchors.centerIn: parent
        visible: host.mode === 2
        text: "Change picture"
        name: "Astronaut"
        source: portraitUrl
    }
    Tuxphone.ProfilePortrait {
        objectName: "loginPortrait"
        anchors.centerIn: parent
        visible: host.mode === 3
        interactive: false
        name: "Astronaut"
        source: portraitUrl
    }
}
""")
engine.rootContext().setContextProperty("fixtureUrl", QUrl.fromLocalFile(str(fixtureQml)))
engine.loadData(b"""import QtQuick
import QtQuick.Controls as QQC
QQC.ApplicationWindow {
    id: host
    visible: true
    width: 360
    height: 640
    property int mode: 0
    property bool captureDone: false
    readonly property var overlay: QQC.Overlay.overlay
    function applicationWindow() { return host }
    function capture(item, filename) {
        captureDone = false
        item.grabToImage(function(result) { captureDone = result.saveToFile(filename) })
    }
    Loader {
        anchors.fill: parent
        asynchronous: true
        property var host: hostWindow
        source: fixtureUrl
    }
    property var hostWindow: host
}
""")
print("Native profile QML host loaded", flush=True)
assert engine.rootObjects(), "Native profile host failed to load"
window = engine.rootObjects()[0]


def wait(predicate, message):
    for _ in range(100):
        app.processEvents()
        if predicate():
            return
        QTest.qWait(30)
    raise AssertionError(message)


def find(name):
    return window.findChild(QObject, name)


wait(lambda: find("profilePortrait"), "Actual profile KCM did not load")
profile = find("profilePortrait")
original = find("originalPortrait")
setup = find("setupPortrait")
login = find("loginPortrait")
assert all((original, setup, login))


def image(item, filename, mode):
    window.setProperty("mode", mode)
    QTest.qWait(250)
    wait(lambda: item.property("visible"), "Portrait not visible")
    window.capture(item, str(filename))
    wait(lambda: window.property("captureDone"), "Native portrait capture did not complete")
    result = QImage(str(filename))
    assert not result.isNull()
    return result


def equal_pixels(a, b):
    assert a.size() == b.size(), (a.size(), b.size())
    different = 0
    for y in range(a.height()):
        for x in range(a.width()):
            aa, bb = a.pixelColor(x, y).getRgb(), b.pixelColor(x, y).getRgb()
            if max(abs(v-w) for v, w in zip(aa, bb)) > 4:
                different += 1
    assert different <= a.width()*a.height()*0.03, (different, a.size())


for w, h in ((320, 568), (360, 640), (412, 915)):
    window.resize(w, h)
    QTest.qWait(150)
    profile_photo = image(profile, temp / "profile.png", 0)
    unit = profile.property("frameGridUnit")
    padding = profile.property("framePadding")
    for item in (profile, setup, login):
        assert abs(item.property("width") - (7*unit + 2*padding)) < 0.1
        assert item.property("width") == item.property("height")
        assert abs(item.property("avatarDiameter") - 7*unit) < 0.1
        assert item.property("avatarDiameter") == item.property("avatarHeight")
    assert profile.property("width") == original.property("width") and profile.property("height") == original.property("height")
    assert not login.property("interactive")
    if w == 360 and os.environ.get("PORTRAIT_SCREENSHOT_DIR"):
        folder = Path(os.environ["PORTRAIT_SCREENSHOT_DIR"])
        folder.mkdir(parents=True, exist_ok=True)
        window.capture(find("portraitFixture"), str(folder / "profile-kcm-360.png"))
        wait(lambda: window.property("captureDone"), "Native full KCM screenshot did not complete")
        assert profile_photo.save(str(folder / "profile-frame-360.png"))
    expected = image(original, temp / "original.png", 1)
    setup_photo = image(setup, temp / "setup.png", 2)
    login_photo = image(login, temp / "login.png", 3)
    equal_pixels(profile_photo, expected)
    equal_pixels(setup_photo, expected)
    equal_pixels(login_photo, expected)
    assert expected.pixelColor(expected.width()//2, expected.height()//2).red() > 200
    # Visible native square outside the circular artwork, not a transparent
    # background with only a circle; all three variants match these pixels.
    edge = expected.pixelColor(round(padding/2), expected.height()//2)
    assert edge.alpha() > 0 and edge != expected.pixelColor(expected.width()//2, expected.height()//2)
    if w == 360 and os.environ.get("PORTRAIT_SCREENSHOT_DIR"):
        assert setup_photo.save(str(folder / "setup-frame-360.png"))
        assert login_photo.save(str(folder / "login-frame-360.png"))
    print(f"Actual KCM and native reference/setup/login frames match: {w}×{h}; {7*unit:g} avatar, {profile.property('width'):g} frame", flush=True)

window.close()
print("PASS: native profile, first-run and login portrait component geometry and rendered frame match", flush=True)
