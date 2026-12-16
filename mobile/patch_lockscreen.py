#!/usr/bin/env python3
"""Backport KDE Plasma Mobile's PAM prompt-state fix to Debian plasma-mobile 6.7.4."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

MARKER = "tuxphonePamPromptStateFix"

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one upstream anchor, found {count}")
    return source.replace(old, new, 1)

def patch_state(source: str) -> str:
    if MARKER in source:
        return source
    source = replace_once(
        source,
        '    // whether waiting for authentication after trying password\n    property bool waitingForAuth: false\n',
        '    // whether waiting for authentication after trying password\n'
        '    property bool waitingForAuth: false\n\n'
        '    // tuxphonePamPromptStateFix: do not answer PAM before its prompt is ready.\n'
        '    property bool promptReady: false\n'
        '    property bool responsePending: false\n'
        '    property bool pinError: false\n',
        "state properties")
    source = replace_once(
        source,
        '    Component.onCompleted: authenticator.startAuthenticating();\n',
        '    Component.onCompleted: {\n'
        '        promptReady = authenticator.prompt !== "" || authenticator.promptForSecret !== "";\n'
        '        if (!promptReady) {\n'
        '            authenticator.startAuthenticating();\n'
        '        }\n'
        '    }\n',
        "initial PAM prompt state")
    source = replace_once(
        source,
        '    function tryPassword() {\n'
        '        // ensure it\'s in authenticating state (it might get unset after suspend)\n'
        '        authenticator.startAuthenticating();\n\n'
        '        // prevent typing lock when password is empty\n'
        '        if (root.password !== \'\') {\n'
        '            root.waitingForAuth = true;\n'
        '        }\n'
        '        console.log(\'attempt password\');\n'
        '        authenticator.respond(root.password);\n'
        '    }\n',
        '    function tryPassword() {\n'
        '        if (waitingForAuth || password === "") {\n'
        '            return;\n'
        '        }\n\n'
        '        waitingForAuth = true;\n'
        '        responsePending = true;\n'
        '        if (promptReady) {\n'
        '            Qt.callLater(root.respondToPrompt);\n'
        '        } else {\n'
        '            retryAuthentication();\n'
        '        }\n'
        '    }\n\n'
        '    function respondToPrompt() {\n'
        '        if (!responsePending || !promptReady) {\n'
        '            return;\n'
        '        }\n'
        '        responsePending = false;\n'
        '        promptReady = false;\n'
        '        authenticator.respond(password);\n'
        '    }\n\n'
        '    function handlePrompt(message: string): void {\n'
        '        if (message === "") {\n'
        '            return;\n'
        '        }\n\n'
        '        promptReady = true;\n'
        '        if (responsePending) {\n'
        '            Qt.callLater(root.respondToPrompt);\n'
        '        } else if (waitingForAuth && !pinError) {\n'
        '            // Wait for onFailed; never show raw PAM prompt text in the PIN label.\n'
        '        }\n'
        '    }\n',
        "single queued PAM response")
    source = replace_once(
        source,
        '    function resetPassword() {\n'
        '        password = "";\n'
        '        root.reset();\n'
        '    }\n',
        '    function resetPassword() {\n'
        '        if (responsePending) {\n'
        '            responsePending = false;\n'
        '            waitingForAuth = false;\n'
        '        }\n'
        '        password = "";\n'
        '        root.reset();\n'
        '    }\n',
        "reset queued response")
    source = replace_once(
        source,
        '    property var graceLockTimer: Timer {\n'
        '        interval: 3000\n'
        '        onTriggered: {\n'
        '            root.waitingForAuth = false;\n'
        '            root.password = "";\n'
        '            authenticator.startAuthenticating();\n'
        '        }\n'
        '    }\n',
        '    function retryAuthentication(): void {\n'
        '        if (!canBeUnlocked && !promptReady && (!waitingForAuth || responsePending || pinError)) {\n'
        '            authenticator.startAuthenticating();\n'
        '        }\n'
        '    }\n\n'
        '    // Retry until PAM publishes its next prompt; never guess a timeout.\n'
        '    property var authenticationRetryTimer: Timer {\n'
        '        interval: 1000\n'
        '        repeat: true\n'
        '        running: !root.canBeUnlocked && !root.promptReady\n'
        '            && (!root.waitingForAuth || root.responsePending || root.pinError)\n'
        '        onTriggered: root.retryAuthentication()\n'
        '    }\n\n'
        '    // Keep rejected PIN dots visible during the native error animation.\n'
        '    property var failureFeedbackTimer: Timer {\n'
        '        interval: 650\n'
        '        onTriggered: {\n'
        '            root.resetPassword();\n'
        '            root.waitingForAuth = false;\n'
        '            root.pinError = false;\n'
        '        }\n'
        '    }\n',
        "replace fixed grace timeout with prompt retry")
    source = replace_once(
        source,
        '        function onSucceeded() {\n'
        '            if (authenticator.hadPrompt) {\n'
        '                console.log(\'login succeeded\');\n'
        '                root.waitingForAuth = false;\n'
        '                root.unlockSucceeded();\n'
        '                Qt.quit();\n'
        '            }\n'
        '        }\n',
        '        function onSucceeded() {\n'
        '            root.responsePending = false;\n'
        '            root.promptReady = false;\n'
        '            if (authenticator.hadPrompt) {\n'
        '                console.log(\'login succeeded\');\n'
        '                root.waitingForAuth = false;\n'
        '                root.unlockSucceeded();\n'
        '                Qt.quit();\n'
        '            }\n'
        '        }\n',
        "success state reset")
    source = replace_once(
        source,
        '            console.log(\'login failed\');\n'
        '            graceLockTimer.restart();\n'
        '            root.pinLabel = root.wrongPinLabel;\n'
        '            root.unlockFailed();\n',
        '            console.log(\'login failed\');\n'
        '            root.responsePending = false;\n'
        '            root.promptReady = false;\n'
        '            root.pinError = true;\n'
        '            root.waitingForAuth = true;\n'
        '            root.pinLabel = root.wrongPinLabel;\n'
        '            root.unlockFailed();\n'
        '            root.failureFeedbackTimer.restart();\n'
        '            // Let the authenticator finish its failure handling before retrying.\n'
        '            Qt.callLater(root.retryAuthentication);\n',
        "failure reset and retry")
    source = replace_once(
        source,
        '        function onPromptChanged() {\n'
        '            console.log(\'prompt: \' + authenticator.prompt);\n'
        '        }\n',
        '        function onPromptChanged() {\n'
        '            root.handlePrompt(authenticator.prompt);\n'
        '        }\n',
        "normal PAM prompt handling")
    source = replace_once(
        source,
        '        function onPromptForSecretChanged() {\n'
        '            console.log(\'prompt secret: \' + authenticator.promptForSecret);\n'
        '        }\n',
        '        function onPromptForSecretChanged() {\n'
        '            root.handlePrompt(authenticator.promptForSecret);\n'
        '        }\n',
        "secret PAM prompt handling")
    return source

def patch_password_bar(source: str) -> str:
    marker = "tuxphonePAMReadOnlyWhileAuthenticating"
    if marker not in source:
        source = replace_once(
            source,
            '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n',
            '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n'
            '        // tuxphonePAMReadOnlyWhileAuthenticating: block virtual-keyboard edits during PAM.\n'
            '        readOnly: root.lockScreenState.waitingForAuth\n',
            "disable virtual keyboard edits during authentication")
    if "tuxphonePlasmaPinErrorDots" not in source:
        old_color = "color: lockScreenState.waitingForAuth ? root.headerTextInactiveColor : root.headerTextColor // dim when waiting for auth"
        new_color = "color: lockScreenState.pinError ? Qt.rgba(1, 0.22, 0.25, 1) : (lockScreenState.waitingForAuth ? root.headerTextInactiveColor : root.headerTextColor) // tuxphonePlasmaPinErrorDots"
        if source.count(old_color) != 2:
            raise RuntimeError(f"PIN indicator colours: expected two upstream anchors, found {source.count(old_color)}")
        source = source.replace(old_color, new_color)
    return source

def patch_keypad(source: str) -> str:
    marker = "tuxphonePlasmaPinErrorFeedback"
    if marker in source:
        return source
    source = replace_once(
        source,
        '    MobileShell.HapticsEffect {\n        id: haptics\n    }\n',
        '    MobileShell.HapticsEffect {\n        id: haptics\n    }\n\n'
        '    // tuxphonePlasmaPinErrorFeedback: keep upstream keypad and add failure motion.\n'
        '    Connections {\n        target: root.lockScreenState\n        function onUnlockFailed() { pinErrorShake.restart(); }\n    }\n\n'
        '    SequentialAnimation {\n        id: pinErrorShake\n'
        '        NumberAnimation { target: headerShake; property: "x"; to: -9; duration: 45 }\n'
        '        NumberAnimation { target: headerShake; property: "x"; to: 9; duration: 55 }\n'
        '        NumberAnimation { target: headerShake; property: "x"; to: -6; duration: 45 }\n'
        '        NumberAnimation { target: headerShake; property: "x"; to: 6; duration: 45 }\n'
        '        NumberAnimation { target: headerShake; property: "x"; to: 0; duration: 45 }\n'
        '    }\n',
        "native keypad failure animation")
    source = replace_once(
        source,
        '    ColumnLayout {\n        id: header\n        spacing: Kirigami.Units.gridUnit\n',
        '    ColumnLayout {\n        id: header\n        spacing: Kirigami.Units.gridUnit\n'
        '        transform: Translate { id: headerShake; x: 0 }\n',
        "header shake transform")
    source = replace_once(
        source,
        '            Layout.alignment: Qt.AlignHCenter\n            opacity: root.lockScreenState.password.length === 0 ? 1 : 0\n',
        '            Layout.alignment: Qt.AlignHCenter\n'
        '            Layout.preferredWidth: Kirigami.Units.gridUnit * 14\n'
        '            Layout.maximumWidth: Kirigami.Units.gridUnit * 14\n'
        '            horizontalAlignment: Text.AlignHCenter\n'
        '            wrapMode: Text.NoWrap\n'
        '            elide: Text.ElideRight\n'
        '            opacity: root.lockScreenState.password.length === 0 ? 1 : 0\n',
        "bounded prompt label")
    return source

def locate(root: Path):
    candidates = []
    for state in root.rglob("LockScreenState.qml"):
        bar = state.parent / "PasswordBar.qml"
        keypad = state.parent / "Keypad.qml"
        if state.parent.name == "lockscreen" and bar.is_file() and keypad.is_file():
            candidates.append((state, bar, keypad))
    if len(candidates) != 1:
        raise RuntimeError(f"expected one Plasma Mobile lockscreen QML trio below {root}, found {len(candidates)}")
    return candidates[0]

def apply(root: Path):
    state_path, bar_path, keypad_path = locate(root)
    state = patch_state(state_path.read_text())
    bar = patch_password_bar(bar_path.read_text())
    keypad = patch_keypad(keypad_path.read_text())
    state_path.write_text(state)
    bar_path.write_text(bar)
    keypad_path.write_text(keypad)
    print(f"Patched {state_path}, {bar_path}, and {keypad_path}")

def self_test():
    state = """    // whether waiting for authentication after trying password
    property bool waitingForAuth: false
    Component.onCompleted: authenticator.startAuthenticating();
    function tryPassword() {
        // ensure it's in authenticating state (it might get unset after suspend)
        authenticator.startAuthenticating();

        // prevent typing lock when password is empty
        if (root.password !== '') {
            root.waitingForAuth = true;
        }
        console.log('attempt password');
        authenticator.respond(root.password);
    }
    function resetPassword() {
        password = "";
        root.reset();
    }
    property var graceLockTimer: Timer {
        interval: 3000
        onTriggered: {
            root.waitingForAuth = false;
            root.password = "";
            authenticator.startAuthenticating();
        }
    }
        function onSucceeded() {
            if (authenticator.hadPrompt) {
                console.log('login succeeded');
                root.waitingForAuth = false;
                root.unlockSucceeded();
                Qt.quit();
            }
        }
            console.log('login failed');
            graceLockTimer.restart();
            root.pinLabel = root.wrongPinLabel;
            root.unlockFailed();
        function onPromptChanged() {
            console.log('prompt: ' + authenticator.prompt);
        }
        function onPromptForSecretChanged() {
            console.log('prompt secret: ' + authenticator.promptForSecret);
        }
