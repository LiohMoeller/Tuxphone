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
    component PinField: QQC.TextField {
        Layout.fillWidth: true
        echoMode: TextInput.Password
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
            }
        }
    }
    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing
        ProfilePicture {
            Layout.alignment: Qt.AlignHCenter
            source: root.account && root.account.avatar.toString() ? root.account.avatar.toString() + "?revision=" + root.pictureRevision : ""
        }
        Kirigami.Heading {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: root.account ? root.account.realName : ""
            wrapMode: Text.Wrap
        }
        QQC.Button {
            Layout.fillWidth: true
            text: root.tr("Change name")
            icon.name: "document-edit"
            enabled: !!root.account && !kcm.busy
            onClicked: { displayName.text = root.account.realName; nameDialog.open() }
        }
        QQC.Button {
            Layout.fillWidth: true
            text: root.tr("Change picture")
            icon.name: "user-identity"
            enabled: !!root.account && !kcm.busy
            onClicked: pictureDialog.open()
        }
        QQC.Button {
            Layout.fillWidth: true
            text: root.tr("Change PIN")
            icon.name: "object-locked"
            enabled: !!root.account && !kcm.busy
            onClicked: pinDialog.open()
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
            visible: kcm.error !== ""
            type: Kirigami.MessageType.Error
            text: root.errorText(kcm.error)
        }
    }
    PhoneDialog {
        id: nameDialog
        title: root.tr("Change name")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            spacing: Kirigami.Units.largeSpacing
            QQC.TextField {
                id: displayName
                Layout.minimumHeight: Math.max(44, Kirigami.Units.gridUnit * 2.5)
                Layout.fillWidth: true
                placeholderText: root.tr("Name")
                maximumLength: 80
                validator: RegularExpressionValidator { regularExpression: /^[^\x00-\x1f\x7f]*$/ }
            }
            QQC.Button {
                Layout.fillWidth: true
                text: root.tr("Save name")
                enabled: !!root.account && displayName.text.trim().length >= 2 && !kcm.busy && displayName.text.trim() !== root.account.realName
                onClicked: { root.pendingResult = root.tr("Changes saved."); kcm.name(root.account.name, displayName.text); nameDialog.close() }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: nameDialog.close() }
        }
        onClosed: displayName.clear()
    }
    PhoneDialog {
        id: pinDialog
        title: root.tr("Change PIN")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            spacing: Kirigami.Units.largeSpacing
            PinField { id: oldPin; placeholderText: root.tr("Current PIN") }
            PinField { id: newPin; placeholderText: root.tr("New PIN") }
            PinField { id: repeatPin; placeholderText: root.tr("Repeat PIN") }
            QQC.Button {
                Layout.fillWidth: true
                text: root.tr("Change PIN")
                enabled: root.validPin(oldPin.text) && root.validPin(newPin.text) &&
                         newPin.text !== oldPin.text && newPin.text === repeatPin.text && !kcm.busy
                onClicked: {
                    root.pendingResult = root.tr("PIN changed.")
                    kcm.password(root.account.name, oldPin.text, newPin.text)
                    pinDialog.close()
                }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: pinDialog.close() }
        }
        onClosed: { oldPin.clear(); newPin.clear(); repeatPin.clear() }
    }
    PhoneDialog {
        id: pictureDialog
        property url chosen
        title: root.tr("Change picture")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            spacing: Kirigami.Units.largeSpacing
            ProfilePicture {
                Layout.alignment: Qt.AlignHCenter
                source: pictureDialog.chosen.toString() !== "" ? pictureDialog.chosen :
                    (root.account ? root.account.avatar : "")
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
                    Accessible.onPressAction: pictureDialog.chosen = modelData
                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing
                        radius: width/2
                        color: "transparent"
                        border.width: pictureDialog.chosen.toString() === tile.modelData.toString() || tile.activeFocus ? 3 : 0
                        border.color: Kirigami.Theme.highlightColor
                        ProfilePicture {
                            anchors.fill: parent
                            anchors.margins: 3
                            source: tile.modelData
                        }
                    }
                    TapHandler {
                        gesturePolicy: TapHandler.DragThreshold
                        onTapped: pictureDialog.chosen = tile.modelData
                    }
                    Keys.onReturnPressed: pictureDialog.chosen = modelData
                    Keys.onSpacePressed: pictureDialog.chosen = modelData
                }
                QQC.ScrollBar.vertical: QQC.ScrollBar {
                    policy: profileGrid.contentHeight > profileGrid.height ? QQC.ScrollBar.AlwaysOn : QQC.ScrollBar.AlwaysOff
                    interactive: true
                }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Choose image file"); onClicked: fileDialog.open() }
            QQC.Button {
                Layout.fillWidth: true
                text: root.tr("Save picture")
                enabled: pictureDialog.chosen.toString() !== "" && !kcm.busy
                onClicked: { root.pendingResult = root.tr("Changes saved."); kcm.avatar(root.account.name, pictureDialog.chosen); pictureDialog.close() }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: pictureDialog.close() }
        }
        onClosed: chosen = ""
    }
    FileDialog {
        id: fileDialog
        title: root.tr("Choose image file")
        nameFilters: [root.tr("Images") + " (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: pictureDialog.chosen = selectedFile
    }
}
