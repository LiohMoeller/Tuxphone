#!/usr/bin/env python3
"""Apply the Tuxphone PAM prompt-race fix to the installed Plasma lock screen.

The patch is deliberately fail-closed: an unknown upstream QML layout aborts the
image build instead of silently shipping an unpatched lock screen.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one upstream anchor, found {count}")
    return source.replace(old, new, 1)


def patch_lockscreen(source: str) -> str:
    if "tuxphonePendingPromptFix" in source:
        return source
    source = replace_once(
        source,
        "    property string pendingPassword\n",
        "    // tuxphonePendingPromptFix: keep a single response until PAM has emitted its secret prompt.\n"
        "    property string pendingPassword\n"
        "    property bool pendingPasswordReady: false\n"
        "    function deliverPendingPassword() {\n"
        "        if (!pendingPasswordReady || pendingPassword.length === 0) return;\n"
        "        const response = pendingPassword;\n"
        "        pendingPassword = \"\";\n"
        "        pendingPasswordReady = false;\n"
        "        authenticator.respond(response);\n"
        "    }\n",
        "lockscreen pending-password state",
    )
    source = replace_once(
        source,
        "    SessionManagement {\n",
        "    // PAM emits promptForSecretChanged before its D-Bus prompt reply is stored.\n"
        "    // Deferring to the next event-loop turn ensures respond() sees that pending reply.\n"
        "    Connections {\n"
        "        target: authenticator\n"
        "        function onPromptForSecretChanged() {\n"
        "            Qt.callLater(() => {\n"
        "                if (authenticator.promptForSecret.length > 0) {\n"
        "                    lockScreenUi.pendingPasswordReady = true;\n"
        "                    lockScreenUi.deliverPendingPassword();\n"
        "                }\n"
        "            });\n"
        "        }\n"
        "    }\n\n"
        "    SessionManagement {\n",
        "lockscreen prompt-ready connection",
    )
    source = replace_once(
        source,
        "                onPasswordResult: password => {\n"
        "                    if (authenticator.pamTimeout) {\n"
        "                        lockScreenUi.pendingPassword = password\n"
        "                        mainBlock.enabled = false\n"
        "                    } else {\n"
        "                        authenticator.respond(password)\n"
        "                    }\n"
        "                }\n",
        "                onPasswordResult: password => {\n"
        "                    // Empty Enter presses (often used to wake the display) are not PAM attempts.\n"
        "                    if (!password || password.length === 0) return;\n"
        "                    // Never replace or submit a response already waiting for the PAM prompt.\n"
        "                    if (lockScreenUi.pendingPassword.length > 0) return;\n"
        "                    lockScreenUi.pendingPassword = password;\n"
        "                    Qt.callLater(() => lockScreenUi.deliverPendingPassword());\n"
        "                }\n",
        "lockscreen password submission",
    )
    source = replace_once(
        source,
        "            root.clearPassword();\n            authenticator.startAuthenticating();\n",
        "            lockScreenUi.pendingPassword = \"\";\n"
        "            lockScreenUi.pendingPasswordReady = false;\n"
        "            mainBlock.showRejectedDots();\n"
        "            root.clearPassword();\n"
        "            authenticator.startAuthenticating();\n",
        "lockscreen failed-authentication reset",
    )
    source = replace_once(
        source,
        "        function onSucceeded() {\n",
        "        function onSucceeded() {\n"
        "            lockScreenUi.pendingPassword = \"\";\n"
        "            lockScreenUi.pendingPasswordReady = false;\n",
        "lockscreen successful-authentication reset",
    )
    source = replace_once(
        source,
        "        function onAboutToSuspend() {\n            root.clearPassword();\n        }\n",
        "        function onAboutToSuspend() {\n"
        "            // Never carry a queued credential across a power-state transition.\n"
        "            lockScreenUi.pendingPassword = \"\";\n"
        "            lockScreenUi.pendingPasswordReady = false;\n"
        "            mainBlock.rejectedDots = 0;\n"
        "            root.clearPassword();\n"
        "        }\n",
        "lockscreen suspend reset",
    )
    if "authenticator.pamTimeout" in source:
        raise RuntimeError("obsolete pamTimeout reference remains after patch")
    return source


def patch_main_block(source: str) -> str:
    if "tuxphoneRejectedDots" in source:
        return source
    source = replace_once(
        source,
        "    property bool lockScreenUiVisible: false\n",
        "    property bool lockScreenUiVisible: false\n"
        "    // Store only the number of rejected characters, never the credential itself.\n"
        "    property int lastAttemptLength: 0\n"
        "    property int rejectedDots: 0\n"
        "    function showRejectedDots() {\n"
        "        rejectedDots = lastAttemptLength;\n"
        "        rejectedDotsTimer.restart();\n"
        "    }\n",
        "main block rejected-dot state",
    )
    source = replace_once(
        source,
        "    function startLogin() {\n"
        "        const password = passwordBox.text\n",
        "    function startLogin() {\n"
        "        const password = passwordBox.text\n"
        "        // Do not turn empty Enter presses into PAM authentication attempts.\n"
        "        if (!password || password.length === 0) return;\n"
        "        lastAttemptLength = password.length;\n"
        "        rejectedDots = 0;\n"
        "        passwordBox.text = \"\";\n",
        "main block single-submit and immediate clear",
    )
    source = replace_once(
        source,
        '            placeholderText: i18ndc("plasma_shell_org.kde.plasma.desktop", "@info:placeholder in text field", "Password")\n',
        '            placeholderText: sessionManager.rejectedDots > 0 ? "" : i18ndc("plasma_shell_org.kde.plasma.desktop", "@info:placeholder in text field", "Password")\n'
        "            onTextEdited: sessionManager.rejectedDots = 0\n",
        "main block password placeholder",
    )
    source = replace_once(
        source,
        "        Binding {\n            target: PasswordSync\n",
        "        // Visual feedback uses only a character count; the password field is already empty.\n"
        "        Text {\n"
        "            objectName: \"tuxphoneRejectedDots\"\n"
        "            anchors.centerIn: passwordBox\n"
        "            z: 2\n"
        "            visible: sessionManager.rejectedDots > 0\n"
        "            text: \"•\".repeat(sessionManager.rejectedDots)\n"
        "            color: Kirigami.Theme.negativeTextColor\n"
        "            font.pointSize: passwordBox.font.pointSize\n"
        "            Accessible.ignored: true\n"
        "        }\n"
        "        Timer {\n"
        "            id: rejectedDotsTimer\n"
        "            interval: 900\n"
        "            onTriggered: sessionManager.rejectedDots = 0\n"
        "        }\n\n"
        "        Binding {\n            target: PasswordSync\n",
        "main block rejected-dot overlay",
    )
    return source


def apply(root: Path) -> tuple[Path, Path]:
    candidates = []
    for path in root.rglob("LockScreenUi.qml"):
        sibling = path.with_name("MainBlock.qml")
        if sibling.is_file():
            candidates.append((path, sibling))
    if len(candidates) != 1:
        raise RuntimeError(
            f"expected one Plasma lockscreen QML pair below {root}, found {len(candidates)}"
        )
    lock_path, main_path = candidates[0]
    lock_source = lock_path.read_text()
    main_source = main_path.read_text()
    new_lock = patch_lockscreen(lock_source)
    new_main = patch_main_block(main_source)
    # Write only after both source files have passed all structural checks.
    lock_path.write_text(new_lock)
    main_path.write_text(new_main)
    return lock_path, main_path


def self_test() -> None:
    lock = """    property string pendingPassword

    SessionManagement {
    }
        function onFailed(kind) {
            root.clearPassword();
            authenticator.startAuthenticating();
        }
        function onSucceeded() {
        }
        function onAboutToSuspend() {
            root.clearPassword();
        }
                onPasswordResult: password => {
                    if (authenticator.pamTimeout) {
                        lockScreenUi.pendingPassword = password
                        mainBlock.enabled = false
                    } else {
                        authenticator.respond(password)
                    }
                }
"""
    main = """    property bool lockScreenUiVisible: false
    function startLogin() {
        const password = passwordBox.text

        loginButton.forceActiveFocus();
        passwordBox.showPassword = false;
        passwordResult(password);
    }
            placeholderText: i18ndc("plasma_shell_org.kde.plasma.desktop", "@info:placeholder in text field", "Password")
        Binding {
            target: PasswordSync
"""
    patched_lock = patch_lockscreen(lock)
    patched_main = patch_main_block(main)
    assert "authenticator.pamTimeout" not in patched_lock
    assert "pendingPasswordReady" in patched_lock
    assert "Qt.callLater" in patched_lock
    assert "password.length === 0" in patched_lock
    assert "passwordBox.text = \"\"" in patched_main
    assert "tuxphoneRejectedDots" in patched_main
    assert patch_lockscreen(patched_lock) == patched_lock
    assert patch_main_block(patched_main) == patched_main


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("Tuxphone lockscreen patch self-test passed")
    if args.root:
        lock, main_block = apply(args.root)
        print(f"Patched {lock} and {main_block}")
    if not args.self_test and not args.root:
        parser.error("specify --self-test and/or --root")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Tuxphone lockscreen patch failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
