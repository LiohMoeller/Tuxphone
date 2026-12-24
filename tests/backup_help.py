"""Exercise the actual Backup KCM QML and native Kirigami dialog without a backup account."""
import os
import sys
import faulthandler
faulthandler.dump_traceback_later(25, repeat=True)
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "org.kde.desktop")
print("Loading native Qt/PySide6 for backup help", flush=True)
from PySide6.QtCore import QObject, QPoint, QPointF, QUrl, Qt, QCoreApplication, QEvent
from PySide6.QtGui import QGuiApplication, QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest



def wait_for(predicate, message):
    for _ in range(80):
        app.processEvents()
        if predicate():
            return
        QTest.qWait(50)
    raise AssertionError(message)


def click(item):
    center = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)


def swipe(item, start, end):
    a = item.mapToScene(QPointF(item.width()*start[0], item.height()*start[1])).toPoint()
    b = item.mapToScene(QPointF(item.width()*end[0], item.height()*end[1])).toPoint()
    QTest.touchEvent(window, device).press(0, a, window).commit()
    for i in range(1, 13):
        p = QPoint(round(a.x()+(b.x()-a.x())*i/12), round(a.y()+(b.y()-a.y())*i/12))
        QTest.touchEvent(window, device).move(0, p, window).commit()
        QTest.qWait(24)
    QTest.touchEvent(window, device).release(0, b, window).commit()
    QTest.qWait(250)


app = QGuiApplication([])
print("Native QGuiApplication initialized", flush=True)
app.setFont(QFont("Sans Serif", 13))
device = QTest.createTouchDevice()
print("Native Qt touch device initialized", flush=True)
# Keep the fake status provider in QML and load the actual KCM asynchronously.
# Qt 6.11 can deadlock the old synchronous Python-context PageRow bootstrap.
print("Creating asynchronous native QML test host", flush=True)
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("backupQmlUrl", QUrl.fromLocalFile(str(Path(sys.argv[1]).resolve())))
print("About to load native QML host", flush=True)
engine.loadData(b"""import QtQuick
import QtQuick.Controls as QQC
QQC.ApplicationWindow {
    id: host
    visible: true
    width: 360
    height: 640
    readonly property var overlay: QQC.Overlay.overlay
    function applicationWindow() { return host }
    Loader {
        anchors.fill: parent
        asynchronous: true
        property QtObject kcm: QtObject {
            signal completed()
            property string name: "Backup"
            property bool busy:false
            property bool interactiveBusy:false
            property string action:"status"
            property var result:({ok:true, configured:false, running:false, schedule:"off"})
            function request(action,data) {}
        }
        function i18nd(domain, message) { return message }
        source: backupQmlUrl
    }
}
""")
print("Native Kirigami QML engine loaded", flush=True)
assert engine.rootObjects(), "Could not load native test window"
window = engine.rootObjects()[0]
window.showNormal()
find = lambda name: window.findChild(QObject, name)
wait_for(lambda: find("backupHelpButton"), "Backup KCM did not load")
button = find("backupHelpButton")
dialog = find("backupHelpDialog")
flick = find("backupHelpFlickable")
sections = find("backupHelpSections")
assert dialog and flick and sections
for width, height in ((320, 568), (360, 640), (900, 700)):
    window.resize(width, height)
    QTest.qWait(300)
    print("viewport", window.width(), window.height(), "button",button.width(),button.height(), flush=True)
    assert button.width() >= 48 and button.height() >= 48
    click(button)
    wait_for(lambda: dialog.property("opened"), "Help button did not open its dialog")
    QTest.qWait(250)
    print("dialog", dialog.property("width"),dialog.property("height"),"flick",flick.width(),flick.height(),flick.property("contentWidth"),flick.property("contentHeight"), "sections",sections.width(),sections.height(),flush=True)
    assert 0 < dialog.property("width") <= window.width()
    assert 0 < dialog.property("height") <= window.height()
    assert abs(flick.property("contentWidth")-flick.width()) < 1
    assert 0 < sections.width() <= flick.width()
    assert abs(flick.property("contentX")) < 1
    assert flick.property("contentY") == 0
    header, footer = dialog.property("header"), dialog.property("footer")
    fixed = tuple(item.mapToScene(QPointF(0,0)) for item in (header, footer))
    swipe(flick, (.85,.5), (.15,.5))
    assert abs(flick.property("contentX")) < 1, "Horizontal drag moved help"
    if width <= 360:
        assert flick.property("contentHeight") > flick.height()
        swipe(flick, (.5,.8), (.5,.2))
        wait_for(lambda: flick.property("contentY") > 10, "Vertical touch drag did not scroll")
        assert abs(flick.property("contentX")) < 1
    assert tuple(item.mapToScene(QPointF(0,0)) for item in (header,footer)) == fixed
    if width <= 360:
        for _ in range(6):
            if flick.property("atYEnd"):
                break
            swipe(flick, (.5,.85), (.5,.15))
        assert flick.property("atYEnd"), "Last help section is unreachable"
    if os.environ.get("BACKUP_HELP_SCREENSHOT") and width == 360:
        window.grabWindow().save(os.environ["BACKUP_HELP_SCREENSHOT"])
    # The native Close footer must stay visible and usable during the swipe.
    close = next(item for item in footer.findChildren(QQuickItem) if item.property("text") == "Close" and item.isVisible() and item.width() > 0)
    assert close.height() >= 48, "Close target too small"
    click(close)
    wait_for(lambda: not dialog.property("visible"), "Close footer did not dismiss help")

# The same accessible help button must work before/after configuration,
# and the restore screen must offer that same help dialog.
window.resize(360, 640)
root = find("backupKcm")
root.setProperty("backupStatus", {"configured":True,"schedule":"off","running":False,"pending":False,"server":"https://cloud.example.org","folder":"Tuxphone-Backup"})
QTest.qWait(250)
click(button)
wait_for(lambda: dialog.property("opened"), "Configured backup help did not open")
dialog.close()
wait_for(lambda: not dialog.property("visible"), "Configured backup help did not close")
root.setProperty("choosingBackup", True)
QTest.qWait(250)
restore = find("restoreHelpButton")
assert restore.isVisible() and restore.width() >= 48 and restore.height() >= 48
click(restore)
wait_for(lambda: dialog.property("opened"), "Restore help did not open")
assert abs(flick.property("contentX")) < 1 and flick.property("contentY") == 0
dialog.close()
wait_for(lambda: not dialog.property("visible"), "Restore help did not close")
window.close()
engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
QTest.qWait(50)
faulthandler.cancel_dump_traceback_later()
print("Native Backup KCM help passed initial/configured/restore, portrait and wide viewports.")
