# Native Mac window (optional)

The browser route (`python3 tools/serve.py --open`) is the supported way to run the visualizer and needs none of this. This folder builds the same page into a small Mac app with its own window, a menu bar icon, hourly sync and a start-at-login switch.

```
xcode-select --install        # once, if the Swift compiler is missing
./platforms/mac/build.sh
```

The script prints the command that copies the app into `~/Applications`.

- On first launch the app asks for your vault folder. Its settings and index live in `~/Library/Application Support/Obsidian Visualizer/`; the menu bar icon has **Edit Settings (config.json)…**, which takes the same settings as `docs/CONFIG.md`.
- The app does not update itself and does not show the update prompt. After `python3 tools/update.py --apply`, run `build.sh` again and copy the new app over the old one.
- It is ad-hoc signed, so it runs on the Mac that built it. It is not notarised for handing to other people.
