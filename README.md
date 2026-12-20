# Omarchy Freefall plugin

An Omarchy plugin that wraps [Freefall](https://github.com/colonelpanic8/freefall), Ivan Malison’s unofficial client for OpenAI Skydive. Start voice control from the bar, with a shortcut or with an optional local wake phrase. Replies type in over a soft white background and fade away.

## Install on Omarchy

Use a Codex account with Skydive access. If you haven’t signed in, run `omarchy agent account add codex`.

On stock Omarchy 4.6 with Hyprland, run the following commands. If you already have a working Rust toolchain through rustup, omit `rust`.

```sh
omarchy pkg add rust clang wtype
omarchy plugin add https://github.com/depletionmode/omarchy-freefall-plugin.git --enable
```

This is enough for the bar, **Super + D**, voice control and on-screen replies. Only the [optional wake phrase](#optional-wake-phrase) needs Vosk. The plugin uses Freefall’s Wayland helper on Hyprland, so you can leave `ydotool` and `/dev/uinput` alone.

<details>
<summary>Full dependency list for a customized Omarchy installation</summary>

If you’ve removed stock packages, use this in place of the first command.

```sh
omarchy pkg add base-devel git rust cmake pkgconf python curl jq cairo pango opus grim wtype libpulse clang libpipewire wayland libxkbcommon libxcb libglvnd mesa libdrm libx11 libxcursor libxi libxrandr libnotify
```

For the optional listener, also install `vosk-api json-c webrtc-audio-processing-1` with `omarchy pkg add`.

</details>

Enabling the plugin adds the parachute to the bar, registers **Super + D** if free and installs the Freefall launcher and `omarchy-freefall-plugin` command. No separate install script is needed.

**First start** downloads [Freefall v0.13.3](https://github.com/colonelpanic8/freefall/releases/tag/v0.13.3) at the [pinned commit](FREEFALL_REVISION), applies the Omarchy patch, then builds and tests three binaries in `~/.local/share/omarchy-freefall-plugin/bin`. Setup can take several minutes. **Start again once it finishes.** Setup itself doesn’t share your screen or mic.

## Use

- **Super + D** or **right-click** the parachute to start voice control or stop sharing.
- **Left-click** to open the panel. Freefall can click, type, open apps and draw on your screen.
- **Middle-click** to clear drawings.

Live sessions share your focused display and microphone with OpenAI for up to ten minutes and use account quota. Supervise live sessions. [Skydive’s safety checks](https://openai.com/index/meet-skydive/) run silently. Blocked actions and replies show a brief explanation when available.

## Optional wake phrase

**Off by default.** To start Freefall by voice, install [Vosk](https://archlinux.org/packages/extra/x86_64/vosk-api/) from the official Arch repository. You can do this before or after adding the plugin.

```sh
omarchy pkg add vosk-api
```

1. Open the parachute panel and enable **Voice trigger**. If you just installed Vosk, click **Retry voice trigger** if shown. First use downloads and verifies [Vosk Small English 0.15](https://alphacephei.com/vosk/models) (40 MB). A missing package or failed download only affects wake phrases.
2. **Keep the panel open to test.** Wait for **Testing locally**, say **Okay Skydive** on its own and pause. **Heard it!** confirms a match without starting a session. Enter 2–6 English words and press Enter to change the phrase. Try **High** for missed phrases or **Low** for accidental starts.
3. **Close the panel to arm the trigger.** Wait for the listening dot on the parachute. A fresh match starts voice control and sharing. Similar speech or audio from speakers can also trigger it.

The listener processes the default mic locally without saving audio. It pauses during sessions and while locked. If the meter stays flat, check your default input and mute switch.

**Upgrading from PocketSphinx?** Use the [update commands](#update-or-remove) and install `vosk-api` if you use wake phrases. Your saved phrase and sensitivity still apply. The plugin no longer uses the AUR package. If the old panel persists, finish any live session and run `omarchy restart shell` once.

## Update or remove

If you already have the plugin, these commands preserve your shortcut, wake phrase and sensitivity settings.

```sh
omarchy plugin update omarchy-freefall-plugin
omarchy-freefall-plugin --update
```

The second command builds the pinned Freefall revision ahead of time. If you skip it, the next start builds Freefall and you can start voice control once setup finishes. Use `omarchy-freefall-plugin --revision` to see the installed commit.

An older Linux client could pass `--probe` and still get **HTTP 403** when starting a session. Freefall v0.13.2 fixes the [Linux client identification issue](https://github.com/colonelpanic8/freefall/pull/74). The probe checks account and desktop support. It doesn’t start a Skydive session.

```sh
omarchy plugin remove omarchy-freefall-plugin
```

Disabling or removing the plugin releases its shortcut, stops the listener and removes its launcher links. The model and build cache remain in `~/.cache/omarchy-freefall-plugin`. Freefall binaries remain in `~/.local/share/omarchy-freefall-plugin`.
