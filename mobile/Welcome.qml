import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.private.mobileshell as MobileShell
import "views" as Mobile

Window {
    id: win
    visibility: Window.FullScreen
    readonly property bool light: typeof lightMode !== "undefined" && lightMode
    color: Kirigami.Theme.backgroundColor
    readonly property real unit: Kirigami.Units.gridUnit
    readonly property real touch: Math.max(44, 2.5 * unit)
    // Fullscreen setup cannot rely on the compositor reporting the display cutout.
    readonly property real setupTopInset: height > width ? Math.max(32, 2 * unit) : 0
    property string user: accountName || "user"
    property string realName: ""
    property string selectedAvatar: ""
    readonly property string selectedAvatarUrl: avatarUrl(selectedAvatar)
    // Use the original compact portrait in both setup and login. The form
    // scrolls around the keyboard without changing the portrait diameter.
    readonly property real setupAvatarExtent: Math.min(4.3 * unit, height * 0.125, width * 0.28)
    property int step: accountName.length ? 4 : -1
    property string value: ""
    property string previous: ""
    property string error: ""
    property bool busy: false
    property string language: initialLanguage
    property string keyboardLayout: initialKeyboard
    property bool keyboardManuallySelected: false
    readonly property bool localeStep: step === -1
    readonly property bool fullNameStep: step === 0
    readonly property bool pinStep: step === 2 || step === 3 || step === 4
    readonly property bool valid: fullNameStep ? value.trim().length >= 2 && value.trim().length <= 80 : /^[0-9]{4,16}$/.test(value)
    // A read-only QEMU probe. Never expose typed text or PIN digits.
    function center(item) {
        const p = item.mapToItem(contentItem, item.width / 2, item.height / 2)
        return [p.x / width, p.y / height]
    }
    // Read only the on-screen delegate positions for touch tests, including
    // styles which wrap their list view inside a scroll container.
    function choices(picker) {
        const points = {}
        if (!picker.popup.opened) return points
        function visit(item) {
            if (!item || !item.visible) return
            if (typeof item.itemAtIndex === "function") {
                for (let i = 0; i < picker.count; ++i) {
                    const row = item.itemAtIndex(i)
                    if (!row || !row.visible || !row.height) continue
                    const local = row.mapToItem(item, row.width / 2, row.height / 2)
                    if (local.y >= 0 && local.y < item.height)
                        points[picker.valueAt(i)] = center(row)
                }
                return
            }
            for (const child of item.children) visit(child)
        }
        visit(picker.popup.contentItem)
        return points
    }
    function avatarUrl(id) {
        for (const p of supportedAvatars) if (p.id === id) return p.url
        return ""
    }
    function selectAvatar(id) {
        if (id !== "" && !avatarUrl(id)) return
        selectedAvatar = id
        pictureDialog.close()
    }
    function openPictureChooser() {
        if (!fullNameStep || !supportedAvatars.length || busy) return
        Qt.inputMethod.hide()
        entry.focus = false
        pictureDialog.open()
    }
    function avatarChoices() {
        const points = {}
        if (!pictureDialog.opened) return points
        for (let i = 0; i < avatarGrid.count; ++i) {
            const item = avatarGrid.itemAtIndex(i)
            if (!item || !item.visible) continue
            const pos = item.mapToItem(avatarGrid,item.width/2,item.height/2)
            if (pos.y >= 0 && pos.y < avatarGrid.height) points[supportedAvatars[i].id] = center(item)
        }
        return points
    }
    function withinScreen(item) {
        const a = item.mapToItem(contentItem, 0, 0)
        const b = item.mapToItem(contentItem, item.width, item.height)
        return item.visible && item.width > 0 && item.height > 0 &&
               a.x >= -1 && a.y >= -1 && b.x <= width + 1 && b.y <= height + 1
    }
    function snapshot() {
        if (!testing) return ""
        const buttons = {}
        let keypadVisible = pad.visible && pad.buttons.count === 12
        if (pinStep) {
            for (let i = 0; i < pad.buttons.count; ++i) {
                const button = pad.buttons.itemAt(i)
                keypadVisible = keypadVisible && !!button && button.visible && button.opacity > 0.5
                if (button && !busy) buttons["123456789R0E"[i]] = center(button)
            }
        }
        return JSON.stringify({
        buttons, keypadVisible, profileVisible: profileColumn.visible, avatarLoaded: avatarImage.status === Image.Ready,
        profileStacked: profileColumn.visible && withinScreen(avatarFrame) && withinScreen(profileName) &&
                        avatarFrame.y + avatarFrame.height <= profileName.y &&
                        profileColumn.y + profileColumn.height <= pad.y &&
                        Math.abs(center(avatarFrame)[0] - 0.5) < 0.01 &&
                        Math.abs(center(profileName)[0] - 0.5) < 0.01,
        avatarSize: avatarFrame.width / unit,
        loginAvatarDiameter: avatarFrame.width, avatarGridUnit: unit, avatarViewport: [width, height],
        pinMessageVisible: withinScreen(pad.pinDescription) && pad.pinDescription.opacity > 0.5 &&
                           pad.pinDescription.text === pinState.pinLabel,
        pinLabel: pinState.pinLabel, languageRows: choices(languagePicker), keyboardRows: choices(keyboardPicker),
        step, language, keyboardLayout, busy, valid, error,
        avatarChooser: center(setupAvatar), avatarOpen: pictureDialog.opened,
        setupAvatarDiameter: setupAvatarCircle.width, setupKeyboardVisible: Qt.inputMethod.visible,
        avatarChoices: avatarChoices(), avatarSelected: selectedAvatar !== "",
        defaultAvatar: center(defaultAvatarButton), closeAvatar: center(closeAvatarButton),
        avatarPickerFits: pictureDialog.opened && withinScreen(avatarGrid) &&
                         withinScreen(defaultAvatarButton) && withinScreen(closeAvatarButton),
        avatarPickerScrollable: avatarGrid.contentHeight > avatarGrid.height,
        avatarGridCenter: center(avatarGrid),
        avatarGridTop: center(avatarGrid)[1] - avatarGrid.height / (2 * height),
        avatarGridBottom: center(avatarGrid)[1] + avatarGrid.height / (2 * height),
        avatarScrollY: avatarGrid.contentY,
        languageOpen: languagePicker.popup.visible, keyboardOpen: keyboardPicker.popup.visible,
        action: proceed.text, light, failed: error.length > 0,
        focus: pinStep ? pad.activeFocus : entry.activeFocus, input: center(entry), next: center(proceed),
        languages: center(languagePicker), keyboards: center(keyboardPicker),
        title: setupTitle.text,
        mapped: fullNameStep && value.toLowerCase() === "y",
        empty: value.length === 0, complete: pinStep && value.length === 4,
        named: fullNameStep && value.toLowerCase() === "tuxcheck"
        })
    }
    function trText(key) {
        const text = messages[key][win.language.slice(0, 2)]
        return win.language === "de_CH" ? text.replace(/ß/g, "ss") : text
    }
    // TextInput provides the platform caret, selection, Shift and composition.
    function activateField() {
        if (busy || localeStep || pictureDialog.visible) return
        if (pinStep) {
            Qt.inputMethod.hide()
            pad.forceActiveFocus()
            return
        }
        entry.forceActiveFocus()
        Qt.inputMethod.update(Qt.ImHints | Qt.ImEnabled)

        entry.cursorPosition = entry.length
        Qt.inputMethod.show()
    }
    Component.onCompleted: Qt.callLater(activateField)
    function advance() {
        if (busy) return
        error = ""
        Qt.inputMethod.commit()
        if (step !== -1 && !valid) return
        if (step === -1) {
            if (!login.applyLayout(keyboardLayout)) {
                error = trText("layoutError")
                return
            }
            step = 0
            value = ""
        } else if (step === 0) {
            realName = value.trim()
            user = "user"
            value = ""
            step = 2
        } else if (step === 2) {
            previous = value
            step = 3
            value = ""
        } else if (step === 3 && value !== previous) {
            error = trText("mismatch")
            previous = ""
            value = ""
            step = 2
        } else {
            busy = true
            Qt.inputMethod.hide()
            previous = ""
            const secret = value
            // Like Plasma's locker, retain the masked dots until the login replies.
            // Initial setup still clears the PIN immediately.
            if (step === 3) value = ""
            login.submit(user, secret, step === 3, language, realName, keyboardLayout, selectedAvatar)
        }
        Qt.callLater(activateField)
    }
    function goBack() {
        if (busy || step < 0 || step > 3) return
        Qt.inputMethod.reset()
        error = ""
        previous = ""
        value = ""
        step = step === 2 ? 0 : step - 1
        value = step === 0 ? realName : ""
        Qt.callLater(activateField)
    }
    Connections {
        target: login
        function onFinished(result, name) {
            value = ""
            if (result === "ok") { Qt.quit(); return }
            busy = false
            Qt.callLater(activateField)
            if (name.length) { user = name; step = 4 }
            else step = 0
            error = result === "auth" ? trText("auth") :
                    result === "name" ? trText("name") :
                    result === "avatar" ? trText("pictureError") :
                    trText("failed")
        }
    }

    Image {
        anchors.fill: parent
        source: "solar-system.jpg"
        fillMode: Image.PreserveAspectCrop
    }
    Rectangle {
        anchors.fill: parent
        Kirigami.Theme.inherit: false
        Kirigami.Theme.colorSet: pinStep ? Kirigami.Theme.Complementary : Kirigami.Theme.Window
        color: Kirigami.Theme.backgroundColor
        opacity: pinStep ? (light ? 0.38 : 0.58) : 0.93
    }

    ToolButton {
        id: backButton
        z: 2
        visible: !busy && step >= 0 && step < 4
        anchors.margins: Kirigami.Units.largeSpacing
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.topMargin: setupTopInset + Kirigami.Units.largeSpacing
        width: touch
        height: touch
        icon.name: "go-previous"
        Accessible.name: trText("back")
        onClicked: win.goBack()
    }

    ScrollView {
        id: form
        visible: !pinStep && !busy
        anchors.fill: parent
        anchors.topMargin: backButton.y + backButton.height + Kirigami.Units.largeSpacing
        anchors.bottomMargin: Math.max(Kirigami.Units.largeSpacing,
            Qt.inputMethod.visible ? Qt.inputMethod.keyboardRectangle.height : 0)
        clip: true
        contentWidth: availableWidth
        contentHeight: fields.implicitHeight + unit
        ColumnLayout {
            id: fields
            x: (form.availableWidth - width) / 2
            width: Math.min(24 * unit, form.availableWidth - 2 * unit)
            spacing: Kirigami.Units.largeSpacing
            Label {
                text: "Tuxphone · " + trText("setup")
                opacity: 0.8
                Layout.alignment: Qt.AlignHCenter
            }
            Kirigami.Heading {
                id: setupTitle
                objectName: "setupTitle"
                text: localeStep ? trText("title") : trText("full")
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                text: localeStep ? trText("choose") : trText("enter")
            }
            Label { visible: localeStep; text: trText("language") }
            ComboBox {
                id: languagePicker
                visible: localeStep
                Layout.fillWidth: true
                Layout.minimumHeight: touch
                model: supportedLanguages
                textRole: "label"
                valueRole: "id"
                Accessible.name: trText("language")
                // A touch press must also focus the control for hardware key navigation.
                onPressedChanged: if (pressed) forceActiveFocus(Qt.OtherFocusReason)
                Component.onCompleted: currentIndex = indexOfValue(win.language)
                onActivated: {
                    win.language = currentValue
                    if (!win.keyboardManuallySelected) {
                        win.keyboardLayout = keyboardForLanguage[currentValue] || win.keyboardLayout
                        keyboardPicker.currentIndex = keyboardPicker.indexOfValue(win.keyboardLayout)
                    }
                    win.error = ""
                }
            }
            Label { visible: localeStep; text: trText("keyboard") }
            ComboBox {
                id: keyboardPicker
                visible: localeStep
                Layout.fillWidth: true
                Layout.minimumHeight: touch
                model: supportedKeyboards
                textRole: "label"
                valueRole: "value"
                Accessible.name: trText("keyboard")
                // A touch press must also focus the control for hardware key navigation.
                onPressedChanged: if (pressed) forceActiveFocus(Qt.OtherFocusReason)
                Component.onCompleted: currentIndex = indexOfValue(win.keyboardLayout)
                onActivated: {
                    win.keyboardLayout = currentValue
                    win.keyboardManuallySelected = true
                    win.error = ""
                }
            }
            ItemDelegate {
                id: setupAvatar
                visible: fullNameStep && supportedAvatars.length > 0
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: Math.max(10 * unit, implicitWidth)
                Layout.preferredHeight: win.setupAvatarExtent + pictureLabel.implicitHeight + Kirigami.Units.largeSpacing
                Layout.bottomMargin: Kirigami.Units.largeSpacing
                padding: Kirigami.Units.smallSpacing
                Accessible.name: trText("picture")
                onClicked: win.openPictureChooser()
                background: Rectangle {
                    radius: unit / 2
                    color: setupAvatar.down || setupAvatar.activeFocus ? Kirigami.Theme.highlightColor : "transparent"
                    opacity: 0.15
                }
                contentItem: Column {
                    spacing: Kirigami.Units.smallSpacing
                    Item {
                        id: setupAvatarCircle
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: win.setupAvatarExtent
                        height: width
                        Rectangle {
                            anchors.fill: parent
                            radius: width / 2
                            color: Kirigami.Theme.backgroundColor
                            border.color: Kirigami.Theme.highlightColor
                            border.width: 1
                        }
                        Kirigami.Icon {
                            anchors.centerIn: parent
                            width: parent.width * 0.58
                            height: width
                            source: "user-identity"
                            visible: setupAvatarImage.status !== Image.Ready
                        }
                        Image {
                            id: setupAvatarImage
                            anchors.fill: parent
                            anchors.margins: 2
                            source: win.selectedAvatarUrl
                            fillMode: Image.PreserveAspectFit
                            sourceSize.width: 256
                            sourceSize.height: 256
                        }
                    }
                    Label { id: pictureLabel; anchors.horizontalCenter: parent.horizontalCenter; text: trText("picture") }
                }
            }
            TextField {
                id: entry
                objectName: "setupInput"
                visible: fullNameStep
                enabled: visible && !busy
                Layout.fillWidth: true
                Layout.minimumHeight: touch
                Accessible.name: setupTitle.text
                text: visible && !win.pinStep ? win.value : ""
                maximumLength: 80
                inputMethodHints: Qt.ImhNone
                validator: RegularExpressionValidator {
                    regularExpression: /^[^\x00-\x1f\x7f]*$/
                }
                onTextEdited: {
                    win.value = text
                    win.error = ""
                }
                onAccepted: win.advance()
            }
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                visible: !pinStep && win.error.length > 0
                text: win.error
            }
            Button {
                id: proceed
                Layout.fillWidth: true
                Layout.minimumHeight: touch
                enabled: (localeStep || valid) && !busy
                text: step === 4 ? trText("login") : trText("next")
                icon.name: "go-next"
                onClicked: win.advance()
            }
        }
    }

    Dialog {
        id: pictureDialog
        parent: Overlay.overlay
        width: Math.min(win.width - 2 * unit, 32 * unit)
        height: Math.min(win.height - win.setupTopInset - 2 * unit, 40 * unit)
        x: (win.width - width) / 2
        y: win.setupTopInset + (win.height - win.setupTopInset - height) / 2
        modal: true
        title: trText("picture")
        padding: Kirigami.Units.largeSpacing
        onOpened: avatarGrid.positionViewAtBeginning()
        onClosed: Qt.callLater(win.activateField)
        contentItem: ColumnLayout {
            spacing: Kirigami.Units.smallSpacing
            GridView {
                id: avatarGrid
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: Math.min(2 * unit, pictureDialog.availableHeight / 4)
                clip: true
                model: supportedAvatars
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                interactive: true
                cellWidth: Math.floor(width / Math.max(2, Math.min(4, Math.floor(width / (6 * unit)))))
                cellHeight: cellWidth
                delegate: FocusScope {
                    id: cell
                    required property var modelData
                    required property int index
                    width: avatarGrid.cellWidth
                    height: avatarGrid.cellHeight
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: trText("picture") + " " + (index + 1)
                    Accessible.onPressAction: win.selectAvatar(modelData.id)
                    Rectangle {
                        anchors.centerIn: parent
                        width: Math.min(parent.width, parent.height) - 2 * Kirigami.Units.smallSpacing
                        height: width
                        radius: width / 2
                        color: Kirigami.Theme.backgroundColor
                        border.color: win.selectedAvatar === cell.modelData.id || cell.activeFocus || tap.pressed ?
                                      Kirigami.Theme.highlightColor : Kirigami.Theme.disabledTextColor
                        border.width: win.selectedAvatar === cell.modelData.id || cell.activeFocus ? 3 : 1
                        Image {
                            anchors.fill: parent
                            anchors.margins: 3
                            source: cell.modelData.url
                            sourceSize.width: 160
                            sourceSize.height: 160
                            fillMode: Image.PreserveAspectFit
                            asynchronous: true
                        }
                    }
                    // The passive tap gesture yields to GridView when a
                    // finger drags so scrolling never selects a picture.
                    TapHandler {
                        id: tap
                        gesturePolicy: TapHandler.DragThreshold
                        onTapped: win.selectAvatar(cell.modelData.id)
                    }
                    Keys.onReturnPressed: win.selectAvatar(modelData.id)
                    Keys.onSpacePressed: win.selectAvatar(modelData.id)
                }
                ScrollBar.vertical: ScrollBar {
                    policy: avatarGrid.contentHeight > avatarGrid.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                    interactive: true
                }
            }
            GridLayout {
                columns: pictureDialog.availableWidth >= 20 * unit ? 2 : 1
                Layout.fillWidth: true
                Button {
                    id: defaultAvatarButton
                    text: trText("defaultPicture")
                    Layout.fillWidth: true
                    Layout.minimumHeight: touch
                    onClicked: win.selectAvatar("")
                }
                Button {
                    id: closeAvatarButton
                    text: trText("back")
                    Layout.fillWidth: true
                    Layout.minimumHeight: touch
                    onClicked: pictureDialog.close()
                }
            }
        }
    }

    QtObject {
        id: pinState
        property alias password: win.value
        readonly property bool isKeyboardMode: false
        readonly property bool waitingForAuth: win.busy
        readonly property string pinLabel: win.error || (step === 2 ? trText("pin") :
            step === 3 ? trText("confirm") : trText("unlock"))
        function resetPassword() { win.value = "" }
        function resetPinLabel() { win.error = "" }
        function tryPassword() { if (win.pinStep) win.advance() }
    }
    Item {
        anchors.fill: parent
        visible: pinStep && (!busy || step === 4)
        MobileShell.StatusBar {
            id: status
            visible: step === 4
            width: parent.width
            height: 1.6 * unit
            showTime: false
        }
        Column {
            id: profileColumn
            // Visual reference: KDE Plasma Workspace UserDelegate (Plasma Login Manager).
            // Keep its circular profile and breathing room, adapted to a phone keypad.
            readonly property real avatarExtent: win.setupAvatarExtent
            readonly property real gap: unit / 2
            y: Math.max(status.height, pad.y - height - gap)
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(parent.width - 2 * unit, 24 * unit)
            height: visible ? implicitHeight : 0
            visible: step === 4
            spacing: unit / 2
            Item {
                id: avatarFrame
                anchors.horizontalCenter: parent.horizontalCenter
                width: profileColumn.avatarExtent
                height: width
                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: Kirigami.Theme.backgroundColor
                    opacity: 0.6
                }
                Kirigami.Icon {
                    anchors.centerIn: parent
                    width: parent.width * 0.7
                    height: width
                    source: "user-identity"
                    visible: avatarImage.status !== Image.Ready
                }
                Image {
                    id: avatarImage
                    anchors.fill: parent
                    source: typeof accountAvatar !== "undefined" ? accountAvatar : ""
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: 256
                    sourceSize.height: 256
                }
            }
            Label {
                id: profileName
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: typeof accountRealName !== "undefined" && accountRealName ? accountRealName : ""
                font.pointSize: Kirigami.Theme.defaultFont.pointSize + 2
                font.weight: Font.Medium
                elide: Text.ElideRight
                Kirigami.Theme.colorSet: Kirigami.Theme.Complementary
                Kirigami.Theme.inherit: false
            }
        }
        Mobile.MobileClock {
            id: clock
            transformOrigin: Item.Top
            scale: Math.min(1, parent.height * 0.25 / Math.max(1, implicitHeight), parent.width / Math.max(1, implicitWidth))
            visible: step === 4 && profileColumn.y >= implicitHeight * scale + status.height
            localeName: win.language
            layoutAlignment: Qt.AlignHCenter
            anchors.top: status.bottom
            width: parent.width
        }
        Label {
            id: pinHeading
            visible: step !== 4
            anchors.top: parent.top
            anchors.topMargin: setupTopInset
            anchors.horizontalCenter: parent.horizontalCenter
            height: Math.max(implicitHeight, touch + 2 * Kirigami.Units.largeSpacing)
            width: parent.width - 3 * touch
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.Wrap
            Kirigami.Theme.colorSet: Kirigami.Theme.Complementary
            Kirigami.Theme.inherit: false
            text: step === 2 ? trText("digits") : trText("repeat")
        }
        Mobile.Keypad {
            id: pad
            // PasswordBar already blocks edits while waitingForAuth is true.
            // Disabling Keypad itself would fade out all of its keys.
            readonly property real room: parent.height - (step === 4
                ? status.height + profileColumn.height + profileColumn.gap + (wide || parent.height < 36 * unit ? 0 : Math.min(parent.height * 0.18, clock.implicitHeight + unit))
                : pinHeading.y + pinHeading.height + Kirigami.Units.largeSpacing)
            readonly property bool wide: parent.width > parent.height && parent.width > 31 * unit
            scale: Math.min(1, Math.max(1, room) / ((wide ? 23 : 33) * unit), parent.width / ((wide ? 32 : 16) * unit))
            width: parent.width / Math.max(0.01, scale)
            height: (wide ? 23 : 33) * unit
            transformOrigin: Item.TopLeft
            y: parent.height - height * scale
            openProgress: visible ? 1 : 0
            lockScreenState: pinState
            Keys.onPressed: event => {
                if (win.busy || !win.pinStep) return
                if (event.key === Qt.Key_Backspace) passwordBar.backspace()
                else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) pinState.tryPassword()
                else if (/^[0-9]$/.test(event.text)) passwordBar.keyPress(event.text)
                else return
                event.accepted = true
            }
        }
    }
    ColumnLayout {
        visible: busy && step === 3
        anchors.centerIn: parent
        BusyIndicator { running: parent.visible; Layout.alignment: Qt.AlignHCenter }
        Kirigami.Heading { text: trText("starting"); Layout.alignment: Qt.AlignHCenter }
        Label { text: trText("wait"); Layout.alignment: Qt.AlignHCenter }
    }
}
