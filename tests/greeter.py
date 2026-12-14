"""Run the real greeter QML against a stub for first setup and returning users."""
import os
from pathlib import Path
os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software')
from PySide6.QtCore import QObject, Signal, Slot, QUrl, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtQuick import QQuickWindow


class Login(QObject):
    finished = Signal(str, str)
    result = None

    @Slot(str, str, bool, str, str)
    def submit(self, name, pin, first, locale, real_name):
        self.result = name, pin, first


app = QGuiApplication([])
for user, light in [('', False), ('test', False), ('test', True)]:
    login = Login()
    engine = QQmlApplicationEngine()
    for key, value in dict(accountName=user, login=login, lightMode=light).items():
        engine.rootContext().setContextProperty(key, value)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'mobile/Welcome.qml')))
    window = engine.rootObjects()[0]
    QTest.qWait(50)
    assert window.property('light') == light
    field = window.findChild(QObject, 'setupInput')
    if not user:
        window.setProperty('value', 'Test')
        window.advance()
        window.advance()
    for step in ([4] if user else [2, 3]):
        window.activateField()
        QTest.qWait(50)
        assert window.property('step') == step
        hints = field.property('inputMethodHints')
        for hint in [Qt.ImhDialableCharactersOnly, Qt.ImhSensitiveData,
                     Qt.ImhHiddenText, Qt.ImhNoPredictiveText]:
            assert hints & hint, hints
        for key in [Qt.Key_A, Qt.Key_0, Qt.Key_2, Qt.Key_3, Qt.Key_4]:
            QTest.keyClick(window, key)
        assert window.property('value') == '0234'
        window.advance()
    assert login.result == ('test', '0234', not user)
    window.close()
    del field, window, engine
