// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    id: root
    objectName: "backupKcm"
    implicitWidth: 360
    implicitHeight: 640
    leftPadding: Kirigami.Units.largeSpacing
    rightPadding: Kirigami.Units.largeSpacing
    topPadding: Kirigami.Units.largeSpacing
    bottomPadding: Kirigami.Units.largeSpacing
    property var backupStatus: ({configured:false, schedule:"off", running:false, pending:false})
    property var snapshots: []
    property var treeChildren: ({})
    property var expandedPaths: ({})
    property var selectionRules: ({})
    property string snapshot: ""
    property string backupRoot: "/"
    property bool showHidden: false
    readonly property var displayedRows: visibleRows(backupRoot,0)
    onDisplayedRowsChanged: syncRows()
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
    function loadSnapshots() {
        choosingBackup=true; snapshot=""; treeChildren=({}); expandedPaths=({}); selectionRules=({})
        showHidden=false; recovered=""; snapshots=[]; appCount=0; reinstall.checked=false
        kcm.request("snapshots", {})
    }
    function loadApps(id) {
        appCount=0; reinstall.checked=false
        if (id) kcm.request("apps", {id:id})
    }
    function selectBackup(id) {
        const chosen=snapshots.find(item => item.id===id)
        if (!chosen) return
        backupRoot=chosen.paths.length===1 ? chosen.paths[0] : "/"
        snapshot=id; treeChildren=({}); expandedPaths=({}); selectionRules=({[backupRoot]:true})
        showHidden=false; appCount=0; reinstall.checked=false; fetchAppsAfterListing=true
        requestChildren(backupRoot)
    }
    function ancestor(parent, path) {
        return parent===path || path.startsWith(parent==="/" ? "/" : parent+"/")
    }
    function ruleFor(path) {
        let value=false, length=-1
        for (const key of Object.keys(selectionRules)) {
            if (ancestor(key,path) && key.length>length) { value=selectionRules[key]; length=key.length }
        }
        return value
    }
    function stateFor(path) {
        const current=ruleFor(path)
        const hasException=Object.keys(selectionRules).some(key => key!==path && ancestor(path,key) && selectionRules[key]!==current)
        if (!hasException) return current ? Qt.Checked : Qt.Unchecked
        if (!(path in treeChildren)) return Qt.PartiallyChecked
        const children=treeChildren[path]
        const states=children.map(item => stateFor(item.path))
        if (states.length && states.every(state => state===Qt.Checked)) return Qt.Checked
        if (states.length && states.every(state => state===Qt.Unchecked)) return Qt.Unchecked
        return Qt.PartiallyChecked
    }
    function setSelection(path, value) {
        let rules={}
        for (const key of Object.keys(selectionRules)) {
            if (!ancestor(path,key)) rules[key]=selectionRules[key]
        }
        rules[path]=value; selectionRules=rules
        if (stateFor(backupRoot)!==Qt.Checked) reinstall.checked=false
    }
    function requestChildren(path) {
        kcm.request("list", {id:snapshot,path:path})
    }
    function toggleExpanded(path) {
        let expanded=Object.assign({},expandedPaths)
        if (expanded[path]) { delete expanded[path]; expandedPaths=expanded; return }
        if (path in treeChildren) { expanded[path]=true; expandedPaths=expanded }
        else requestChildren(path)
    }
    function cacheListing(path, entries) {
        // A QVariantList read from kcm.result may reference the live
        // property. Detach every row before the next backend response.
        const stablePath=String(path)
        const stableEntries=[]
        for (const entry of entries)
            stableEntries.push({path:String(entry.path), name:String(entry.name), directory:Boolean(entry.directory)})
        const children=Object.assign({},treeChildren)
        children[stablePath]=stableEntries
        treeChildren=children
        const expanded=Object.assign({},expandedPaths)
        expanded[stablePath]=true
        expandedPaths=expanded
    }
    function visibleRows(path, depth) {
        let rows=[]
        for (const entry of treeChildren[path] || []) {
            if (!showHidden && entry.name.startsWith(".")) continue
            rows.push(Object.assign({},entry,{depth:depth}))
            if (entry.directory && expandedPaths[entry.path]) rows=rows.concat(visibleRows(entry.path,depth+1))
        }
        return rows
    }
    // Incremental changes preserve the folder delegate and scroll position
    // when its children arrive from the asynchronous backup listing.
    function syncRows() {
        if (!fileRows) return
        const rows=displayedRows.map(row => ({entryPath:row.path,entryName:row.name,
            isDirectory:row.directory,entryDepth:row.depth}))
        function same(a,b) {
            return a.entryPath===b.entryPath && a.entryName===b.entryName &&
                a.isDirectory===b.isDirectory && a.entryDepth===b.entryDepth
        }
        let prefix=0, suffix=0
        while (prefix<fileRows.count && prefix<rows.length &&
               same(fileRows.get(prefix),rows[prefix])) prefix++
        while (suffix<fileRows.count-prefix && suffix<rows.length-prefix &&
               same(fileRows.get(fileRows.count-1-suffix), rows[rows.length-1-suffix])) suffix++
        const removed=fileRows.count-prefix-suffix
        if (removed) fileRows.remove(prefix,removed)
        for (let i=prefix;i<rows.length-suffix;i++) fileRows.insert(i,rows[i])
    }
    function selectedFrontier(path) {
        const state=stateFor(path)
        if (state===Qt.Unchecked) return []
        if (state===Qt.Checked) return [path]
        let result=[]
        for (const child of treeChildren[path] || []) result=result.concat(selectedFrontier(child.path))
        return result
    }
    function restoreSelection() {
        recovered=""; appRestoreResult=({})
        if (stateFor(backupRoot)===Qt.Checked)
            kcm.request("restore", {id:snapshot,path:"/",installApps:reinstall.visible && reinstall.checked})
        else {
            const paths=selectedFrontier(backupRoot)
            if (paths.length) kcm.request("restore", {id:snapshot,paths:paths,installApps:false})
        }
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
                backupStatus=Object.assign({},result)
                if (kcm.action==="configure") {
                    setup.close()
                    if (setup.mode==="existing") Qt.callLater(root.loadSnapshots)
                }
            } else if (kcm.action==="snapshots") {
                snapshots=JSON.parse(JSON.stringify(result.snapshots))
                if (snapshots.length) Qt.callLater(function() { root.selectBackup(versions.currentValue) })
            } else if (kcm.action==="apps") {
                appCount=result.appCount
            } else if (kcm.action==="list") {
                root.cacheListing(result.path,result.entries)
                if (fetchAppsAfterListing) { fetchAppsAfterListing=false; Qt.callLater(function() { if (choosingBackup) root.loadApps(snapshot) }) }
            } else if (kcm.action==="restore") {
                recovered=result.target
                appRestoreResult=result
                choosingBackup=false; snapshot=""; selectionRules=({}); treeChildren=({})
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
                    objectName: "backupHelpButton"
                    icon.name: "help-contextual"
                    icon.width: Kirigami.Units.iconSizes.medium
                    icon.height: Kirigami.Units.iconSizes.medium
                    Layout.minimumWidth: Math.max(48, Kirigami.Units.gridUnit * 2.6)
                    Layout.minimumHeight: Math.max(48, Kirigami.Units.gridUnit * 2.6)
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
                    objectName: "restoreHelpButton"
                    Accessible.name: root.tr("Help")
                    icon.name: "help-contextual"
                    icon.width: Kirigami.Units.iconSizes.medium
                    icon.height: Kirigami.Units.iconSizes.medium
                    Layout.minimumWidth: Math.max(48, Kirigami.Units.gridUnit * 2.6)
                    Layout.minimumHeight: Math.max(48, Kirigami.Units.gridUnit * 2.6)
                    onClicked: helpDialog.open()
                }
                QQC.ToolButton {
                    icon.name: "go-previous"
                    Accessible.name: root.tr("Back")
                    enabled: !kcm.interactiveBusy
                    onClicked: { choosingBackup=false; snapshot=""; selectionRules=({}); treeChildren=({}) }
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
            ColumnLayout {
                visible: snapshot !== ""
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                RowLayout {
                    Layout.fillWidth: true
                    QQC.CheckBox {
                        Accessible.name: "Tuxphone"
                        Layout.minimumHeight: Kirigami.Units.gridUnit * 2.6
                        tristate: true
                        checkState: root.stateFor(root.backupRoot)
                        enabled: !kcm.interactiveBusy && !backupStatus.running
                        nextCheckState: function() { return checkState===Qt.Checked ? Qt.Unchecked : Qt.Checked }
                        onClicked: root.setSelection(root.backupRoot,checkState===Qt.Checked)
                    }
                    Kirigami.Icon {
                        source: "tuxphone"
                        Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                        Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                    }
                    QQC.Label { text: "Tuxphone"; font.bold: true; Layout.fillWidth: true }
                }
                QQC.CheckBox {
                    text: root.tr("Show hidden files")
                    Layout.minimumHeight: Kirigami.Units.gridUnit * 2.6
                    checked: root.showHidden
                    onToggled: root.showHidden=checked
                }
            }
            QQC.ScrollView {
                visible: snapshot !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 14
                Layout.fillHeight: true
                ListView {
                    id: fileList
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: ListModel { id: fileRows }
                    currentIndex: -1
                    Component.onCompleted: root.syncRows()
                    delegate: QQC.ItemDelegate {
                        required property string entryPath
                        required property string entryName
                        required property bool isDirectory
                        required property int entryDepth
                        width: fileList.width
                        height: Math.max(implicitHeight, Kirigami.Units.gridUnit * 2.6)
                        enabled: !kcm.interactiveBusy && !backupStatus.running
                        onClicked: {
                            if (isDirectory) root.toggleExpanded(entryPath)
                            else root.setSelection(entryPath,root.stateFor(entryPath)!==Qt.Checked)
                        }
                        contentItem: RowLayout {
                            Item { Layout.preferredWidth: Math.min(entryDepth,4)*Kirigami.Units.largeSpacing }
                            QQC.ToolButton {
                                visible: isDirectory
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.6
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2.6
                                icon.name: root.expandedPaths[entryPath] ? "go-down" : "go-next"
                                Accessible.name: entryName
                                onClicked: root.toggleExpanded(entryPath)
                            }
                            Item { visible: !isDirectory; Layout.preferredWidth: Kirigami.Units.gridUnit * 2.6 }
                            QQC.CheckBox {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.6
                                Layout.preferredHeight: Kirigami.Units.gridUnit * 2.6
                                tristate: true
                                checkState: root.stateFor(entryPath)
                                Accessible.name: entryName
                                nextCheckState: function() { return checkState===Qt.Checked ? Qt.Unchecked : Qt.Checked }
                                onClicked: root.setSelection(entryPath,checkState===Qt.Checked)
                            }
                            Kirigami.Icon { source: isDirectory ? "folder" : "text-x-generic"; Layout.preferredWidth: 24; Layout.preferredHeight: 24 }
                            QQC.Label { text: entryName; elide: Text.ElideRight; Layout.fillWidth: true }
                        }
                    }
                }
            }
            QQC.CheckBox {
                id: reinstall
                visible: root.appCount > 0 && root.stateFor(root.backupRoot)===Qt.Checked
                enabled: !kcm.interactiveBusy && !backupStatus.running
                text: root.tr("Also reinstall my apps") + " (" + root.appCount + ")"
                checked: false
            }
            QQC.Button {
                visible: snapshot !== ""
                Layout.fillWidth: true
                text: root.tr("Restore")
                Layout.minimumHeight: Kirigami.Units.gridUnit * 2.6
                enabled: root.stateFor(root.backupRoot)!==Qt.Unchecked && !kcm.interactiveBusy && !backupStatus.running &&
                         (root.backupRoot in root.treeChildren)
                onClicked: root.restoreSelection()
            }
        }
    }

    Kirigami.Dialog {
        id: helpDialog
        objectName: "backupHelpDialog"
        title: root.tr("Backup help")
        standardButtons: QQC.Dialog.Close
        padding: Kirigami.Units.largeSpacing
        width: Math.min(root.width - Kirigami.Units.largeSpacing, Kirigami.Units.gridUnit * 36)
        y: parent ? Math.round((parent.height - height) / 2) : 0
        // The native Kirigami dialog owns the fixed header and footer.
        // Its default ScrollView can still flick horizontally even when
        // the horizontal bar is hidden. Size our one viewport explicitly.
        contentItem: QQC.ScrollView {
            id: helpScroll
            Kirigami.Theme.colorSet: Kirigami.Theme.View
            Kirigami.Theme.inherit: false
            implicitHeight: Math.min(helpSections.implicitHeight,
                Math.max(0, helpDialog.absoluteMaximumHeight - helpDialog.topPadding - helpDialog.bottomPadding
                    - helpDialog.implicitHeaderHeight - helpDialog.implicitFooterHeight - 2 * helpDialog.spacing))
            contentWidth: availableWidth
            contentHeight: helpSections.implicitHeight
            QQC.ScrollBar.horizontal.policy: QQC.ScrollBar.AlwaysOff
            QQC.ScrollBar.vertical: QQC.ScrollBar { id: helpBar; policy: QQC.ScrollBar.AsNeeded }
            clip: true
            Flickable {
                id: helpFlick
                objectName: "backupHelpFlickable"
                contentWidth: width
                contentHeight: helpSections.implicitHeight
                flickableDirection: Flickable.VerticalFlick
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ColumnLayout {
                    id: helpSections
                    objectName: "backupHelpSections"
                    width: Math.max(0, helpFlick.width - helpBar.width - Kirigami.Units.smallSpacing)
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
                            Layout.minimumWidth: 0
                            spacing: Kirigami.Units.smallSpacing
                            Kirigami.Heading {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                level: 3
                                wrapMode: Text.Wrap
                                text: modelData.heading
                            }
                            QQC.Label {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                wrapMode: Text.Wrap
                                text: modelData.body
                            }
                        }
                    }
                }
            }
        }
        onOpened: {
            helpFlick.contentY = 0
            const closeButton = standardButton(QQC.Dialog.Close)
            if (closeButton) closeButton.implicitHeight = Math.max(closeButton.implicitHeight, 48, Kirigami.Units.gridUnit * 2.6)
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
