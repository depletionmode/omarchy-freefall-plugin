import QtQuick
import Quickshell.Io

// A single one-shot process for all monitors. A change to any input
// invalidates in-flight results, including a match just as the panel closes.
Item {
    id: root
    property bool armed: false
    property bool testing: false
    property string phrase: "Hey Skydive"
    property string sensitivity: "low"
    property string status: "off"
    property bool discarded: false
    property bool matched: false
    readonly property bool running: listener.running
    readonly property string program: decodeURIComponent(Qt.resolvedUrl("wake/listen").toString().replace(/^file:\/\//, ""))
    signal triggered()
    signal released()

    function reset() {
        retry.stop()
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
    onTestingChanged: reset()
    onPhraseChanged: reset()
    onSensitivityChanged: reset()
    Component.onDestruction: {
        discarded = true
        retry.stop()
        if (listener.running) listener.signal(15)
    }
    Timer {
        id: retry
        onTriggered: {
            if (!root.armed || listener.running) return
            root.matched = false
            root.discarded = false
            root.status = "preparing"
            listener.command = [root.program, root.sensitivity, root.phrase]
            listener.running = true
        }
    }
    Process {
        id: listener
        stdout: SplitParser {
            onRead: line => {
                if (root.discarded || !root.armed) return
                if (line === "listening") root.status = "listening"
                if (line === "match" && root.status === "listening") root.matched = true
            }
        }
        stderr: SplitParser { onRead: line => {} }
        onExited: function(code, exitStatus) {
            if (root.discarded || !root.armed) {
                Qt.callLater(root.reset)
                root.released()
                return
            }
            if (code === 0 && exitStatus === 0 && root.matched) {
                if (!root.testing) {
                    root.triggered()
                    return
                }
                root.status = "heard"
                retry.interval = 1300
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
