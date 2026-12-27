# Windows

The core runs on Windows as it is, and the tests run on Windows for every change:

```
python tools\serve.py --open
python tools\autostart.py install      # start at login, hidden, via the Startup folder
```

## Not built yet: a native Windows wrapper

The Mac folder next to this one has a small native app: a window around the same page, a tray icon with Refresh and Quit, hourly sync, and a start-at-login switch. A Windows equivalent is welcome here. What it needs to do:

1. Show `web/index.html` in a WebView2 window (or simply run `tools/serve.py` hidden and open the default browser).
2. Run `tools/build_index.py --config <settings> --out <data folder>` at launch, on a timer and on request, and keep settings and index under `%APPDATA%\Obsidian Visualizer\`.
3. Tell the page about syncs the way the Mac app does: call `window.__sbgSyncing()` when a sync starts and `window.__sbgSynced({ok, at, msg})` when it ends. The page then decides whether to reload.
4. Offer a tray icon: Open, Refresh Now, Start at Login, Quit.

Keep everything in this folder, leave the core untouched, and open the pull request against `dev` (see `CONTRIBUTING.md`).

## Known gaps on Windows

- `tools/autostart.py` on Windows has been checked for what it writes, not on a real login.
- File creation dates come from the file system's creation time, which copying a vault can reset; `created:` in a note's frontmatter always wins.
