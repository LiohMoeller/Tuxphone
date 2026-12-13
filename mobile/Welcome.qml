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
    readonly property bool naming: step === 0
    readonly property bool valid: naming ? /^[a-z][a-z0-9]{1,23}$/.test(value) : value.length >= 8
    function press(k) {
        if (busy) return
        error = ""
        if (k === "⌫") value = value.slice(0,-1)
        else if (k === "↵") {
            if (!valid) return
            if (step === 0) { user = value; step = 1 }
            else if (step === 1) { previous = value; step = 2 }
            else if (step === 2 && value !== previous) {
                error = "Die PINs stimmen nicht überein."
                previous = ""
                step = 1
            } else {
                busy = true
                previous = ""
                login.submit(user, value, step === 2)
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
            error = result === "auth" ? "Anmeldung fehlgeschlagen." :
                    result === "name" ? "Wähle einen anderen Namen." :
                    "Einrichtung fehlgeschlagen. Bitte erneut versuchen."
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
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: 150*u; width: 336*u
            text: busy ? (step === 2 ? "Konto wird angelegt …" : "Anmeldung …") :
                  ["Willkommen", "PIN festlegen", "PIN bestätigen", user][step]
            horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
            font.pixelSize: 27*u; font.bold: true; color: "white"
        }
        Text {
            x: 19*u; y: 196*u; width: 322*u; horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; font.pixelSize: 15*u; color: error ? "#ffd0bd" : "#e1eaff"
            text: error || (busy ? "Bitte warten" : [
                "Wähle einen Benutzernamen. Beginne mit einem Kleinbuchstaben.",
                "8 bis 16 Ziffern für die Anmeldung und dein verschlüsseltes Konto.",
                "Gib dieselbe PIN noch einmal ein.", "Gib deine PIN ein."][step])
        }
        Rectangle {
            y: 256*u; x: 24*u; width: 312*u; height: 52*u; radius: 16*u
            color: "#cc151e36"; border.color: "#98caff"; visible: !busy
            Text {
                anchors.centerIn: parent; width: 285*u; horizontalAlignment: Text.AlignHCenter
                font.pixelSize: 20*u; color: "white"; elide: Text.ElideLeft
                text: value ? (naming ? value : "•".repeat(value.length)) : (naming ? "Benutzername" : "PIN")
            }
        }
        Column {
            y: 338*u; width: parent.width; spacing: 7*u; visible: !busy
            Repeater {
                model: naming ? ["1234567890","qwertzuiop","asdfghjkl","yxcvbnm⌫","↵"] :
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
                                text: parent.next ? (naming ? "Weiter" : "✓") : parent.modelData
                            }
                            MouseArea { id: touch; anchors.fill: parent; onClicked: press(parent.modelData) }
                        }
                    }
                }
            }
        }
    }
}
