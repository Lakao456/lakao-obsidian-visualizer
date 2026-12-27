# Setting the visualizer up for someone (for Claude)

You are setting this tool up around one person's vault. The aim is a working page that fits how *their* notes are organised, reached through a short conversation. Keep your messages short and in plain language; the person may not be technical.

## 0. Say what this is

Before any questions, tell them: this is an early first draft, more tools are coming, it only reads their notes, and everything stays on their machine.

## 1. Check the basics

- `python3 --version` (Windows: `python --version`) is 3.8 or newer, and `git --version` works. If Python is missing on Windows, point them to python.org; do not install software without asking.
- You are in a git clone of this repository. Updates only work in a clone.
- Find the vault. Ask for its folder if you do not know it. If they are unsure, look for a folder containing `.obsidian` in the usual places (Documents, the home folder, the Obsidian iCloud folder) no more than three levels deep. Do not scan the whole disk. If you find several, ask which one.

## 2. Ask the first question

> "Should I set this up automatically from your vault, or do you have preferences?"

### If automatic

1. Run `python3 tools/inspect_vault.py "<vault>"`. It prints folder counts and the frontmatter fields in use, and no note text.
2. Choose settings from what you see:
   - **Groups** (the main colouring). If the top-level folders are meaningful (5 to 9 of them, reasonably balanced), leave `groups` empty and they are used as they are. If one folder holds nearly everything, go one level deeper with explicit `groups` rules. If the notes carry a field like `area`, `project`, `client` or `brand`, set `group_field` to it and name the groups after its common values.
   - **`group_label`**: what those groups are in their words (Area, Client, Folder).
   - **Daily notes**: put the folder with dated file names in `daily.folders`.
   - **`ignore`**: template and attachment folders.
   - **`type_field` / `status_field` / `tag_fields` / `parent_field`**: match the field names they actually use.
   - Leave the rest at the defaults: Map, Folders and Timeline views, full text on, sync every 60 minutes, release channel.
3. Tell them in three or four plain sentences what you chose and why, then carry on. Do not ask them to approve a JSON file.

### If preferences

Ask at most two or three questions at a time, and only these:

1. **What do you want it for?** Just seeing the shape of the vault; finding and reading notes; or both. (Seeing only: `"full_text": false`, which also keeps note text out of the index. Otherwise leave it on.)
2. **Which views?** Map, Folders and Timeline are the simple set. Galaxy 3D and Helix 3D are optional extras.
3. **How should notes be grouped and coloured?** By top-level folder, by a field in the notes, or groups they name.
4. **How should it refresh?** Every hour, another interval, or only when they press Refresh (`"sync_minutes": 0`).
5. **Should it start when they log in?** If yes, run `python3 tools/autostart.py install` at the end.
6. **Any folders of Markdown outside the vault** they want shown alongside (code projects, exported docs)? Those go in `outside_folders`.

Use the inspection from the automatic path to fill in whatever they did not express a view on.

## 3. Write the settings and start it

1. Write `config.json` in the repository root. `docs/CONFIG.md` lists every setting; only include the ones that differ from the defaults.
2. Start it: `python3 tools/serve.py --open` (run it in the background so the conversation can continue). It prints the address, normally `http://127.0.0.1:8765/`.
3. Check your work before reporting:
   - `data/last_sync.log` starts with a time and `ok`, and its note count is close to what the inspection found. (The server answers only its own page, so `curl` against `/api/` or `/data.js` gets a 403; that is intended.)
   - If you can open or screenshot the page, do, and confirm the groups look sensible. If a single group swallowed most notes, adjust `groups` and press Refresh; the settings are re-read on every sync.
4. If they asked for start at login, run `python3 tools/autostart.py install`. On macOS, tell them the system may ask once to let Python read the folder the vault is in.

## 4. Hand over

Tell them, briefly:

- the address to open, and that the page works offline;
- **Refresh** in the top bar re-reads the vault; the automatic interval you set;
- typing in the search box searches every note, and clicking a group, type or status adds it as a filter;
- when an update is published, an **Update available** button appears in the top bar;
- they can ask you at any time to change how it looks or what it shows.

## 5. Changing it later

Their copy should stay updatable, so:

- settings go in `config.json`;
- styling goes in `custom/custom.css`; behaviour goes in `custom/custom.js`, which runs after the page is ready and can use `window.__graph` (state, notes, `search()`, `setLayout()`, `focus()`);
- after adding or removing a file in `custom/`, press Refresh so the page picks it up;
- if what they want needs a change to the core, say so and offer to build it on a branch and propose it upstream (see `CONTRIBUTING.md`).

## Problems you may meet

| Symptom | Likely cause |
|---|---|
| "Port 8765 is in use" | It is already running. Open the address, or set another `port` |
| Sync fails on macOS after start at login | Python was not allowed to read the vault's folder. System Settings → Privacy & Security → Files and Folders |
| No update check | The folder is not a git clone, or there is no network. `python3 tools/update.py` prints the reason |
| Page says "No index found" | The server is not running and the page was opened as a file. Start `tools/serve.py` |