"""
    bar = """        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData
        color: lockScreenState.waitingForAuth ? root.headerTextInactiveColor : root.headerTextColor // dim when waiting for auth
        color: lockScreenState.waitingForAuth ? root.headerTextInactiveColor : root.headerTextColor // dim when waiting for auth
"""
    keypad = """    MobileShell.HapticsEffect {
        id: haptics
    }
    ColumnLayout {
        id: header
        spacing: Kirigami.Units.gridUnit
        Label {
            Layout.alignment: Qt.AlignHCenter
            opacity: root.lockScreenState.password.length === 0 ? 1 : 0
"""
    fixed = patch_state(state)
    fixed_bar = patch_password_bar(bar)
    fixed_keypad = patch_keypad(keypad)
    assert "promptReady" in fixed and "responsePending" in fixed
    assert "pinError: false" in fixed and "failureFeedbackTimer" in fixed
    assert "graceLockTimer" not in fixed
    assert "authenticator.respond(root.password)" not in fixed
    assert "root.handlePrompt(authenticator.promptForSecret)" in fixed
    assert "readOnly: root.lockScreenState.waitingForAuth" in fixed_bar
    assert fixed_bar.count("pinError ? Qt.rgba") == 2
    assert "onUnlockFailed() { pinErrorShake.restart(); }" in fixed_keypad
    assert "Text.ElideRight" in fixed_keypad and "headerShake" in fixed_keypad
    assert patch_state(fixed) == fixed
    assert patch_password_bar(fixed_bar) == fixed_bar
    assert patch_keypad(fixed_keypad) == fixed_keypad

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("Tuxphone Plasma Mobile PAM regression self-test passed")
    if args.root:
        apply(args.root)
    if not args.self_test and not args.root:
        parser.error("specify --self-test and/or --root")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Tuxphone Plasma Mobile PAM patch failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
