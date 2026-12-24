// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    id: root
    property string pendingResult: ""
    property string resultText: ""
    property int pictureRevision: 0
    readonly property var account: kcm.users.length === 1 ? kcm.users[0] : null
    function tr(s) { return i18nd("kcm_tuxphone_profile", s) }
    function validPin(s) { return /^[0-9]{4,16}$/.test(s) }
    function saveName() {
        if (!root.account || kcm.busy || displayName.text.trim().length < 2 ||
            displayName.text.trim() === root.account.realName) return
        root.pendingResult = root.tr("Changes saved.")
        kcm.name(root.account.name, displayName.text.trim())
    }
    function errorText(code) {
        switch (code) {
        case "quality": return tr("Choose a stronger PIN.")
        case "password": return tr("The current PIN is incorrect.")
        case "pending":
        case "busy": return tr("Your home is busy. Try again in a moment.")
        case "denied": return tr("Authorization was denied.")
        case "image": return tr("Choose a supported image.")
        case "avatarSync": return tr("Picture saved, but the lock screen could not be updated.")
        case "invalid": return tr("Check the entered information.")
        case "connection": return tr("The user management service is unavailable.")
        default: return tr("The operation could not be completed.")
        }
    }
    component PinField: Kirigami.PasswordField {
        Layout.fillWidth: true
        inputMethodHints: Qt.ImhDialableCharactersOnly | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
        Layout.minimumHeight: Math.max(44, Kirigami.Units.gridUnit * 2.5)
        maximumLength: 16
        validator: RegularExpressionValidator { regularExpression: /^[0-9]{0,16}$/ }
    }
    // Use the same native circular avatar control as KDE's Users KCM.
    component ProfilePicture: Kirigami.Avatar {
        implicitWidth: Kirigami.Units.gridUnit * 6
        implicitHeight: implicitWidth
        cache: false
        name: root.account ? root.account.realName : ""
        icon.name: "user-identity"
    }
    component PhoneDialog: Kirigami.Dialog {
        parent: root.QQC.Overlay.overlay
        preferredWidth: Math.min(parent.width * 0.92, Kirigami.Units.gridUnit * 32)
        maximumWidth: preferredWidth
        padding: Kirigami.Units.largeSpacing
    }
    Connections {
        target: kcm
        function onChanged() {
            if (kcm.busy) { root.resultText = ""; return }
            if (root.pendingResult !== "") {
                root.pictureRevision++
                if (kcm.error === "") root.resultText = root.pendingResult
                root.pendingResult = ""
                if (pinDialog.visible && pinDialog.attempted) {
                    if (kcm.error === "") pinDialog.close()
                    else {
                        oldPin.clear()
                        oldPin.forceActiveFocus()
                    }
                }
            }
        }
    }
    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing
        // Like Plasma's own Users KCM, use the portrait as the picture
        // button and edit the name inline, not through a tiny extra dialog.
        QQC.Button {
            id: portraitButton
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Kirigami.Units.largeSpacing
            text: root.tr("Change picture")
            padding: Kirigami.Units.largeSpacing
            enabled: !!root.account && !kcm.busy
            implicitWidth: Kirigami.Units.gridUnit * 7 + padding * 2
            implicitHeight: implicitWidth
            Accessible.name: text
            onClicked: pictureDialog.open()
            contentItem: ProfilePicture {
                source: root.account && root.account.avatar.toString() ? root.account.avatar.toString() + "?revision=" + root.pictureRevision : ""
            }
            QQC.ToolTip.text: text
            QQC.ToolTip.visible: hovered || visualFocus
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 18
            Layout.alignment: Qt.AlignHCenter
            spacing: Kirigami.Units.smallSpacing
            QQC.Label {
                Layout.alignment: Qt.AlignHCenter
                text: root.tr("Name")
            }
            QQC.TextField {
                id: displayName
                Accessible.name: root.tr("Name")
                Layout.fillWidth: true
                horizontalAlignment: TextInput.AlignHCenter
                Layout.minimumHeight: Math.max(44, Kirigami.Units.gridUnit * 2.5)
                text: root.account ? root.account.realName : ""
                maximumLength: 80
                enabled: !!root.account && !kcm.busy
                validator: RegularExpressionValidator { regularExpression: /^[^\x00-\x1f\x7f]*$/ }
                onAccepted: root.saveName()
            }
            QQC.Button {
                text: root.tr("Save name")
                Layout.fillWidth: true
                visible: !!root.account && displayName.text.trim() !== root.account.realName
                enabled: displayName.text.trim().length >= 2 && !kcm.busy
                icon.name: "document-save"
                onClicked: root.saveName()
            }
            QQC.Button {
                text: root.tr("Change PIN")
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: Kirigami.Units.largeSpacing
                icon.name: "object-locked"
                enabled: !!root.account && !kcm.busy
                onClicked: pinDialog.open()
            }
        }
        QQC.Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: root.tr("Your PIN also protects your encrypted home. Keep it safe.")
        }
        QQC.BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: kcm.busy; visible: running }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: root.resultText !== ""
            type: Kirigami.MessageType.Positive
            text: root.resultText
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: kcm.error !== "" && !pinDialog.visible
            type: Kirigami.MessageType.Error
            text: root.errorText(kcm.error)
        }
    }
    // Follow Plasma Users' native prompt with footer actions and reveal
    // buttons. Unlike the desktop KCM, homed also needs the current PIN.
    Kirigami.PromptDialog {
        id: pinDialog
        property bool attempted: false
        title: root.tr("Change PIN")
        parent: root.QQC.Overlay.overlay
        preferredWidth: Math.min(parent.width * 0.92, Kirigami.Units.gridUnit * 32)
        maximumWidth: preferredWidth
        standardButtons: Kirigami.Dialog.Cancel
        closePolicy: kcm.busy ? QQC.Popup.NoAutoClose : QQC.Popup.CloseOnEscape | QQC.Popup.CloseOnPressOutside
        onOpened: { attempted = false; oldPin.forceActiveFocus() }
        customFooterActions: Kirigami.Action {
            id: changePinAction
            text: root.tr("Change PIN")
            enabled: root.validPin(oldPin.text) && root.validPin(newPin.text) &&
                     newPin.text !== oldPin.text && newPin.text === repeatPin.text && !kcm.busy
            onTriggered: {
                pinDialog.attempted = true
                root.pendingResult = root.tr("PIN changed.")
                kcm.password(root.account.name, oldPin.text, newPin.text)
            }
        }
        ColumnLayout {
            spacing: Kirigami.Units.smallSpacing
            PinField {
                id: oldPin
                placeholderText: root.tr("Current PIN")
                enabled: !kcm.busy
                onAccepted: newPin.forceActiveFocus()
            }
            PinField {
                id: newPin
                placeholderText: root.tr("New PIN")
                enabled: !kcm.busy
                onAccepted: repeatPin.forceActiveFocus()
            }
            PinField {
                id: repeatPin
                placeholderText: root.tr("Repeat PIN")
                enabled: !kcm.busy
                onAccepted: if (changePinAction.enabled) changePinAction.trigger()
            }
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                visible: root.validPin(newPin.text) && root.validPin(repeatPin.text) && newPin.text !== repeatPin.text
                text: root.tr("The PINs do not match.")
            }
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                visible: pinDialog.attempted && kcm.error !== "" && !kcm.busy
                text: root.errorText(kcm.error)
            }
        }
        onClosed: { oldPin.clear(); newPin.clear(); repeatPin.clear() }
    }
    PhoneDialog {
        id: pictureDialog
        function applyPicture(url) {
            if (!root.account || kcm.busy || url.toString() === "") return
            root.pendingResult = root.tr("Changes saved.")
            kcm.avatar(root.account.name, url)
            close()
        }
        title: root.tr("Change picture")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            spacing: Kirigami.Units.largeSpacing
            ProfilePicture {
                Layout.alignment: Qt.AlignHCenter
                source: root.account ? root.account.avatar : ""
            }
            QQC.Label { text: root.tr("Choose a Plasma picture"); visible: kcm.avatars.length > 0 }
            GridView {
                id: profileGrid
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(root.height * 0.52, 24 * Kirigami.Units.gridUnit)
                Layout.minimumHeight: 3 * Kirigami.Units.gridUnit
                visible: kcm.avatars.length > 0
                cellWidth: Math.floor(width / Math.max(2, Math.min(4, Math.floor(width / (6 * Kirigami.Units.gridUnit)))))
                cellHeight: cellWidth
                model: kcm.avatars
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                delegate: Item {
                    id: tile
                    required property var modelData
                    width: profileGrid.cellWidth
                    height: width
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: root.tr("Choose a Plasma picture")
                    Accessible.onPressAction: pictureDialog.applyPicture(modelData)
                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing
                        radius: width/2
                        color: "transparent"
                        border.width: (root.account && root.account.avatar.toString() === tile.modelData.toString()) || tile.activeFocus ? 3 : 0
                        border.color: Kirigami.Theme.highlightColor
                        ProfilePicture {
                            anchors.fill: parent
                            anchors.margins: 3
                            source: tile.modelData
                        }
                    }
                    TapHandler {
                        gesturePolicy: TapHandler.DragThreshold
                        onTapped: pictureDialog.applyPicture(tile.modelData)
                    }
                    Keys.onReturnPressed: pictureDialog.applyPicture(modelData)
                    Keys.onSpacePressed: pictureDialog.applyPicture(modelData)
                }
                QQC.ScrollBar.vertical: QQC.ScrollBar {
                    policy: profileGrid.contentHeight > profileGrid.height ? QQC.ScrollBar.AlwaysOn : QQC.ScrollBar.AlwaysOff
                    interactive: true
                }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Choose image file"); onClicked: fileDialog.open() }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: pictureDialog.close() }
        }
    }
    FileDialog {
        id: fileDialog
        title: root.tr("Choose image file")
        nameFilters: [root.tr("Images") + " (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: pictureDialog.applyPicture(selectedFile)
    }
}
