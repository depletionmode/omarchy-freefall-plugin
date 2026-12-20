import QtQuick
import Quickshell

ShellRoot {
    id: root
    property int step: 0
    property int ticks: 0
    property int disabledAt: 0
    property bool sawInput: false
    property bool sawMiss: false
    Service {
        id: svc
        onMicActivityChanged: {
            if (micActivity === "speech" && micLevel === 67) root.sawInput = true
            if (micActivity === "miss") root.sawMiss = true
        }
    }
    QtObject {
        id: view
        property bool opened: true
        property bool triggerEnabled: false
        property string wakePhrase: "Hey Skydive"
        property string sensitivity: "low"
        property QtObject bar: QtObject { property bool sessionLocked: false }
        function close() { opened = false }
    }
    Component.onCompleted: svc.attach(view)
    Timer {
        interval: 25; repeat: true; running: true
        onTriggered: {
            root.ticks++
            if (root.ticks > 680 || (svc.failure && root.step !== 14)) {
                console.log("Failure", root.step, svc.phase, svc.triggerState, svc.failure)
                Qt.quit()
                return
            }
            switch (root.step) {
            case 0: // Off at launch. A hit with the panel open stays local.
                if (svc.triggerState !== "off" || svc.phase !== "idle") return
                view.triggerEnabled = true
                break
            case 1:
                if (svc.triggerState !== "heard" || svc.phase !== "idle") return
                if (!root.sawInput || !root.sawMiss || svc.micLevel) return
                view.opened = false
                break
            case 2: // A hit with the panel closed starts Control once.
                if (!svc.live || svc.triggerState !== "off") return
                svc.stop()
                break
            case 3: // The listener resumes, then a lock cancels an in-flight hit.
                if (svc.phase !== "idle" || svc.triggerState !== "listening") return
                view.bar.sessionLocked = true
                break
            case 4:
                if (svc.triggerState !== "off" || !svc.locked) return
                view.wakePhrase = "Hello Computer"
                view.sensitivity = "medium"
                view.bar.sessionLocked = false
                break
            case 5: // Manual start waits until the local mic has been released.
                if (svc.triggerState !== "listening") return
                svc.start()
                break
            case 6:
                if (!svc.live || svc.triggerState !== "off") return
                view.triggerEnabled = false
                svc.stop()
                break
            case 7:
                if (svc.phase !== "idle" || svc.triggerState !== "off") return
                view.wakePhrase = "Missing Package"
                view.opened = true
                view.triggerEnabled = true
                break
            case 8: // The optional dependency never gates a manual start.
                if (svc.triggerState !== "needsPackage" || svc.phase !== "idle") return
                svc.quickToggle()
                break
            case 9:
                if (!svc.live || svc.triggerState !== "off") return
                svc.stop()
                view.opened = true
                view.wakePhrase = "First Download"
                break
            case 10: // A failed model fetch can be retried from the panel.
                if (svc.triggerState !== "modelError" || svc.phase !== "idle") return
                svc.retryTrigger()
                break
            case 11: // Closing the panel must not cancel or duplicate a download.
                if (svc.triggerState !== "downloading") return
                view.opened = false
                break
            case 12:
                if (svc.triggerState !== "listening" || svc.phase !== "idle") return
                view.triggerEnabled = false
                root.disabledAt = root.ticks
                break
            case 13:
                if (svc.triggerState !== "off" || svc.phase !== "idle") return
                // Stay alive past the simulated match and verify it is discarded.
                if (root.ticks - root.disabledAt < 20) return
                svc.start()
                break
            case 14: // A rejected offer reopens the panel with a specific error.
                if (svc.phase !== "idle" || !view.opened || svc.failure !== "forbidden") return
                console.log("LIFECYCLE_OK")
                Qt.quit()
                return
            }
            root.step++
        }
    }
}
