# Omarchy Freefall plugin

An Omarchy plugin that wraps [Freefall](https://github.com/colonelpanic8/freefall), Ivan Malison’s unofficial client for OpenAI Skydive. Start a voice session from the bar, by shortcut or with an optional local wake phrase. Replies type in over a soft white background and fade away.

## Install

Use a Codex login with Skydive access. Install the dependencies you need, then add the plugin. The [PocketSphinx package](https://aur.archlinux.org/packages/pocketsphinx) is only needed for the voice trigger. If you already use rustup, omit `rust`.

```sh
omarchy pkg add base-devel git rust cmake pkgconf python curl cairo pango opus grim wtype ydotool libpulse clang libpipewire wayland libxkbcommon libxcb libglvnd mesa libdrm libx11 libxcursor libxi libxrandr libnotify
omarchy pkg aur add pocketsphinx
omarchy plugin add https://github.com/depletionmode/omarchy-freefall-plugin.git --enable
```

Enabling the plugin registers **Super + D** if free, the Freefall app launcher, and `omarchy-freefall-plugin` in `~/.local/bin`. No install script or edits to Hyprland files are needed.

The first start downloads the [tested Freefall revision](FREEFALL_REVISION), applies the Omarchy overlay patch, then builds and tests three Rust binaries in `~/.local/share/omarchy-freefall-plugin/bin`. Start again after setup. Voice control needs write access to `/dev/uinput`.

## Use

- **Super + D** or **right-click** the parachute to start voice control or stop sharing.
- **Left-click** to open the panel. Freefall can click, type, open apps and draw on your screen.
- **Middle-click** to clear drawings.

Live sessions share your focused display and microphone with OpenAI for up to ten minutes and use account quota. Supervise live sessions. [Skydive’s safety checks](https://openai.com/index/meet-skydive/) run silently. Blocked actions and replies show a brief explanation when available.

## Voice trigger

**Off by default.** Enable **Voice trigger** in the panel. Start with **Hey Skydive** and **Low** sensitivity. To change the phrase, enter two to six US English dictionary words and press Enter. Raise sensitivity if it misses you.

- **Panel open** — say the phrase on its own, then pause. “Heard it!” confirms a local match without starting a session.
- **Panel closed** — a match starts **voice control**. Similar speech or audio from a speaker can also trigger it.

The first activation compiles a small listener using the packaged [PocketSphinx](https://github.com/cmusphinx/pocketsphinx) library and English model. It processes audio locally without saving it, releases the microphone before a session or when locked, and resumes when idle and unlocked.

## Update or remove

```sh
omarchy plugin update omarchy-freefall-plugin
omarchy-freefall-plugin --update
```

The second command builds the plugin’s pinned Freefall revision ahead of time. Use `--revision` to see the installed commit or `--probe` to check account access.

```sh
omarchy plugin remove omarchy-freefall-plugin
```

Disabling or removing the plugin releases its shortcut, stops the listener and removes its launcher links. Cached builds remain in `~/.cache/omarchy-freefall-plugin` and `~/.local/share/omarchy-freefall-plugin`.
