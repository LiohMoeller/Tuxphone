#!/usr/bin/env python3
"""Backport KDE's upstream Plasma Mobile lock-screen fix to Debian's package."""
from __future__ import annotations

import argparse
import gettext
import json
import subprocess
from pathlib import Path
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one upstream anchor, found {count}")
    return source.replace(old, new, 1)


def patch_state(source: str) -> str:
    # The upstream change is already present in newer Plasma Mobile versions.
    if "property bool promptReady: false" in source:
        if "property bool responsePending: false" not in source:
            raise RuntimeError("incomplete upstream PAM state fix")
        return source

    source = replace_once(
        source,
        '    // whether waiting for authentication after trying password\n'
        '    property bool waitingForAuth: false\n',
        '    // whether waiting for authentication after trying password\n'
        '    property bool waitingForAuth: false\n\n'
        '    // whether PAM has requested input and is waiting for our response\n'
        '    property bool promptReady: false\n\n'
        '    // whether the user submitted a response that is queued until a PAM prompt is ready\n'
        '    property bool responsePending: false\n',
        "upstream PAM state properties")
    source = replace_once(
        source,
        '    Component.onCompleted: authenticator.startAuthenticating();\n',
        '    Component.onCompleted: {\n'
        '        promptReady = authenticator.prompt !== "" || authenticator.promptForSecret !== "";\n'
        '        if (!promptReady) {\n'
        '            authenticator.startAuthenticating();\n'
        '        }\n'
        '    }\n',
        "upstream initial prompt handling")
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
        '        if (waitingForAuth) {\n'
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
        '            // move to next event loop after kscreenlocker handles\n'
        '            Qt.callLater(root.respondToPrompt);\n'
        '        } else if (waitingForAuth) {\n'
        '            waitingForAuth = false;\n'
        '            resetPassword();\n'
        '            pinLabel = message;\n'
        '        }\n'
        '    }\n',
        "upstream queued PAM response")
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
        "upstream pending-response reset")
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
        '    // Retry until a prompt arrives\n'
        '    property var authenticationRetryTimer: Timer {\n'
        '        interval: 1000\n'
        '        repeat: true\n'
        '        running: !root.canBeUnlocked && !root.promptReady\n'
        '            && (!root.waitingForAuth || root.responsePending)\n'
        '        onTriggered: root.retryAuthentication()\n'
        '    }\n',
        "upstream prompt retry")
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
        "upstream successful-authentication state reset")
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
        '            root.unlockFailed();\n\n'
        '            // Let the backend finish handling failure before starting the next\n'
        '            Qt.callLater(root.retryAuthentication);\n',
        "upstream failed-authentication handling")
    source = replace_once(
        source,
        '        function onPromptChanged() {\n'
        '            console.log(\'prompt: \' + authenticator.prompt);\n'
        '        }\n',
        '        function onPromptChanged() {\n'
        '            root.handlePrompt(authenticator.prompt);\n'
        '        }\n',
        "upstream normal PAM prompt handling")
    source = replace_once(
        source,
        '        function onPromptForSecretChanged() {\n'
        '            console.log(\'prompt secret: \' + authenticator.promptForSecret);\n'
        '        }\n',
        '        function onPromptForSecretChanged() {\n'
        '            root.handlePrompt(authenticator.promptForSecret);\n'
        '        }\n',
        "upstream secret PAM prompt handling")
    return source


