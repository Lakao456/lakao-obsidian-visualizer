#!/usr/bin/env python3
"""Start the visualizer's local server when you log in (optional).

    python3 tools/autostart.py install     # start at login, and start now
    python3 tools/autostart.py remove
    python3 tools/autostart.py status
    python3 tools/autostart.py install --dry-run   # only print what would be written

macOS:   a LaunchAgent in ~/Library/LaunchAgents
Windows: a small script in the Startup folder (runs hidden, no console window)
Linux:   a .desktop file in ~/.config/autostart
Each is one small file; `remove` deletes it. Nothing else is changed.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVE = os.path.join(ROOT, "tools", "serve.py")
LABEL = "local.obsidian-visualizer"


def target():
    """(path of the file to write, its contents, command that starts it now or None)"""
    py = sys.executable
    if sys.platform == "darwin":
        path = os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)
        log = os.path.join(ROOT, "data", "serve.log")
        body = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>%s</string>
  <key>ProgramArguments</key><array><string>%s</string><string>%s</string></array>
  <key>EnvironmentVariables</key><dict><key>LOV_SUPERVISED</key><string>1</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>%s</string>
  <key>StandardErrorPath</key><string>%s</string>
</dict></plist>
""" % (LABEL, py, SERVE, log, log)
        return path, body, ["launchctl", "load", "-w", path]
    if os.name == "nt":
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        pyw = pyw if os.path.exists(pyw) else py
        path = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Microsoft", "Windows", "Start Menu",
                            "Programs", "Startup", "Obsidian Visualizer.vbs")
        body = 'CreateObject("WScript.Shell").Run """%s"" ""%s""", 0, False\r\n' % (pyw, SERVE)
        return path, body, ["wscript.exe", path]
    path = os.path.expanduser("~/.config/autostart/obsidian-visualizer.desktop")
    body = "[Desktop Entry]\nType=Application\nName=Obsidian Visualizer\nExec=%s %s\nX-GNOME-Autostart-enabled=true\n" % (py, SERVE)
    return path, body, None


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    dry = "--dry-run" in sys.argv
    path, body, start = target()
    if cmd == "status":
        print("Start at login is %s (%s)" % ("ON" if os.path.exists(path) else "off", path))
    elif cmd == "install":
        if dry:
            print("Would write %s:\n\n%s" % (path, body))
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        print("Start at login is ON: " + path)
        if start:
            try:
                if sys.platform == "darwin":
                    subprocess.run(["launchctl", "unload", path], capture_output=True)
                subprocess.run(start, capture_output=True, timeout=20)
                print("Started now.")
            except (OSError, subprocess.TimeoutExpired) as e:
                print("Could not start it now (%s). It will start at the next login." % e)
        if sys.platform == "darwin":
            print("macOS may ask once to let Python read the folder your vault is in. Allow it, or the sync fails.")
    elif cmd == "remove":
        if dry:
            print("Would delete " + path)
            return
        if sys.platform == "darwin" and os.path.exists(path):
            subprocess.run(["launchctl", "unload", "-w", path], capture_output=True)
        if os.path.exists(path):
            os.remove(path)
        print("Start at login is off.")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
