"""Stage Plasma Mobile's installed views after the distro backport.

LockScreenState belongs to KScreenLocker and InitialStart requires its own
in-process wizard module. Neither can run the pre-session greetd protocol.
Only copy presentation components, never their session controllers.
"""
from pathlib import Path
import sys


def once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError(f'Review Plasma Mobile greeter interface: {anchor}')
    return source.replace(anchor, replacement)


def stage(source, dest):
    dest.mkdir(exist_ok=True)
    # Avoid a local type name collision with org.kde.plasma.clock.Clock.
    clock = (source / 'Clock.qml').read_text()
    (dest / 'MobileClock.qml').write_text(once(clock, 'Qt.locale()', 'Qt.locale(root.localeName)')
        .replace('property int layoutAlignment', 'required property string localeName\n    property int layoutAlignment'))
    keypad = (source / 'Keypad.qml').read_text()
    # Give QEMU the geometry of all keys, independent of what was pressed.
    keypad = once(keypad, 'Repeater {', 'Repeater {\n            id: keys')
    keypad = once(keypad, 'id: root', 'id: root\n    property alias buttons: keys\n    property alias pinDescription: descriptionLabel')
    (dest / 'Keypad.qml').write_text(keypad)
    bar = (source / 'PasswordBar.qml').read_text()
    # This greeter accepts only numeric PINs. Disable keyboard mode and
    # remove both the last-character preview and the glyph itself.
    bar = once(bar, 'property bool showChar: index === root.previewCharIndex',
               'readonly property bool showChar: false')
    bar = once(bar, 'text: model.char', 'text: ""')
    bar = once(bar, 'visible: (dotDisplay.width / 2)', 'visible: false && (dotDisplay.width / 2)')
    bar = once(bar, 'lockScreenState.password += data',
               'if (lockScreenState.password.length < 16 && /^[0-9]$/.test(data)) lockScreenState.password += data')
    (dest / 'PasswordBar.qml').write_text(bar)


if __name__ == '__main__':
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
