import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons

BarWidget {
    id: root
    moduleName: "omarchy-freefall-plugin"
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight
    property bool opened: false
    readonly property var service: bar?.shell?.serviceFor?.(moduleName) ?? null
    property var attached: null
    onServiceChanged: {
        if (attached) attached.detach(root)
        attached = service
        if (service) service.attach(root)
    }
    Component.onDestruction: if (attached) attached.detach(root)
    readonly property string phase: service?.phase ?? "idle"
    readonly property string failure: service?.failure ?? ""
    readonly property bool building: phase === "building"
    readonly property int elapsed: service?.elapsed ?? 0
    readonly property bool triggerEnabled: setting("voiceTrigger", false) === true
    readonly property string wakePhrase: String(setting("wakePhrase", "Okay Skydive")).slice(0, 64)
    readonly property string sensitivity: ["low", "medium", "high"].includes(setting("sensitivity", "")) ? settings.sensitivity : "medium"
    readonly property string triggerState: service?.triggerState ?? "off"
    readonly property bool listening: triggerState === "listening"
    readonly property bool testing: listening || triggerState === "heard"
    readonly property bool setupError: ["needsPackage", "modelError", "listenerError"].includes(triggerState)
    readonly property bool configuring: setupError || triggerState === "downloading"
    readonly property bool triggerError: setupError || ["unknownPhrase", "audioError"].includes(triggerState)
    readonly property bool live: phase === "live"
    readonly property bool activeSession: live || phase === "starting" || phase === "stopping"
    readonly property string counter: String(Math.floor(elapsed / 60)).padStart(2, "0") + ":" + String(elapsed % 60).padStart(2, "0")
    readonly property color ink: Commons.Color.popups.text
    readonly property color tint: Commons.Color.accent
    Translations { id: tr; directory: Qt.resolvedUrl("i18n") }

    function close() { opened = false }
    function toggle() { opened = !opened }
    function save(options) {
        if (bar?.shell) bar.shell.updateEntryInline(moduleName, Object.assign({}, settings, options))
    }
    function savePhrase() {
        const value = phrase.text.trim().replace(/\s+/g, " ")
        if (value.length) save({wakePhrase: value})
        phrase.text = value || wakePhrase
        body.forceActiveFocus()
    }
    onOpenedChanged: if (!opened) phrase.text = wakePhrase
    onWakePhraseChanged: phrase.text = wakePhrase

    BarIconButton {
        id: button
        bar: root.bar
        anchors.fill: parent
        text: "󰲵"
        dimmed: !root.activeSession && !root.listening
        labelText: root.vertical ? "" : root.live ? "󰳽 󰍬 " + root.counter : root.building ? "…" : root.activeSession ? "󰍬 …" : ""
        active: root.activeSession
        Rectangle {
            visible: root.activeSession
            z: -1
            anchors.fill: parent
            anchors.margins: Style.space(2)
            radius: height / 2
            color: Commons.Color.urgent
            opacity: 0.13
        }
        Rectangle {
            visible: !root.activeSession && (root.listening || root.triggerError)
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Style.space(3)
            width: Style.space(5)
            height: width
            radius: width / 2
            color: root.triggerError ? Commons.Color.urgent : Commons.Color.accent
        }
        tooltipText: tr.t(root.activeSession ? "live" : root.triggerError ? "triggerIssue" : root.listening ? "triggerTip" : "open")
        onPressed: function(mouseButton) {
            if (mouseButton === Qt.RightButton) root.service?.quickToggle()
            else if (mouseButton === Qt.MiddleButton && root.live) root.service?.clear()
            else root.toggle()
        }
    }

    component Label: Text {
        textFormat: Text.PlainText
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        color: root.ink
        wrapMode: Text.WordWrap
    }
    KeyboardPanel {
        id: panel
        anchorItem: button
        owner: root
        bar: root.bar
        open: root.opened
        focusTarget: body
        contentWidth: panel.fittedContentWidth(Style.space(384))
        contentHeight: panel.fittedContentHeight(body.implicitHeight)
        ColumnLayout {
            id: body
            width: parent.width
            spacing: Style.space(12)
            Keys.onEscapePressed: root.close()
            RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(9)
                Label { text: "󰲴"; font.pixelSize: Style.space(23); color: root.tint }
                Label { text: "Freefall"; font.bold: true; font.pixelSize: Style.space(19); Layout.fillWidth: true }
                Rectangle { width: Style.space(7); height: width; radius: width/2; color: root.activeSession || root.triggerError ? Commons.Color.urgent : root.testing ? Commons.Color.accent : Commons.Color.muted }
                Label { text: root.live ? root.counter : tr.t(root.testing ? "testing" : root.setupError ? "setupNeeded" : root.phase); font.pixelSize: Style.font.bodySmall }
            }
            Rectangle {
                visible: root.phase === "idle"
                Layout.fillWidth: true
                height: 1
                opacity: 0.25
                color: root.ink
            }
            RowLayout {
                visible: root.phase === "idle"
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Style.space(2)
                    Label { text: tr.t("trigger"); font.bold: true; Layout.fillWidth: true }
                    Label {
                        visible: !root.triggerEnabled
                        text: tr.t("triggerOff")
                        Layout.fillWidth: true
                        font.pixelSize: Style.font.bodySmall
                        opacity: 0.75
                    }
                }
                ToggleSwitch {
                    checked: root.triggerEnabled
                    activeFocusOnTab: true
                    hasCursor: activeFocus
                    Keys.onSpacePressed: toggled()
                    Keys.onReturnPressed: toggled()
                    onToggled: root.save({ voiceTrigger: !root.triggerEnabled })
                }
            }
            ColumnLayout {
                visible: root.phase === "idle" && root.triggerEnabled
                Layout.fillWidth: true
                spacing: Style.space(8)
                RowLayout {
                    visible: !root.configuring
                    Layout.fillWidth: true
                    Label { text: tr.t("phrase"); font.pixelSize: Style.font.bodySmall; Layout.preferredWidth: sensitivityLabel.implicitWidth }
                    TextField {
                        id: phrase
                        Layout.fillWidth: true
                        Layout.minimumWidth: Style.space(86)
                        maximumLength: 64
                        text: root.wakePhrase
                        onAccepted: root.savePhrase()
                    }
                    Button {
                        visible: phrase.text !== root.wakePhrase
                        text: tr.t("save")
                        enabled: !!phrase.text.trim()
                        focusable: true
                        bordered: true
                        onClicked: root.savePhrase()
                    }
                }
                RowLayout {
                    visible: !root.configuring
                    Layout.fillWidth: true
                    spacing: Style.space(4)
                    Label { id: sensitivityLabel; text: tr.t("sensitivity"); font.pixelSize: Style.font.bodySmall }
                    Repeater {
                        model: ["low", "medium", "high"]
                        Button {
                            required property string modelData
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            text: tr.t(modelData)
                            selected: root.sensitivity === modelData
                            bordered: true
                            focusable: true
                            onClicked: root.save({sensitivity: modelData})
                        }
                    }
                }
                RowLayout {
                    visible: !root.triggerError && !root.configuring
                    Layout.fillWidth: true
                    spacing: Style.space(8)
                    Label {
                        text: "󰍬 " + tr.t("micInput")
                        font.pixelSize: Style.font.bodySmall
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: Style.space(6)
                        radius: height / 2
                        color: Qt.rgba(root.ink.r, root.ink.g, root.ink.b, 0.14)
                        Rectangle {
                            height: parent.height
                            width: parent.width * (root.service?.micLevel ?? 0) / 100
                            radius: height / 2
                            color: root.tint
                            Behavior on width { NumberAnimation { duration: Style.duration(95); easing.type: Easing.OutCubic } }
                        }
                    }
                }
                Label {
                    Layout.fillWidth: true
                    font.pixelSize: Style.font.bodySmall
                    lineHeight: 1.18
                    Layout.minimumHeight: root.triggerError ? 0 : Math.ceil(font.pixelSize * 3)
                    verticalAlignment: Text.AlignVCenter
                    color: root.triggerError ? Commons.Color.urgent : root.triggerState === "heard" ? root.tint : root.ink
                    font.bold: root.triggerState === "heard"
                    text: tr.t(root.triggerState === "off" ? "paused" : root.listening ? root.service.micActivity : root.triggerState)
                }
                Button {
                    visible: root.setupError
                    text: tr.t("retry")
                    bordered: true
                    focusable: true
                    onClicked: root.service?.retryTrigger()
                }
                Label {
                    visible: !root.triggerError && !root.configuring
                    Layout.fillWidth: true
                    font.pixelSize: Style.font.bodySmall
                    opacity: 0.78
                    text: tr.t("armedHint")
                }
            }
            RowLayout {
                visible: root.activeSession
                Layout.fillWidth: true
                Label { text: tr.t("sharing"); color: Commons.Color.urgent; Layout.fillWidth: true }
                Label { text: tr.t("micOn") }
            }
            Label {
                Layout.fillWidth: true
                font.pixelSize: Style.font.bodySmall
                lineHeight: 1.18
                opacity: root.failure ? 1 : 0.78
                color: root.failure ? Commons.Color.urgent : root.ink
                text: tr.t(root.failure || (root.building ? "buildHint" : root.activeSession ? "end" : "privacy"))
            }
            RowLayout {
                Layout.fillWidth: true
                Button {
                    visible: root.live
                    text: tr.t("clear")
                    iconText: "󰇾"
                    focusable: true; bordered: true
                    onClicked: root.service?.clear()
                }
                Button {
                    Layout.fillWidth: true
                    text: tr.t(root.building ? "building" : root.activeSession ? (root.live ? "stop" : "cancel") : "start")
                    iconText: root.activeSession ? "󰙧" : "󰲴"
                    enabled: !!root.service && !root.building && root.phase !== "stopping"
                    foreground: Commons.Color.background
                    color: Qt.rgba(base.r, base.g, base.b, hot ? 0.90 : 1)
                    readonly property color base: root.activeSession ? Commons.Color.urgent : root.tint
                    focusable: true
                    onClicked: { if (root.activeSession) root.service?.stop(); else root.service?.start() }
                }
            }
        }
    }
}
