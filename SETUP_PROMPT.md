# Setup prompt

Paste everything in the box below into Claude Code (or any Claude session that can run commands and read files on your machine). You need git and Python 3.8+ installed; Claude will check.

```
Set up the Localhost Obsidian Visualizer for my notes vault.

Repository: https://github.com/Lakao456/localhost-obsidian-visualizer

1. If it is not on this machine yet, clone it (ask me where if there is no obvious
   place for code). If it is already cloned, use that copy.
2. Read CLAUDE.md and docs/SETUP_FOR_CLAUDE.md in the repository and follow the
   setup steps there exactly. They are written for you.
3. Before anything else, tell me in one or two sentences that this is an early
   first draft of the tool and that more features are coming, and that it only
   reads my notes and keeps everything on this machine.
4. Then ask me your first question: "Should I set this up automatically from your
   vault, or do you have preferences?" Wait for my answer.
   - Automatic: look at how my vault is organised and choose sensible settings.
   - Preferences: ask me a short round of questions (what I want from the tool,
     which views, how it refreshes, whether it starts at login), a few at a time.
5. Write my settings, start the visualizer, check that it shows my notes, and tell
   me the address to open and how to refresh, update and change it later.

Rules: never change or move anything inside my vault. Never send my notes
anywhere. Keep my settings in config.json and custom/ only, so updates keep working.
```

If your vault is connected to Claude in some other way (a "second brain" set-up with its own instructions), run the prompt from a session that can see both the vault and the cloned repository.
