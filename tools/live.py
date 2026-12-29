#!/usr/bin/env python3
"""Live view: which notes the Claude Code sessions on this machine are reading, writing and finding.

Claude Code keeps a log of every session as a .jsonl file under ~/.claude/projects/. This module tails
those files and reports, per session, the files it touched. Nothing is asked of Claude and nothing is
added to any conversation, so the live view uses no tokens. It only reads the logs, only while the
page's Live panel is open, and only keeps tool names and file paths (never what was said).

    python3 tools/live.py                       # print what the running sessions touched lately
    python3 tools/live.py --since 12 --json     # machine-readable; state is kept in the data folder

Standard library only.
"""
import argparse
import datetime as dt
import json
import os
import re
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_index  # noqa: E402

WINDOW = 60 * 60          # sessions with activity in the last hour are listed
ACTIVE = 120              # ... and count as running if their log changed in the last two minutes
BACKFILL = 400 * 1024     # on first sight of a log, read this much of its end
MAX_LINE = 6 * 1024 * 1024
MAX_EVENTS = 600
MAX_REFS = 30             # paths taken from one search result or command

READ_TOOLS = {"Read", "NotebookRead"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SEARCH_TOOLS = {"Grep", "Glob", "LS"}
PATH_KEYS = ("file_path", "notebook_path", "path")


def norm(path):
    return os.path.normpath(os.path.expanduser(path)).replace("\\", "/")


class Roots:
    """The vault and the outside folders: turns a file on disk into the note paths the page knows."""

    def __init__(self, cfg):
        self.vault = norm(cfg["vault"])
        self.outside = [norm(r) for r, _ in build_index.outside_roots(cfg, lambda *_: None)]
        self.all = [self.vault] + self.outside
        home = norm("~")
        pats = [re.escape(r) for r in sorted(set(self.all), key=len, reverse=True)]
        # a path under one of the roots, up to the first ".md" (paths may hold spaces)
        self.find = re.compile("(?:%s)/[^\\n\\r\"'`*?<>|]*?\\.md(?![A-Za-z0-9])" % "|".join(pats), re.I) if pats else None
        self.home = home

    def under(self, path, root):
        p, r = path.lower(), root.lower()
        return p == r or p.startswith(r + "/")

    def candidates(self, path):
        """Note paths to light for this file, best first: the note itself, then the folders above it."""
        path = norm(path)
        if self.under(path, self.vault):
            rel = path[len(self.vault):].strip("/")
            return [rel[:-3]] if rel.lower().endswith(".md") else []
        for root in self.outside:
            if not self.under(path, root):
                continue
            shown = (os.path.basename(root) + "/" + path[len(root):].strip("/")).strip("/")
            out = [shown[:-3]] if shown.lower().endswith(".md") else []
            folder = os.path.dirname(shown)
            while folder:
                out.append(folder)
                folder = os.path.dirname(folder)
            return out
        return []

    def mentioned(self, text, cwd=""):
        """Markdown files under the roots that a command or a search result names."""
        if not text or not self.find:
            return []
        text = text[:200000]
        if os.sep == "\\":
            text = text.replace("\\\\", "/").replace("\\", "/")      # Windows paths, also when written with doubled backslashes
        else:
            text = text.replace("\\ ", " ")                        # spaces escaped in a shell command
        text = text.replace("~/", self.home + "/")
        found, seen = [], set()
        for m in self.find.finditer(text):
            p = m.group(0)
            if p.lower() not in seen:
                seen.add(p.lower())
                found.append(p)
                if len(found) >= MAX_REFS:
                    return found
        if cwd:                                   # search results are often relative to the session's folder
            for line in text.splitlines()[:400]:
                line = line.strip()
                cut = line.lower().find(".md")
                if cut < 1 or line.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", line):
                    continue
                p = norm(os.path.join(cwd, line[:cut + 3]))
                if p.lower() not in seen and any(self.under(p, r) for r in self.all):
                    seen.add(p.lower())
                    found.append(p)
                    if len(found) >= MAX_REFS:
                        break
        return found


def stamp(o):
    try:
        return dt.datetime.fromisoformat(str(o.get("timestamp", "")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def plain(text, limit=64):
    text = re.sub(r"<[^>]{1,80}>", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


class Live:
    def __init__(self, state=None):
        state = state or {}
        self.epoch = state.get("epoch") or secrets.token_hex(4)     # changes when the history is lost, so the page starts over
        self.seq = state.get("seq", 0)
        self.files = state.get("files", {})        # log path -> {off, sid, cwd, name, title, pending}
        self.events = state.get("events", [])

    def state(self):
        return {"epoch": self.epoch, "seq": self.seq, "files": self.files, "events": self.events}

    # ---- finding the logs
    def logs(self, base, now):
        """(path, session id, mtime) of every session log that changed within the window."""
        out = []
        try:
            projects = [e.path for e in os.scandir(base) if e.is_dir()]
        except OSError:
            return None
        for proj in projects:
            try:
                entries = list(os.scandir(proj))
            except OSError:
                continue
            for e in entries:
                try:
                    if e.name.endswith(".jsonl") and e.is_file():
                        mt = e.stat().st_mtime
                        if now - mt <= WINDOW:
                            out.append((e.path, e.name[:-6], mt))
                    elif e.is_dir():                       # helpers a session started write their own logs here
                        sub = os.path.join(e.path, "subagents")
                        if os.path.isdir(sub):
                            for s in os.scandir(sub):
                                if s.name.endswith(".jsonl") and now - s.stat().st_mtime <= WINDOW:
                                    out.append((s.path, e.name, s.stat().st_mtime))
                except OSError:
                    continue
        return out

    # ---- reading one log
    def add(self, sid, t, kind, path, tool, roots):
        cands = roots.candidates(path)
        label = os.path.basename(norm(path))
        last = self.events[-1] if self.events else None
        if last and last["s"] == sid and last["k"] == kind and last["n"] == label and last["c"] == cands and abs(t - last["t"]) < 3:
            return
        self.seq += 1
        self.events.append({"q": self.seq, "s": sid, "t": round(t, 1), "k": kind, "c": cands, "n": label, "tool": tool})

    def line(self, raw, info, roots):
        if len(raw) > MAX_LINE:
            return
        is_tool = '"tool_use"' in raw or '"tool_result"' in raw
        is_title = '-title"' in raw or '"summary"' in raw
        if not is_tool and not is_title and info.get("name") and info.get("cwd"):
            return
        try:
            o = json.loads(raw)
        except ValueError:
            return
        if not isinstance(o, dict):
            return
        kind = o.get("type")
        if o.get("cwd") and not info.get("cwd"):
            info["cwd"] = o["cwd"]
        for key in ("customTitle", "aiTitle", "summary"):
            if isinstance(o.get(key), str) and o[key].strip() and (key == "customTitle" or info.get("title_from") != "customTitle"):
                info["title"], info["title_from"] = plain(o[key]), key
        msg = o.get("message") if isinstance(o.get("message"), dict) else {}
        content = msg.get("content")
        if kind == "user" and not info.get("name") and not o.get("isSidechain"):
            text = content if isinstance(content, str) else " ".join(
                b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")
            if plain(text):
                info["name"] = plain(text)
        if kind not in ("assistant", "user") or not isinstance(content, list):     # other line types repeat the same calls
            return
        t, sid, cwd = stamp(o), info["sid"], info.get("cwd", "")
        pending = info.setdefault("pending", {})
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                tool, inp = str(b.get("name", "")), b.get("input") if isinstance(b.get("input"), dict) else {}
                path = next((inp[k] for k in PATH_KEYS if isinstance(inp.get(k), str) and inp[k]), "")
                if path and not os.path.isabs(os.path.expanduser(path)) and cwd:
                    path = os.path.join(cwd, path)
                if tool in READ_TOOLS and path:
                    self.add(sid, t, "r", path, tool, roots)
                elif tool in WRITE_TOOLS and path:
                    self.add(sid, t, "w", path, tool, roots)
                elif tool in SEARCH_TOOLS:
                    if b.get("id"):
                        pending[b["id"]] = tool
                        while len(pending) > 40:
                            pending.pop(next(iter(pending)))
                    if path.lower().endswith(".md"):
                        self.add(sid, t, "f", path, tool, roots)
                else:                                   # a shell command or any other tool: the notes it names
                    for p in roots.mentioned("\n".join(v for v in inp.values() if isinstance(v, str))):
                        self.add(sid, t, "f", p, tool, roots)
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                tool = pending.pop(b["tool_use_id"])
                c = b.get("content")
                text = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                for p in roots.mentioned(text, cwd):
                    self.add(sid, t, "f", p, tool, roots)

    def read(self, path, sid, roots):
        info = self.files.get(path)
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if info is None:
            info = self.files[path] = {"off": max(0, size - BACKFILL), "sid": sid, "fresh": size > BACKFILL}
        if size < info["off"]:                 # the log was replaced
            info["off"] = 0
        if size == info["off"]:
            return
        try:
            with open(path, "rb") as fh:
                fh.seek(info["off"])
                chunk = fh.read(size - info["off"])
        except OSError:
            return
        end = chunk.rfind(b"\n")
        if end < 0:
            return                              # a line still being written
        info["off"] += end + 1
        lines = chunk[:end].split(b"\n")
        if info.pop("fresh", False):
            lines = lines[1:]                   # started mid-line
        for raw in lines:
            if raw.strip():
                self.line(raw.decode("utf-8", "ignore"), info, roots)

    # ---- one poll from the page
    def poll(self, cfg, since=0, epoch=""):
        base = norm(cfg.get("live_dir") or "~/.claude/projects")
        now = time.time()
        logs = self.logs(base, now) if cfg.get("live", True) else None
        if logs is None:
            return {"ok": False, "msg": "No Claude Code session logs found on this machine (looked in %s)." % base
                    if cfg.get("live", True) else "The live view is turned off in config.json."}
        roots = Roots(cfg)
        seen = set()
        sessions = {}
        for path, sid, mt in sorted(logs, key=lambda x: x[2]):
            seen.add(path)
            self.read(path, sid, roots)
            info = self.files.get(path, {})
            s = sessions.setdefault(sid, {"id": sid, "name": "", "project": "", "last": 0, "active": False})
            main = os.path.basename(os.path.dirname(path)) != "subagents"
            if main or not s["name"]:
                s["name"] = info.get("title") or info.get("name") or s["name"]
            if info.get("cwd") and (main or not s["project"]):
                s["project"] = os.path.basename(norm(info["cwd"]))
            s["last"] = max(s["last"], round(mt, 1))
            s["active"] = s["active"] or now - mt <= ACTIVE
        for path in [p for p in self.files if p not in seen]:
            del self.files[path]
        self.events = [e for e in self.events if now - e["t"] <= WINDOW * 2][-MAX_EVENTS:]
        for s in sessions.values():
            s["name"] = s["name"] or (s["project"] or "Session") + " " + s["id"][:6]
        if epoch != self.epoch:
            since = 0
        return {"ok": True, "epoch": self.epoch, "seq": self.seq, "now": round(now, 1),
                "sessions": sorted(sessions.values(), key=lambda s: -s["last"]),
                "events": [e for e in self.events if e["q"] > since and e["s"] in sessions]}


def poll_with_state(cfg, since=0, epoch=""):
    """For callers that start a fresh process each time (the Mac app): the state lives in the data folder."""
    path = os.path.join(cfg["data_dir"], ".live.json")
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = None
    live = Live(state)
    out = live.poll(cfg, since, epoch)
    try:
        os.makedirs(cfg["data_dir"], exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(live.state(), fh)
        os.replace(path + ".tmp", path)
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(description="What the Claude Code sessions on this machine touched lately.")
    ap.add_argument("--config", help="config file (default: config.json in the repo root)")
    ap.add_argument("--out", help="data folder (default: from the config)")
    ap.add_argument("--since", type=int, default=0)
    ap.add_argument("--epoch", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cfg = build_index.load_config(a.config)
    if a.out:
        cfg["data_dir"] = os.path.abspath(a.out)
    if a.json:
        print(json.dumps(poll_with_state(cfg, a.since, a.epoch), ensure_ascii=False))
        return
    r = Live().poll(cfg)
    if not r["ok"]:
        raise SystemExit(r["msg"])
    names = {s["id"]: s for s in r["sessions"]}
    for s in r["sessions"]:
        print("%s  %s  (%s)" % ("running" if s["active"] else "idle   ", s["name"], s["project"]))
    words = {"r": "read ", "w": "wrote", "f": "found"}
    for e in r["events"][-40:]:
        print("  %s  %s  %-40s %s" % (dt.datetime.fromtimestamp(e["t"]).strftime("%H:%M:%S"), words[e["k"]], e["n"][:40],
                                      names[e["s"]]["name"][:30]))


if __name__ == "__main__":
    main()