def patch_password_bar(source: str) -> str:
    # Backport only the PasswordBar changes from the same KDE upstream commit.
    if "readOnly: root.lockScreenState.waitingForAuth" in source:
        if "textField.externalEdit = false;" not in source:
            raise RuntimeError("incomplete upstream PasswordBar fix")
        return source

    source = replace_once(
        source,
        '                dotDisplayModel.append({"char": root.lockScreenState.password.charAt(dotDisplayModel.count)});\n'
        '            }\n',
        '                dotDisplayModel.append({"char": root.lockScreenState.password.charAt(dotDisplayModel.count)});\n'
        '            }\n'
        '            for (let i = 0; i < dotDisplayModel.count; ++i) {\n'
        '                dotDisplayModel.setProperty(i, "char", root.lockScreenState.password.charAt(i));\n'
        '            }\n',
        "upstream PIN dot model refresh")
    source = replace_once(
        source,
        '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n',
        '        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData\n'
        '        readOnly: root.lockScreenState.waitingForAuth\n',
        "upstream keyboard input lock")
    source = replace_once(
        source,
        '        property bool externalEdit: false\n'
        '        property string prevText: ""\n',
        '        property bool externalEdit: false\n',
        "upstream remove obsolete text tracking")
    source = replace_once(
        source,
        '                    textField.text = root.lockScreenState.password;\n'
        '                }\n',
        '                    textField.text = root.lockScreenState.password;\n'
        '                    textField.externalEdit = false;\n'
        '                }\n',
        "upstream external edit state")
    source = replace_once(
        source,
        '        onTextChanged: {\n'
        '            if (!externalEdit) {\n'
        '                if (prevText.length > text.length) { // backspace\n'
        '                    for (let i = 0; i < (prevText.length - text.length); i++) {\n'
        '                        root.backspace();\n'
        '                    }\n'
        '                } else if (text.length > 0) { // key enter\n'
        '                    root.keyPress(text.charAt(text.length - 1));\n'
        '                }\n'
        '            }\n'
        '            prevText = text;\n'
        '            externalEdit = false;\n'
        '        }\n',
        '        onTextChanged: {\n'
        '            if (externalEdit) {\n'
        '                return;\n'
        '            }\n'
        '            if (root.lockScreenState.waitingForAuth) {\n'
        '                externalEdit = true;\n'
        '                text = root.lockScreenState.password;\n'
        '                externalEdit = false;\n'
        '                return;\n'
        '            }\n\n'
        '            const previousPassword = root.lockScreenState.password;\n'
        '            root.previewCharIndex = text.length > previousPassword.length && text.startsWith(previousPassword) ? text.length - 1 : -2;\n'
        '            root.lockScreenState.resetPinLabel();\n'
        '            root.lockScreenState.password = text;\n'
        '            letterTimer.restart();\n'
        '        }\n',
        "upstream virtual keyboard input handling")
    return source


def patch_keypad(source: str) -> str:
    # Keep the layout's size independent of the translated PAM message.
    old = """            id: descriptionLabel
            Layout.alignment: Qt.AlignHCenter
"""
    new = old + """            Layout.minimumWidth: 0
            Layout.preferredWidth: keypadGrid.intendedWidth
            Layout.preferredHeight: descriptionMetrics.height + descriptionMetrics.lineSpacing
                                    + topPadding + bottomPadding
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            FontMetrics {
                id: descriptionMetrics
                font: descriptionLabel.font
            }
"""
    if new in source:
        return source

    source = replace_once(source, old, new, "keypad message geometry")
    return replace_once(
        source,
        "            id: passwordBar\n",
        "            id: passwordBar\n"
        "            Layout.alignment: Qt.AlignHCenter\n",
        "keypad PIN bar alignment")


# Use the same two labels as the greeter, in an explicit KI18n domain.
# KDE's implicit domain in the standalone locker may otherwise be kscreenlocker.
def patch_pin_labels(source: str) -> str:
    for message in ("Enter PIN", "Wrong PIN"):
        old = f'i18n("{message}")'
        new = f'i18nd("tuxphone-pin", "{message}")'
        if new not in source:
            source = replace_once(source, old, new, "localized PIN label")
    # PAM can also return these unlocalized labels as a new prompt.
    old_prompt = "pinLabel = message;"
    localized_prompt = ('pinLabel = message === "Enter PIN" ? enterPinLabel : '
                        'message === "Wrong PIN" ? wrongPinLabel : message;')
    if old_prompt in source:
        source = replace_once(source, old_prompt, localized_prompt, "localized PAM PIN prompt")
    return source


def install_pin_catalogs(assets: Path, locale_root: Path) -> None:
    messages = json.loads((assets / "messages.json").read_text())
    locales = {entry["id"] for entry in json.loads((assets / "languages.json").read_text())}
    locales |= {locale.split("_")[0] for locale in locales}
    for locale in sorted(locales):
        language = locale.split("_")[0]
        translations = {
            "Enter PIN": messages["unlock"][language],
            "Wrong PIN": messages["auth"][language],
        }
        destination = locale_root / locale / "LC_MESSAGES" / "tuxphone-pin.mo"
        destination.parent.mkdir(parents=True, exist_ok=True)
        header = "Content-Type: text/plain; charset=UTF-8\n"
        po = 'msgid ""\nmsgstr ' + json.dumps(header) + "\n"
        for original, translated in translations.items():
            if not translated:
                raise ValueError(f"Missing PIN label for {locale}: {original}")
            po += "\nmsgid " + json.dumps(original) + "\nmsgstr " + json.dumps(translated, ensure_ascii=False) + "\n"
        subprocess.run(["msgfmt", "-o", str(destination), "-"], input=po, text=True, encoding="utf-8", check=True)
        with destination.open("rb") as catalog:
            compiled = gettext.GNUTranslations(catalog)
            for original, translated in translations.items():
                if compiled.gettext(original) != translated:
                    raise ValueError(f"Invalid PIN catalog for {locale}: {original}")


