# Contributing

## Branches

| Branch | Channel | What it is |
|---|---|---|
| `main` | release | Stable. Everyone on the default channel runs this. Only receives tested merges from `dev` |
| `dev` | dev | The testing playground. All work lands here first |

1. Branch off `dev` (`git switch -c my-change dev`).
2. Make the change. Run `python3 tests/smoke_test.py`. For page changes, open the page and look.
3. Open a pull request **against `dev`**. The tests run on macOS, Windows and Linux; all three must pass.

Never commit `config.json`, `data/` or `custom/`. They hold someone's personal settings and note text.

## Releasing (maintainer)

1. On `dev`: raise `VERSION` and add a section at the top of `CHANGELOG.md`. Its first lines are what people see in the page's update prompt, so write them for users.
2. Open a pull request from `dev` to `main` and merge it once the tests pass. Use a merge commit or fast-forward, not squash, so `dev` and `main` keep a shared history and installs can fast-forward.
3. Tag the merge: `git tag v0.2.0 && git push --tags`.

Installs notice the new commit on their channel within a few hours and show the update prompt.

## Ground rules for the core

- Python standard library only, Python 3.8+. No build step for the page: `web/index.html` stays one file, with three.js vendored in `web/vendor/`.
- Paths inside the index always use `/`. Use `os.path` for anything that touches the disk.
- The vault is read-only. The server binds to `127.0.0.1` only.
- Anything personal must be reachable through `config.json` or `custom/`. If a person has to edit a tracked file to get what they want, that is a missing setting: add one.
- A new setting needs a default in `tools/build_index.py`, a row in `docs/CONFIG.md`, and a check in `tests/smoke_test.py`.

## Platform ports

The core is the same on every platform, so a port is only the platform-specific wrapper: a native window, a tray icon, an installer. Put it in `platforms/<name>/` with its own README, keep the core working without it, and do not change core behaviour for one platform. `platforms/mac/` is the model: it wraps the same `web/` and `tools/build_index.py`, and adds nothing the browser route lacks except the window and the menu bar icon.

`platforms/windows/` is the Windows tray app; its README lists the known gaps. Its scripts are checked on GitHub's Windows runners by `Visualizer.ps1 -SelfTest`.
