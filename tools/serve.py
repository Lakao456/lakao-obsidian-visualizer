#!/usr/bin/env python3
"""Run the visualizer on this machine: http://127.0.0.1:8765

    python3 tools/serve.py            # index the vault, serve the page, keep both fresh
    python3 tools/serve.py --open     # ...and open it in the browser
    python3 tools/serve.py --config other.json --port 9000

What it does:
  - serves web/ and the index (data.js, text.js) to this machine only
  - reads the vault again every `sync_minutes` and when the page's Refresh button is pressed
  - checks GitHub for a newer version a few times a day; the page then offers the update

Standard library only. Nothing leaves the machine except the `git fetch` of the update check
(turn that off with "check_updates": false).
"""
import argparse
import datetime as dt
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_index  # noqa: E402
import live  # noqa: E402
import update  # noqa: E402

ROOT = build_index.ROOT
WEB = os.path.join(ROOT, "web")
CUSTOM = os.path.join(ROOT, "custom")
UPDATE_EVERY = 6 * 3600

STATE = {"last_sync": "", "sync_ok": True, "sync_msg": "", "rev": "", "notes": 0,
         "update": {"available": False, "latest": "", "notes": "", "channel": "release", "error": ""}}
LOCK = threading.Lock()
LIVE = live.Live()
LIVE_LOCK = threading.Lock()
ARGS = None
CFG = {}
SERVER = None
TOKEN = ""


def session_token():
    """A random secret kept next to the index. The page gets it as a cookie that browsers only send
    back from this page itself, so a script on another website cannot fetch the notes index."""
    os.makedirs(CFG["data_dir"], exist_ok=True)
    path = os.path.join(CFG["data_dir"], ".session")
    try:
        tok = open(path, encoding="utf-8").read().strip()
    except OSError:
        tok = ""
    if len(tok) < 20:
        tok = secrets.token_urlsafe(24)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(tok)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return tok


def load():
    global CFG
    CFG = build_index.load_config(ARGS.config)
    return CFG


def sync():
    """Read the vault again. One run at a time; the config is re-read so edits apply without a restart."""
    with LOCK:
        lines = []
        try:
            summary = build_index.build(load(), log=lines.append)
            STATE.update(sync_ok=True, sync_msg="; ".join(lines), rev=summary["rev"], notes=summary["notes"])
        except SystemExit as e:
            STATE.update(sync_ok=False, sync_msg=str(e))
        except Exception as e:       # a broken note must not take the server down
            STATE.update(sync_ok=False, sync_msg="%s: %s" % (type(e).__name__, e))
        STATE["last_sync"] = dt.datetime.now().strftime("%H:%M")
        try:
            with open(os.path.join(CFG.get("data_dir") or os.path.join(ROOT, "data"), "last_sync.log"), "w", encoding="utf-8") as fh:
                fh.write("%s %s\n%s\n" % (dt.datetime.now().isoformat(timespec="seconds"),
                                          "ok" if STATE["sync_ok"] else "FAILED", STATE["sync_msg"]))
        except OSError:
            pass
        return {"ok": STATE["sync_ok"], "at": STATE["last_sync"], "msg": STATE["sync_msg"], "rev": STATE["rev"]}


def background():
    last_sync, last_check = time.time(), 0.0
    while True:
        time.sleep(20)
        now = time.time()
        minutes = CFG.get("sync_minutes") or 0
        if minutes and now - last_sync >= minutes * 60:
            last_sync = now
            sync()
        if CFG.get("check_updates", True) and now - last_check >= UPDATE_EVERY:
            last_check = now
            STATE["update"] = update.check(CFG.get("channel", "release"))


