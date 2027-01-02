#!/usr/bin/env python3
"""Live view: which notes the Claude Code and Codex sessions on this machine are reading, writing and finding.

Claude Code keeps a log of every session as a .jsonl file under ~/.claude/projects/, and Codex (the CLI and
the desktop app) under ~/.codex/sessions/. This module tails those files and reports, per session, the files
it touched. Nothing is asked of either assistant and nothing is added to any conversation, so the live view
uses no tokens. It only reads the logs, only while the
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
import shlex
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_index  # noqa: E402

WINDOW = 60 * 60          # sessions with activity in the last hour are listed
AGENT_WINDOW = 10 * 60    # a helper agent a session started is listed for ten minutes after its last step ...
AGENT_DONE = 90           # ... or a minute and a half once it has finished
ACTIVE = 120              # ... and count as running if their log changed in the last two minutes
BACKFILL = 4 * 1024 * 1024  # on first sight of a log, read this much of its end (lines holding screenshots are large)
MAX_LINE = 6 * 1024 * 1024
MAX_EVENTS = 600
MAX_REFS = 30             # paths taken from one search result
MAX_NAMED = 12            # files taken from one command

READ_TOOLS = {"Read", "NotebookRead"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SEARCH_TOOLS = {"Grep", "Glob", "LS"}
PATH_KEYS = ("file_path", "notebook_path", "path")
# Files a shell command or another tool names. Only these kinds count, so program names and options are not mistaken for files.
FILE_EXTS = ("md|txt|pdf|docx?|xlsx?|pptx?|csv|json|ya?ml|toml|py|js|ts|tsx|jsx|html|css|sh|ps1|swift|rs|go|c|cpp|h|java|rb|"
             "png|jpe?g|gif|webp|svg|psd|blend|fbx|obj|glb|mp4|mov|wav|mp3|zip|ipynb|sql|log")
NAMED = re.compile(r"(?:(?<=[\s\"'=(:])|^)((?:~|/|[A-Za-z]:/)[^\s\"'`*?<>|;&()$,]*\.(?:%s))(?![A-Za-z0-9])" % FILE_EXTS, re.I)
QUOTED = re.compile(r"[\"']((?:~|/|[A-Za-z]:/)[^\"'\n`*?<>|]*\.(?:%s))[\"']" % FILE_EXTS, re.I)
PATCHED = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$", re.M)          # files named in a Codex patch
MOVED = re.compile(r"^\*\*\* Move to: (.+?)\s*$", re.M)
ROLLOUT = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$", re.I)
PARENT = re.compile(r'"parent_thread_id":\s*"([0-9a-f-]{36})"', re.I)
STAMP = re.compile(r'"timestamp":\s*"([^"]+)"')
SYSTEM = ("/usr/", "/bin/", "/sbin/", "/opt/", "/system/", "/library/", "/dev/", "/proc/", "/etc/", "/applications/")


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

    def named(self, text):
        """Files of any kind that a command names by full path (vault or not)."""
        if not text:
            return []
        text = text[:20000]
        if os.sep == "\\":
            text = text.replace("\\\\", "/").replace("\\", "/")
        else:
            text = text.replace("\\ ", "\x00")                     # an escaped space is part of the path
        found, seen = [], set()
        for m in list(QUOTED.finditer(text)) + list(NAMED.finditer(text)):
            p = norm(m.group(1).replace("\x00", " "))
            low = p.lower()
            if low in seen or low.startswith(SYSTEM) or "/node_modules/" in low or "/site-packages/" in low:
                continue
            seen.add(low)
            found.append(p)
            if len(found) >= MAX_NAMED:
                break
        return found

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
        return 0


def plain(text, limit=64):
    text = re.sub(r"<[^>]{1,80}>", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PROGRAMS = frozenset("""git gh python python3 pip pip3 uv uvx node npm npx pnpm yarn bun deno cargo rustc go swift swiftc xcodebuild make cmake
    curl wget ssh scp rsync rclone tar zip unzip ditto cp mv rm mkdir touch chmod ln ls cat head tail sed awk grep rg find fd jq wc sort
    echo printf open osascript ffmpeg ffprobe magick convert sips exiftool blender codex claude docker brew apt pytest ruff black eslint
    tsc vite next bash zsh sh pwsh powershell cmd sqlite3 psql say pbcopy pbpaste diff patch kill pkill ps lsof du df which""".split())


def shell_label(cmd, parsed=()):
    """A plain name for a shell step. Never the command itself: a command line can hold keys, tokens and passwords."""
    kinds = [c.get("type") for c in parsed]
    if "search" in kinds:
        return "Search files"
    if "list_files" in kinds:
        return "List files"
    if "read" in kinds:
        return "Read a file"
    try:
        words = shlex.split(str(cmd)[:4000], posix=True)
    except ValueError:                                      # an unfinished quote: say nothing about it
        return "Run a command"
    for word in words:
        if ASSIGN.match(word):
            continue                                        # VAR=value in front of the program
        name = os.path.basename(word).lower()
        if name.endswith(".exe"):
            name = name[:-4]
        return "Run " + name if name in PROGRAMS else "Run a command"      # only names from a fixed list are ever shown
    return "Run a command"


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
                                    out.append((s.path, e.name + "/" + s.name[:-6], s.stat().st_mtime))
                except OSError:
                    continue
        return out

    def codex_logs(self, base, now):
        """The same for Codex: sessions/<year>/<month>/<day>/rollout-<time>-<id>.jsonl. None if the folder is missing."""
        if not os.path.isdir(base):
            return None
        out = []
        for folder, _, names in os.walk(base):
            for name in names:
                m = ROLLOUT.search(name)
                if not m:
                    continue
                path = os.path.join(folder, name)
                try:
                    mt = os.stat(path).st_mtime
                except OSError:
                    continue
                if now - mt > WINDOW:
                    continue
                info = self.files.get(path)
                if info:
                    sid = info["sid"]
                else:                                       # a helper thread names the thread that started it in its first line
                    sid = m.group(1)
                    try:
                        with open(path, "rb") as fh:
                            head = fh.read(8192).decode("utf-8", "ignore")
                    except OSError:
                        head = ""
                    pm = PARENT.search(head)
                    if pm and pm.group(1) != sid:
                        sid = pm.group(1) + "/" + sid
                out.append((path, sid, mt))
        return out

    def codex_names(self, base):
        """Thread names the Codex app gave its sessions (session_index.jsonl beside the sessions folder)."""
        path = os.path.join(os.path.dirname(base), "session_index.jsonl")
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return {}
        cache = getattr(self, "_names", None)
        if cache and cache[0] == (path, mt):
            return cache[1]
        names = {}
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                for raw in fh:
                    try:
                        o = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(o, dict) and o.get("id") and isinstance(o.get("thread_name"), str):
                        names[o["id"]] = plain(o["thread_name"])
        except OSError:
            pass
        self._names = ((path, mt), names)
        return names

    # ---- reading one log
    def add(self, sid, t, kind, path, tool, roots):
        cands = roots.candidates(path)
        label = os.path.basename(norm(path))
        last = self.events[-1] if self.events else None
        if last and last["s"] == sid and last["k"] == kind and last["n"] == label and last["c"] == cands and abs(t - last["t"]) < 3:
            return
        self.seq += 1
        folder = os.path.dirname(norm(path))
        home = norm("~")
        if folder.lower().startswith(home.lower() + "/"):
            folder = "~" + folder[len(home):]
        self.events.append({"q": self.seq, "s": sid, "t": round(t, 1), "k": kind, "c": cands, "n": label, "d": folder, "tool": tool})

    def step(self, sid, t, tool, inp):
        """A tool call that is not a file read or write: shown as a pulse on the session, with a short plain label."""
        label = inp.get("description") if isinstance(inp.get("description"), str) else ""
        label = plain(label or tool.split("__")[-1].replace("_", " "), 60)
        last = self.events[-1] if self.events else None
        if last and last["s"] == sid and last["k"] == "a" and last["n"] == label and abs(t - last["t"]) < 3:
            return
        self.seq += 1
        self.events.append({"q": self.seq, "s": sid, "t": round(t, 1), "k": "a", "c": [], "n": label, "d": "", "tool": tool})

    def line(self, raw, info, roots):
        if len(raw) > MAX_LINE:
            return
        if '"type":"assistant"' in raw or '"type": "assistant"' in raw or '"type":"user"' in raw or '"type": "user"' in raw:
            m = STAMP.search(raw)                 # when the conversation last moved (the log file itself is touched more often)
            if m:
                info["last"] = max(info.get("last", 0), stamp({"timestamp": m.group(1)}))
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
        if kind == "user" and not info.get("name") and (not o.get("isSidechain") or "/" in info["sid"]):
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
                    self.step(sid, t, tool, inp)
                    if b.get("id"):
                        pending[b["id"]] = tool
                        while len(pending) > 40:
                            pending.pop(next(iter(pending)))
                    if path.lower().endswith(".md"):
                        self.add(sid, t, "f", path, tool, roots)
                else:                                   # a shell command or any other tool: the files it names
                    self.step(sid, t, tool, inp)
                    text = "\n".join(v for k, v in inp.items() if isinstance(v, str) and k != "description")
                    done = set()
                    for p in roots.mentioned(text) + roots.named(text):
                        if norm(p).lower() not in done:
                            done.add(norm(p).lower())
                            self.add(sid, t, "f", p, tool, roots)
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                tool = pending.pop(b["tool_use_id"])
                c = b.get("content")
                text = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                for p in roots.mentioned(text, cwd):
                    self.add(sid, t, "f", p, tool, roots)

    def codex_files(self, sid, t, tool, text, cwd, roots, kind="f"):
        done = set()
        for p in roots.mentioned(text, cwd if kind == "f" and tool == "search" else "") + roots.named(text):
            if norm(p).lower() not in done:
                done.add(norm(p).lower())
                self.add(sid, t, kind, p, tool, roots)

    def codex_line(self, raw, info, roots):
        """One line of a Codex session log. Steps come as finished items; older versions only log the raw calls."""
        if len(raw) > MAX_LINE or not raw.startswith("{"):
            return
        head = raw[:400]
        is_meta = '"session_meta"' in head or '"turn_context"' in head
        is_step = '"item_completed"' in head or '_call"' in head or '"task_' in head or '"message"' in head
        if not is_meta and not is_step:
            return
        try:
            o = json.loads(raw)
        except ValueError:
            return
        p = o.get("payload") if isinstance(o, dict) else None
        if not isinstance(p, dict):
            return
        t, sid, kind, pt = stamp(o), info["sid"], o.get("type"), p.get("type")
        if is_meta:
            if isinstance(p.get("cwd"), str) and p["cwd"]:
                info["cwd"] = p["cwd"]
            return
        info["last"] = max(info.get("last", 0), t)
        cwd = info.get("cwd", "")

        def full(path):
            path = str(path or "")
            if path.startswith("file://"):
                path = path[7:]
            if path and not os.path.isabs(os.path.expanduser(path)) and not re.match(r"^[A-Za-z]:[\\/]", path):
                path = os.path.join(cwd, path) if cwd else ""
            return path

        def said(content):
            return " ".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str))

        if kind == "event_msg" and pt == "task_started":
            info["busy"] = True
        elif kind == "event_msg" and pt in ("task_complete", "turn_aborted"):
            info["busy"] = False
        elif kind == "event_msg" and pt == "item_completed" and isinstance(p.get("item"), dict):
            it = p["item"]
            what = it.get("type")
            info["items"] = True
            if what == "UserMessage" and not info.get("name"):
                text = plain(said(it.get("content")))
                if text:
                    info["name"] = text
            elif what == "CommandExecution":
                here = full(it.get("cwd")) or cwd
                cmd = it.get("command")
                cmd = (cmd[-1] if cmd else "") if isinstance(cmd, list) else str(cmd or "")
                parsed = [c for c in it.get("parsed_cmd") or [] if isinstance(c, dict)]
                self.step(sid, t, "shell", {"description": shell_label(cmd, parsed)})
                seen = set()
                for c in parsed:
                    path = c.get("path") or (c.get("name") if c.get("type") == "read" else "")
                    path = full(path) if isinstance(path, str) and path else ""
                    if path and c.get("type") == "read" and "." in os.path.basename(path):
                        seen.add(norm(path).lower())
                        self.add(sid, t, "r", path, "shell", roots)
                for path in roots.mentioned(cmd) + roots.named(cmd):
                    if norm(path).lower() not in seen:
                        seen.add(norm(path).lower())
                        self.add(sid, t, "f", path, "shell", roots)
                if any(c.get("type") in ("search", "list_files") for c in parsed):
                    for path in roots.mentioned(str(it.get("aggregated_output") or ""), here):
                        if norm(path).lower() not in seen:
                            seen.add(norm(path).lower())
                            self.add(sid, t, "f", path, "search", roots)
            elif what in ("FileChange", "PatchApply", "Patch"):
                ch = it.get("changes")
                paths = list(ch) if isinstance(ch, dict) else [c.get("path") for c in ch or [] if isinstance(c, dict)]
                for path in paths:
                    if isinstance(path, str) and full(path):
                        self.add(sid, t, "w", full(path), "patch", roots)
            elif what == "ImageView" and full(it.get("path")):
                self.add(sid, t, "r", full(it["path"]), "view", roots)
            elif what in ("McpToolCall", "WebSearch", "DynamicToolCall", "CollabAgentToolCall"):
                tool = str(it.get("tool") or what)
                self.step(sid, t, tool, {})
                args = it.get("arguments")
                if isinstance(args, dict):
                    self.codex_files(sid, t, tool, "\n".join(v for v in args.values() if isinstance(v, str)), cwd, roots)
        elif kind == "response_item" and pt == "message" and p.get("role") == "user" and not info.get("name"):
            text = said(p.get("content")).strip()
            if text and not text.startswith("<"):
                info["name"] = plain(text)
        elif kind == "response_item" and pt in ("custom_tool_call", "function_call", "local_shell_call"):
            body = p.get("input") if isinstance(p.get("input"), str) else p.get("arguments") if isinstance(p.get("arguments"), str) else ""
            if pt == "local_shell_call" and isinstance(p.get("action"), dict):
                body = " ".join(str(x) for x in p["action"].get("command") or [])
            patched = PATCHED.findall(body.replace("\\n", "\n")) + MOVED.findall(body.replace("\\n", "\n"))
            for path in patched:                        # a patch names the files it writes, whichever tool carried it
                if full(path.strip().strip("\"'")):
                    self.add(sid, t, "w", full(path.strip().strip("\"'")), "patch", roots)
            if not info.get("items") and not patched:   # older Codex: no finished items, so take the files the call names
                self.step(sid, t, str(p.get("name") or "shell"), {})
                self.codex_files(sid, t, "shell", body.replace("\\n", "\n").replace('\\"', '"'), cwd, roots)

    def read(self, path, sid, roots, codex=False):
        info = self.files.get(path)
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if info is None:
            info = self.files[path] = {"off": max(0, size - BACKFILL), "sid": sid, "fresh": size > BACKFILL}
            if codex:
                info["app"] = "codex"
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
                (self.codex_line if codex else self.line)(raw.decode("utf-8", "ignore"), info, roots)

    # ---- one poll from the page
    def poll(self, cfg, since=0, epoch=""):
        base = norm(cfg.get("live_dir") or "~/.claude/projects")
        now = time.time()
        cbase = norm(cfg.get("codex_dir") or os.path.join(os.environ.get("CODEX_HOME") or "~/.codex", "sessions"))
        if not cfg.get("live", True):
            return {"ok": False, "msg": "The live view is turned off in config.json."}
        logs = self.logs(base, now)
        clogs = self.codex_logs(cbase, now) if cfg.get("live_codex", True) else None
        if logs is None and clogs is None:
            return {"ok": False, "msg": "No Claude Code or Codex session logs found on this machine (looked in %s and %s)." % (base, cbase)}
        cpaths = {x[0] for x in clogs or []}
        cnames = self.codex_names(cbase) if cpaths else {}
        roots = Roots(cfg)
        seen = set()
        sessions = {}
        for path, sid, mt in sorted((logs or []) + (clogs or []), key=lambda x: x[2]):
            seen.add(path)
            codex = path in cpaths
            self.read(path, sid, roots, codex)
            info = self.files.get(path, {})
            s = sessions.setdefault(sid, {"id": sid, "name": "", "project": "", "last": 0, "active": False})
            main = "/" not in sid
            if codex:
                s["app"] = "codex"
                s["name"] = cnames.get(sid.split("/")[-1]) or info.get("name") or s["name"]
                if not main:
                    s["parent"] = sid.split("/")[0]
                    s["name"] = s["name"] or "Agent"
                    s["done"] = info.get("busy") is False
            elif main:
                s["name"] = info.get("title") or info.get("name") or s["name"]
            else:                                   # a helper agent: its own marker, grouped under the session that started it
                meta = {}
                try:
                    with open(path[:-6] + ".meta.json", encoding="utf-8") as fh:
                        meta = json.load(fh)
                except (OSError, ValueError):
                    pass
                meta = meta if isinstance(meta, dict) else {}
                s["parent"] = sid.split("/")[0]
                s["name"] = plain(str(meta.get("description") or "")) or info.get("name") or plain(str(meta.get("agentType") or "")) or "Agent"
                s["done"] = bool(meta.get("finished"))
            if info.get("cwd"):
                s["project"] = os.path.basename(norm(info["cwd"]))
            last = min(mt, info.get("last") or 0)          # no conversation line seen = nothing happened lately
            s["last"] = max(s["last"], round(last, 1))
            s["active"] = s["active"] or now - last <= ACTIVE or bool(codex and info.get("busy") and now - mt <= 900)   # a long command
        for path in [p for p in self.files if p not in seen]:
            del self.files[path]
        self.events = [e for e in self.events if now - e["t"] <= WINDOW * 2][-MAX_EVENTS:]
        keep = {}
        for k, s in sessions.items():
            age, done = now - s["last"], s.pop("done", False)
            if age <= (AGENT_WINDOW if s.get("parent") else WINDOW) and not (done and age > AGENT_DONE):
                keep[k] = s
        for s in list(keep.values()):               # an agent still at work keeps its session listed
            p = s.get("parent")
            if p and p not in keep:
                if p in sessions:
                    keep[p] = sessions[p]
                else:
                    s.pop("parent")
        sessions = keep
        for s in sessions.values():
            s["name"] = s["name"] or (s["project"] or "Session") + " " + s["id"].split("/")[-1][:6]
        if epoch != self.epoch:
            since = 0
        return {"ok": True, "epoch": self.epoch, "seq": self.seq, "now": round(now, 1),
                "sessions": sorted(sessions.values(), key=lambda s: -s["last"]),
                "events": [e if e["s"] in sessions else dict(e, s=e["s"].split("/")[0]) for e in self.events
                           if e["q"] > since and e["s"].split("/")[0] in sessions]}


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
        fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # file names of your sessions: yours only
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(live.state(), fh)
        os.replace(path + ".tmp", path)
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(description="What the Claude Code and Codex sessions on this machine touched lately.")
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
        print("%s  %s%s  (%s)" % ("running" if s["active"] else "idle   ", "Codex · " if s.get("app") == "codex" else "", s["name"], s["project"]))
    words = {"r": "read ", "w": "wrote", "f": "used ", "a": "ran  "}
    for e in r["events"][-40:]:
        print("  %s  %s  %-40s %s" % (dt.datetime.fromtimestamp(e["t"]).strftime("%H:%M:%S"), words[e["k"]], e["n"][:40],
                                      names[e["s"]]["name"][:30]))


if __name__ == "__main__":
    main()
