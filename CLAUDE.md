# Notes for Claude sessions working in this repository

This is the Localhost Obsidian Visualizer: a local, read-only viewer for a folder of Markdown notes. You are most likely here for one of three jobs.

| The person asks for | Do this |
|---|---|
| Setting it up for their vault | Follow `docs/SETUP_FOR_CLAUDE.md` step by step |
| A change to how *their* copy looks or behaves | Edit `config.json` (see `docs/CONFIG.md`) or add `custom/custom.css` / `custom/custom.js`. Do not edit tracked files |
| A fix or feature for everyone | Branch off `dev`, change the core, run `python3 tests/smoke_test.py`, open a pull request against `dev` (see `CONTRIBUTING.md`) |

## How it fits together

- `tools/build_index.py` reads the vault and writes `data/data.js` (titles, fields, links) and `data/text.js` (note text). Settings come from `config.json`.
- `tools/serve.py` serves `web/` and `data/` on `127.0.0.1`, re-runs the indexer on a timer and on the page's Refresh button, and checks for updates.
- `web/index.html` is the whole page: one file, three.js vendored under `web/vendor/`. It reads `window.VAULT` and `window.VAULT_TEXT`; group names, colours, views and labels come from `VAULT.cfg`, which the indexer fills from `config.json`.
- `tools/update.py` fast-forwards the clone to the newest commit on the person's channel (`release` = `main`, `dev` = `dev`).
- `tools/autostart.py` adds or removes start at login.
- `platforms/` holds optional platform-specific extras. The core must keep working without them.

## Rules that always apply

1. **The vault is read-only.** Never write, move, rename or delete anything inside the person's vault as part of working on this tool.
2. **Notes stay on the machine.** Never upload note content or the files in `data/`. Never commit or push `config.json`, `data/` or `custom/` (git ignores them; keep it that way).
3. **Personal changes stay out of tracked files.** `git status` should stay clean on a user's install, or the updater will refuse to run. If a wish cannot be met through `config.json` or `custom/`, say so and offer to make it a proper feature on a branch.
4. **Standard library only, Python 3.8+.** No pip installs. Paths in the index always use `/`, on every platform.
5. **Test before you say it works.** `python3 tests/smoke_test.py` must pass, and for page changes open the page and look at it.
6. **Say plainly that this is an early draft** when something is missing or rough; do not paper over it.

## Common requests

- "Update the visualizer": `python3 tools/update.py`, show what is new, then `python3 tools/update.py --apply` and restart the server. If it refuses because core files were edited, move those edits to `custom/` or a branch first; never discard someone's changes without asking.
- "Switch me to the dev build": set `"channel": "dev"` in `config.json`, then update.
- "It shows old notes": press Refresh in the page, or `python3 tools/build_index.py`. Check `data/last_sync.log` for the last sync result.
- "Stop it starting at login": `python3 tools/autostart.py remove`.
