// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    id: root
    implicitWidth: 360
    implicitHeight: 640
    leftPadding: Kirigami.Units.largeSpacing
    rightPadding: Kirigami.Units.largeSpacing
    topPadding: Kirigami.Units.largeSpacing
    bottomPadding: Kirigami.Units.largeSpacing
    property var backupStatus: ({configured:false, schedule:"off", running:false})
    property var snapshots: []
    property var entries: []
    property string snapshot: ""
    property string folder: "/"
    property string parentFolder: "/"
    property string backupRoot: "/"
    property var selectedPaths: []
    property bool showHidden: false
    property bool allSelected: false
    property bool fetchAppsAfterListing: false
    property string recovered: ""
    property string error: ""
    property bool choosingBackup: false
    property int appCount: 0
    property var appRestoreResult: ({})
    property var retentionChoices: [0,7,14,30,90]
    property int pendingRetention: 0
    function tr(message) { return i18nd("kcm_tuxos_backup", message) }
    function message(code) {
        switch (code) {
        case "invalid": return tr("Check the entered information.")
        case "nextcloud_url": return tr("Enter the HTTPS address of your Nextcloud server.")
        case "password": return tr("The backup password is incorrect.")
        case "storage": return tr("The backup server is not reachable. Check your connection.")
        case "incomplete": return tr("Some files could not be backed up. Run another backup.")
        case "busy": return tr("A backup or restore is already running.")
        case "network": return tr("The backup server is not reachable. Check your connection.")
        case "metered": return tr("Waiting for a connection without a data limit.")
        case "retention": return tr("The backup was saved, but old versions could not be cleaned up.")
        default: return tr("The operation failed. Check the connection and try again.")
        }
    }
    function loadSnapshots() { choosingBackup=true; snapshot=""; selectedPaths=[]; allSelected=false; showHidden=false; recovered=""; entries=[]; snapshots=[]; appCount=0; reinstall.checked=false; kcm.request("snapshots", {}) }
    function loadApps(id) {
        appCount=0; reinstall.checked=false
        if (id) kcm.request("apps", {id:id})
    }
    function selectBackup(id) {
        snapshot=""; selectedPaths=[]; allSelected=false; entries=[]; appCount=0; reinstall.checked=false
        fetchAppsAfterListing=true; browseSnapshot(id)
    }
    function browse(id, path) { snapshot=id; entries=[]; kcm.request("list", {id:id,path:path}) }
    function browseSnapshot(id) {
        const chosen = snapshots.find(item => item.id === id)
        const start = chosen && chosen.paths.length === 1 ? chosen.paths[0] : "/"
        backupRoot=start; folder=start; parentFolder=start; selectedPaths=[]; allSelected=false; showHidden=false
        browse(id, start)
    }
    function togglePath(path) {
        const selected=selectedPaths.indexOf(path)
        if (selected>=0) selectedPaths=selectedPaths.filter(p => p!==path)
        else if (selectedPaths.length<1000) selectedPaths=selectedPaths.concat([path])
    }
    function folderLabel() {
        if (folder === backupRoot) return tr("Personal folder")
        return tr("Personal folder") + " / " + folder.slice(backupRoot === "/" ? 1 : backupRoot.length + 1).split("/").join(" / ")
    }
    function restoreSelection() {
        recovered=""; appRestoreResult=({})
        if (allSelected) kcm.request("restore", {id:snapshot,path:"/",installApps:reinstall.visible && reinstall.checked})
        else kcm.request("restore", {id:snapshot,paths:selectedPaths,installApps:false})
    }
    Component.onCompleted: kcm.request("status", {})
    Connections {
        target: kcm
        function onCompleted() {
            const result=kcm.result
            if (!result.ok) {
                if (kcm.action === "configure" && setup.visible) setup.setupError=root.message(result.error)
                else error=root.message(result.error)
                return
            }
            error=""
            if (["status","configure","schedule","options","start"].includes(kcm.action)) {
                backupStatus=result
                if (kcm.action==="configure") {
                    setup.close()
                    if (setup.mode==="existing") Qt.callLater(root.loadSnapshots)
                }
            } else if (kcm.action==="snapshots") {
                snapshots=result.snapshots
                if (snapshots.length) Qt.callLater(function() { root.selectBackup(versions.currentValue) })
            } else if (kcm.action==="apps") {
                appCount=result.appCount
            } else if (kcm.action==="list") {
                entries=result.entries; folder=result.path; parentFolder=result.parent
                if (fetchAppsAfterListing) { fetchAppsAfterListing=false; Qt.callLater(function() { if (choosingBackup) root.loadApps(snapshot) }) }
            } else if (kcm.action==="restore") {
                recovered=result.target
                appRestoreResult=result
                choosingBackup=false; snapshot=""; selectedPaths=[]; allSelected=false
            }
        }
    }
    Timer { interval: backupStatus.running ? 3000 : 10000; repeat: true; running: backupStatus.configured; onTriggered: if (!kcm.busy && !choosingBackup) kcm.request("status",{}) }
    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing
        ColumnLayout {
            visible: !choosingBackup
            Layout.fillWidth: true
            RowLayout {
                Layout.fillWidth: true
                Kirigami.Icon {
                    source: "document-save"
                    Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                }
                Kirigami.Heading { text: root.tr("Back up your files"); level: 2; Layout.fillWidth: true; wrapMode: Text.Wrap }
                QQC.ToolButton {
                    icon.name: "help-contextual"
                    Accessible.name: root.tr("Help")
                    onClicked: helpDialog.open()
                }
            }
            QQC.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: root.tr("Keep encrypted versions of your personal files on Nextcloud. You can recover individual files or a whole backup.")
            }
        }
        Kirigami.Separator { Layout.fillWidth: true; visible: !choosingBackup }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: root.error !== ""
            type: Kirigami.MessageType.Error
            text: root.error
        }
        QQC.BusyIndicator { running: kcm.interactiveBusy || backupStatus.running; visible: running; Layout.alignment: Qt.AlignHCenter }
        QQC.Label { visible: backupStatus.running; text: root.tr("Backup is running…"); Layout.alignment: Qt.AlignHCenter }
        ColumnLayout {
            visible: !backupStatus.configured && !choosingBackup
            Layout.fillWidth: true
            spacing: Kirigami.Units.largeSpacing
            QQC.Button {
                text: root.tr("Set up a backup")
                icon.name: "document-save"
                enabled: !kcm.interactiveBusy
                onClicked: setup.openFor("new")
                Layout.fillWidth: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2
            }
            QQC.Button {
                text: root.tr("Connect an existing backup")
                icon.name: "document-revert"
                enabled: !kcm.interactiveBusy
                onClicked: setup.openFor("existing")
                Layout.fillWidth: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2
            }
        }
        ColumnLayout {
            visible: backupStatus.configured && !choosingBackup
            spacing: Kirigami.Units.smallSpacing
            Layout.fillWidth: true
            QQC.Label { text: root.tr("Backup location") }
            QQC.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: (backupStatus.server || "")+" · "+(backupStatus.folder || "")
            }
            QQC.Label { text: root.tr("Last successful backup") }
            QQC.Label {
                Layout.fillWidth: true
                text: backupStatus.lastBackup ? Qt.formatDateTime(new Date(backupStatus.lastBackup), Qt.locale().dateTimeFormat(Locale.ShortFormat)) : root.tr("Not yet backed up")
            }
            QQC.Label { text: root.tr("Automatic backups") }
            QQC.ComboBox {
                id: schedule
                Layout.fillWidth: true
                enabled: !kcm.interactiveBusy && !backupStatus.running
                textRole: "label"
                valueRole: "id"
                model: [{id:"off",label:root.tr("Off")},{id:"daily",label:root.tr("Daily")},{id:"weekly",label:root.tr("Weekly")}]
                currentIndex: backupStatus.schedule==="daily" ? 1 : backupStatus.schedule==="weekly" ? 2 : 0
                onActivated: kcm.request("schedule",{schedule:currentValue})
            }
            QQC.Label { text: root.tr("Keep backups for") }
            QQC.ComboBox {
                id: retention
                Layout.fillWidth: true
                enabled: !kcm.interactiveBusy && !backupStatus.running
                textRole: "label"
                valueRole: "days"
                model: [{days:0,label:root.tr("Unlimited")},
                        {days:7,label:root.tr("7 days")},
                        {days:14,label:root.tr("14 days")},
                        {days:30,label:root.tr("30 days")},
                        {days:90,label:root.tr("90 days")}]
                currentIndex: root.retentionChoices.indexOf(backupStatus.retentionDays || 0)
                onActivated: {
                    const selected=currentValue
                    retention.currentIndex=Qt.binding(function() { return root.retentionChoices.indexOf(backupStatus.retentionDays || 0) })
                    if (selected === 0) kcm.request("options",{retentionDays:0})
                    else { root.pendingRetention=selected; retentionConfirm.open() }
                }
            }
        }
        ColumnLayout {
            visible: backupStatus.configured && !choosingBackup
            Layout.fillWidth: true
            QQC.CheckBox {
                text: root.tr("Do not back up Downloads")
                checked: !!backupStatus.excludeDownloads
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onToggled: kcm.request("options",{excludeDownloads:checked,unmeteredOnly:backupStatus.unmeteredOnly !== false})
            }
            QQC.CheckBox {
                Layout.fillWidth: true
                text: root.tr("Avoid mobile data and metered connections")
                contentItem: QQC.Label {
                    text: parent.text
                    wrapMode: Text.Wrap
                    leftPadding: parent.indicator.width + parent.spacing
                    verticalAlignment: Text.AlignVCenter
                }
                checked: backupStatus.unmeteredOnly !== false
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onToggled: kcm.request("options",{unmeteredOnly:checked,excludeDownloads:!!backupStatus.excludeDownloads})
            }
            QQC.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                opacity: 0.8
                text: root.tr("Only runs Nextcloud backups when your device reports a connection without a data limit.")
            }
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: backupStatus.pending && !choosingBackup
            type: Kirigami.MessageType.Information
            text: root.tr("The automatic backup will resume when the connection is available.")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: backupStatus.configured && !choosingBackup && !!backupStatus.lastError
            type: Kirigami.MessageType.Warning
            text: root.message(backupStatus.lastError)
        }
        Kirigami.Separator { Layout.fillWidth: true; visible: backupStatus.configured && !choosingBackup }
        ColumnLayout {
            visible: backupStatus.configured && !choosingBackup
            Layout.fillWidth: true
            spacing: Kirigami.Units.largeSpacing
            QQC.Button {
                Layout.fillWidth: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2
                text: root.tr("Back up now")
                icon.name: "document-save"
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onClicked: kcm.request("start",{})
            }
            QQC.Button {
                Layout.fillWidth: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2
                text: root.tr("Restore files")
                icon.name: "document-revert"
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onClicked: root.loadSnapshots()
            }
            QQC.Button {
                Layout.fillWidth: true
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2
                icon.name: "settings-configure"
                text: root.tr("Change backup location")
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onClicked: setup.openFor("existing")
            }
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: recovered !== ""
            type: Kirigami.MessageType.Positive
            text: root.tr("Your files were restored to a separate folder.")
            actions: [Kirigami.Action { text: root.tr("Open folder"); icon.name: "folder-open"; onTriggered: kcm.openRecovery(recovered) }]
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: recovered !== "" && appRestoreResult.appsInstalled !== undefined
            type: appRestoreResult.appsMissing && appRestoreResult.appsMissing.length ? Kirigami.MessageType.Warning : Kirigami.MessageType.Positive
            text: root.tr("Installed apps:") + " " + (appRestoreResult.appsInstalled || 0) + " · " +
                  root.tr("Already installed:") + " " + (appRestoreResult.appsPresent || 0) + " · " +
                  root.tr("Could not install:") + " " + ((appRestoreResult.appsMissing || []).length) +
                  ((appRestoreResult.appsMissing || []).length ? "\n" + appRestoreResult.appsMissing.join("\n") : "")
        }
        ColumnLayout {
            visible: choosingBackup
            Layout.fillWidth: true
            Layout.fillHeight: true
            RowLayout {
                Layout.fillWidth: true
                Kirigami.Heading { text: root.tr("Restore files"); level: 3; Layout.fillWidth: true; wrapMode: Text.Wrap }
                QQC.ToolButton {
                    Accessible.name: root.tr("Help")
                    icon.name: "help-contextual"
                    onClicked: helpDialog.open()
                }
                QQC.ToolButton {
                    icon.name: "go-previous"
                    Accessible.name: root.tr("Back")
                    enabled: !kcm.interactiveBusy
                    onClicked: { choosingBackup=false; snapshot=""; selectedPaths=[]; allSelected=false }
                }
            }
            QQC.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: root.tr("Select a backup date. Restored files go to a new folder; your current files will not be overwritten.")
            }
            QQC.ComboBox {
                id: versions
                Layout.fillWidth: true
                enabled: !kcm.interactiveBusy && snapshots.length > 0
                model: snapshots.map(s => ({id:s.id, label:Qt.formatDateTime(new Date(s.time), Qt.locale().dateTimeFormat(Locale.ShortFormat))+" · "+s.host}))
                textRole: "label"; valueRole: "id"
                onActivated: root.selectBackup(currentValue)
            }
            QQC.Label { visible: !snapshots.length && !kcm.interactiveBusy; text: root.tr("No backups found.") }
            QQC.CheckBox {
                visible: snapshot !== ""
                text: root.tr("Select everything")
                checked: root.allSelected
                enabled: !kcm.interactiveBusy && !backupStatus.running
                onClicked: { root.allSelected=checked; root.selectedPaths=[]; if (!checked) reinstall.checked=false }
            }
            QQC.CheckBox {
                id: reinstall
                visible: root.appCount > 0 && root.allSelected
                enabled: !kcm.interactiveBusy && !backupStatus.running
                text: root.tr("Also reinstall my apps") + " (" + root.appCount + ")"
                checked: false
            }
            RowLayout {
                visible: snapshot !== ""
                Layout.fillWidth: true
                QQC.ToolButton {
                    icon.name: "go-up"
                    Accessible.name: root.tr("Parent folder")
                    enabled: !kcm.interactiveBusy && folder !== backupRoot
                    onClicked: root.browse(snapshot,parentFolder)
                }
                QQC.Label {
                    Layout.fillWidth: true
                    text: root.folderLabel()
                    elide: Text.ElideLeft
                    font.bold: true
                }
            }
            QQC.CheckBox {
                visible: snapshot !== ""
                text: root.tr("Show hidden files")
                checked: root.showHidden
                onToggled: root.showHidden=checked
            }
            QQC.ScrollView {
                visible: snapshot !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 12
                Layout.fillHeight: true
                ListView {
                    id: fileList
                    clip: true
                    model: entries.filter(entry => root.showHidden || !entry.name.startsWith("."))
                    delegate: QQC.ItemDelegate {
                        required property var modelData
                        width: fileList.width
                        enabled: !kcm.interactiveBusy && !backupStatus.running
                        onClicked: {
                            if (modelData.directory) root.browse(snapshot,modelData.path)
                            else if (!root.allSelected) root.togglePath(modelData.path)
                        }
                        contentItem: RowLayout {
                            QQC.CheckBox {
                                checked: root.allSelected || root.selectedPaths.includes(modelData.path)
                                enabled: !root.allSelected
                                Accessible.name: modelData.name
                                onClicked: root.togglePath(modelData.path)
                            }
                            Kirigami.Icon { source: modelData.directory ? "folder" : "text-x-generic"; Layout.preferredWidth: 24; Layout.preferredHeight: 24 }
                            QQC.Label { text: modelData.name; elide: Text.ElideRight; Layout.fillWidth: true }
                            Kirigami.Icon {
                                visible: modelData.directory
                                source: "go-next"
                                Layout.preferredWidth: 18; Layout.preferredHeight: 18
                            }
                        }
                    }
                }
            }
            RowLayout {
                visible: snapshot !== ""
                Layout.fillWidth: true
                QQC.Label {
                    Layout.fillWidth: true
                    text: root.allSelected ? root.tr("Everything selected") : root.tr("Selected:") + " " + root.selectedPaths.length
                }
                QQC.Button {
                    text: root.tr("Clear selection")
                    enabled: (root.allSelected || root.selectedPaths.length > 0) && !kcm.interactiveBusy
                    onClicked: { root.selectedPaths=[]; root.allSelected=false; reinstall.checked=false }
                }
            }
            QQC.Button {
                visible: snapshot !== ""
                Layout.fillWidth: true
                text: root.tr("Restore")
                enabled: (root.allSelected || root.selectedPaths.length > 0) && !kcm.interactiveBusy && !backupStatus.running
                onClicked: root.restoreSelection()
            }
        }
    }

    Kirigami.Dialog {
        id: helpDialog
        title: root.tr("Backup help")
        standardButtons: QQC.Dialog.Close
        padding: Kirigami.Units.largeSpacing
        width: Math.min(root.width - Kirigami.Units.largeSpacing, Kirigami.Units.gridUnit * 36)
        QQC.ScrollView {
            id: helpScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(root.height * 0.66, Kirigami.Units.gridUnit * 25)
            contentWidth: availableWidth
            contentHeight: helpContent.implicitHeight
            rightPadding: Kirigami.Units.largeSpacing
            clip: true
            QQC.ScrollBar.vertical.policy: QQC.ScrollBar.AlwaysOn
            ColumnLayout {
                id: helpContent
                width: helpScroll.availableWidth
                spacing: Kirigami.Units.largeSpacing * 2
                Repeater {
                    model: [
                        { heading: root.tr("What is backed up?"), body: root.tr("Your photos, documents, personal settings and app data are saved. Installed Flatpak apps can be downloaded again, so they are not copied. Temporary files and items in the Trash are not backed up. You can also exclude Downloads.") },
                        { heading: root.tr("Set up Nextcloud"), body: root.tr("Your encrypted backup is stored in Nextcloud. Create an app password there under Personal settings → Security to connect your account. Choose a separate password to encrypt your backup and keep it somewhere safe: you will need it to recover your files.") },
                        { heading: root.tr("Back up automatically"), body: root.tr("Choose daily or weekly backups, or start one yourself. With Nextcloud, you can avoid mobile data and metered connections. Scheduled backups wait until a suitable connection is available.") },
                        { heading: root.tr("How long to keep your backups"), body: root.tr("If you set a time limit, only older backup copies from this device are deleted at your backup destination, and only after a new backup succeeds. Your original files and backups from other devices are never deleted. Your latest backup is always kept.") },
                        { heading: root.tr("Get your files back"), body: root.tr("Choose a date to recover a file, a folder or a whole backup. Your recovered files go into a new folder, so nothing is overwritten. If you wish, you can also reinstall saved Flatpak apps from your existing trusted sources.") }
                    ]
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        Kirigami.Heading {
                            Layout.fillWidth: true
                            level: 3
                            wrapMode: Text.Wrap
                            text: modelData.heading
                        }
                        QQC.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: modelData.body
                        }
                    }
                }
            }
        }
    }
    Kirigami.Dialog {
        id: retentionConfirm
        title: root.tr("Change retention")
        padding: Kirigami.Units.largeSpacing
        width: Math.min(root.width - Kirigami.Units.largeSpacing, Kirigami.Units.gridUnit * 30)
        standardButtons: QQC.Dialog.Ok | QQC.Dialog.Cancel
        onAccepted: kcm.request("options",{retentionDays:root.pendingRetention})
        onRejected: retention.currentIndex=Qt.binding(function() { return root.retentionChoices.indexOf(backupStatus.retentionDays || 0) })
        QQC.Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: root.tr("Only older backup copies from this device will be deleted at your backup destination after a new backup succeeds. Your original files and other devices' backups are not affected. The latest backup is always kept.")
        }
    }
    Kirigami.Dialog {
        id: setup
        objectName: "backupSetup"
        title: mode==="new" ? root.tr("Set up a backup") : root.tr("Connect an existing backup")
        property string mode: "new"
        property string setupError: ""
        padding: Kirigami.Units.largeSpacing
        width: Math.min(root.width - Kirigami.Units.largeSpacing, Kirigami.Units.gridUnit * 36)
        standardButtons: QQC.Dialog.NoButton
        function openFor(which) {
            setupError=""; mode=which; server.text=backupStatus.server || ""; username.text=backupStatus.username || ""; repoFolder.text=backupStatus.folder || "Tuxphone-Backup"; open()
        }
        QQC.ScrollView {
            id: setupScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(root.height * 0.72, Kirigami.Units.gridUnit * 30)
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: setupScroll.availableWidth
                Kirigami.InlineMessage {
                    Layout.fillWidth: true
                    visible: setup.setupError !== ""
                    type: Kirigami.MessageType.Error
                    text: setup.setupError
                }
                Kirigami.FormLayout {
                    Layout.fillWidth: true
                    wideMode: false
                    QQC.TextField {
                        id: server
                        Kirigami.FormData.label: root.tr("Nextcloud server")
                        Layout.fillWidth: true
                        placeholderText: "https://cloud.example.org"
                        Accessible.name: root.tr("Nextcloud server")
                    }
                    QQC.TextField {
                        id: username
                        Kirigami.FormData.label: root.tr("Nextcloud username")
                        Layout.fillWidth: true
                        Accessible.name: root.tr("Nextcloud username")
                    }
                    QQC.TextField {
                        id: token
                        Kirigami.FormData.label: root.tr("Nextcloud app password")
                        Layout.fillWidth: true
                        Accessible.name: root.tr("Nextcloud app password")
                        echoMode: TextInput.Password
                        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                    }
                    QQC.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        opacity: 0.8
                        text: root.tr("Create an app password in Nextcloud under Personal settings → Security.")
                    }
                    QQC.TextField {
                        id: repoFolder
                        Kirigami.FormData.label: root.tr("Backup folder")
                        Layout.fillWidth: true
                        Accessible.name: root.tr("Backup folder")
                    }
                    QQC.TextField {
                        id: password
                        Kirigami.FormData.label: (setup.mode==="new" ? root.tr("Backup password (at least 8 characters)") : root.tr("Backup password"))
                        Layout.fillWidth: true
                        Accessible.name: (setup.mode==="new" ? root.tr("Backup password (at least 8 characters)") : root.tr("Backup password"))
                        echoMode: TextInput.Password
                        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                    }
                }
                QQC.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: setup.mode==="new" ? root.tr("Keep this password safe. It is required to recover your files.") : root.tr("Enter the password you used to encrypt this backup.") }
                RowLayout {
                    Layout.fillWidth: true
                    QQC.Button {
                        text: root.tr("Cancel")
                        enabled: !kcm.interactiveBusy
                        onClicked: setup.close()
                    }
                    Item { Layout.fillWidth: true }
                    QQC.Button {
                        text: setup.mode==="new" ? root.tr("Create backup") : root.tr("Connect")
                        enabled: !kcm.interactiveBusy && password.text.length>=8 &&
                            server.text.length>0 && username.text.length>0 && token.text.length>0 && repoFolder.text.length>0
                        onClicked: {
                            setup.setupError=""
                            kcm.request("configure", {mode:setup.mode,kind:"nextcloud",server:server.text,username:username.text,token:token.text,folder:repoFolder.text,password:password.text,excludeDownloads:!!backupStatus.excludeDownloads,unmeteredOnly:backupStatus.unmeteredOnly !== false,retentionDays:0})
                        }
                    }
                    QQC.BusyIndicator { running: kcm.interactiveBusy; visible: running }
                }
            }
        }
        onClosed: { token.clear(); password.clear() }
    }
}
