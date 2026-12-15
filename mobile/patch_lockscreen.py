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
        '    property bool responsePending: false\n',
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
        '        } else if (waitingForAuth) {\n'
        '            waitingForAuth = false;\n'
        '            resetPassword();\n'
        '            pinLabel = message;\n'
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
        '        if (!canBeUnlocked && !promptReady && (!waitingForAuth || responsePending)) {\n'
        '            authenticator.startAuthenticating();\n'
        '        }\n'
        '    }\n\n'
        '    // Retry until PAM publishes its next prompt; never guess a timeout.\n'
        '    property var authenticationRetryTimer: Timer {\n'
        '        interval: 1000\n'
        '        repeat: true\n'
        '        running: !root.canBeUnlocked && !root.promptReady\n'
        '            && (!root.waitingForAuth || root.responsePending)\n'
        '        onTriggered: root.retryAuthentication()\n'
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
        '            root.waitingForAuth = false;\n'
        '            root.resetPassword();\n'
        '            root.pinLabel = root.wrongPinLabel;\n'
        '            root.unlockFailed();\n'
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
    if marker in source:
        return source
    return replace_once(
        source,
        '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n',
        '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n'
        '        // tuxphonePAMReadOnlyWhileAuthenticating: block virtual-keyboard edits during PAM.\n'
        '        readOnly: root.lockScreenState.waitingForAuth\n',
        "disable virtual keyboard edits during authentication")

def locate(root: Path):
    candidates = []
    for state in root.rglob("LockScreenState.qml"):
        if state.parent.name == "lockscreen" and (state.parent / "PasswordBar.qml").is_file():
            candidates.append((state, state.parent / "PasswordBar.qml"))
    if len(candidates) != 1:
        raise RuntimeError(f"expected one Plasma Mobile lockscreen QML pair below {root}, found {len(candidates)}")
    return candidates[0]

def apply(root: Path):
    state_path, bar_path = locate(root)
    state = patch_state(state_path.read_text())
    bar = patch_password_bar(bar_path.read_text())
    state_path.write_text(state)
    bar_path.write_text(bar)
    print(f"Patched {state_path} and {bar_path}")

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
"""
    fixed = patch_state(state)
    fixed_bar = patch_password_bar(bar)
    assert "promptReady" in fixed and "responsePending" in fixed
    assert "graceLockTimer" not in fixed
    assert "authenticator.respond(root.password)" not in fixed
    assert "root.handlePrompt(authenticator.promptForSecret)" in fixed
    assert "readOnly: root.lockScreenState.waitingForAuth" in fixed_bar
    assert patch_state(fixed) == fixed
    assert patch_password_bar(fixed_bar) == fixed_bar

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
