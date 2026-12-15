# Omarchy Freefall plugin

An Omarchy plugin that wraps [Freefall](https://github.com/colonelpanic8/freefall), Ivan Malison’s unofficial client for OpenAI Skydive. Start voice control from the bar, with a shortcut or with an optional local wake phrase. Replies type in over a soft white background and fade away.

## Install on Omarchy

Use a Codex account with Skydive access. If you haven’t signed in, run `omarchy agent account add codex`.

On stock Omarchy 4.6 with Hyprland, run the following commands. Skip the second line if you don’t want the wake phrase. If you already have a working Rust toolchain through rustup, omit `rust`.

```sh
omarchy pkg add rust clang wtype
omarchy pkg aur add pocketsphinx
omarchy plugin add https://github.com/depletionmode/omarchy-freefall-plugin.git --enable
```

**Used the older install instructions?** Add `clang` and, for the voice trigger, [PocketSphinx](https://aur.archlinux.org/packages/pocketsphinx). [Update](#update-or-remove) an existing plugin. The plugin uses Freefall’s Wayland helper on Hyprland. You can leave an existing `ydotool` installation alone. No daemon, input group change or `/dev/uinput` permission change is needed.

<details>
<summary>Full dependency list for a customized Omarchy installation</summary>

If you’ve removed stock packages, use this in place of the first command.

```sh
omarchy pkg add base-devel git rust cmake pkgconf python curl jq cairo pango opus grim wtype libpulse clang libpipewire wayland libxkbcommon libxcb libglvnd mesa libdrm libx11 libxcursor libxi libxrandr libnotify
```

</details>

Enabling the plugin adds the parachute to the bar, registers **Super + D** if free and installs the Freefall launcher and `omarchy-freefall-plugin` command. No separate install script is needed.

**First start** downloads the [pinned Freefall revision](FREEFALL_REVISION), applies the Omarchy patch, then builds and tests three binaries in `~/.local/share/omarchy-freefall-plugin/bin`. Setup can take several minutes. **Start again once it finishes.** Setup itself doesn’t share your screen or mic.

## Use

- **Super + D** or **right-click** the parachute to start voice control or stop sharing.
- **Left-click** to open the panel. Freefall can click, type, open apps and draw on your screen.
- **Middle-click** to clear drawings.

Live sessions share your focused display and microphone with OpenAI for up to ten minutes and use account quota. Supervise live sessions. [Skydive’s safety checks](https://openai.com/index/meet-skydive/) run silently. Blocked actions and replies show a brief explanation when available.

## Voice trigger

**Off by default.** Turn on **Voice trigger** in the panel. The listener uses [PocketSphinx](https://github.com/cmusphinx/pocketsphinx) and the default microphone. It processes speech locally without saving audio, pauses during a session or while locked, and resumes when idle and unlocked.

1. **Keep the panel open to test.** Wait for **Testing locally**, say **Hey Skydive** on its own, then pause. **Heard it!** confirms a match without starting a session.
2. If the mic meter stays flat while you speak, check the default input, input volume and mute switch. If it moves but the phrase misses, try **Medium** or **High**. You can also enter two to six US English dictionary words, such as **Ok Skydive** or **Hello Computer**, and press Enter.
3. **Close the panel to arm the trigger.** Wait for the dot on the parachute, then say the phrase again. A new match starts voice control. Similar speech and audio from speakers can also trigger it, especially on High.

If the panel still shows “listening” without a mic meter after an update or reinstall, the shell may have kept the old panel in memory. Finish any live session, run `omarchy restart shell` once and reopen the panel. You should see **Testing locally** and **Mic input**.

## Update or remove

```sh
omarchy plugin update omarchy-freefall-plugin
omarchy-freefall-plugin --update
```

The second command builds the pinned Freefall revision ahead of time. Use `--revision` to see the installed commit or `--probe` to check desktop support and account access.

```sh
omarchy plugin remove omarchy-freefall-plugin
```

Disabling or removing the plugin releases its shortcut, stops the listener and removes its launcher links. Cached builds remain in `~/.cache/omarchy-freefall-plugin` and `~/.local/share/omarchy-freefall-plugin`.
