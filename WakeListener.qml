import QtQuick
import Quickshell.Io

// A single one-shot process for all monitors. A change to any input
// invalidates in-flight results, including a match just as the panel closes.
Item {
    id: root
    property bool armed: false
    property bool testing: false
    property string phrase: "Okay Skydive"
    property string sensitivity: "medium"
    property string status: "off"
    property int level: 0
    property int quietFrames: 0
    property string activity: ""
    property bool discarded: false
    property bool matched: false
    readonly property bool running: listener.running
    readonly property string program: decodeURIComponent(Qt.resolvedUrl("wake/listen").toString().replace(/^file:\/\//, ""))
    signal triggered()
    signal released()

    function reset() {
        retry.stop()
        clearActivity.stop()
        level = 0
        quietFrames = 0
        activity = ""
        status = armed ? "preparing" : "off"
        if (listener.running) {
            discarded = true
            listener.signal(15)
        } else if (armed) {
            retry.interval = 500
            retry.restart()
        }
    }
    onArmedChanged: reset()
    // Model preparation never opens the mic. Let it finish across panel
    // changes and start with the latest settings once the files are ready.
    onTestingChanged: if (!["downloading", "modelError", "needsPackage", "listenerError"].includes(status)) reset()
    onPhraseChanged: if (status !== "downloading") reset()
    onSensitivityChanged: if (status !== "downloading") reset()
    Component.onDestruction: {
        discarded = true
        retry.stop()
        if (listener.running) listener.signal(15)
    }
    Timer {
        id: clearActivity
        interval: 3500
        onTriggered: root.activity = ""
    }
    Timer {
        id: retry
        onTriggered: {
            if (!root.armed || listener.running) return
            root.matched = false
            root.discarded = false
            if (root.status === "downloading") {
                listener.command = [root.program, "--prepare"]
            } else {
                root.status = "preparing"
                listener.command = root.testing
                    ? [root.program, "--test", root.sensitivity, root.phrase]
                    : [root.program, root.sensitivity, root.phrase]
            }
            listener.running = true
        }
    }
    Process {
        id: listener
        stdout: SplitParser {
            onRead: line => {
                if (root.discarded || !root.armed || root.status === "downloading") return
                if (line === "listening") root.status = "listening"
                if (root.status !== "listening") return
                if (line === (root.testing ? "heard" : "match")) root.matched = true
                if (!root.testing) return
                if (/^level [0-9]{1,3}$/.test(line)) {
                    root.level = Math.min(100, Number(line.slice(6)))
                    root.quietFrames = root.level ? 0 : Math.min(20, root.quietFrames + 1)
                } else if (["speech", "continuous", "miss"].includes(line)) {
                    root.activity = line
                    clearActivity.stop()
                    if (line === "miss") clearActivity.restart()
                }
            }
        }
        stderr: SplitParser { onRead: line => {} }
        onExited: function(code, exitStatus) {
            if (root.discarded || !root.armed) {
                Qt.callLater(root.reset)
                root.released()
                return
            }
            root.level = 0
            root.activity = ""
            clearActivity.stop()
            if (root.status === "downloading") {
                if (code === 0 && exitStatus === 0) Qt.callLater(root.reset)
                else root.status = code === 20 ? "needsPackage" : "modelError"
                return
            }
            if (code === 24 && exitStatus === 0) {
                root.status = "downloading"
                retry.interval = 50
                retry.restart()
                return
            }
            if (code === 0 && exitStatus === 0 && root.matched) {
                if (!root.testing) {
                    root.triggered()
                    return
                }
                root.status = "heard"
                retry.interval = 2500
                retry.restart()
                return
            }
            root.status = code === 20 ? "needsPackage" : code === 21 ? "unknownPhrase" :
                          code === 23 ? "audioError" : "listenerError"
            if (code === 23) {
                retry.interval = 5000
                retry.restart()
            }
        }
    }
}
