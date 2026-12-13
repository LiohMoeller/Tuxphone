import QtQuick
import QtQuick.Window

Window {
    id: win
    visibility: Window.FullScreen
    color: "#090d19"
    property real u: Math.min(width/360, height/640)
    property string user: accountName
    property string realName: ""
    property int step: accountName.length ? 4 : 0
    property string value: ""
    property string previous: ""
    property string error: ""
    property bool busy: false
    property string language: "de"
    readonly property bool fullNameStep: step === 0
    readonly property bool usernameStep: step === 1
    readonly property bool pinStep: step === 2 || step === 3 || step === 4
    readonly property bool naming: fullNameStep || usernameStep
    readonly property bool valid: fullNameStep ? value.trim().length >= 2 && value.trim().length <= 80 : usernameStep ? /^[a-z][a-z0-9]{1,23}$/.test(value) : /^[0-9]{4,16}$/.test(value)
    function suggestUsername(name) {
        let result = name.trim().toLowerCase().normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").replace(/[^a-z0-9]+/g, "")
        if (!result || !/^[a-z]/.test(result)) result = "user" + result
        return result.slice(0, 24)
    }
    function translated(german, english) {
        return language === "de" ? german : english
    }
    function press(k) {
        if (busy) return
        error = ""
        if (k === "⌫") value = value.slice(0,-1)
        else if (k === "↵") {
            if (!valid) return
            if (step === 0) {
                realName = value.trim().replace(/(^|[ '-])[a-z]/g, match => match.toUpperCase())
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
                previous = ""
                login.submit(user, value, step === 3, language, realName)
                value = ""
            }
        } else if (k === "‹" && step > 0 && step < 4) {
            step--
            previous = ""
            value = step === 0 ? realName : step === 1 ? user : ""
        } else if (fullNameStep && (k === " " || /^[a-zA-ZäöüÄÖÜßéèàç'-]$/.test(k)) && value.length < 80) value += k
        else if (usernameStep && /^[a-z0-9]$/.test(k) && value.length < 24) value += k
        else if (pinStep && /^[0-9]$/.test(k) && value.length < 16) value += k
    }
    Connections {
        target: login
        function onFinished(result, name) {
            if (result === "ok") { Qt.quit(); return }
            busy = false
            if (name.length) { user = name; step = 4 }
            else step = 0
            error = result === "auth" ? translated("Anmeldung fehlgeschlagen.", "Sign-in failed.") :
                    result === "name" ? translated("Wähle einen anderen Namen.", "Choose a different username.") :
                    translated("Einrichtung fehlgeschlagen. Bitte erneut versuchen.", "Setup failed. Try again.")
        }
    }
    Image { anchors.fill: parent; source: "solar-system.jpg"; fillMode: Image.PreserveAspectCrop }
    Rectangle { anchors.fill: parent; gradient: Gradient {
        GradientStop { position: 0; color: "#62091325" }
        GradientStop { position: 0.57; color: "#db0b1122" }
        GradientStop { position: 1; color: "#ff090e1a" }
    }}
    Item {
        anchors.centerIn: parent
        width: 360*u; height: 640*u
        focus: true
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) press("↵")
            else if (event.key === Qt.Key_Backspace) press("⌫")
            else press(event.text)
            event.accepted = true
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: 53*u
            text: "T U X P H O N E"; color: "white"; font.pixelSize: 13*u; font.bold: true
        }
        Text {
            x: 20*u; y: 51*u; text: "‹"; font.pixelSize: 32*u; color: "white"
            visible: !busy && (step > 0 && step < 4)
            MouseArea { anchors.fill: parent; anchors.margins: -14*u; onClicked: press("‹") }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 94*u
            spacing: 8*u
            visible: !busy && step < 4
            Repeater {
                model: ["de", "en"]
                delegate: Rectangle {
                    id: option
                    required property string modelData
                    width: 84*u; height: 38*u; radius: 10*u
                    color: language === modelData ? "#446694c4" : "#cc151e36"
                    border.color: language === modelData ? "#a7d6ff" : "#567296"
                    Accessible.role: Accessible.Button
                    Accessible.name: languageLabel.text
                    Accessible.onPressAction: option.selectLanguage()
                    function selectLanguage() {
                        win.language = option.modelData
                        win.error = ""
                    }
                    Text {
                        id: languageLabel
                        anchors.centerIn: parent
                        text: option.modelData === "de" ? "Deutsch" : "English"
                        color: "white"; font.pixelSize: 15*u
                        font.bold: language === option.modelData
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: option.selectLanguage()
                    }
                }
            }
        }
        Text {
            objectName: "setupTitle"
            anchors.horizontalCenter: parent.horizontalCenter; y: 150*u; width: 336*u
            text: busy ? translated("Tuxphone startet …", "Starting Tuxphone …") :
                  [translated("Wie heisst du?", "What is your name?"), translated("Benutzername", "Username"), translated("PIN festlegen", "Choose a PIN"), translated("PIN bestätigen", "Confirm your PIN"), user][step]
            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
            font.pixelSize: 27*u; font.bold: true; color: "white"
        }
        Text {
            x: 19*u; y: 196*u; width: 322*u; horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; font.pixelSize: 15*u; color: error ? "#ffd0bd" : "#e1eaff"
            text: error || (busy ? translated("Einen Moment bitte", "Please wait a moment") : [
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
            y: 256*u; x: 24*u; width: 312*u; height: 52*u; radius: 16*u
            color: "#cc151e36"; border.color: "#98caff"; visible: !busy
            Text {
                anchors.centerIn: parent; width: 285*u; horizontalAlignment: Text.AlignHCenter
                font.pixelSize: 20*u; color: "white"; elide: Text.ElideLeft
                text: value ? (pinStep || step === 4 ? "•".repeat(value.length) : value) : (fullNameStep ? translated("Vollständiger Name", "Full name") : usernameStep ? translated("Benutzername", "Username") : "PIN")
            }
        }
        Column {
            y: 338*u; width: parent.width; spacing: 7*u; visible: !busy
            Repeater {
                model: naming ? ["qwertyuiop", "asdfghjkl", "zxcvbnm⌫", "äöüß", "␣↵"] :
                                ["123","456","789","⌫0↵"]
                delegate: Row {
                    id: keys
                    required property string modelData
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: (naming ? 3 : 10)*u
                    Repeater {
                        model: keys.modelData.split("")
                        delegate: Rectangle {
                            required property string modelData
                            readonly property bool next: modelData === "↵"
                            width: (naming ? (next ? 56 : modelData === "␣" ? 230 : modelData.length > 1 ? 42 : 31) : 96)*u
                            height: (naming ? 48 : 60)*u; radius: (naming ? 8 : 19)*u
                            color: touch.pressed ? "#6f94c4" : next ? "#a7d6ff" : "#ec28344e"
                            opacity: next && !valid ? 0.45 : 1
                            Text {
                                anchors.centerIn: parent; color: parent.next ? "#0c1c30" : "white"
                                font.pixelSize: (naming ? 18 : 24)*u
                                text: parent.next ? (naming ? translated("Weiter", "Next") : "✓") : parent.modelData === "␣" ? " " : parent.modelData
                            }
                            MouseArea { id: touch; anchors.fill: parent; onClicked: press(parent.modelData === "␣" ? " " : parent.modelData) }
                        }
                    }
                }
            }
        }
    }
}
