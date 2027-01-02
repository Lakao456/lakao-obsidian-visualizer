# Changelog

The newest section is shown in the page's update prompt.

## 0.5.2

- Codex shell steps: the program name is now shown only when it is one of a fixed list of common programs (git, curl, python and so on), read with proper shell quoting rules. Anything else is "Run a command". In 0.5.1 a quoted value with a space in front of the program could leave a piece of that value in the step's name.

## 0.5.1

- Privacy fix for Codex sessions: a shell step is now named plainly ("Run curl", "Read a file", "Search files") and the command line itself is never kept or shown, because a command can hold keys or passwords. 0.5.0 showed the command text in the Live feed.
- The live view's saved state (`.live.json` in the data folder) is now readable by your user only.

## 0.5.0

- Live view now also shows **Codex** sessions (the Codex CLI and the desktop app), beside the Claude Code ones. They get the same marker, tab, feed and Follow, with a small "Codex" tag on the tab and a tinted name. Files a Codex session reads, finds or patches light up the same way; its helper threads group under the thread that started them.
- Like the Claude side, this only reads the logs Codex already writes (`~/.codex/sessions`), costs no tokens and keeps tool names and file paths only. `"live_codex": false` in `config.json` leaves Codex out; `"codex_dir"` points at another folder.

## 0.4.4

- Live view: the session markers now sit on an orbit around the graph, evenly spaced, instead of in rows below it. The orbit grows when there are more sessions than fit, and the camera frames the graph and the orbit together.

## 0.4.3

- Live view with many sessions: the session markers sit in a grid below the graph, each in its own cell, instead of one crowded row. The grid is sized to the view and the camera frames it when it changes.
- Helper agents a session starts now get their own smaller marker on a ring around that session, tied to it by a faint line and named by their task. They share the session's tab. A finished agent leaves after a minute and a half, an idle one after ten minutes.
- Marker names are cut to the room there is on screen, so they no longer run into each other.

## 0.4.2

- The left column now has two tabs on every screen: **Search** and **Live**. The Live tab turns the live view on and shows its log; the Live button in the top bar and the floating panel on the right are gone, so nothing covers the graph. Going back to Search leaves the live view running; × turns it off.
- The view switcher (Map, Folders, Timeline, Galaxy 3D, Helix 3D) sits at the top centre.
- Daily notes start hidden. Tick **Daily notes** to see them, or set `"daily": {"show": true}` to start with them shown.
- `live_panel` from 0.4.1 is removed (it is ignored if set).

## 0.4.1

- Live panel moved into the left column on small screens.

## 0.4.0

- Live view, livelier: spinners on notes being read (blue, clockwise) and written (amber, anticlockwise), beams from each session, links that flash, and a marker per session.
- Files outside the vault that a session touches now show around its marker, and every step a session runs makes its marker pulse.
- A Demo button plays made-up sessions so you can see the live view in every layout.
- A session only counts as running while its conversation is moving.

## 0.3.0

- Live view: a Live button shows which notes your running Claude Code sessions read, write and find, with one tab per session. It reads the session logs on your machine, so it uses no tokens.

## 0.2.0

- Windows: a tray app with a Start menu shortcut, Refresh Now, Start at Login and Quit (`platforms/windows/`). New and only machine-tested so far.
- `platforms/windows/SETUP_WINDOWS.md`: a setup file to hand to Claude on a PC.

## 0.1.1

- Folders view: notes outside the search results stay visible as small dots.
- Outside folders: a folder holding a `.visualizer-ignore` file is left out. The sample vault has one, so its made-up dates no longer stretch the timeline when the repository sits inside a scanned folder.

## 0.1.0 — first draft

- Map, Folders and Timeline views, plus optional Galaxy 3D and Helix 3D.
- Search across every note with clickable filters: group, type, status, tag, folder.
- Note reader: links, text, outline map, timeline.
- Local server with a Refresh button and timed sync.
- Settings in `config.json`; personal styling and scripts in `custom/`.
- Update prompt in the page, with release and dev channels.
- Optional start at login on macOS, Windows and Linux; optional native Mac window.
