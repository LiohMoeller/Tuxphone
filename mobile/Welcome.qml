import QtQuick
import QtQuick.Window

Window {
    id: win
    visibility: Window.FullScreen
    color: "#090d19"
    property real u: Math.min(width/360, height/640)
    property string user: accountName
    property int step: accountName.length ? 3 : 0
    property string value: ""
    property string previous: ""
    property string error: ""
    property bool busy: false
    property string language: "de"
    readonly property bool naming: step === 0
    readonly property bool valid: naming ? /^[a-z][a-z0-9]{1,23}$/.test(value) : value.length >= 4
    function translated(german, english) {
        return language === "de" ? german : english
    }
    function press(k) {
        if (busy) return
        error = ""
        if (k === "⌫") value = value.slice(0,-1)
        else if (k === "↵") {
            if (!valid) return
            if (step === 0) { user = value; step = 1 }
            else if (step === 1) { previous = value; step = 2 }
            else if (step === 2 && value !== previous) {
                error = translated("Die PINs stimmen nicht überein.", "The PINs do not match.")
                previous = ""
                step = 1
            } else {
                busy = true
                previous = ""
                login.submit(user, value, step === 2, language)
            }
            value = ""
        } else if (k === "‹" && step > 0 && step < 3) {
            step--
            previous = ""
            value = naming ? user : ""
        } else if (naming && /^[a-z0-9]$/.test(k) && value.length < 24) value += k
        else if (!naming && /^[0-9]$/.test(k) && value.length < 16) value += k
    }
    Connections {
        target: login
        function onFinished(result, name) {
            if (result === "ok") { Qt.quit(); return }
            busy = false
            if (name.length) { user = name; step = 3 }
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
            else press(event.text.toLowerCase())
            event.accepted = true
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: 53*u
            text: "T U X P H O N E"; color: "white"; font.pixelSize: 13*u; font.bold: true
        }
        Text {
            x: 20*u; y: 51*u; text: "‹"; font.pixelSize: 32*u; color: "white"
            visible: !busy && (step === 1 || step === 2)
            MouseArea { anchors.fill: parent; anchors.margins: -14*u; onClicked: press("‹") }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 94*u
            spacing: 8*u
            visible: !busy && step < 3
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
            text: busy ? (step === 2 ? translated("Konto wird angelegt …", "Creating account …") :
                  translated("Anmeldung …", "Signing in …")) :
                  [translated("Willkommen", "Welcome"), translated("PIN festlegen", "Choose a PIN"),
                   translated("PIN bestätigen", "Confirm your PIN"), user][step]
            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
            font.pixelSize: 27*u; font.bold: true; color: "white"
        }
        Text {
            x: 19*u; y: 196*u; width: 322*u; horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; font.pixelSize: 15*u; color: error ? "#ffd0bd" : "#e1eaff"
            text: error || (busy ? translated("Bitte warten", "Please wait") : [
                translated("Wähle einen Benutzernamen. Beginne mit einem Kleinbuchstaben.",
                           "Choose a username. Start with a lowercase letter."),
                translated("4 bis 16 Ziffern. Wir empfehlen mindestens 8 zufällige Ziffern.",
                           "4 to 16 digits. We recommend at least 8 random digits."),
                translated("Gib dieselbe PIN noch einmal ein.", "Enter the same PIN again."),
                translated("Gib deine PIN ein.", "Enter your PIN.")][step])
        }
        Rectangle {
            y: 256*u; x: 24*u; width: 312*u; height: 52*u; radius: 16*u
            color: "#cc151e36"; border.color: "#98caff"; visible: !busy
            Text {
                anchors.centerIn: parent; width: 285*u; horizontalAlignment: Text.AlignHCenter
                font.pixelSize: 20*u; color: "white"; elide: Text.ElideLeft
                text: value ? (naming ? value : "•".repeat(value.length)) : (naming ? translated("Benutzername", "Username") : "PIN")
            }
        }
        Column {
            y: 338*u; width: parent.width; spacing: 7*u; visible: !busy
            Repeater {
                model: naming ? ["1234567890", translated("qwertzuiop", "qwertyuiop"), "asdfghjkl",
                                 translated("yxcvbnm⌫", "zxcvbnm⌫"), "↵"] :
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
                            width: (naming ? (next ? 316 : 31) : 96)*u
                            height: (naming ? 48 : 60)*u; radius: (naming ? 8 : 19)*u
                            color: touch.pressed ? "#6f94c4" : next ? "#a7d6ff" : "#ec28344e"
                            opacity: next && !valid ? 0.45 : 1
                            Text {
                                anchors.centerIn: parent; color: parent.next ? "#0c1c30" : "white"
                                font.pixelSize: (naming ? 18 : 24)*u
                                text: parent.next ? (naming ? translated("Weiter", "Next") : "✓") : parent.modelData
                            }
                            MouseArea { id: touch; anchors.fill: parent; onClicked: press(parent.modelData) }
                        }
                    }
                }
            }
        }
    }
}
