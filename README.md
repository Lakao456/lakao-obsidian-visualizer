# Lakao Obsidian Visualizer

A search-first map of your Markdown notes that runs on your own machine. Point it at an Obsidian vault, or any folder of `.md` files, and it shows how the notes connect, lets you search all of them at once, and lets you read them, in the browser at `http://127.0.0.1:8765`.

> **This is an early first draft.** It works, it has rough edges, and more tools are on the way. It only ever reads your notes; it never changes them.

## What you get

- **Map**: notes pulled together by their links, coloured by group, type or status.
- **Folders**: every folder as a box sized by its note count, sub-folders nested inside.
- **Timeline**: notes by the day they were created.
- **Galaxy 3D** and **Helix 3D**: optional 3D views, off by default.
- **Search across every note**, with filters you can click together: `group:work status:active "exact phrase" -draft`.
- **A reader** for the selected note: its links, its text, an outline map and a timeline of the dates it mentions.
- **A Refresh button**, plus an automatic re-read of the vault every hour (your choice).
- **An update prompt** in the page when a newer version is published.

Nothing is uploaded. The index of your notes is written to a folder on your machine and served only to `127.0.0.1`.

## Set it up with Claude (recommended)

The package is meant to be set up by your own Claude session, around your own vault, instead of being a fixed app. In Claude Code (or any Claude that can run commands on your machine), paste the prompt in **[SETUP_PROMPT.md](SETUP_PROMPT.md)**. Claude asks whether to set things up automatically from your vault or to your preferences, asks a few short questions, writes your settings and starts the visualizer.

## Set it up by hand

You need Python 3.8 or newer (already on macOS; on Windows install it from python.org) and git.

```
git clone https://github.com/Lakao456/lakao-obsidian-visualizer.git
cd lakao-obsidian-visualizer
python3 tools/serve.py --open                      # after the next step
```

Before that last line, copy `config.example.json` to `config.json` and set `"vault"` to your vault's folder. On Windows use `python` in place of `python3`.

To try it without your own notes: `python3 tools/build_index.py --vault sample-vault`, then put `"vault": "sample-vault"` in `config.json` and start the server.

| Command | What it does |
|---|---|
| `python3 tools/serve.py --open` | Index the vault, serve the page, keep both fresh |
| `python3 tools/build_index.py` | Only rebuild the index |
| `python3 tools/inspect_vault.py <vault>` | Describe a vault, to help write its settings |
| `python3 tools/autostart.py install` | Start the server whenever you log in (`remove` undoes it) |
| `python3 tools/live.py` | Print what the running Claude Code and Codex sessions touched lately |
| `python3 tools/update.py` | Check for an update (`--apply` installs it) |

## Live view

If you use Claude Code or Codex on the same machine, the **Live** tab, next to Search in the left column, shows what its sessions are doing as it happens, in every view:

- each session is a marker below the graph, with one tab per session and a feed of what it read, wrote, found and ran;
- a note being read gets a blue spinner turning clockwise, a note being written an amber one turning anticlockwise, a note found by a search a violet ping; a beam runs from the session to the note and the note's links flash;
- files that are not notes in the graph (PDFs, code, Markdown written elsewhere) circle their session's marker, so a session that works outside the vault is still visible.

**Demo** in the Live panel plays made-up sessions, to see all of this without waiting for a real one.

It costs no tokens. Claude Code and Codex already keep a log of every session on disk; the visualizer reads those logs, and only while the Live panel is open. Nothing is added to any conversation, and it keeps tool names and file paths only, never what was said. Set `"live": false` in `config.json` to remove it.

## Settings

Everything personal lives in three places that git ignores and updates never touch:

- `config.json`: your vault, groups and colours, which views to show, how often to sync. See [docs/CONFIG.md](docs/CONFIG.md).
- `data/`: the index built from your notes.
- `custom/`: optional `custom.css` and `custom.js` for your own look and additions.

## Updates and channels

- **release** (the `main` branch): stable features. This is the default.
- **dev** (the `dev` branch): the testing playground. Things land here first and may break.

Set `"channel"` in `config.json`. The server checks its channel a few times a day; when there is something new the page shows an **Update available** button with what changed. Updating is a fast-forward `git pull`, and it refuses to run if you edited the core files by hand, so keep personal changes in `custom/` and `config.json`.

## Mac and Windows

The core (the page, the indexer, the local server) is plain Python and a browser, so the same code runs on macOS, Windows and Linux; every change is tested on all three. Platform extras live in `platforms/`:

- `platforms/mac/`: an optional native Mac window with a menu bar icon. Builds from source.
- `platforms/windows/`: a tray app for Windows with Start menu shortcut and start at login. PowerShell and Python only, nothing to compile. To have Claude set it up on a PC, give it `platforms/windows/SETUP_WINDOWS.md`; to update one later, `platforms/windows/UPDATE_WINDOWS.md`.

## Contributing

Work happens on `dev`; `main` only receives tested releases. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT. See [LICENSE](LICENSE).
