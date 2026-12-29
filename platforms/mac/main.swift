// Obsidian Visualizer: an optional native Mac window around web/index.html (the browser + tools/serve.py route needs none of this).
// It serves the page from the app bundle, runs tools/build_index.py at launch, every hour and on request,
// and keeps its settings (config.json) and the index in ~/Library/Application Support/Obsidian Visualizer/.
import Cocoa
import WebKit

let appName = "Obsidian Visualizer"
let fm = FileManager.default
let webDir = Bundle.main.resourceURL!.appendingPathComponent("web")
let toolsDir = Bundle.main.resourceURL!.appendingPathComponent("tools")
let dataDir: URL = {
    let u = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent(appName)
    try? fm.createDirectory(at: u, withIntermediateDirectories: true)
    return u
}()
let args = CommandLine.arguments
let selfTest = args.contains("--selftest")
let agentPlist = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents/local.obsidian-visualizer-app.plist")

let configFile = dataDir.appendingPathComponent("config.json")

// First run: ask which folder is the vault and write a minimal config.json. Everything else is edited in that file.
func ensureConfig() -> Bool {
    if fm.fileExists(atPath: configFile.path) { return true }
    var vault = UserDefaults.standard.string(forKey: "vault")
    if vault == nil && !selfTest {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true; panel.canChooseFiles = false; panel.allowsMultipleSelection = false
        panel.message = "Choose your vault: the folder that holds your notes."; panel.prompt = "Use This Vault"
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK { vault = panel.url?.path }
    }
    guard let v = vault, let data = try? JSONSerialization.data(withJSONObject: ["vault": v], options: [.prettyPrinted]) else { return false }
    return (try? data.write(to: configFile)) != nil
}

