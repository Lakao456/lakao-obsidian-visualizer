# Windows

A tray app around the same local server and page. It is PowerShell and Python only, so there is nothing to compile.

## Install

You need Python 3.8+ from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH") and git. In a PowerShell window, from the repository folder:

```
powershell -ExecutionPolicy Bypass -File platforms\windows\install.ps1 -Desktop -StartAtLogin
```

Leave out `-Desktop` or `-StartAtLogin` if you do not want them. Then open **Obsidian Visualizer** from the Start menu. The first start asks for your vault folder and writes `config.json`.

To try it without installing, double-click `platforms\windows\Obsidian Visualizer.cmd`.

If you would rather have Claude do all of this, give it [SETUP_WINDOWS.md](SETUP_WINDOWS.md). To have Claude update an install that is already there, and keep the changes made on that PC, give it [UPDATE_WINDOWS.md](UPDATE_WINDOWS.md).

## What you get

- A window without tabs or address bar (Edge or Chrome in app mode; the default browser if neither is installed).
- A tray icon near the clock. Left-click opens the window. Right-click: **Open**, **Refresh Now**, **Start at Login**, **Edit Settings**, **Quit**.
- The server runs hidden and is restarted if it stops. Timed sync, the Refresh button and the update prompt in the page work as everywhere else.

Settings stay in `config.json` in the repository root and the index in `data\`, the same as the browser route, so `docs/CONFIG.md` applies unchanged.

## Remove

```
powershell -ExecutionPolicy Bypass -File platforms\windows\install.ps1 -Uninstall
```

This deletes the shortcuts only. Delete the repository folder to remove everything else.

## Files

| File | What it does |
|---|---|
| `Visualizer.ps1` | The tray app. `-NoWindow` starts in the tray only; `-SelfTest` runs the checks the automated tests use |
| `install.ps1` | Draws the icon and makes the shortcuts. Nothing is copied: shortcuts point at this folder |
| `Obsidian Visualizer.cmd` | Double-click starter that needs no install |
| `make_icon.py` | Draws the icon into `build\visualizer.ico` |

## Without the tray app

The core works on its own, as on any platform:

```
python tools\serve.py --open
python tools\autostart.py install      # start at login, hidden, no tray icon
```

Use one start-at-login method, not both.

## Known gaps

- Tested on GitHub's Windows runners (server start, refresh, shortcut, stop, under Windows PowerShell 5.1 and PowerShell 7). The tray icon, the window and the vault picker have not been checked by a person on a real PC yet. Reports and fixes welcome: pull requests against `dev`.
- There is no native WebView2 window. The app-mode browser window is the stand-in.
- File creation dates come from the file system, which copying a vault can reset; `created:` in a note's frontmatter always wins.
- The script files must stay plain ASCII, because Windows PowerShell 5.1 misreads other characters.
