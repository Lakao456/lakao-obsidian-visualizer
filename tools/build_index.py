#!/usr/bin/env python3
"""Read a Markdown vault and write the index the page (web/index.html) loads.

Two files are written to the data folder:
  data.js  titles, frontmatter fields and links (small, loads first)
  text.js  the full text of every note, for search and the reader (large)
Both stay on this machine. Nothing is sent anywhere.

    python3 tools/build_index.py                      # uses config.json in the repo root
    python3 tools/build_index.py --vault ~/MyVault    # no config needed, all defaults
    python3 tools/build_index.py --config my.json --out /some/folder

Only the Python standard library is used, and the code runs on Python 3.8+,
so it works with the Python that ships with macOS and on Windows.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"node_modules", "site-packages", "venv", "__pycache__", "Library", "dist", "build"}
SKIP_MARKER = ".visualizer-ignore"   # an outside folder holding this file is left out (the sample vault has one: its dates are made up)
GENERIC = {"readme", "changelog", "license", "claude", "notes", "index", "todo", "skill", "agents", "contributing"}
MAX_OUTSIDE = 3000          # safety cap on files from outside folders
MAX_FILE = 600_000          # bytes; bigger .md files are skipped
MAX_AUTO_GROUPS = 9
EPOCH = dt.date(1970, 1, 1)
ALL_VIEWS = ["map", "folders", "timeline", "galaxy", "helix"]

DEFAULTS = {
    "vault": "",
    "title": "",                    # shown in the top bar; default is the vault folder's name
    "data_dir": "",                 # where data.js and text.js go; default is <repo>/data
    "port": 8765,
    "sync_minutes": 60,             # 0 = only when the Refresh button is pressed
    "channel": "release",           # release (main branch) or dev
    "check_updates": True,
    "views": ["map", "folders", "timeline"],
    "default_view": "map",
    "full_text": True,              # False = titles and links only: no search inside notes, no reader
    "group_label": "Group",         # what a group is called in the page: Area, Client, Brand, Folder...
    "group_field": "group",         # a frontmatter field that names the group directly
    "group_aliases": {},            # {"value written in a note": "Group name"}
    "groups": [],                   # [{"name": "Work", "path": "Work", "color": "#5b9dff"}]; empty = top-level folders
    "tag_fields": ["tags"],         # frontmatter fields searched with tag:
    "type_field": "type",
    "status_field": "status",
    "parent_field": "up",           # frontmatter field holding a [[link]] to the parent note
    "daily": {"folders": ["Daily", "Daily Notes", "Journal", "Calendar"],
              "types": ["daily", "daily-note", "daily-log", "daily-brief", "daily-report", "journal"]},
    "ignore": [],                   # folders (relative to the vault) to leave out
    "outside_folders": [],          # [{"path": "~/Code", "group": "Work"}]: .md files outside the vault
    "live": True,                   # the Live panel: which notes running Claude Code sessions touch (reads their logs, no tokens)
    "live_dir": "",                 # where Claude Code keeps its session logs; empty = ~/.claude/projects
    "live_codex": True,             # also show Codex sessions (the CLI and the desktop app) in the Live panel
    "codex_dir": "",                # where Codex keeps its session logs; empty = ~/.codex/sessions
}

# First match wins, so the order is the priority.
STATUS_BUCKETS = [
    ("archived", r"archiv|superseded|deprecated|obsolete|retired"),
    ("hold", r"hold|paused|blocked|parked|stalled"),
    ("review", r"draft|review|await|pending|needs"),
    ("active", r"progress|active|ongoing|wip|running|building|testing|doing|reading"),
    ("done", r"deliver|done|complete|shipped|final|finish|closed|built|live|adopted|installed|ready"),
    ("planning", r"plan|scop|concept|discover|research|idea|not tested|todo|to do|queued|backlog|try"),
]


def load_config(path=None, vault=None):
    """Defaults, overlaid with the config file (if there is one), overlaid with --vault."""
    cfg = json.loads(json.dumps(DEFAULTS))
    path = path or os.path.join(ROOT, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            user = json.load(fh)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    if vault:
        cfg["vault"] = vault
    if not cfg["vault"]:
        raise SystemExit("No vault set. Copy config.example.json to config.json and set \"vault\", "
                         "or run with --vault /path/to/vault.")
    # A relative vault path is relative to the config file, not to wherever the command was started.
    cfg["vault"] = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(path)), os.path.expanduser(cfg["vault"])))
    if not os.path.isdir(cfg["vault"]):
        raise SystemExit("Vault folder not found: " + cfg["vault"])
    cfg["data_dir"] = os.path.abspath(os.path.expanduser(cfg["data_dir"])) if cfg["data_dir"] else os.path.join(ROOT, "data")
    cfg["views"] = [v for v in cfg["views"] if v in ALL_VIEWS] or ["map"]
    return cfg


def version():
    try:
        return open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    except OSError:
        return "0"


def day(d):
    return (d - EPOCH).days


def parse_date(s):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    if not m:
        return None
    try:
        return day(dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    except ValueError:
        return None


def read(path):
    with open(path, encoding="utf-8", errors="ignore") as fh:
        return fh.read().replace("\r\n", "\n")


def frontmatter(text):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    fm = {}
    for m in re.finditer(r"^([A-Za-z_][\w -]*):[ \t]*(.*(?:\n[ \t]+.*)*)", text[3:end], re.M):
        fm[m.group(1).strip()] = m.group(2).strip().strip("\"'")
    return fm, text[end + 4:]


def as_list(raw):
    """A frontmatter list in either form: `[a, b]` on one line or `- a` lines."""
    out = []
    for part in re.split(r"[,\n]", raw or ""):
        part = part.strip().strip("[]").strip().lstrip("-").strip().strip("\"'").lstrip("#").strip()
        if part:
            out.append(part.lower())
    return out


def status_bucket(raw):
    if not raw:
        return "none"
    low = raw.lower()
    for name, pattern in STATUS_BUCKETS:
        if re.search(pattern, low):
            return name
    return "other"


def file_days(st, fm, name):
    """(created, updated) as day numbers, from frontmatter, then the file name, then the file system."""
    birth = getattr(st, "st_birthtime", st.st_ctime if os.name == "nt" else st.st_mtime)
    fs_day = day(dt.date.fromtimestamp(min(birth, st.st_mtime)))
    updated = parse_date(fm.get("updated")) or parse_date(fm.get("modified")) or day(dt.date.fromtimestamp(st.st_mtime))
    created = parse_date(fm.get("created")) or parse_date(fm.get("date")) or parse_date(name) or min(fs_day, updated)
    return created, max(updated, created)


class Groups:
    """Which group a note belongs to: its frontmatter field, else the longest matching folder rule."""

    def __init__(self, cfg, rels):
        self.field = cfg["group_field"]
        rules = [g for g in cfg["groups"] if g.get("name")]
        self.colors = {g["name"]: g.get("color") for g in rules}
        self.order = [g["name"] for g in rules]
        if not rules:       # no rules given: the biggest top-level folders become the groups
            tops = Counter(r.split("/")[0] for r in rels if "/" in r)
            rules = [{"name": t, "path": t} for t, _ in tops.most_common(MAX_AUTO_GROUPS)]
            self.order = [g["name"] for g in rules]
        self.paths = sorted(((g["path"].strip("/").lower(), g["name"]) for g in rules if g.get("path")),
                            key=lambda x: -len(x[0]))
        self.names = {name.lower(): name for name in self.order}
        self.names.update({k.lower(): v for k, v in cfg["group_aliases"].items()})

    def named(self, fm):
        return self.names.get((fm.get(self.field) or "").strip().lower()) if self.field else None

    def of(self, rel, fm):
        low = rel.lower()
        return self.named(fm) or next((name for p, name in self.paths if low.startswith(p + "/") or low == p + ".md"), "Other")

    def table(self, used):
        names = [n for n in self.order if n in used] + sorted(n for n in used if n not in self.order and n != "Other")
        if "Other" in used:
            names.append("Other")
        return [{"name": n, "color": self.colors.get(n)} if self.colors.get(n) else {"name": n} for n in names]


def outside_roots(cfg, log):
    roots = []
    for item in cfg["outside_folders"]:
        if isinstance(item, str):
            item = {"path": item}
        path = os.path.abspath(os.path.expanduser(item.get("path", "")))
        if os.path.isdir(path):
            roots.append((path, item.get("group") or "Other"))
        else:
            log("outside folder not found, skipped: " + path)
    return roots


def add_outside_files(cfg, groups, nodes, bodies, links, by_name, by_path, notes, log):
    """Add .md files that live outside the vault as ghost nodes (g=1) under
    folder nodes (g=2). Returns how many files were added."""
    vault = os.path.realpath(cfg["vault"])
    vault_n = len(nodes)
    titles = sorted(((n["t"].lower(), i) for i, n in enumerate(nodes) if len(n["t"]) >= 6 and not n["d"]),
                    key=lambda x: -len(x[0]))
    seen, folders, added = set(), {}, 0

    def resolve(target):
        t = target.strip().lower()
        t = t[:-3] if t.endswith(".md") else t
        return by_path.get(t, by_name.get(t.split("/")[-1]))

    for root, group in outside_roots(cfg, log):
        for cur, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
                             and os.path.realpath(os.path.join(cur, d)) != vault
                             and not os.path.exists(os.path.join(cur, d, SKIP_MARKER)))
            for f in sorted(files):
                full = os.path.join(cur, f)
                if not f.endswith(".md") or full in seen or added >= MAX_OUTSIDE:
                    continue
                try:
                    if os.path.getsize(full) > MAX_FILE:
                        continue
                    text = read(full)
                    st = os.stat(full)
                except OSError:
                    continue
                seen.add(full)
                fm, body = frontmatter(text)
                shown = os.path.join(os.path.basename(root), os.path.relpath(full, root))[:-3].replace(os.sep, "/")

                # one folder node per directory, hung off the vault note it is named after
                if cur not in folders:
                    parent, anc = -1, os.path.dirname(cur)
                    while len(anc) >= len(root) and parent < 0:      # nearest folder node above this one
                        parent = folders.get(anc, -1)
                        anc = os.path.dirname(anc)
                    for part in () if parent >= 0 else reversed(os.path.relpath(cur, os.path.dirname(root)).split(os.sep)):
                        low = part.lower()
                        parent = next((i for t, i in titles if low == t or low.startswith(t + " ")), -1)
                        if parent >= 0:
                            break
                    folders[cur] = len(nodes)
                    day0 = day(dt.date.fromtimestamp(st.st_mtime))
                    nodes.append({"t": os.path.basename(cur) + "/", "p": os.path.dirname(shown), "b": group,
                                  "ty": "outside folder", "s": "none", "sr": "", "nt": "", "up": parent,
                                  "fu": 1, "c": day0, "u": day0, "w": 0, "d": 0, "g": 2, "f": cur})
                    bodies.append("")
                    if parent >= 0:
                        links[(parent, folders[cur])] += 1
                hub = folders[cur]

                i = len(nodes)
                created, updated = file_days(st, fm, f)
                nodes[hub]["c"] = min(nodes[hub]["c"], created)
                nodes[hub]["u"] = max(nodes[hub]["u"], updated)
                status = fm.get(cfg["status_field"])
                nodes.append({"t": fm.get("title") or f[:-3], "p": shown, "b": groups.named(fm) or group,
                              "ty": fm.get(cfg["type_field"]) or "outside file", "s": status_bucket(status),
                              "sr": (status or "")[:90], "nt": "", "up": hub, "c": created,
                              "u": updated, "w": len(body.split()), "d": 0, "g": 1, "f": full})
                bodies.append(body.strip("\n"))
                links[(hub, i)] += 1
                for target in re.findall(r"\[\[([^\]|#]+)", text):
                    j = resolve(target)
                    if j is not None:
                        links[(i, j)] += 1
                added += 1

    # vault notes that name an outside file (by file name) link to its ghost
    if 0 < added <= 500:
        lows = [t.lower() for _, _, t in notes]
        for i in range(vault_n, len(nodes)):
            if nodes[i].get("g") != 1:
                continue
            name = os.path.basename(nodes[i]["f"]).lower()
            stem = name[:-3]
            if len(stem) < 8 or stem.split()[0] in GENERIC:
                continue
            for j, low in enumerate(lows):
                if name in low:
                    links[(j, i)] += 1
    if added:
        log("%d outside files in %d folders added as ghost nodes" % (added, len(folders)))
    return added


def build(cfg, out_dir=None, log=print):
    """Index the vault described by cfg. Returns a summary dict."""
    vault = cfg["vault"]
    out_dir = out_dir or cfg["data_dir"]
    ignore = [p.strip("/").lower() for p in cfg["ignore"] if p.strip("/")]
    daily_folders = [p.strip("/").lower() for p in cfg["daily"].get("folders", [])]
    daily_types = {t.lower() for t in cfg["daily"].get("types", [])}

    def ignored(rel_low):
        return any(rel_low == p or rel_low.startswith(p + "/") for p in ignore)

    notes = []
    for root, dirs, files in os.walk(vault):
        rel_root = os.path.relpath(root, vault).replace(os.sep, "/")
        rel_root = "" if rel_root == "." else rel_root + "/"
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not ignored((rel_root + d).lower()))
        for f in sorted(files):
            if not f.endswith(".md"):
                continue
            full = os.path.join(root, f)
            try:
                if os.path.getsize(full) > MAX_FILE * 5:
                    continue
                text = read(full)
            except OSError:
                continue
            notes.append((rel_root + f, full, text))
    if not notes:
        raise SystemExit("No .md files found in " + vault)

    by_name = {}
    for i, (rel, _, _) in enumerate(notes):
        by_name.setdefault(rel.split("/")[-1][:-3].lower(), i)
    by_path = {rel[:-3].lower(): i for i, (rel, _, _) in enumerate(notes)}

    def resolve(target):
        t = target.strip().lower()
        if t.endswith(".md"):
            t = t[:-3]
        if t in by_path:
            return by_path[t]
        return by_name.get(t.split("/")[-1])

    groups = Groups(cfg, [rel for rel, _, _ in notes])
    nodes, bodies, links, dangling = [], [], Counter(), set()
    for i, (rel, full, text) in enumerate(notes):
        fm, body = frontmatter(text)
        name = rel.split("/")[-1][:-3]
        low = rel.lower()
        ntype = fm.get(cfg["type_field"]) or ""

        daily = (any(low.startswith(p + "/") for p in daily_folders) or ntype.lower() in daily_types
                 or re.fullmatch(r"\d{4}-\d{2}-\d{2}", name) is not None)
        created, updated = file_days(os.stat(full), fm, name)

        up = None
        for target in re.findall(r"\[\[([^\]|#]+)", fm.get(cfg["parent_field"], "") if cfg["parent_field"] else ""):
            up = resolve(target)
            if up is not None:
                break

        for target in re.findall(r"\[\[([^\]|#]+)", text):
            j = resolve(target)
            if j is None:
                dangling.add(target.strip().lower())
            elif j != i:
                links[(i, j)] += 1

        tags = []
        for field in cfg["tag_fields"]:
            tags += [t for t in as_list(fm.get(field)) if t not in tags]
        status = fm.get(cfg["status_field"])
        bodies.append(body.strip("\n"))
        nodes.append({
            "t": fm.get("title") or name,
            "p": rel[:-3],
            "b": groups.of(rel, fm),
            "ty": ntype or ("daily" if daily else "untyped"),
            "ts": tags,
            "s": status_bucket(status),
            "sr": (status or "")[:90],
            "nt": fm.get("node_type") or "",
            "up": -1 if up is None or up == i else up,
            "c": created,
            "u": updated,
            "w": len(body.split()),
            "d": 1 if daily else 0,
        })

    ghosts = add_outside_files(cfg, groups, nodes, bodies, links, by_name, by_path, notes, log)

    # Notes without a parent link hang off the nearest folder note (a note named
    # like one of its parent folders), so the hierarchy has fewer strays.
    for i, node in enumerate(nodes):
        if node["up"] >= 0 or node["d"] or node.get("g"):
            continue
        parts = node["p"].split("/")
        for depth in range(len(parts) - 1, 0, -1):
            folder = parts[depth - 1].lower()
            j = by_path.get("/".join(parts[:depth] + [parts[depth - 1]]).lower())
            if j is None:
                j = by_name.get(folder)
            if j is not None and j != i:
                node["up"] = j
                node["fu"] = 1  # parent inferred from the folder, not from the parent field
                break

    # Break parent cycles so every chain ends at a root.
    for i in range(len(nodes)):
        seen, j = {i}, nodes[i]["up"]
        while j >= 0:
            if j in seen:
                nodes[i]["up"] = -1
                break
            seen.add(j)
            j = nodes[j]["up"]

    full_text = bool(cfg["full_text"])
    if not full_text:
        bodies = ["" for _ in bodies]
    custom = os.path.join(ROOT, "custom")
    days = [n["c"] for n in nodes]
    data = {
        "vault": os.path.basename(vault.rstrip("/\\")),
        "exported": dt.date.today().isoformat(),
        "cfg": {
            "title": cfg["title"] or os.path.basename(vault.rstrip("/\\")),
            "groupLabel": cfg["group_label"],
            "groups": groups.table({n["b"] for n in nodes}),
            "views": cfg["views"],
            "defaultView": cfg["default_view"],
            "fullText": full_text,
            "custom": {"css": os.path.exists(os.path.join(custom, "custom.css")),
                       "js": os.path.exists(os.path.join(custom, "custom.js"))},
            "version": version(),
            "live": bool(cfg.get("live", True)),
            "dailyOn": bool(cfg["daily"].get("show", False)),
        },
        "minDay": min(days),
        "maxDay": max(max(days), max(n["u"] for n in nodes)),
        "dangling": len(dangling),
        "ghosts": ghosts,
        "words": sum(n["w"] for n in nodes),
        "nodes": nodes,
        "links": [[a, b, w] for (a, b), w in sorted(links.items())],
    }
    # "rev" changes only when the notes or the settings shown in the page do, so the page can tell a real change from a re-run.
    text_json = json.dumps(bodies, ensure_ascii=False, separators=(",", ":"))
    rev = hashlib.md5((json.dumps([nodes, data["links"], data["cfg"]], ensure_ascii=False, sort_keys=True) + text_json)
                      .encode("utf-8")).hexdigest()[:16]
    data = dict([("rev", rev)] + list(data.items()))
    os.makedirs(out_dir, exist_ok=True)
    # Text first, then data: write to a temp file and swap, so the page never reads half a file.
    for name, head, body in (("text.js", "window.VAULT_TEXT=", text_json),
                             ("data.js", "window.VAULT=", json.dumps(data, ensure_ascii=False, separators=(",", ":")))):
        path = os.path.join(out_dir, name)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(head)
            fh.write(body)
            fh.write(";\n")
        os.replace(path + ".tmp", path)

    summary = {"notes": len(nodes), "links": len(links), "ghosts": ghosts, "dangling": len(dangling), "rev": rev,
               "groups": dict(Counter(n["b"] for n in nodes)), "out": out_dir}
    log("%d notes, %d links, %d dangling link targets -> %s" % (len(nodes), len(links), len(dangling), out_dir))
    log("groups: %s" % summary["groups"])
    log("status: %s" % dict(Counter(n["s"] for n in nodes)))
    return summary


def main():
    ap = argparse.ArgumentParser(description="Index a Markdown vault for the visualizer page.")
    ap.add_argument("--config", help="config file (default: config.json in the repo root)")
    ap.add_argument("--vault", help="vault folder; overrides the config")
    ap.add_argument("--out", help="folder for data.js and text.js; overrides the config")
    a = ap.parse_args()
    cfg = load_config(a.config, a.vault)
    build(cfg, os.path.abspath(os.path.expanduser(a.out)) if a.out else None)


if __name__ == "__main__":
    main()
