import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io

// One controller per plugin, even when Omarchy creates a bar on every screen.
Item {
    id: root
    property var views: []
    readonly property var first: views.length ? views[0] : null
    readonly property bool locked: !first || views.some(v => !v || !v.bar || v.bar.sessionLocked)
    readonly property bool panelOpen: views.some(v => v && v.opened)
    readonly property string launcher: decodeURIComponent(Qt.resolvedUrl("omarchy-freefall-plugin").toString().replace(/^file:\/\//, ""))
    property string phase: "idle"
    property string failure: ""
    property int elapsed: 0
    readonly property bool building: phase === "building"
    readonly property bool live: phase === "live"
    readonly property string triggerState: wake.status
    readonly property int micLevel: wake.level
    readonly property string micActivity: wake.activity || (wake.quietFrames >= 20 ? "noSignal" : "testHint")

    function attach(view) {
        if (views.indexOf(view) < 0) views = views.concat([view])
    }
    function detach(view) {
        views = views.filter(v => v && v !== view)
    }
    function close() {
        for (var view of views) if (view) view.close()
    }
    function show() {
        const monitor = Hyprland.focusedMonitor?.name
        var selected = views.find(v => v && v.QsWindow?.window?.screen?.name === monitor)
        if (!selected) selected = first
        if (selected && !locked) selected.opened = true
    }
    function start() {
        if (worker.running || phase !== "idle" || locked) return
        failure = ""
        elapsed = 0
        phase = "starting"
        close()
        // Quickshell delivers exited before updating the process running flag.
        Qt.callLater(launchWhenReleased)
    }
    function launchWhenReleased() {
        if (phase !== "starting" || worker.running || wake.running) return
        if (locked) { phase = "idle"; return }
        worker.command = [launcher, "--bar"]
        worker.running = true
    }
    function quickToggle() {
        if (building) show()
        else if (phase === "idle") start()
        else stop()
    }
    function stop() {
        if (building) return
        if (!worker.running) { phase = "idle"; return }
        phase = "stopping"
        worker.signal(15)
    }
    function clear() { if (live) worker.write("/clear\n") }
    function retryTrigger() { wake.reset() }
    function update(line) {
        if (phase === "starting" && line === "ready") phase = "live"
        if (phase === "starting" && line === "building") {
            phase = "building"
            show()
        }
    }

    Desktop { onToggle: root.quickToggle() }
    WakeListener {
        id: wake
        armed: !root.locked && root.phase === "idle" && !cooldown.running && !!root.first?.triggerEnabled
        testing: root.panelOpen
        phrase: root.first?.wakePhrase ?? "Okay Skydive"
        sensitivity: root.first?.sensitivity ?? "medium"
        onReleased: Qt.callLater(root.launchWhenReleased)
        onTriggered: {
            if (armed && !root.panelOpen && !root.locked && root.phase === "idle") root.start()
        }
    }
    Timer { id: cooldown; interval: 1600 }
    Process {
        id: worker
        stdinEnabled: true
        stdout: SplitParser { onRead: data => root.update(data) }
        stderr: SplitParser { onRead: data => {} }
        onExited: function(code, exitStatus) {
            if (root.building) {
                root.failure = code === 0 ? "" : "buildFailed"
                root.show()
            } else if (code !== 0 && root.phase !== "stopping") {
                root.failure = code === 73 ? "busy" : code === 74 ? "missing" : code === 77 ? "forbidden" : root.live ? "error" : "failed"
                root.show()
            }
            cooldown.restart()
            root.phase = "idle"
        }
    }
    Timer { interval: 1000; repeat: true; running: root.live; onTriggered: root.elapsed++ }
    Timer { interval: 25000; running: root.phase === "starting"; onTriggered: { root.failure = "failed"; root.stop(); root.show() } }
    Component.onDestruction: if (worker.running) worker.signal(15)
    IpcHandler {
        target: "omarchy-freefall-plugin"
        function clear(): void { root.clear() }
        function panel(): void { root.show() }
        function voice(): void { root.quickToggle() }
        function toggle(): void { if (root.panelOpen) root.close(); else root.show() }
        function close(): void { root.close() }
        function stop(): void { root.stop() }
        function path(): string { return root.launcher }
        function status(): string { return root.phase }
        function listener(): string { return root.triggerState }
    }
}