def restart_soon():
    """After an update the server's own code is new: start a fresh copy and leave."""
    def go():
        time.sleep(0.6)
        SERVER.server_close()
        if os.environ.get("LOV_SUPERVISED"):     # started at login on macOS: launchd starts the fresh copy itself
            os._exit(0)
        subprocess.Popen([sys.executable, os.path.abspath(__file__)] + [a for a in sys.argv[1:] if a != "--open"],
                         env=dict(os.environ, LOV_WAIT_FOR_PORT="1"))
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "LOV"

    def log_message(self, *a):
        pass

    def local(self):
        """Only this machine, and only when addressed as localhost (blocks other sites' scripts and DNS tricks)."""
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def own_page(self):
        """True only for requests made by the visualizer page itself: the browser says the request is not
        cross-site, and it carries the session cookie (SameSite=Strict, so other sites' requests never do)."""
        if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            return False
        cookies = [c.strip() for c in (self.headers.get("Cookie") or "").split(";")]
        return any(secrets.compare_digest(c, "lov=" + TOKEN) for c in cookies)

    def send(self, code, body, ctype="application/json", cookie=False):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if cookie:
            self.send_header("Set-Cookie", "lov=%s; Path=/; HttpOnly; SameSite=Strict" % TOKEN)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def file(self, base, rel, cookie=False):
        full = os.path.realpath(os.path.join(base, rel))
        if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
            return self.send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".js"):
            ctype = "text/javascript"
        if ctype.startswith("text/") or ctype == "application/json":
            ctype += "; charset=utf-8"
        with open(full, "rb") as fh:
            self.send(200, fh.read(), ctype, cookie)

    def do_GET(self):
        if not self.local():
            return self.send(403, b"local use only", "text/plain")
        path = self.path.split("?")[0].lstrip("/")
        # Anything that holds or describes the notes is only for the page itself, never for another site's script.
        if (path.startswith("api/") or path.startswith("custom/") or path in ("data.js", "text.js")) and not self.own_page():
            return self.send(403, b"only the visualizer page may read this", "text/plain")
        if path == "api/status":
            return self.send(200, dict(STATE, version=update.local_version(), channel=CFG.get("channel", "release"),
                                       sync_minutes=CFG.get("sync_minutes") or 0))
        if path == "api/live":
            # Only runs while the page's Live panel is open and asking; reads Claude Code's session logs on this machine.
            q = dict(p.split("=", 1) for p in self.path.partition("?")[2].split("&") if "=" in p)
            with LIVE_LOCK:
                try:
                    return self.send(200, LIVE.poll(CFG, int(q.get("since") or 0), q.get("epoch", "")))
                except Exception as e:
                    return self.send(200, {"ok": False, "msg": "%s: %s" % (type(e).__name__, e)})
        if path in ("data.js", "text.js"):
            return self.file(CFG["data_dir"], path)
        if path.startswith("custom/"):
            return self.file(CUSTOM, path[7:])
        path = path or "index.html"
        return self.file(WEB, path, cookie=path == "index.html")

    do_HEAD = do_GET

    def do_POST(self):
        # The X-LOV header cannot be sent by another site's page without a permission this server never gives.
        if not self.local() or self.headers.get("X-LOV") != "1" or not self.own_page():
            return self.send(403, {"ok": False, "msg": "local use only"})
        path = self.path.split("?")[0].lstrip("/")
        if path == "api/refresh":
            return self.send(200, sync())
        if path == "api/update":
            ok, msg = update.apply(CFG.get("channel", "release"))
            self.send(200, {"ok": ok, "msg": msg})
            if ok:
                restart_soon()
            return
        self.send(404, {"ok": False, "msg": "unknown"})


def main():
    global ARGS, SERVER, TOKEN
    ap = argparse.ArgumentParser(description="Serve the visualizer on this machine.")
    ap.add_argument("--config", help="config file (default: config.json in the repo root)")
    ap.add_argument("--port", type=int, help="port (default: from the config, 8765)")
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    ARGS = ap.parse_args()
    load()
    port = ARGS.port or int(CFG.get("port") or 8765)
    TOKEN = session_token()

    deadline = time.time() + (12 if os.environ.get("LOV_WAIT_FOR_PORT") else 0)
    while True:
        try:
            SERVER = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError as e:
            if time.time() >= deadline:
                raise SystemExit("Port %d is in use (%s). Is the visualizer already running? "
                                 "Set another \"port\" in config.json or pass --port." % (port, e))
            time.sleep(0.5)

    url = "http://127.0.0.1:%d/" % port
    print("Reading the vault: " + CFG["vault"], flush=True)
    r = sync()
    print(("Indexed. " if r["ok"] else "Indexing FAILED: ") + r["msg"], flush=True)
    threading.Thread(target=background, daemon=True).start()
    print("Visualizer running at " + url + "  (Ctrl+C to stop)", flush=True)
    if ARGS.open:
        webbrowser.open(url)
    try:
        SERVER.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