// Serves sbg://app/... : data.js and text.js from Application Support, everything else from the bundle.
final class Files: NSObject, WKURLSchemeHandler {
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let url = task.request.url!
        var rel = String(url.path.dropFirst())
        if rel.isEmpty { rel = "index.html" }
        if rel == "api/live" { return live(task, url) }
        let isData = rel == "data.js" || rel == "text.js"
        let file = (isData ? dataDir : webDir).appendingPathComponent(rel)
        guard !rel.contains(".."), var data = try? Data(contentsOf: file) else {
            task.didFailWithError(NSError(domain: NSURLErrorDomain, code: NSURLErrorFileDoesNotExist))
            return
        }
        if rel == "index.html", let s = String(data: data, encoding: .utf8) {
            // The page asks a CDN for three.js so it also works in a browser; the app carries its own copy.
            data = Data(s.replacingOccurrences(of: "https://cdn.jsdelivr.net/npm/three@0.170.0/", with: "/vendor/three/").utf8)
        }
        let types = ["html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "json": "application/json", "png": "image/png", "svg": "image/svg+xml"]
        let head = ["Content-Type": types[file.pathExtension] ?? "application/octet-stream", "Content-Length": "\(data.count)", "Cache-Control": "no-store"]
        task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: head)!)
        task.didReceive(data)
        task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) { stopped.insert(ObjectIdentifier(task)) }

    // The Live panel: which notes the running Claude Code sessions touch. tools/live.py reads their logs; no tokens involved.
    private var stopped = Set<ObjectIdentifier>()
    private let liveQueue = DispatchQueue(label: "live")
    private func live(_ task: WKURLSchemeTask, _ url: URL) {
        let q = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        let since = q.first { $0.name == "since" }?.value ?? "0", epoch = q.first { $0.name == "epoch" }?.value ?? ""
        let id = ObjectIdentifier(task)
        stopped.remove(id)
        liveQueue.async {
            let p = Process(), pipe = Pipe()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = [toolsDir.appendingPathComponent("live.py").path, "--config", configFile.path, "--out", dataDir.path,
                           "--json", "--since", String(Int(since) ?? 0), "--epoch", epoch.filter { $0.isLetter || $0.isNumber }]
            p.standardOutput = pipe
            p.standardError = FileHandle.nullDevice
            var data = Data("{\"ok\": false, \"msg\": \"Could not start python3.\"}".utf8)
            if (try? p.run()) != nil {
                let out = pipe.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                if p.terminationStatus == 0, !out.isEmpty { data = out }
                else { data = Data("{\"ok\": false, \"msg\": \"The session logs could not be read.\"}".utf8) }
            }
            DispatchQueue.main.async {
                if self.stopped.remove(id) != nil { return }          // the page went away while we were reading
                let head = ["Content-Type": "application/json", "Content-Length": "\(data.count)", "Cache-Control": "no-store"]
                task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: head)!)
                task.didReceive(data)
                task.didFinish()
            }
        }
    }
}

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, NSWindowDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var status: NSStatusItem!
    var lastItem: NSMenuItem!
    var loginItem: NSMenuItem!
    var syncing = false
    var lastSync: Date?
    var lastText = "not yet"
    var timer: Timer?
    var loaded = false

    func applicationDidFinishLaunching(_ note: Notification) {
        // First run: pick the vault, and switch on start at login.
        _ = ensureConfig()
        if !selfTest && !UserDefaults.standard.bool(forKey: "loginAsked") { UserDefaults.standard.set(true, forKey: "loginAsked"); setLogin(true) }

        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(Files(), forURLScheme: "sbg")
        cfg.userContentController.add(self, name: "sbg")
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        if #available(macOS 13.3, *) { web.isInspectable = true }

        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1600, height: 1000)
        let size = NSSize(width: min(1640, screen.width * 0.92), height: min(1040, screen.height * 0.92))
        window = NSWindow(contentRect: NSRect(origin: .zero, size: size), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = appName
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(red: 0.024, green: 0.027, blue: 0.047, alpha: 1)
        window.appearance = NSAppearance(named: .darkAqua)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("main")
        buildMenus()

        if fm.fileExists(atPath: dataDir.appendingPathComponent("data.js").path) { loadPage() }
        if !args.contains("--background") { showWindow() }
        sync()
        timer = Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { [weak self] _ in self?.sync() }
        timer?.tolerance = 120
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            if let s = self, s.lastSync == nil || Date().timeIntervalSince(s.lastSync!) > 3600 { s.sync() }
        }
        if selfTest { DispatchQueue.main.asyncAfter(deadline: .now() + 14) { self.runSelfTest() } }
    }

    func loadPage() { loaded = true; web.load(URLRequest(url: URL(string: "sbg://app/index.html")!)) }

    @objc func showWindow() {
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(web)
        NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool { showWindow(); return true }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }   // keeps syncing in the background

    // ---- sync: run the export, then tell the page
    @objc func sync() {
        if syncing { return }
        syncing = true
        lastItem.title = "Syncing…"
        web.evaluateJavaScript("window.__sbgSyncing && __sbgSyncing()", completionHandler: nil)
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [toolsDir.appendingPathComponent("build_index.py").path, "--config", configFile.path, "--out", dataDir.path]
        p.standardOutput = pipe
        p.standardError = pipe
        p.terminationHandler = { proc in
            let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            DispatchQueue.main.async { self.synced(ok: proc.terminationStatus == 0, out: out) }
        }
        do { try p.run() } catch { synced(ok: false, out: "Could not start python3: \(error.localizedDescription)") }
    }

    func synced(ok: Bool, out: String) {
        syncing = false
        let f = DateFormatter(); f.dateFormat = "HH:mm"
        let stamp = DateFormatter(); stamp.dateFormat = "yyyy-MM-dd HH:mm:ss"
        try? "\(stamp.string(from: Date()))  \(ok ? "ok" : "FAILED")\n\(out)".write(to: dataDir.appendingPathComponent("last_sync.log"), atomically: true, encoding: .utf8)
        if ok { lastSync = Date(); lastText = f.string(from: lastSync!) }
        lastItem.title = ok ? "Last synced \(lastText)" : "Last sync failed (see last_sync.log)"
        if !loaded { if ok { loadPage() }; return }
        let msg = String(out.suffix(300))
        let payload: [String: Any] = ["ok": ok, "at": lastText, "msg": msg]
        let json = String(data: try! JSONSerialization.data(withJSONObject: payload), encoding: .utf8)!
        web.evaluateJavaScript("window.__sbgLast = \(ok ? "'\(lastText)'" : "window.__sbgLast"); typeof window.__sbgSynced") { r, _ in
            if (r as? String) == "function" { self.web.evaluateJavaScript("__sbgSynced(\(json))", completionHandler: nil) }
            else if ok { self.web.reload() }      // the page had no data yet
        }
    }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
        if (message.body as? String) == "refresh" { sync() }
    }

    // ---- links that leave the page (Obsidian, web) open in their own apps
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.cancel) }
        if url.scheme == "sbg" || url.scheme == "about" { return decisionHandler(.allow) }
        openOutside(url)
        decisionHandler(.cancel)
    }
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url { openOutside(url) }
        return nil
    }
    // Links come from note text, so only web and Obsidian links are opened. A file link is shown in Finder,
    // never launched, and every other kind of link is ignored.
    func openOutside(_ url: URL) {
        switch (url.scheme ?? "").lowercased() {
        case "http", "https", "obsidian": NSWorkspace.shared.open(url)
        case "file": if fm.fileExists(atPath: url.path) { NSWorkspace.shared.activateFileViewerSelecting([url]) }
        default: break
        }
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if lastSync != nil { web.evaluateJavaScript("window.__sbgLast = '\(lastText)'; var e = document.getElementById('synclbl'); if (e && !document.getElementById('sync').classList.contains('busy')) e.textContent = 'Synced \(lastText)';", completionHandler: nil) }
        window.makeFirstResponder(web)
    }

    // ---- start at login: a LaunchAgent that opens the app in the background
    var loginOn: Bool { fm.fileExists(atPath: agentPlist.path) }
    func setLogin(_ on: Bool) {
        if on {
            let plist: [String: Any] = ["Label": "local.obsidian-visualizer-app", "RunAtLoad": true,
                                        "ProgramArguments": ["/usr/bin/open", "-g", "-a", Bundle.main.bundlePath, "--args", "--background"]]
            try? fm.createDirectory(at: agentPlist.deletingLastPathComponent(), withIntermediateDirectories: true)
            (plist as NSDictionary).write(to: agentPlist, atomically: true)
        } else { try? fm.removeItem(at: agentPlist) }
        loginItem?.state = loginOn ? .on : .off
    }
    @objc func toggleLogin() { setLogin(!loginOn) }
    @objc func editOutside() { if ensureConfig() { NSWorkspace.shared.open(configFile) } }
    @objc func showData() { NSWorkspace.shared.open(dataDir) }
    @objc func reloadPage() { web.evaluateJavaScript("document.getElementById('sync') ? document.getElementById('sync').click() : location.reload()", completionHandler: nil) }

    func buildMenus() {
        let main = NSMenu()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About \(appName)", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide \(appName)", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit \(appName)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let appItem = NSMenuItem(); appItem.submenu = appMenu; main.addItem(appItem)

        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let editItem = NSMenuItem(); editItem.submenu = edit; main.addItem(editItem)

        let vault = NSMenu(title: "Vault")
        vault.addItem(withTitle: "Refresh Now", action: #selector(reloadPage), keyEquivalent: "r")
        vault.addItem(withTitle: "Edit Settings (config.json)…", action: #selector(editOutside), keyEquivalent: "")
        vault.addItem(withTitle: "Show Data Folder", action: #selector(showData), keyEquivalent: "")
        let vaultItem = NSMenuItem(); vaultItem.submenu = vault; main.addItem(vaultItem)

        let win = NSMenu(title: "Window")
        win.addItem(withTitle: "Show Graph", action: #selector(showWindow), keyEquivalent: "0")
        win.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        win.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        win.addItem(withTitle: "Enter Full Screen", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f").keyEquivalentModifierMask = [.command, .control]
        let winItem = NSMenuItem(); winItem.submenu = win; main.addItem(winItem)
        NSApp.mainMenu = main

        // menu bar item, so the app is reachable while its window is closed
        status = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        status.button?.image = NSImage(systemSymbolName: "point.3.connected.trianglepath.dotted", accessibilityDescription: appName)
        let m = NSMenu()
        m.addItem(withTitle: "Open \(appName)", action: #selector(showWindow), keyEquivalent: "")
        m.addItem(withTitle: "Refresh Now", action: #selector(sync), keyEquivalent: "")
        lastItem = m.addItem(withTitle: "Not synced yet", action: nil, keyEquivalent: "")
        m.addItem(.separator())
        loginItem = m.addItem(withTitle: "Start at Login", action: #selector(toggleLogin), keyEquivalent: "")
        loginItem.state = loginOn ? .on : .off
        m.addItem(withTitle: "Edit Settings (config.json)…", action: #selector(editOutside), keyEquivalent: "")
        m.addItem(.separator())
        m.addItem(withTitle: "Quit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        for i in m.items where i.action != #selector(NSApplication.terminate(_:)) { i.target = self }
        status.menu = m
    }

    // ---- self test: load, look, write a report and a picture, quit
    func runSelfTest() {
        let js = "JSON.stringify({graph: !!window.__graph, notes: window.VAULT ? VAULT.nodes.length : 0, text: !!window.VAULT_TEXT, rev: window.VAULT && VAULT.rev, sync: (document.getElementById('synclbl') || {}).textContent, err: (document.getElementById('err') || {}).textContent, live: (document.getElementById('lsub') || {}).textContent, liveTabs: document.querySelectorAll('#ltabs button').length, liveMsg: (document.getElementById('lnone') || {}).textContent || '', app: !!(window.webkit && webkit.messageHandlers && webkit.messageHandlers.sbg)})"
        // press the page's own refresh button first, then wait for the round trip
        web.evaluateJavaScript("window.__mark = 1; var lb = document.querySelector('#ltop [data-t=live]'); if (lb && !lb.classList.contains('run')) lb.click(); document.getElementById('sync').click()", completionHandler: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 9) { self.finishSelfTest(js.replacingOccurrences(of: "JSON.stringify({", with: "JSON.stringify({kept: window.__mark === 1, busy: document.getElementById('sync').classList.contains('busy'), ")) }
    }
    func finishSelfTest(_ js: String) {
        web.evaluateJavaScript(js) { r, e in
            let out = dataDir.appendingPathComponent("selftest.json")
            try? ((r as? String) ?? "{\"error\": \"\(String(describing: e))\"}").write(to: out, atomically: true, encoding: .utf8)
            self.web.takeSnapshot(with: nil) { img, _ in
                if let tiff = img?.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff), let png = rep.representation(using: .png, properties: [:]) {
                    try? png.write(to: dataDir.appendingPathComponent("selftest.png"))
                }
                NSApp.terminate(nil)
            }
        }
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
