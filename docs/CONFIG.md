# Settings (`config.json`)

`config.json` sits in the repository root and is yours: git ignores it and updates never touch it. Only `vault` is required. The file is re-read on every sync, so most changes apply when you press Refresh; `port` needs a restart of the server.

| Setting | Default | Meaning |
|---|---|---|
| `vault` | *(required)* | The folder that holds your notes. `~` works |
| `title` | the vault folder's name | Name shown in the top bar |
| `views` | `["map", "folders", "timeline"]` | Which view tabs to show. Also available: `"galaxy"`, `"helix"` (3D) |
| `default_view` | `"map"` | The view the page opens on |
| `full_text` | `true` | `false` = titles and links only: no searching inside notes, no reader, and no note text in the index |
| `sync_minutes` | `60` | How often the server re-reads the vault. `0` = only when Refresh is pressed |
| `channel` | `"release"` | `"release"` = stable, `"dev"` = the testing build |
| `check_updates` | `true` | `false` stops the server contacting GitHub at all |
| `port` | `8765` | The page is served at `http://127.0.0.1:<port>/` |
| `data_dir` | `data/` in the repository | Where the index is written |
| `live` | `true` | The Live panel: which notes the Claude Code and Codex sessions on this machine read, write and find. `false` removes the Live tab and never reads the session logs |
| `live_dir` | `~/.claude/projects` | Where Claude Code keeps its session logs |
| `live_codex` | `true` | Also show Codex sessions (CLI and desktop app) in the Live panel |
| `codex_dir` | `~/.codex/sessions` | Where Codex keeps its session logs (`$CODEX_HOME/sessions` if that is set) |
| `ignore` | `[]` | Folders, relative to the vault, to leave out. Folders starting with `.` are always left out |

## Groups

A group is the main way notes are coloured and clustered: an area, a client, a top-level folder.

| Setting | Default | Meaning |
|---|---|---|
| `group_label` | `"Group"` | What a group is called in the page |
| `groups` | `[]` | Empty = the largest top-level folders become the groups. Otherwise a list of rules, see below |
| `group_field` | `"group"` | A frontmatter field that names a note's group directly; it wins over the folder rules |
| `group_aliases` | `{}` | Maps a value written in notes to a group name: `{"acme inc": "Acme"}` |

A rule is `{"name": "Work", "path": "Work", "color": "#5b9dff"}`. `path` is a folder relative to the vault; the longest matching path wins, so `Work/Clients/Acme` can be its own group inside `Work`. `color` is optional. A group with no `path` can still be reached through `group_field`. Notes that match nothing land in "Other". The order of the list is the order of the legend and of the Timeline lanes.

## Fields read from your notes

| Setting | Default | Meaning |
|---|---|---|
| `type_field` | `"type"` | Frontmatter field for the kind of note |
| `status_field` | `"status"` | Free-text status, sorted into: in progress, draft or in review, planning, on hold, done, archived |
| `tag_fields` | `["tags"]` | Frontmatter lists searched with `tag:` |
| `parent_field` | `"up"` | Field holding a `[[link]]` to the parent note. Notes without one hang off a note named like their folder |

`title`, `created` (or `date`) and `updated` (or `modified`) in the frontmatter are used when present; otherwise the file name and the file's own dates are used.

## Daily notes

```json
"daily": {"folders": ["Journal"], "types": ["daily"]}
```

Notes in these folders, with these types, or with a file name that is exactly a date (`2026-05-20.md`) count as daily notes. They have their own on/off switch in the page and pull less on the map. The switch starts off; add `"show": true` to start with them shown.

## Outside folders

```json
"outside_folders": [{"path": "~/Code", "group": "Work"}]
```

Markdown files that live outside the vault (READMEs, exported documents) are shown as hollow "ghost" notes, linked to the vault note that shares their folder's name. Folders that are not connected at the time are skipped, so paths on external drives can stay listed.

To leave one folder out of these scans, put an empty file named `.visualizer-ignore` in it. The repository's `sample-vault/` has one, because its notes carry made-up dates.

## Your own look and additions

- `custom/custom.css` is loaded after the page's own styles.
- `custom/custom.js` runs once the page is ready and can use `window.__graph`.

Both are picked up at the next sync after you add them.

## Example

```json
{
  "vault": "~/Documents/Notes",
  "title": "Notes",
  "group_label": "Area",
  "groups": [
    {"name": "Work", "path": "Work", "color": "#5b9dff"},
    {"name": "Acme", "path": "Work/Clients/Acme", "color": "#ffb347"},
    {"name": "Home", "path": "Personal"}
  ],
  "daily": {"folders": ["Journal"]},
  "ignore": ["Templates", "Attachments"],
  "views": ["map", "folders", "timeline", "galaxy"],
  "sync_minutes": 30
}
```
