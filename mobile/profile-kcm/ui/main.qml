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
        inputMethodHints: Qt.ImhDigitsOnly | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
        maximumLength: 16
        validator: RegularExpressionValidator { regularExpression: /^[0-9]{0,16}$/ }
    }
    component ProfilePicture: Item {
        property url source
        implicitWidth: Kirigami.Units.gridUnit * 5
        implicitHeight: implicitWidth
        Kirigami.Icon {
            anchors.fill: parent
            source: "user-identity"
            visible: picture.status !== Image.Ready
        }
        Image {
            id: picture
            anchors.fill: parent
            source: parent.source
            cache: false
            fillMode: Image.PreserveAspectFit
            sourceSize.width: 256
            sourceSize.height: 256
        }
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
            icon.name: "password-change"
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
    Kirigami.Dialog {
        id: nameDialog
        title: root.tr("Change name")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            QQC.TextField {
                id: displayName
                Layout.fillWidth: true
                placeholderText: root.tr("Name")
                maximumLength: 80
                validator: RegularExpressionValidator { regularExpression: /^[^\x00-\x1f\x7f]*$/ }
            }
            PinField { id: namePin; placeholderText: root.tr("Current PIN") }
            QQC.Button {
                Layout.fillWidth: true
                text: root.tr("Save name")
                enabled: displayName.text.trim().length >= 2 && root.validPin(namePin.text) && !kcm.busy
                onClicked: { root.pendingResult = root.tr("Changes saved."); kcm.name(root.account.name, displayName.text, namePin.text); nameDialog.close() }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: nameDialog.close() }
        }
        onClosed: { namePin.clear(); displayName.clear() }
    }
    Kirigami.Dialog {
        id: pinDialog
        title: root.tr("Change PIN")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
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
    Kirigami.Dialog {
        id: pictureDialog
        property url chosen
        title: root.tr("Change picture")
        standardButtons: QQC.Dialog.NoButton
        ColumnLayout {
            ProfilePicture { Layout.alignment: Qt.AlignHCenter; source: pictureDialog.chosen }
            QQC.Label { text: root.tr("Choose a Plasma picture"); visible: kcm.avatars.length > 0 }
            QQC.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(3 * Kirigami.Units.gridUnit * 4, 180)
                visible: kcm.avatars.length > 0
                GridView {
                    cellWidth: Kirigami.Units.gridUnit * 4
                    cellHeight: cellWidth
                    model: kcm.avatars
                    clip: true
                    delegate: QQC.ItemDelegate {
                        required property var modelData
                        width: Kirigami.Units.gridUnit * 4
                        height: width
                        highlighted: pictureDialog.chosen.toString() === modelData.toString()
                        contentItem: ProfilePicture { source: modelData }
                        onClicked: pictureDialog.chosen = modelData
                    }
                }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Choose image file"); onClicked: fileDialog.open() }
            PinField { id: avatarPin; placeholderText: root.tr("Current PIN") }
            QQC.Button {
                Layout.fillWidth: true
                text: root.tr("Save picture")
                enabled: pictureDialog.chosen.toString() !== "" && root.validPin(avatarPin.text) && !kcm.busy
                onClicked: { root.pendingResult = root.tr("Changes saved."); kcm.avatar(root.account.name, pictureDialog.chosen, avatarPin.text); pictureDialog.close() }
            }
            QQC.Button { Layout.fillWidth: true; text: root.tr("Cancel"); onClicked: pictureDialog.close() }
        }
        onClosed: { avatarPin.clear(); chosen = "" }
    }
    FileDialog {
        id: fileDialog
        title: root.tr("Choose image file")
        nameFilters: [root.tr("Images") + " (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: pictureDialog.chosen = selectedFile
    }
}
