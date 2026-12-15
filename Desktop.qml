import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io

Item {
    id: root
    signal toggle()
    readonly property string owner: Date.now().toString() + "-" + Math.random().toString(36).slice(2)
    readonly property string directory: decodeURIComponent(Qt.resolvedUrl(".").toString().replace(/^file:\/\//, "").replace(/\/$/, ""))

    GlobalShortcut {
        appid: "omarchy-freefall-plugin"
        name: "voice"
        description: "Toggle Freefall voice control"
        onPressed: root.toggle()
    }

    // GlobalShortcut names the action. Hyprland still needs a key for it.
    // Keep the handle so disabling this plugin can't remove a user's binding.
    function bindIfFree(text) {
        var keys
        try { keys = JSON.parse(text) } catch (e) { return }
        if (!Array.isArray(keys)) return
        var busy = keys.some(b => b.modmask === 64 &&
            (String(b.key).toUpperCase() === "D" || b.keycode === 40))
        var lua = "local owner = " + JSON.stringify(owner) + "; " +
            "local old = _G.omarchy_freefall_key; " +
            "if old and tostring(old.bind) ~= 'HL.Keybind(expired)' then old.owner = owner; " +
            "elseif " + (busy ? "false" : "true") + " then " +
            "local key = hl.bind('SUPER + D', hl.dsp.global('omarchy-freefall-plugin:voice'), " +
            "{description='Toggle Freefall voice control'}); " +
            "_G.omarchy_freefall_key = {owner=owner, bind=key}; end"
        Quickshell.execDetached(["hyprctl", "eval", lua])
    }
    Process {
        id: binds
        command: ["hyprctl", "binds", "-j"]
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: root.bindIfFree(text)
        }
    }
    Connections {
        target: Hyprland
        function onRawEvent(event) {
            if (event && event.name === "configreloaded") rebind.restart()
        }
    }
    Timer { id: rebind; interval: 200; onTriggered: binds.running = true }

    // Keep cleanup available even if plugin remove has already deleted the
    // checkout. Values are positional arguments, never interpolated into code.
    function links(install) {
        const script = `
set -eu
id=omarchy-freefall-plugin
owner=$XDG_RUNTIME_DIR/$id.links.owner
exec 9>"$XDG_RUNTIME_DIR/$id.links.lock"
flock 9
data=$(printenv XDG_DATA_HOME || true)
[[ -n "$data" ]] || data=$HOME/.local/share
mode=$3
if [[ $mode == enable ]]; then
    mkdir -p "$HOME/.local/bin" "$data/applications"
    printf '%s' "$2" >"$owner"
else
    [[ -f "$owner" && $(<"$owner") == "$2" ]] || exit 0
    unlink -- "$owner"
fi
manage_link() {
    if [[ $mode == enable ]]; then
        [[ -e "$2" || -L "$2" ]] || ln -sT -- "$1" "$2"
    elif [[ -L "$2" && $(readlink -- "$2") == "$1" ]]; then
        unlink -- "$2"
    fi
}
manage_link "$1/$id" "$HOME/.local/bin/$id"
manage_link "$1/$id.desktop" "$data/applications/$id.desktop"
`
        Quickshell.execDetached(["bash", "-c", script, "freefall-links", directory, owner, install ? "enable" : "disable"])
    }
    Component.onCompleted: {
        links(true)
        rebind.start()
    }
    Component.onDestruction: {
        links(false)
        var lua = "local key = _G.omarchy_freefall_key; if key and key.owner == " +
            JSON.stringify(owner) + " then _G.omarchy_freefall_key = nil; " +
            "pcall(function() key.bind:remove() end); end"
        Quickshell.execDetached(["hyprctl", "eval", lua])
    }
}
