#!/usr/bin/env python3
"""Check for, and apply, updates from GitHub.

    python3 tools/update.py            # is there an update on my channel?
    python3 tools/update.py --apply    # install it

Channels are branches: "release" is main (stable), "dev" is the testing branch.
An update is a fast-forward `git pull`, so it only works in a git clone, and it
refuses to run when tracked files were edited by hand. Personal settings live in
config.json, data/ and custom/, which git ignores, so an update never touches them.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRANCH = {"release": "main", "dev": "dev"}


def git(*args, timeout=40):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")       # never hang waiting for a password
    try:
        r = subprocess.run(("git", "-C", ROOT) + args, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except FileNotFoundError:
        return 127, "", "git is not installed"
    except subprocess.TimeoutExpired:
        return 124, "", "git took too long (no network?)"


def local_version():
    try:
        return open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    except OSError:
        return "0"


def top_of_changelog(text):
    """The newest section of CHANGELOG.md: from the first '## ' heading to the next."""
    out = []
    for line in text.splitlines():
        if line.startswith("## "):
            if out:
                break
            out.append(line[3:].strip())
        elif out:
            out.append(line)
    return "\n".join(out).strip()[:1200]


def check(channel="release"):
    """{'available': bool, 'latest': str, 'notes': str, 'channel': str, 'error': str}"""
    branch = BRANCH.get(channel, "main")
    res = {"available": False, "latest": "", "notes": "", "channel": channel, "error": ""}
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        res["error"] = "not a git clone, so updates cannot be checked"
        return res
    code, _, err = git("fetch", "--quiet", "origin", branch)
    if code:
        res["error"] = "could not reach GitHub: " + (err.splitlines()[-1] if err else "git fetch failed")
        return res
    code, behind, _ = git("rev-list", "--count", "HEAD..origin/" + branch)
    if code or not behind.isdigit():
        res["error"] = "could not compare with origin/" + branch
        return res
    res["available"] = int(behind) > 0
    if res["available"]:
        res["latest"] = git("show", "origin/%s:VERSION" % branch)[1].strip()
        res["notes"] = top_of_changelog(git("show", "origin/%s:CHANGELOG.md" % branch)[1])
    return res


def apply(channel="release"):
    """Fast-forward to the newest commit on the channel. Returns (ok, message)."""
    branch = BRANCH.get(channel, "main")
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return False, "This copy is not a git clone. Download the repository again, or clone it with git."
    code, dirty, _ = git("status", "--porcelain", "--untracked-files=no")
    if code:
        return False, "git status failed."
    if dirty:
        files = ", ".join(line.split(None, 1)[-1] for line in dirty.splitlines()[:6])
        return False, ("These core files were edited by hand: %s. An update would overwrite them. "
                       "Move the changes into custom/ or config.json (or commit them on your own branch), then try again." % files)
    code, _, err = git("fetch", "--quiet", "origin", branch)
    if code:
        return False, "Could not reach GitHub: " + (err or "git fetch failed")
    current = git("rev-parse", "--abbrev-ref", "HEAD")[1]
    if current != branch:
        code, _, err = git("checkout", branch)
        if code:
            code, _, err = git("checkout", "-b", branch, "--track", "origin/" + branch)
        if code:
            return False, "Could not switch to the %s branch: %s" % (branch, err)
    code, _, err = git("merge", "--ff-only", "origin/" + branch)
    if code:
        return False, "Your copy has commits that are not on GitHub, so it cannot be fast-forwarded: " + err
    return True, "Updated to version %s (%s channel)." % (local_version(), channel)


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    channel = "release"
    try:
        import build_index
        channel = build_index.load_config().get("channel", "release")
    except SystemExit:
        pass
    if "--channel" in sys.argv:
        channel = sys.argv[sys.argv.index("--channel") + 1]
    if "--apply" in sys.argv:
        ok, msg = apply(channel)
        print(msg)
        sys.exit(0 if ok else 1)
    r = check(channel)
    if r["error"]:
        print("Update check failed:", r["error"])
        sys.exit(1)
    if r["available"]:
        print("Update available on the %s channel: %s (you have %s)\n\n%s\n\nInstall it with: python3 tools/update.py --apply"
              % (channel, r["latest"], local_version(), r["notes"]))
    else:
        print("Up to date: version %s on the %s channel." % (local_version(), channel))


if __name__ == "__main__":
    main()
