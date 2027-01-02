#!/usr/bin/env python3
"""End-to-end checks on the made-up sample vault. Standard library only.

    python3 tests/smoke_test.py

Covers the indexer (groups, tags, daily notes, ignore, full_text, a stable rev),
the local server (page, index, status, refresh, the local-only guards) and the
small helpers. Exits non-zero on the first failure.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_index  # noqa: E402
import update  # noqa: E402

VAULT = os.path.join(ROOT, "sample-vault")
done = []


def check(name, ok, detail=""):
    if not ok:
        print("FAIL  %s  %s" % (name, detail))
        sys.exit(1)
    done.append(name)
    print("ok    " + name)


def write_config(folder, **extra):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "config.json")
    cfg = dict({"vault": VAULT, "data_dir": os.path.join(folder, "data"), "check_updates": False}, **extra)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    return path


def load_js(path, prefix):
    text = open(path, encoding="utf-8").read().strip()
    assert text.startswith(prefix) and text.endswith(";"), path
    return json.loads(text[len(prefix):-1])


def index(folder, **extra):
    cfg = build_index.load_config(write_config(folder, **extra))
    summary = build_index.build(cfg, log=lambda *_: None)
    data = load_js(os.path.join(cfg["data_dir"], "data.js"), "window.VAULT=")
    text = load_js(os.path.join(cfg["data_dir"], "text.js"), "window.VAULT_TEXT=")
    return summary, data, text


def test_indexer(tmp):
    summary, data, text = index(os.path.join(tmp, "a"))
    nodes = {n["t"]: n for n in data["nodes"]}
    check("indexes every note", len(data["nodes"]) == 19 and len(text) == 19, len(data["nodes"]))
    check("paths use forward slashes", all("\\" not in n["p"] for n in data["nodes"]))
    check("top-level folders become groups", nodes["Balcony Garden"]["b"] == "Projects" and nodes["Home"]["b"] == "Other")
    check("group table lists Other last", data["cfg"]["groups"][-1]["name"] == "Other")
    check("inline tag list", nodes["Balcony Garden"]["ts"] == ["garden", "home"], nodes["Balcony Garden"]["ts"])
    check("multi-line tag list", nodes["Watering Notes"]["ts"] == ["garden", "how-to"], nodes["Watering Notes"]["ts"])
    check("date-named notes are daily", sum(n["d"] for n in data["nodes"]) == 3)
    check("status buckets", nodes["Balcony Garden"]["s"] == "active" and nodes["Kitchen Shelves"]["s"] == "hold"
          and nodes["Microphone Shortlist"]["s"] == "done")
    check("created date from frontmatter", nodes["Balcony Garden"]["c"] == build_index.parse_date("2026-03-02"))
    ids = {n["t"]: i for i, n in enumerate(data["nodes"])}
    check("parent link resolved", data["nodes"][nodes["Seed Log"]["up"]]["t"] == "Balcony Garden")
    check("wikilink became a link", [ids["Balcony Garden"], ids["Seed Log"], 1] in data["links"])
    check("missing target counted", data["dangling"] == 1)
    check("note text indexed", "drip line" in text[ids["Watering Notes"]])
    check("default views", data["cfg"]["views"] == ["map", "folders", "timeline"])

    again = index(os.path.join(tmp, "a"))[0]
    check("rev is stable when nothing changed", again["rev"] == summary["rev"])

    _, data, text = index(os.path.join(tmp, "b"), ignore=["Templates"], full_text=False, group_label="Area",
                          views=["map", "galaxy", "nonsense"],
                          groups=[{"name": "Making", "path": "Projects", "color": "#123456"},
                                  {"name": "Garden", "path": "projects/seed log"}, {"name": "Books"}],
                          group_field="type", group_aliases={"book": "Books"},
                          outside_folders=[{"path": os.path.join(ROOT, "docs"), "group": "Making"}])
    nodes = {n["t"]: n for n in data["nodes"]}
    check("ignore leaves a folder out", "Project Template" not in nodes)
    check("full_text off keeps note text out", all(t == "" for t in text))
    check("group rule by folder", nodes["Balcony Garden"]["b"] == "Making")
    check("group by frontmatter field and alias", nodes["The Power Broker"]["b"] == "Books")
    check("group colour and label passed to the page", data["cfg"]["groupLabel"] == "Area"
          and {"name": "Making", "color": "#123456"} in data["cfg"]["groups"])
    check("unknown views dropped", data["cfg"]["views"] == ["map", "galaxy"])
    check("daily notes start hidden unless asked for", data["cfg"]["dailyOn"] is False
          and index(os.path.join(tmp, "dn"), daily={"show": True})[1]["cfg"]["dailyOn"] is True)
    check("outside folder files become ghosts", data["ghosts"] >= 2 and nodes["CONFIG"]["g"] == 1 and nodes["CONFIG"]["b"] == "Making")

    # the repo listed as an outside folder: the sample vault (made-up dates) must stay out
    lone = os.path.join(tmp, "lone-vault")
    os.makedirs(lone)
    with open(os.path.join(lone, "Home.md"), "w", encoding="utf-8") as fh:
        fh.write("# Home\n")
    t2 = {n["t"] for n in index(os.path.join(tmp, "c"), vault=lone, outside_folders=[{"path": ROOT}])[1]["nodes"]}
    check("Windows scripts are plain ASCII", all(all(b < 128 for b in open(os.path.join(ROOT, "platforms", "windows", f), "rb").read())
                                                 for f in ("Visualizer.ps1", "install.ps1")))
    sys.path.insert(0, os.path.join(ROOT, "platforms", "windows"))
    import make_icon
    blob = make_icon.ico(sizes=(16, 32))
    check("Windows icon is a valid .ico", blob[:6] == b"\x00\x00\x01\x00\x02\x00" and len(blob) == 6 + 32 + (40 + 16 * 16 * 4 + 16 * 4) + (40 + 32 * 32 * 4 + 32 * 4))
    check("marked folders are left out of outside scans", "CONFIG" in t2 and "Balcony Garden" not in t2)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


COOKIE = {}


def get(url, post=False, headers=None, cookie=True):
    """Like the page's own requests: carries the session cookie unless cookie=False (another site's script)."""
    req = urllib.request.Request(url, data=b"" if post else None, headers=dict(COOKIE if cookie else {}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            if r.headers.get("Set-Cookie"):
                COOKIE["Cookie"] = r.headers["Set-Cookie"].split(";")[0]
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_server(tmp):
    folder = os.path.join(tmp, "s")
    port = free_port()
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "serve.py"), "--config", write_config(folder),
                             "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    base = "http://127.0.0.1:%d" % port
    try:
        status = page = None
        for _ in range(60):
            try:
                code, page = get(base + "/")           # the page comes first: it hands out the session cookie
                status = json.loads(get(base + "/api/status")[1])
                break
            except (urllib.error.URLError, OSError, ValueError):
                time.sleep(0.25)
        check("server starts and reports status", status is not None and status["sync_ok"] and status["notes"] == 19, status)
        check("status carries the version", status["version"] == open(os.path.join(ROOT, "VERSION")).read().strip())
        check("serves the page", code == 200 and b'id="sync"' in page)
        check("another site's script cannot read the index", get(base + "/data.js", cookie=False)[0] == 403
              and get(base + "/text.js", cookie=False)[0] == 403 and get(base + "/api/status", cookie=False)[0] == 403
              and get(base + "/api/live", cookie=False)[0] == 403
              and get(base + "/data.js", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403)
        check("refresh refused without the session cookie", get(base + "/api/refresh", post=True, headers={"X-LOV": "1"}, cookie=False)[0] == 403)
        check("serves the index", get(base + "/data.js")[1].startswith(b"window.VAULT=") and get(base + "/text.js")[0] == 200)
        check("serves vendored three.js", get(base + "/vendor/three/build/three.module.js")[0] == 200)
        check("refresh needs the local header", get(base + "/api/refresh", post=True)[0] == 403)
        code, body = get(base + "/api/refresh", post=True, headers={"X-LOV": "1"})
        check("refresh re-reads the vault", code == 200 and json.loads(body)["ok"] and json.loads(body)["rev"] == status["rev"])
        check("refuses a foreign Host header", get(base + "/api/status", headers={"Host": "evil.example"})[0] == 403)
        check("no path escape", get(base + "/..%2f..%2fREADME.md")[0] == 404 and get(base + "/custom/../config.json")[0] == 404)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_helpers():
    page = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    check("page loads nothing from the internet", "https://cdn" not in page and "http://" not in page.replace("http://www.w3.org", ""))
    notes = update.top_of_changelog("# Changelog\n\nintro\n\n## 9.9.9 — new\n\n- one\n- two\n\n## 0.1.0\n\n- old\n")
    check("update notes are the newest changelog section", notes.startswith("9.9.9") and "two" in notes and "old" not in notes)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "autostart.py"), "install", "--dry-run"],
                       capture_output=True, text=True)
    check("autostart dry run prints its file", r.returncode == 0 and "serve.py" in r.stdout, r.stderr)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "inspect_vault.py"), VAULT], capture_output=True, text=True,
                       encoding="utf-8")
    check("vault inspector", r.returncode == 0 and json.loads(r.stdout)["notes"] == 19, r.stderr)
    example = json.load(open(os.path.join(ROOT, "config.example.json"), encoding="utf-8"))
    check("example config only uses known settings", set(example) <= set(build_index.DEFAULTS), set(example) - set(build_index.DEFAULTS))


def test_live(tmp):
    import datetime
    import live
    logs = os.path.join(tmp, "claude", "projects", "-some-project")
    os.makedirs(os.path.join(logs, "abc123", "subagents"))
    now = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    note = os.path.join(VAULT, "Projects", "Balcony Garden.md")

    def line(kind, content, **extra):
        return json.dumps(dict({"type": kind, "timestamp": now, "cwd": VAULT, "sessionId": "abc123",
                                "message": {"role": kind, "content": content}}, **extra)) + "\n"
    with open(os.path.join(logs, "abc123.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(line("user", "Tidy the <b>garden</b> notes"))
        fh.write(json.dumps({"type": "ai-title", "aiTitle": "Garden tidy", "sessionId": "abc123"}) + "\n")
        fh.write(line("assistant", [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": note}}]))
        fh.write(line("assistant", [{"type": "tool_use", "id": "t2", "name": "Grep", "input": {"pattern": "drip", "path": VAULT}}]))
        fh.write(line("user", [{"type": "tool_result", "tool_use_id": "t2", "content": "Projects/Watering Notes.md\nHome.md:3: drip"}]))
        fh.write(line("assistant", [{"type": "tool_use", "id": "t3", "name": "Edit", "input": {"file_path": "Projects/Seed Log.md"}}]))
        fh.write(line("assistant", [{"type": "tool_use", "id": "t4", "name": "Bash",
                                     "input": {"description": "Show the health note",
                                               "command": "cat " + os.path.join(VAULT, "Areas", "Health.md").replace(" ", "\\ ")
                                               + " && python make.py --out '" + os.path.join(tmp, "out", "invoice-12.pdf") + "' | /usr/bin/tee x.log"}}]))
        # the same call repeated in a bookkeeping line must not count twice
        fh.write(json.dumps({"type": "api-request", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                                             "input": {"file_path": note}}]}}) + "\n")
        fh.write('{"type": "assistant", "half written')
    with open(os.path.join(logs, "abc123", "subagents", "helper.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(line("assistant", [{"type": "tool_use", "id": "s1", "name": "Write",
                                     "input": {"file_path": os.path.join(VAULT, "Reference", "Reading List.md")}}], isSidechain=True))
    with open(os.path.join(logs, "abc123", "subagents", "helper.meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"agentType": "general-purpose", "description": "Check the reading list"}, fh)
    cfg = build_index.load_config(write_config(os.path.join(tmp, "live"), live_dir=os.path.join(tmp, "claude", "projects")))
    cfg["codex_dir"] = os.path.join(tmp, "no-codex")      # the machine's own Codex sessions stay out of the test
    watcher = live.Live()
    r = watcher.poll(cfg)
    got = [(e["k"], e["c"][0] if e["c"] else "") for e in r["events"]]
    mains = [s for s in r.get("sessions", []) if not s.get("parent")]
    helpers = [s for s in r.get("sessions", []) if s.get("parent")]
    check("live view lists the session by its title", r["ok"] and len(mains) == 1 and mains[0]["name"] == "Garden tidy"
          and mains[0]["active"], r)
    check("live view lists a helper agent under its session, named by its task", len(helpers) == 1 and helpers[0]["parent"] == "abc123"
          and helpers[0]["name"] == "Check the reading list" and helpers[0]["id"] == "abc123/helper"
          and any(e["s"] == "abc123/helper" and e["k"] == "w" for e in r["events"]), r["sessions"])
    with open(os.path.join(logs, "abc123", "subagents", "helper.meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"description": "Check the reading list", "finished": True}, fh)
    old = time.time() - 300
    os.utime(os.path.join(logs, "abc123", "subagents", "helper.jsonl"), (old, old))
    late = live.Live().poll(cfg)
    check("live view drops a finished helper and hands its events to the session",
          [s["id"] for s in late["sessions"]] == ["abc123"] and len(late["events"]) == len(r["events"])
          and all(e["s"] == "abc123" for e in late["events"]), late["sessions"])
    check("live view: read, found, written, named in a command, and by a helper",
          sorted(got) == sorted([("r", "Projects/Balcony Garden"), ("f", "Projects/Watering Notes"), ("f", "Home"),
                                 ("w", "Projects/Seed Log"), ("f", "Areas/Health"), ("w", "Reference/Reading List"),
                                 ("a", ""), ("a", ""), ("f", "")]), got)
    check("live view: steps carry their plain description, files outside the vault their folder",
          any(e["k"] == "a" and e["n"] == "Show the health note" for e in r["events"])
          and any(e["k"] == "f" and e["n"] == "invoice-12.pdf" and e["d"].replace("\\", "/").endswith("/out") for e in r["events"]), r["events"])
    again = watcher.poll(cfg, r["seq"], r["epoch"])
    check("live view sends each event once", again["events"] == [] and again["seq"] == r["seq"])
    with open(os.path.join(logs, "abc123.jsonl"), "a", encoding="utf-8") as fh:
        fh.write('"}\n' + line("assistant", [{"type": "tool_use", "id": "t9", "name": "Write", "input": {"file_path": note}}]))
    more = watcher.poll(cfg, r["seq"], r["epoch"])
    check("live view picks up new lines only", [(e["k"], e["c"]) for e in more["events"]] == [("w", ["Projects/Balcony Garden"])], more["events"])
    off = live.Live().poll(dict(cfg, live=False))
    gone = live.Live().poll(dict(cfg, live_dir=os.path.join(tmp, "nowhere")))
    check("live view can be turned off, and says so when there are no logs", not off["ok"] and not gone["ok"])
    r2 = live.poll_with_state(cfg)
    r3 = live.poll_with_state(cfg, r2["seq"], r2["epoch"])
    check("live view keeps its place between separate runs", len(r2["events"]) == 10 and r3["events"] == [] and r3["epoch"] == r2["epoch"])

    # Codex keeps its own logs: sessions/<year>/<month>/<day>/rollout-<time>-<id>.jsonl
    cid, kid = "01a2d204-85f6-75b0-8970-c490d5cf0102", "01a2d204-85f6-75b0-8970-c490d5cf0999"
    cdir = os.path.join(tmp, "codex", "sessions", "2027", "01", "02")
    os.makedirs(cdir)

    def cx(kind, payload):
        return json.dumps({"timestamp": now, "type": kind, "payload": payload}) + "\n"

    def item(it):
        return cx("event_msg", {"type": "item_completed", "item": it})
    with open(os.path.join(cdir, "rollout-2027-01-02T10-00-00-%s.jsonl" % cid), "w", encoding="utf-8") as fh:
        fh.write(cx("session_meta", {"id": cid, "cwd": VAULT, "base_instructions": {"text": "x" * 9000}}))
        fh.write(cx("event_msg", {"type": "task_started"}))
        fh.write(cx("response_item", {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "<environment_context>x</environment_context>"}]}))
        fh.write(item({"type": "UserMessage", "content": [{"type": "text", "text": "Water the seed notes"}]}))
        fh.write(item({"type": "CommandExecution", "command": ["/bin/zsh", "-lc", "cat Home.md"], "cwd": "file://" + VAULT.replace("\\", "/"),
                       "parsed_cmd": [{"type": "read", "cmd": "cat Home.md", "name": "Home.md", "path": "Home.md"}]}))
        fh.write(item({"type": "CommandExecution", "command": ["/bin/zsh", "-lc", "rg -l drip"], "cwd": VAULT,
                       "parsed_cmd": [{"type": "search", "cmd": "rg -l drip", "query": "drip"}],
                       "aggregated_output": "Projects/Watering Notes.md\n"}))
        fh.write(cx("response_item", {"type": "custom_tool_call", "name": "apply_patch",
                                      "input": "*** Begin Patch\n*** Update File: Projects/Seed Log.md\n@@\n-a\n+b\n*** End Patch"}))
        fh.write(item({"type": "CommandExecution", "command": ["/bin/zsh", "-lc", "API_KEY=sk-secret123 /usr/bin/curl -H 'Authorization: Bearer tok-456' https://example.com"],
                       "cwd": VAULT, "parsed_cmd": [{"type": "unknown", "cmd": "API_KEY=sk-secret123 curl -H 'Authorization: Bearer tok-456' https://example.com"}]}))
        fh.write(item({"type": "McpToolCall", "server": "office", "tool": "send_message", "arguments": {"body": "done"}}))
    with open(os.path.join(cdir, "rollout-2027-01-02T10-01-00-%s.jsonl" % kid), "w", encoding="utf-8") as fh:
        fh.write(cx("session_meta", {"id": kid, "cwd": VAULT, "source": {"subagent": {"thread_spawn": {"parent_thread_id": cid}}}}))
        fh.write(item({"type": "UserMessage", "content": [{"type": "text", "text": "Check the health note"}]}))
        fh.write(item({"type": "FileChange", "changes": {os.path.join(VAULT, "Areas", "Health.md"): {"type": "update"}}}))
    with open(os.path.join(tmp, "codex", "session_index.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": cid, "thread_name": "Seed watering"}) + "\n")
    ccfg = dict(cfg, codex_dir=os.path.join(tmp, "codex", "sessions"))
    c = live.Live().poll(ccfg)
    cs = {s["id"]: s for s in c["sessions"] if s.get("app") == "codex"}
    cev = [(e["k"], e["c"][0] if e["c"] else e["n"]) for e in c["events"] if e["s"] == cid]
    check("live view lists a Codex session beside the Claude ones, named by its thread",
          c["ok"] and cid in cs and cs[cid]["name"] == "Seed watering" and cs[cid]["active"] and "abc123" in [s["id"] for s in c["sessions"]], c["sessions"])
    check("live view: a Codex session's reads, finds, patches and steps",
          cev == [("a", "Read a file"), ("r", "Home"), ("a", "Search files"), ("f", "Projects/Watering Notes"), ("w", "Projects/Seed Log"),
                  ("a", "Run curl"), ("a", "send message")], cev)
    check("live view never keeps a Codex command line (it can hold keys)", "secret123" not in json.dumps(c) and "tok-456" not in json.dumps(c))
    labels = [live.shell_label(x) for x in ('TOKEN="abc def" curl https://x', "PW=a\\ b ./deploy-prod-hunter2 --go", "echo 'unfinished",
                                            "/usr/bin/git status", "sudo -u root thing", "")]
    check("live view names a shell step only from a fixed list of programs",
          labels == ["Run curl", "Run a command", "Run a command", "Run git", "Run a command", "Run a command"], labels)
    live.poll_with_state(ccfg)
    mode = os.stat(os.path.join(ccfg["data_dir"], ".live.json")).st_mode & 0o777
    check("live view's saved state is readable by you only", os.name == "nt" or mode == 0o600, oct(mode))
    check("live view groups a Codex helper thread under the thread that started it",
          cid + "/" + kid in cs and cs[cid + "/" + kid]["parent"] == cid and cs[cid + "/" + kid]["name"] == "Check the health note"
          and any(e["s"] == cid + "/" + kid and e["k"] == "w" and e["c"] == ["Areas/Health"] for e in c["events"]), cs)
    only = live.Live().poll(dict(ccfg, live_dir=os.path.join(tmp, "nowhere")))
    none = live.Live().poll(dict(ccfg, live_codex=False))
    check("live view works with Codex alone, and Codex can be left out",
          only["ok"] and [s["id"] for s in only["sessions"] if not s.get("parent")] == [cid]
          and none["ok"] and not any(s.get("app") == "codex" for s in none["sessions"]), only)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_indexer(tmp)
        test_live(tmp)
        test_server(tmp)
        test_helpers()
    print("\nAll %d checks passed." % len(done))


if __name__ == "__main__":
    main()
