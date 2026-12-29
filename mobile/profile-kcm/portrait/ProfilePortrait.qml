// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC
import org.kde.kirigami as Kirigami

// Keep the profile KCM's native Button and Avatar together. Setup, sign-in
// and Settings use exactly the same sizing, themed frame and portrait.
QQC.Button {
    id: root
    property alias source: avatar.source
    property alias name: avatar.name
    property alias portraitColor: avatar.color
    property bool interactive: true
    readonly property real avatarDiameter: avatar.width
    readonly property real avatarHeight: avatar.height
    readonly property real framePadding: padding
    readonly property real frameGridUnit: Kirigami.Units.gridUnit

    padding: Kirigami.Units.largeSpacing
    implicitWidth: Kirigami.Units.gridUnit * 7 + padding * 2
    implicitHeight: implicitWidth
    hoverEnabled: interactive
    focusPolicy: interactive ? Qt.StrongFocus : Qt.NoFocus
    down: interactive && pressed
    Accessible.name: text
    Accessible.ignored: !interactive

    contentItem: Kirigami.Avatar {
        id: avatar
        implicitWidth: Kirigami.Units.gridUnit * 6
        implicitHeight: implicitWidth
        cache: false
        icon.name: "user-identity"
    }

    // Read-only rendering probe, only used by the existing greeter QA state.
    // Never inspect a path or a user image's content in the UI.
    function imageReady() {
        for (const item of avatar.contentItem.children)
            if (typeof item.status !== "undefined" && item.status === Image.Ready)
                return true
        return false
    }
}
