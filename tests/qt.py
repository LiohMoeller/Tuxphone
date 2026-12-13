"""Test the Qt greeter without an account service, real credentials or a display."""
import os
import secrets
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software')
from PySide6.QtCore import QObject, Signal, Slot, QUrl, Qt, QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest


class Stub(QObject):
    finished = Signal(str, str)
    submitted = False

    @Slot(str, str, bool, str)
    def submit(self, user, pin, first, language):
        self.submitted = user == 'leo' and first and pin == expected and language == 'de'


def tap(x, y):
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(round(x * scale), round((y + 60) * scale)))
    QTest.qWait(32)


def enter(digits):
    for digit in digits:
        pos = (int(digit) or 11) - 1
        tap(74 + pos % 3 * 106, 367 + pos // 3 * 67)
    tap(283, 573)


app = QGuiApplication([])
for scale, digits in ((1, 4), (2, 5), (3, 6), (1, 16)):
    expected = '0' + ''.join(secrets.choice('0123456789') for _ in range(digits - 1))
    login = Stub()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty('login', login)
    engine.rootContext().setContextProperty('accountName', '')
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'mobile/Welcome.qml')))
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    window.showNormal()
    window.resize(360 * scale, 760 * scale)
    QTest.qWait(120)
    title = window.findChild(QObject, 'setupTitle')
    assert title.property('text') == 'Willkommen'
    tap(226, 113)
    assert title.property('text') == 'Welcome'
    tap(316, 472)
    assert window.property('value') == 'l', 'first touch lost'
    tap(94, 416)
    tap(299, 416)
    assert window.property('value') == 'leo'
    tap(176, 582)
    assert window.property('step') == 1
    assert title.property('text') == 'Choose a PIN'
    tap(134, 113)
    assert title.property('text') == 'PIN festlegen'
    enter(expected)
    assert window.property('step') == 2
    enter('1' + expected[1:])
    assert window.property('step') == 1 and not login.submitted
    enter(expected)
    enter(expected)
    assert login.submitted
    print(f'{window.width()} × {window.height()}, {digits} digits passed')
    window.close()
    del window, engine
