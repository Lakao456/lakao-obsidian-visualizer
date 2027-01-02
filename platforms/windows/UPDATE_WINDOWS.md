# Updating on Windows (for Claude)

You are a Claude Code session on a Windows PC that already runs Obsidian Visualizer from a git clone of this repository. Your job: bring that install up to the newest version, keep every change the owner made on this PC, and confirm it works. Nothing is compiled on Windows; the tray app is a PowerShell script that runs from the clone, so "rebuilding" means updating the clone, redrawing the icon and shortcuts, and restarting the tray app.

Use `python` (or `py -3`) where this file says `python`. Run everything from the repository folder.

## 1. Find the install and its state

1. Find the clone. If the owner did not say where it is, read the target of the Start Menu shortcut "Obsidian Visualizer" (`%APPDATA%\Microsoft\Windows\Start Menu\Programs`); it points at `platforms\windows\` inside the clone.
2. Run:
   ```
   git status --short
   git rev-parse --abbrev-ref HEAD
   type VERSION
   python tools\update.py
   ```
3. Note the branch (`main` or `dev`), the installed version and what `update.py` reports.

## 2. Keep the PC's own changes

An earlier session may have changed this install for the owner, for example to show only one part of the vault. Find out how that was done before you change anything.

- **Only `config.json`, `data\` or `custom\` differ** (they are never listed by `git status`): nothing to do. They survive every update.
- **A tracked file is listed as modified** (for example `web\index.html` or `tools\build_index.py`): the update will refuse to run. Do this:
  1. Save the change: `git diff > "%USERPROFILE%\visualizer-local-changes.patch"`.
  2. Read the diff and work out what it achieves.
  3. Move it to where updates never touch it:
     - Showing only one part of the vault: set `"vault"` in `config.json` to that folder (for example `...\My Vault\Work\ClientA`), or keep the whole vault and list the other top-level folders in `"ignore"`. See `docs\CONFIG.md`.
     - Styling: `custom\custom.css`. Behaviour: `custom\custom.js` (it can use `window.__graph`).
  4. Put the tracked file back: `git checkout -- <file>`.
  5. If the change cannot be expressed in `config.json` or `custom\`, stop and tell the owner what it does and why it does not fit. Do not update over it.
- **New untracked files of the owner's** inside the clone: leave them.

Never run `git reset --hard`, `git clean` or `git stash drop` here.

## 3. Update

1. Quit the tray app: right-click its icon in the notification area, then **Quit**. If you cannot reach it, stop the `python` process running `tools\serve.py` from this folder and the `powershell` process running `Visualizer.ps1`.
2. `python tools\update.py --apply`
3. `type VERSION` should now show the version `update.py` announced.
4. If the update is refused, read the message: it names the file in the way. Go back to step 2 of the section above.

## 4. Refresh the Windows parts

1. Redraw the icon and shortcuts (keeps the owner's choices; add `-Desktop` or `-StartAtLogin` only if those shortcuts existed before):
   ```
   powershell -ExecutionPolicy Bypass -File platforms\windows\install.ps1
   ```
2. Check the tray app on this machine:
   ```
   powershell -ExecutionPolicy Bypass -File platforms\windows\Visualizer.ps1 -SelfTest
   ```
   Exit code 0 and no `FAIL` line means Python was found, the server answered, a refresh worked and it stopped cleanly.
3. `python tests\smoke_test.py` should end with "All ... checks passed."

## 5. Start it and look

1. Start it from the Start Menu shortcut (or `platforms\windows\Obsidian Visualizer.cmd`).
2. In the window, check:
   - the version at the top left matches `VERSION`;
   - only the notes the owner wants on this PC are shown, with a sensible note count;
   - the view switcher (Map, Folders, Timeline, ...) is at the top centre;
   - the left column has two tabs, **Search** and **Live**;
   - the **Daily notes** box at the bottom right is unticked (tick it to see them);
   - **Live** tab, then **Demo**: session markers appear on an orbit around the graph, each with its name, some with smaller agent markers around them. One demo session carries a **Codex** tag on its tab and a tinted name;
   - if Codex is installed on this PC (`%USERPROFILE%\.codex\sessions` exists) and a Codex session ran in the last hour, it is listed beside the Claude Code ones. Its shell steps read "Run git", "Read a file" or "Run a command", never the command text. If a command line shows in the feed, the update did not install: check `VERSION` is 0.5.2 or later.
3. If the page still shows the old layout, press Ctrl+F5 once, or quit and reopen the tray app.

## 6. Report to the owner

Say, in plain words:
- the version before and after;
- what local changes you found, and whether you moved them into `config.json` or `custom\`;
- what you checked and whether each check passed (self-test, smoke test, the window);
- anything that failed, with the exact message.

If the owner keeps a log of this tool in their vault, add a line there. The tray app has had little testing on real PCs, so report what you see in it as well.

## What changed since 0.2.0

See `CHANGELOG.md`. In short: the live view (0.3.0, reworked in 0.4.0), Search and Live tabs in the left column, view switcher at the top centre, daily notes hidden by default (0.4.2), helper agents grouped under their session (0.4.3), session markers on an orbit around the graph (0.4.4), Codex sessions in the live view (0.5.0; 0.5.1 and 0.5.2 make sure a Codex command line is never kept or shown). Settings: `"live": false` removes the live view; `"live_codex": false` leaves Codex out; `"daily": {"show": true}` starts with daily notes shown.
