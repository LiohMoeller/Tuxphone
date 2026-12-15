import QtQuick
import QtQuick.Window
import QtQuick.Controls

Window {
    id: win
    visibility: Window.FullScreen
    readonly property bool light: typeof lightMode !== "undefined" && lightMode
    color: light ? "#eff0f1" : "#090d19"
    property real u: Math.min(width/360, height/640)
    property string user: accountName
    property string realName: ""
    property int step: accountName.length ? 4 : -1
    property alias value: entry.text
    property string previous: ""
    property string error: ""
    property bool busy: false
    property string language: "de"
    property string keyboardLayout: "ch"
    readonly property bool localeStep: step === -1
    readonly property bool fullNameStep: step === 0
    readonly property bool usernameStep: step === 1
    readonly property bool pinStep: step === 2 || step === 3 || step === 4
    readonly property bool valid: fullNameStep ? value.trim().length >= 2 && value.trim().length <= 80 : usernameStep ? /^[a-z][a-z0-9]{1,23}$/.test(value) : /^[0-9]{4,16}$/.test(value)
    function suggestUsername(name) {
        let result = name.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "")
        if (!result || !/^[a-z]/.test(result)) result = "user" + result
        return result.slice(0, 24)
    }
    function translated(german, english) {
        return language === "de" ? german : english
    }
    // TextInput provides the platform caret, selection, Shift and composition.
    function activateField() {
        if (busy) return
        entry.forceActiveFocus()
        Qt.inputMethod.update(Qt.ImHints | Qt.ImEnabled)

        entry.cursorPosition = entry.length
        Qt.inputMethod.show()
    }
    // Re-enter Wayland text input with the final purpose, including on cold login.
    onPinStepChanged: {
        if (entry && entry.activeFocus) {
            Qt.inputMethod.hide()
            entry.focus = false
            Qt.callLater(activateField)
        }
    }
    function advance() {
        if (busy) return
        error = ""
        Qt.inputMethod.commit()
        if (step !== -1 && !valid) return
        if (step === -1) {
            step = 0
            value = ""
        } else if (step === 0) {
            realName = value.trim()
            user = suggestUsername(realName)
            step = 1
            value = user
        } else if (step === 1) {
            user = value.toLowerCase()
            step = 2
            value = ""
        } else if (step === 2) {
            previous = value
            step = 3
            value = ""
        } else if (step === 3 && value !== previous) {
            error = translated("Die PINs stimmen nicht überein.", "The PINs do not match.")
            previous = ""
            step = 2
            value = ""
        } else {
            busy = true
            Qt.inputMethod.hide()
            previous = ""
            login.submit(user, value, step === 3, language, realName, keyboardLayout)
            value = ""
        }
        Qt.callLater(activateField)
    }
    function goBack() {
        if (busy || step < 0 || step > 3) return
        Qt.inputMethod.reset()
        error = ""
        previous = ""
        step--
        value = step === 0 ? realName : step === 1 ? user : ""
        Qt.callLater(activateField)
    }
    Connections {
        target: login
        function onFinished(result, name) {
            if (result === "ok") { Qt.quit(); return }
            busy = false
            Qt.callLater(activateField)
            if (name.length) { user = name; step = 4 }
            else step = 0
            error = result === "auth" ? translated("Anmeldung fehlgeschlagen.", "Sign-in failed.") :
                    result === "name" ? translated("Wähle einen anderen Namen.", "Choose a different username.") :
                    translated("Einrichtung fehlgeschlagen. Bitte erneut versuchen.", "Setup failed. Try again.")
        }
    }
    Image { anchors.fill: parent; source: "solar-system.jpg"; fillMode: Image.PreserveAspectCrop }
    Rectangle { anchors.fill: parent; gradient: Gradient {
        GradientStop { position: 0; color: win.light ? "#ebeff0f1" : "#62091325" }
        GradientStop { position: 0.57; color: win.light ? "#ebeff0f1" : "#db0b1122" }
        GradientStop { position: 1; color: win.light ? "#ebeff0f1" : "#ff090e1a" }
    }}
    Item {
        anchors.centerIn: parent
        width: 360*u; height: 640*u
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: 18*u
            text: "T U X P H O N E"; color: win.light ? "#182435" : "white"; font.pixelSize: 13*u; font.bold: true
        }
        Text {
            x: 20*u; y: 10*u; text: "‹"; font.pixelSize: 32*u; color: win.light ? "#182435" : "white"
            visible: !busy && (step > 0 && step < 4)
            MouseArea { anchors.fill: parent; anchors.margins: -14*u; onClicked: goBack() }
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 38*u
            width: 312*u
            height: localeStep ? 300*u : 0
            radius: 22*u
            visible: localeStep
            color: win.light ? "#eaffffff" : "#c9141d32"
            border.color: win.light ? "#d8b77e" : "#5c7595"
            border.width: 1*u
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 50*u
            visible: localeStep
            text: translated("PERSÖNLICHE EINRICHTUNG", "PERSONAL SETUP")
            color: win.light ? "#80551e" : "#ffca77"
            font.pixelSize: 10*u
            font.bold: true
            font.letterSpacing: 2*u
        }
        Text {
            x: 44*u
            y: 91*u
            width: 272*u
            visible: localeStep
            text: translated("Sprache", "Language")
            color: win.light ? "#34445a" : "#d8e3f2"
            font.pixelSize: 13*u
            font.bold: true
        }
        ComboBox {
            id: languagePicker
            anchors.horizontalCenter: parent.horizontalCenter
            y: 113*u
            width: 272*u; height: 48*u
            visible: !busy && localeStep
            model: supportedLanguages
            textRole: "label"
            valueRole: "id"
            currentIndex: Math.max(0, languagePicker.indexOfValue(language))
            Accessible.name: translated("Sprache", "Language")
            leftPadding: 16*u; rightPadding: 42*u
            background: Rectangle {
                radius: 14*u
                color: win.light ? "#ffffff" : "#151e36"
                border.color: "#c69a60"
                border.width: languagePicker.activeFocus ? 2*u : u
            }
            contentItem: Text {
                text: languagePicker.displayText
                color: win.light ? "#182435" : "white"
                font.pixelSize: 15*u
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            indicator: Text {
                x: languagePicker.width - 32*u
                y: (languagePicker.height-height)/2
                text: languagePicker.popup.visible ? "⌃" : "⌄"
                font.pixelSize: 23*u; font.bold: true
                color: win.light ? "#80551e" : "#ffca77"
            }
            delegate: ItemDelegate {
                required property int index
                required property var modelData
                width: languagePicker.width - 12*u
                height: 46*u
                highlighted: languagePicker.highlightedIndex === index
                contentItem: Text {
                    text: modelData.label
                    font.pixelSize: 15*u
                    color: index === languagePicker.currentIndex ? (win.light ? "#80551e" : "#ffca77") : (win.light ? "#182435" : "white")
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 10*u
                    color: parent.highlighted || parent.down ? (win.light ? "#e3e8ef" : "#303b51") : index === languagePicker.currentIndex ? (win.light ? "#fff0d9" : "#292b38") : "transparent"
                }
            }
            popup: Popup {
                y: languagePicker.height + 5*u
                width: languagePicker.width
                padding: 6*u
                implicitHeight: Math.min(contentItem.implicitHeight + 2*padding, 220*u)
                contentItem: ListView {
                    clip: true
                    implicitHeight: contentHeight
                    model: languagePicker.popup.visible ? languagePicker.delegateModel : null
                    currentIndex: languagePicker.highlightedIndex
                    ScrollIndicator.vertical: ScrollIndicator {}
                }
                background: Rectangle {
                    radius: 14*u
                    color: win.light ? "#ffffff" : "#151e36"
                    border.color: "#c69a60"; border.width: u
                }
            }
            onActivated: {
                win.language = currentValue
                win.error = ""
                Qt.callLater(function() {})
            }
        }
        Text {
            x: 44*u
            y: 187*u
            width: 272*u
            visible: localeStep
            text: translated("Tastaturlayout", "Keyboard layout")
            color: win.light ? "#34445a" : "#d8e3f2"
            font.pixelSize: 13*u
            font.bold: true
        }
        ComboBox {
            id: keyboardPicker
            anchors.horizontalCenter: parent.horizontalCenter
            y: 211*u
            width: 272*u; height: 48*u
            visible: !busy && localeStep
            model: [
                {label: "Deutsch (Schweiz)", value: "ch"},
                {label: "Deutsch (Deutschland)", value: "de"},
                {label: "Deutsch (Österreich)", value: "at"},
                {label: "English (US)", value: "us"},
                {label: "English (UK)", value: "gb"},
                {label: "Français", value: "fr"},
                {label: "Italiano", value: "it"},
                {label: "Español", value: "es"},
                {label: "Nederlands", value: "nl"},
                {label: "Português (Brasil)", value: "br"}
            ]
            textRole: "label"
            valueRole: "value"
            currentIndex: Math.max(0, indexOfValue(win.keyboardLayout))
            Accessible.name: translated("Tastaturlayout", "Keyboard layout")
            leftPadding: 16*u; rightPadding: 42*u
            background: Rectangle { radius: 14*u; color: win.light ? "#ffffff" : "#151e36"; border.color: "#c69a60"; border.width: u }
            contentItem: Text { text: keyboardPicker.displayText; color: win.light ? "#182435" : "white"; font.pixelSize: 15*u; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
            indicator: Text { x: keyboardPicker.width - 32*u; y: (keyboardPicker.height-height)/2; text: keyboardPicker.popup.visible ? "⌃" : "⌄"; font.pixelSize: 23*u; font.bold: true; color: win.light ? "#80551e" : "#ffca77" }
            delegate: ItemDelegate {
                required property int index
                required property var modelData
                width: keyboardPicker.width - 12*u; height: 46*u
                highlighted: keyboardPicker.highlightedIndex === index
                contentItem: Text { text: modelData.label; font.pixelSize: 15*u; color: index === keyboardPicker.currentIndex ? (win.light ? "#80551e" : "#ffca77") : (win.light ? "#182435" : "white"); verticalAlignment: Text.AlignVCenter }
                background: Rectangle { radius: 10*u; color: parent.highlighted || parent.down ? (win.light ? "#e3e8ef" : "#303b51") : index === keyboardPicker.currentIndex ? (win.light ? "#fff0d9" : "#292b38") : "transparent" }
            }
            popup: Popup {
                y: keyboardPicker.height + 5*u; width: keyboardPicker.width; padding: 6*u
                implicitHeight: Math.min(contentItem.implicitHeight + 2*padding, 220*u)
                contentItem: ListView { clip: true; implicitHeight: contentHeight; model: keyboardPicker.popup.visible ? keyboardPicker.delegateModel : null; currentIndex: keyboardPicker.highlightedIndex; ScrollIndicator.vertical: ScrollIndicator {} }
                background: Rectangle { radius: 14*u; color: win.light ? "#ffffff" : "#151e36"; border.color: "#c69a60"; border.width: u }
            }
            onActivated: win.keyboardLayout = currentValue
        }
        Text {
            id: setupTitle
            objectName: "setupTitle"
            anchors.horizontalCenter: parent.horizontalCenter; y: (localeStep ? 154 : 94)*u; width: 336*u
            text: busy ? translated("Tuxphone startet …", "Starting Tuxphone …") : localeStep ? translated("Sprache und Tastatur", "Language and keyboard") :
                  [translated("Wie heisst du?", "What is your name?"), translated("Benutzername", "Username"), translated("PIN festlegen", "Choose a PIN"), translated("PIN bestätigen", "Confirm your PIN"), user][step]
            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
            font.pixelSize: 27*u; font.bold: true; color: win.light ? "#182435" : "white"
        }
        Text {
            x: 19*u; y: (localeStep ? 390 : 134)*u; width: 322*u; horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; font.pixelSize: 15*u; color: error ? (win.light ? "#9b2020" : "#ffd0bd") : (win.light ? "#182435" : "#e1eaff")
            text: error || (busy ? translated("Einen Moment bitte", "Please wait a moment") : localeStep ? translated("Wähle zuerst deine Sprache und dein Tastaturlayout.", "Choose your language and keyboard layout first.") : [
                translated("Gib deinen vollständigen Namen ein.", "Enter your full name."),
                translated("Der Loginname wird vorgeschlagen und kann geändert werden.", "A username is suggested and can be changed."),
                translated("4 bis 16 Ziffern. Wir empfehlen mindestens 8 zufällige Ziffern.", "4 to 16 digits. We recommend at least 8 random digits."),
                translated("Gib dieselbe PIN noch einmal ein.", "Enter the same PIN again."),
                translated("Gib deine PIN ein.", "Enter your PIN.")][step])
        }
        Image {
            id: transitionSpinner
            objectName: "transitionSpinner"
            anchors.horizontalCenter: parent.horizontalCenter
            y: 270*u
            width: 64*u; height: 64*u
            source: "transition-spinner.svg"
            visible: busy
            RotationAnimator on rotation {
                from: 0; to: 360
                duration: 1100
                loops: Animation.Infinite
                running: busy
            }
        }
        Rectangle {
            x: 24*u; y: 186*u; width: 312*u; height: 50*u; radius: 14*u
            color: win.light ? "#faffffff" : "#ec151e36"; visible: !busy && !localeStep
            border.color: entry.activeFocus ? "#98caff" : "#657899"
            border.width: entry.activeFocus ? 2*u : u
            TextInput {
                id: entry
                Accessible.name: setupTitle.text
                objectName: "setupInput"
                anchors.fill: parent; anchors.margins: 8*u
                focus: false; enabled: !busy
                clip: true; selectByMouse: true
                font.pixelSize: 20*u; color: win.light ? "#182435" : "white"
                horizontalAlignment: TextInput.AlignHCenter
                verticalAlignment: TextInput.AlignVCenter
                maximumLength: fullNameStep ? 80 : usernameStep ? 24 : 16
                echoMode: pinStep ? TextInput.Password : TextInput.Normal
                passwordMaskDelay: 0
                inputMethodHints: pinStep
                    ? Qt.ImhDialableCharactersOnly | Qt.ImhNoAutoUppercase | Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                    : usernameStep ? Qt.ImhNoAutoUppercase | Qt.ImhPreferLowercase | Qt.ImhNoPredictiveText
                                   : Qt.ImhNone
                validator: RegularExpressionValidator {
                    regularExpression: win.pinStep ? /^[0-9]*$/ : win.usernameStep ? /^[a-z0-9]*$/ : /^[^\x00-\x1f]*$/
                }
                onTextEdited: win.error = ""
                onAccepted: win.advance()
            }
        }
        Rectangle {
            x: 24*u; y: (localeStep ? 444 : 248)*u; width: 312*u; height: 48*u; radius: 14*u
            visible: !busy; enabled: (localeStep || valid) && !busy
            opacity: enabled ? 1 : 0.5
            color: nextTap.pressed ? "#e2a94f" : "#ffca77"
            Accessible.role: Accessible.Button
            Accessible.name: nextLabel.text
            Accessible.onPressAction: win.advance()
            Text {
                id: nextLabel
                anchors.centerIn: parent
                color: "#281b0b"; font.pixelSize: 17*u; font.bold: true
                text: step === 4 ? translated("Anmelden", "Sign in") : translated("Weiter", "Next")
            }
            MouseArea { id: nextTap; anchors.fill: parent; onClicked: win.advance() }
        }
    }
}
