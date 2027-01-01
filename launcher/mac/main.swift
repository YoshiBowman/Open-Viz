// Openviz as a Mac app: a window around the page that launcher.py serves.
// It starts launcher.py, shows its page, and stops it again when the window is closed.
// Built by launcher/build_mac_app.sh, which writes down the project folder it was built from; or,
// for the app in the .dmg on GitHub, by publish/publish.py, which puts the whole project inside
// the app (Resources/Openviz) for it to set up in ~/Openviz.
import Cocoa
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate {
    private var window: NSWindow!
    private var web: WKWebView!
    private var server: Process?
    private var output = Data()
    private var loaded = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Openviz"
        window.minSize = NSSize(width: 720, height: 520)
        window.backgroundColor = NSColor(red: 0.047, green: 0.051, blue: 0.063, alpha: 1)    // the page's --bg, #0c0d10
        window.center()
        window.setFrameAutosaveName("Launcher")

        web = WKWebView(frame: window.contentView!.bounds, configuration: WKWebViewConfiguration())
        web.autoresizingMask = [.width, .height]
        web.uiDelegate = self
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")    // no white flash before the page arrives
        window.contentView!.addSubview(web)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startServer()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        server?.terminationHandler = nil
        server?.terminate()
    }

    // MARK: the server

    // The project folder: the one build_mac_app.sh wrote down, or the one this app carries, put in place.
    private func projectFolder() -> String? {
        if let pathFile = Bundle.main.url(forResource: "repo-path", withExtension: "txt"),
           let repo = try? String(contentsOf: pathFile, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines) {
            return repo
        }
        guard let carried = Bundle.main.resourceURL?.appendingPathComponent("Openviz"),
              FileManager.default.fileExists(atPath: carried.appendingPathComponent("launcher/launcher.py").path) else {
            fail("This copy of the app is incomplete. Download it again, or build it with launcher/build_mac_app.sh.")
            return nil
        }
        return putInPlace(carried)
    }

    // The project this app carries goes to ~/Openviz (or OPENVIZ_FOLDER), and again whenever the app
    // is a different version from what is there. What is copied over is only the app's own files: the
    // library (shows, fixtures, settings) and what was built on this Mac stay.
    private func putInPlace(_ carried: URL) -> String? {
        let files = FileManager.default
        let given = ProcessInfo.processInfo.environment["OPENVIZ_FOLDER"]
        let target = URL(fileURLWithPath: given ?? files.homeDirectoryForCurrentUser.appendingPathComponent("Openviz").path)
        if files.fileExists(atPath: target.appendingPathComponent(".git").path) {
            return target.path    // a copy made with Git is brought up to date with git pull, not from here
        }
        let isOpenviz = files.fileExists(atPath: target.appendingPathComponent("launcher/launcher.py").path)
        let others = ((try? files.contentsOfDirectory(atPath: target.path)) ?? []).filter { !$0.hasPrefix(".") }
        if !isOpenviz && !others.isEmpty {
            fail("Openviz keeps its shows and its own files in a folder called Openviz in your home folder, and \(target.path) already holds other things. Move or rename that folder, then open Openviz again.")
            return nil
        }
        let version = { (folder: URL) in (try? String(contentsOf: folder.appendingPathComponent("openviz-version.txt"), encoding: .utf8)) ?? "" }
        if !isOpenviz || version(carried) != version(target) {
            // Without extended attributes: a downloaded app is in quarantine, and the programs Openviz
            // runs from the copy must not inherit it (--noqtn alone keeps it when copying a folder).
            let copy = Process()
            copy.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
            copy.arguments = ["--noextattr", "--noqtn", carried.path, target.path]
            do {
                try copy.run()
                copy.waitUntilExit()
            } catch {
                copy.terminate()
            }
            if copy.terminationStatus != 0 {
                fail("Openviz could not be put in \(target.path). Is there room on the disk, and may it be written to?")
                return nil
            }
        }
        return target.path
    }

    // MARK: Apple's developer tools

    // Runs a program to its end: how it ended, and what it said.
    private func run(_ path: String, _ arguments: [String]) -> (code: Int32, said: String) {
        let process = Process(), pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: path)
        process.arguments = arguments
        process.standardOutput = pipe
        process.standardError = pipe
        do { try process.run() } catch { return (-1, error.localizedDescription) }
        let said = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        return (process.terminationStatus, said.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    // Openviz runs on the Python that Apple's developer tools bring (the Command Line Tools, or
    // Xcode, which the visualizer needs later). Everything after them is on Openviz's own Setup
    // page; without them that page cannot be shown, so this one step is taken here.
    private enum Tools: Equatable {
        case ready
        case missing                // none on this Mac
        case licence(String)        // Xcode is there, and refuses to work until somebody has opened it and agreed to its licence: its path
        case broken(String)         // there, but Python does not run: what it said
    }

    // OPENVIZ_TOOLS: a folder with stand-ins for xcode-select and python3, to try this on a Mac that has everything.
    private var toolsFolder: String { ProcessInfo.processInfo.environment["OPENVIZ_TOOLS"] ?? "/usr/bin" }

    private func tools() -> Tools {
        let chosen = run(toolsFolder + "/xcode-select", ["-p"])
        guard chosen.code == 0 else { return .missing }    // asked first: without them the python3 of macOS puts up a window of its own
        // One that runs and is too old is none: tools of some years ago bring Python 3.8, and the page would end in an error.
        let python = run(toolsFolder + "/python3", ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 'This is Python ' + sys.version.split()[0] + '; Openviz needs 3.9 or newer, which newer tools bring.')"])
        if python.code == 0 { return .ready }
        let words = python.said.lowercased()
        if words.contains("license") || words.contains("licence") || words.contains("runfirstlaunch") || words.contains("first launch") {
            let path = chosen.said.range(of: ".app").map { String(chosen.said[..<$0.upperBound]) } ?? "/Applications/Xcode.app"
            return .licence(path)
        }
        return .broken(python.said)
    }

    private static let installerID = "com.apple.dt.CommandLineTools.installondemand"
    private static let installerPath = "/System/Library/CoreServices/Install Command Line Developer Tools.app"
    private var waitingForTools: Timer?
    private var shown: Tools?        // what the window says at the moment
    private var unlike = 0           // how many looks in a row found something else

    private var installer: NSRunningApplication? { NSRunningApplication.runningApplications(withBundleIdentifier: Self.installerID).first }

    // Says what is missing, with what can be done about it, and goes on by itself once it is there.
    private func waitForTools(_ found: Tools) {
        showTools(found)
        waitingForTools?.invalidate()
        waitingForTools = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] timer in
            guard let self = self else { return timer.invalidate() }
            let now = self.tools()
            if now == .ready {
                timer.invalidate()
                self.waitingForTools = nil
                NSApp.activate(ignoringOtherApps: true)
                self.startServer()
            } else if now == self.shown {
                self.unlike = 0
            } else if self.installer == nil {
                // Tools that are being put in look broken for a while: that is only said once it lasts, and never beside Apple's installer.
                self.unlike += 1
                if case .broken = now, self.unlike < 20 { return }
                self.showTools(now)
            }
        }
    }

    private func showTools(_ found: Tools) {
        shown = found
        unlike = 0
        switch found {
        case .ready: break
        case .missing:
            showMessage("Openviz needs Apple's Command Line Tools",
                        "They bring the Python that Openviz runs on and the compiler it builds with: a download from Apple that takes a few minutes. Xcode and Unreal Engine, which the visualizer needs, come after; Openviz's Setup page takes you through them.",
                        [("install", "Install")])
        case .licence(let xcode):
            showMessage("Xcode is waiting for you",
                        "Xcode is on this Mac, but it does not work until it has been opened once. Open it, agree to its licence and let it install its components. Openviz goes on by itself after that.",
                        [("xcode?" + (xcode.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""), "Open Xcode")])
        case .broken(let said):
            showMessage("Apple's developer tools do not work on this Mac",
                        "Openviz runs on the Python that comes with them, and that does not start or is too old. Installing the tools again, or updating them in Software Update, usually puts it right.",
                        [("install", "Install Again"), ("update", "Software Update"), ("website", "Apple's Website")], detail: said)
        }
    }

    // Asks for Apple's installer, brings it to the front, and says so if it does not come: macOS refuses without a
    // window where it takes the tools to be there already, and otherwise likes to open it behind this one.
    private func installTools() {
        let asked = run(toolsFolder + "/xcode-select", ["--install"])
        lookForInstaller(tries: asked.code == 0 ? 16 : 3, said: asked.code == 0 ? "" : asked.said)
    }

    private func lookForInstaller(tries: Int, said: String) {
        if let there = installer {
            if #available(macOS 14.0, *) {    // since then an app has to make way for another to come to the front
                NSApp.yieldActivation(to: there)
                there.activate()
            } else {
                there.activate(options: [.activateIgnoringOtherApps])
            }
            showMessage("Installing Apple's Command Line Tools", "Follow Apple's installer. Openviz goes on by itself once they are installed; this window can stay open.",
                        [("front", "Show Apple's Installer")])
        } else if tries > 0 {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in self?.lookForInstaller(tries: tries - 1, said: said) }
        } else {
            showMessage("Apple's installer did not open",
                        "Try it directly, look in Software Update, or download \u{201C}Command Line Tools for Xcode\u{201D} from Apple's website (it asks for an Apple Account). In Terminal, the command is: xcode-select --install. Openviz goes on by itself once they are installed.",
                        [("direct", "Open the Installer"), ("update", "Software Update"), ("website", "Apple's Website")], detail: said)
        }
    }

    // A button of the pages above.
    private func act(_ url: URL) {
        let open = { (address: String) in if let url = URL(string: address) { NSWorkspace.shared.open(url) } }
        switch url.host ?? "" {
        case "install": installTools()
        case "front":
            if installer == nil { installTools() } else { lookForInstaller(tries: 0, said: "") }
        case "direct":
            NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: Self.installerPath), configuration: NSWorkspace.OpenConfiguration()) { [weak self] _, error in
                DispatchQueue.main.async { self?.lookForInstaller(tries: error == nil ? 10 : 0, said: error?.localizedDescription ?? "") }
            }
        case "update": open("x-apple.systempreferences:com.apple.Software-Update-Settings.extension")
        case "website": open("https://developer.apple.com/download/all/?q=command%20line%20tools")
        case "xcode":
            let xcode = URL(fileURLWithPath: url.query?.removingPercentEncoding ?? "/Applications/Xcode.app")
            NSWorkspace.shared.openApplication(at: xcode, configuration: NSWorkspace.OpenConfiguration()) { [weak self] _, error in
                guard let error = error else { return }
                let needs = Bundle(url: xcode)?.object(forInfoDictionaryKey: "LSMinimumSystemVersion") as? String
                let mac = ProcessInfo.processInfo.operatingSystemVersion
                DispatchQueue.main.async {
                    self?.showMessage("Xcode did not open",
                                      (needs.map { "This Xcode needs macOS \($0) or newer; this Mac has \(mac.majorVersion).\(mac.minorVersion).\(mac.patchVersion). If that is older, update macOS first. " } ?? "")
                                      + "Openviz goes on by itself once Xcode has been opened and its licence agreed to.",
                                      [("xcode?" + (url.query ?? ""), "Try Again"), ("update", "Software Update")], detail: error.localizedDescription)
                }
            }
        default: break
        }
    }

    // A few words in the window, in the page's own colours, while there is no page yet, and buttons (openviz://...) under them.
    private func showMessage(_ title: String, _ text: String, _ buttons: [(String, String)] = [], detail: String = "") {
        let escape = { (s: String) in s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: "\"", with: "&quot;") }
        let row = buttons.enumerated().map { index, button in "<a class=\"\(index == 0 ? "first" : "")\" href=\"openviz://\(escape(button.0))\">\(escape(button.1))</a>" }.joined()
        web.loadHTMLString("""
            <html><head><style>
            body { margin:0; height:100vh; display:flex; align-items:center; justify-content:center; background:#0c0d10; color:#e9ebef; font:15px -apple-system,sans-serif }
            main { max-width:560px; text-align:center; line-height:1.5; padding:0 24px } h1 { font-size:20px; font-weight:600; margin:0 0 10px } p { color:#a3a9b5; margin:0 }
            nav { margin-top:22px; display:flex; gap:10px; justify-content:center; flex-wrap:wrap }
            a { color:#e9ebef; text-decoration:none; padding:8px 16px; border-radius:7px; background:#1c1f25; border:1px solid #353a45; font-weight:500 } a:hover { background:#242830 }
            a.first { background:#f2a93b; border-color:#f2a93b; color:#1c1304; font-weight:600 } a.first:hover { background:#f7b955 }
            pre { margin:22px 0 0; color:#6f7581; font:12px ui-monospace,Menlo,monospace; white-space:pre-wrap }
            </style></head><body><main><h1>\(escape(title))</h1><p>\(escape(text))</p><nav>\(row)</nav>\(detail.isEmpty ? "" : "<pre>\(escape(String(detail.prefix(400))))</pre>")</main></body></html>
            """, baseURL: nil)
    }

    private func startServer() {
        let found = tools()
        guard found == .ready else { return waitForTools(found) }
        guard let repo = projectFolder() else { return }
        let script = repo + "/launcher/launcher.py"
        let logs = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0].appendingPathComponent("Logs")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        // OPENVIZ_LOG and OPENVIZ_LAUNCHER_ARGS are for trying a copy of the app beside the one in use
        // (publish/publish.py's checks): another log, and launcher options such as --no-relay.
        let given = ProcessInfo.processInfo.environment
        let logURL = given["OPENVIZ_LOG"].map { URL(fileURLWithPath: $0) } ?? logs.appendingPathComponent("OpenvizLauncher.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)

        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3", script, "--no-open", "--verbose", "--parent", String(ProcessInfo.processInfo.processIdentifier)]
            + (given["OPENVIZ_LAUNCHER_ARGS"] ?? "").split(separator: " ").map(String.init)
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
        environment["OPENVIZ_APP"] = Bundle.main.bundlePath    // the app an update replaces (launcher/updater.py)
        process.environment = environment
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = try? FileHandle(forWritingTo: logURL)

        // launcher.py prints "URL http://127.0.0.1:<port>/#<token>" once it is listening.
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            DispatchQueue.main.async {
                guard let self = self, !self.loaded else { return }
                self.output.append(data)
                guard let text = String(data: self.output, encoding: .utf8), let line = text.split(separator: "\n").first(where: { $0.hasPrefix("URL ") }),
                      text.contains("\n"), let url = URL(string: String(line.dropFirst(4))) else { return }
                self.loaded = true
                handle.readabilityHandler = nil
                self.web.load(URLRequest(url: url))
            }
        }
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self = self, !self.loaded else { return }
                self.fail("The launcher could not start. It expects the project in:\n\(repo)\n\nIf the project folder was moved, build the app again with launcher/build_mac_app.sh. If macOS asked whether this app may access that folder, it needs to be allowed. Details are in \(logURL.path).")
            }
        }
        do {
            try process.run()
            server = process
        } catch {
            fail("python3 could not be started: \(error.localizedDescription)")
        }
    }

    private func fail(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Openviz could not start"
        alert.informativeText = message
        alert.runModal()
        NSApp.terminate(nil)
    }

    // MARK: the page

    // The "choose a file" button of the page.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = false
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.urls : nil) }
    }

    // Only the launcher's own page is shown here; any other link opens in the browser.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { return decisionHandler(.cancel) }
        if url.scheme == "openviz" {    // a button of this app's own pages, never of anybody else's
            decisionHandler(.cancel)
            if !loaded { act(url) }
        } else if url.host == "127.0.0.1" || url.scheme == "about" {
            decisionHandler(.allow)
        } else {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
        }
    }

    // MARK: menu

    private func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        appItem.submenu = NSMenu()
        appItem.submenu!.addItem(withTitle: "Hide Openviz", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appItem.submenu!.addItem(.separator())
        appItem.submenu!.addItem(withTitle: "Quit Openviz", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        main.addItem(appItem)

        // Without an Edit menu, Command-V would not paste into the search or login fields.
        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        main.addItem(editItem)

        let windowItem = NSMenuItem()
        let windowMenu = NSMenu(title: "Window")
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowItem.submenu = windowMenu
        main.addItem(windowItem)
        NSApp.mainMenu = main
        NSApp.windowsMenu = windowMenu
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