def locate(root: Path):
    state = next(root.rglob("LockScreenState.qml"), None)
    if state is None or state.parent.name != "lockscreen":
        raise RuntimeError(f"Plasma Mobile LockScreenState.qml not found below {root}")
    bar = state.parent / "PasswordBar.qml"
    if not bar.is_file():
        raise RuntimeError(f"Plasma Mobile PasswordBar.qml not found beside {state}")
    return state, bar


def apply(root: Path) -> None:
    state_path, bar_path = locate(root)
    state = patch_pin_labels(patch_state(state_path.read_text()))
    bar = patch_password_bar(bar_path.read_text())
    keypad_path = state_path.with_name("Keypad.qml")
    keypad = patch_keypad(keypad_path.read_text())
    state_path.write_text(state)
    bar_path.write_text(bar)
    keypad_path.write_text(keypad)
    install_pin_catalogs(Path(__file__).resolve().parent, Path("/usr/share/locale"))
    print(f"Applied Plasma Mobile lock-screen fixes in {state_path.parent}")


def self_test() -> None:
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
    bar = """            while (root.lockScreenState.password.length > dotDisplayModel.count) {
                dotDisplayModel.append({"char": root.lockScreenState.password.charAt(dotDisplayModel.count)});
            }
        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData
        property bool externalEdit: false
        property string prevText: ""
        onPasswordChanged() {
                    textField.text = root.lockScreenState.password;
                }
        onTextChanged: {
            if (!externalEdit) {
                if (prevText.length > text.length) { // backspace
                    for (let i = 0; i < (prevText.length - text.length); i++) {
                        root.backspace();
                    }
                } else if (text.length > 0) { // key enter
                    root.keyPress(text.charAt(text.length - 1));
                }
            }
            prevText = text;
            externalEdit = false;
        }
"""
    keypad = """            id: descriptionLabel
            Layout.alignment: Qt.AlignHCenter
            id: passwordBar
"""
    labels = 'i18n("Enter PIN")\ni18n("Wrong PIN")'
    localized = patch_pin_labels(labels)
    assert 'i18nd("tuxphone-pin", "Enter PIN")' in localized
    assert 'i18nd("tuxphone-pin", "Wrong PIN")' in localized
    assert patch_pin_labels(localized) == localized
    fixed_keypad = patch_keypad(keypad)
    assert "Layout.preferredWidth: keypadGrid.intendedWidth" in fixed_keypad
    assert "maximumLineCount: 2" in fixed_keypad
    assert patch_keypad(fixed_keypad) == fixed_keypad
    fixed_state = patch_state(state)
    fixed_bar = patch_password_bar(bar)
    assert "property bool promptReady: false" in fixed_state
    assert "property bool responsePending: false" in fixed_state
    assert "property bool pinError" not in fixed_state
    assert "failureFeedbackTimer" not in fixed_state
    assert "graceLockTimer" not in fixed_state
    assert "root.handlePrompt(authenticator.promptForSecret)" in fixed_state
    assert "root.resetPassword();" in fixed_state
    assert "readOnly: root.lockScreenState.waitingForAuth" in fixed_bar
    assert "dotDisplayModel.setProperty" in fixed_bar
    assert "property string prevText" not in fixed_bar
    assert "previousPassword" in fixed_bar
    assert patch_state(fixed_state) == fixed_state
    assert patch_password_bar(fixed_bar) == fixed_bar


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("KDE upstream lock-screen backport self-test passed")
    if args.root:
        apply(args.root)
    if not args.self_test and not args.root:
        parser.error("specify --self-test and/or --root")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Tuxphone KDE upstream lock-screen backport failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
