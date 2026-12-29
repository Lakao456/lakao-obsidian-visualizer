#!/bin/bash
# Builds "Obsidian Visualizer.app" into platforms/mac/build/ (needs the Xcode command line tools: xcode-select --install).
# Run again after an update, then copy the app over the installed one (see the last line this prints).
set -euo pipefail
cd "$(dirname "$0")"
SRC="../.."                               # the repo root
APP="build/Obsidian Visualizer.app"
TMP="${TMPDIR:-/tmp}/lov-build"
rm -rf "$APP" "$TMP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/tools" "$TMP/icon.iconset" "$TMP/mc"

cp -R "$SRC/web" "$APP/Contents/Resources/web"
cp "$SRC/tools/build_index.py" "$SRC/tools/live.py" "$APP/Contents/Resources/tools/"
cp "$SRC/VERSION" "$APP/Contents/Resources/"

swiftc -O -module-cache-path "$TMP/mc" -o "$TMP/make_icon" make_icon.swift
"$TMP/make_icon" "$TMP/icon.iconset"
# Pack the PNGs into an .icns by hand (iconutil does not run inside every sandbox).
python3 - "$TMP/icon.iconset" "$APP/Contents/Resources/AppIcon.icns" <<'PY'
import struct, sys
src, out = sys.argv[1], sys.argv[2]
kinds = [("icp4", "16x16"), ("icp5", "32x32"), ("ic07", "128x128"), ("ic08", "256x256"), ("ic09", "512x512"),
         ("ic10", "512x512@2x"), ("ic11", "16x16@2x"), ("ic12", "32x32@2x"), ("ic13", "128x128@2x"), ("ic14", "256x256@2x")]
body = b""
for code, name in kinds:
    png = open(f"{src}/icon_{name}.png", "rb").read()
    body += code.encode() + struct.pack(">I", len(png) + 8) + png
open(out, "wb").write(b"icns" + struct.pack(">I", len(body) + 8) + body)
PY

cat > "$TMP/Info.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Obsidian Visualizer</string>
  <key>CFBundleDisplayName</key><string>Obsidian Visualizer</string>
  <key>CFBundleIdentifier</key><string>local.obsidian-visualizer-app</string>
  <key>CFBundleExecutable</key><string>ObsidianVisualizer</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>__VERSION__</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSDocumentsFolderUsageDescription</key><string>Obsidian Visualizer reads the notes in your vault to build the graph and the search.</string>
  <key>NSRemovableVolumesUsageDescription</key><string>Obsidian Visualizer reads Markdown files in the outside folders you listed on external drives.</string>
</dict></plist>
P
sed "s/__VERSION__/$(cat "$SRC/VERSION")/" "$TMP/Info.plist" > "$APP/Contents/Info.plist"

swiftc -O -module-cache-path "$TMP/mc" -framework Cocoa -framework WebKit -o "$APP/Contents/MacOS/ObsidianVisualizer" main.swift
codesign --force --deep -s - "$APP"
echo "Built: $(pwd)/$APP"
echo "Install: ditto \"$(pwd)/$APP\" \"$HOME/Applications/Obsidian Visualizer.app\""
