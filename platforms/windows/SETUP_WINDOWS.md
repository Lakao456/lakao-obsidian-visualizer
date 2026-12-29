# Windows setup (for Claude)

Give this file to a Claude session that can run commands on the Windows PC, or paste the box below into it.

```
Set up the Lakao Obsidian Visualizer on this Windows PC.

Repository: https://github.com/Lakao456/lakao-obsidian-visualizer

Clone it if it is not here yet (ask me where if there is no obvious place for code),
then read platforms/windows/SETUP_WINDOWS.md in it and follow the steps exactly.
Never change anything inside my vault, and never send my notes anywhere.
```

---

The rest of this file is for you, Claude. Keep your messages short and plain; the person may not be technical.

## 1. Say what this is

Tell them first: this is an early first draft, more tools are coming, it only reads their notes, and everything stays on this PC.

## 2. Check the basics

Run these in PowerShell:

```
git --version
py -3 --version
python --version
```

- You need git and Python 3.8 or newer. `py -3` or `python` may work; one is enough.
- If `python` opens the Microsoft Store or prints nothing, that is a placeholder, not Python. Point them to https://www.python.org/downloads/ and ask them to tick "Add python.exe to PATH". Do not install software without asking.
- Work in a git clone of the repository. Updates only work in a clone. Avoid cloning into a OneDrive-synced folder; `C:\Users\<name>\Developer` or similar is fine.

## 3. Find the vault

Ask for the vault folder if you do not know it. If they are unsure, look for a folder containing `.obsidian` in Documents, the user folder and OneDrive, no more than three levels deep. Do not scan whole drives. If you find several, ask which one.

## 4. Choose the settings

Follow sections 2 and 3.1 of `docs/SETUP_FOR_CLAUDE.md` (the "automatic or preferences" question, `tools\inspect_vault.py`, then writing `config.json` in the repository root). On Windows:

- use `python` (or `py -3`) where that file says `python3`;
- write paths in `config.json` with forward slashes or doubled backslashes: `"vault": "C:/Users/me/Documents/My Vault"`;
- save `config.json` as UTF-8 **without** a byte-order mark. In Windows PowerShell 5.1, `Set-Content -Encoding UTF8` and `Out-File` add one and the tool then fails to read the file. Write the file with your own file tool, or with `[IO.File]::WriteAllText($path, $json, (New-Object Text.UTF8Encoding($false)))`.

If they already use this tool on another computer, ask whether they want the same settings: they can paste that machine's `config.json` and you only change the paths.

## 5. Install and start

```
powershell -ExecutionPolicy Bypass -File platforms\windows\install.ps1 -Desktop -StartAtLogin
```

Leave out `-Desktop` or `-StartAtLogin` if they said no to those. Then start it, detached so your session carries on:

```
Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','platforms\windows\Visualizer.ps1'
```

A window opens and a tray icon appears near the clock (it may be behind the `^` arrow).

## 6. Check your work

- `data\last_sync.log` starts with a time and `ok`, and the note count is close to what the inspection found. The server answers only its own page, so `curl` or `Invoke-WebRequest` against `/api/` or `/data.js` returns 403; that is intended.
- `Invoke-WebRequest http://127.0.0.1:8765/ -UseBasicParsing` returns status 200.
- For a full check without touching their set-up, stop the app from the tray (Quit) and run
  `powershell -ExecutionPolicy Bypass -File platforms\windows\Visualizer.ps1 -SelfTest`; it must end with "All Windows checks passed." Start the app again afterwards.
- If you can screenshot the window, confirm the groups look sensible. If one group swallowed most notes, adjust `groups` in `config.json` and use Refresh Now.

## 7. Hand over

Tell them, briefly:

- **Obsidian Visualizer** is in the Start menu; the tray icon near the clock opens it, and its right-click menu has Refresh Now, Start at Login and Quit;
- the page re-reads the vault on the interval you set, and when they press Refresh;
- typing in the search box searches every note; clicking a group, type or status adds it as a filter;
- when an update is published, an **Update available** button appears in the page;
- they can ask you at any time to change how it looks or what it shows (`config.json`, and `custom\custom.css` / `custom\custom.js`; never the tracked files).

## Problems you may meet

| Symptom | Likely cause |
|---|---|
| "Running scripts is disabled on this system" | Start the script with `powershell -ExecutionPolicy Bypass -File ...` as shown above |
| The app says it could not start | Wrong vault path or broken `config.json` (often the byte-order mark). Run `python tools\serve.py` in a terminal to read the error |
| "Port 8765 is in use" | It is already running, or another program has the port. Set another `"port"` in `config.json` |
| No tray icon | Look behind the `^` arrow near the clock; Windows hides new icons there |
| Windows SmartScreen or antivirus questions the script | It is a plain-text script from the repository they chose to install; let them decide, do not bypass security software |
| Two copies start at login | Both `install.ps1 -StartAtLogin` and `tools\autostart.py install` were used. Remove one: `python tools\autostart.py remove` |
| Anything in the tray app misbehaves | The tray app is new and only machine-tested. Fall back to `python tools\serve.py --open`, and tell them what failed so it can be reported |
