// Copyright (C) 2026 Don Patterson
// SPDX-License-Identifier: GPL-3.0-or-later
import AppKit
import Sparkle
import SwiftTerm

/// Colors and font for the terminal view. Textual paints every cell itself, so the
/// native colors only show before the board starts and in the exit message. They are the
/// board's own plane and ink (theme.py).
enum Theme {
    static let background = NSColor(srgbRed: 0.051, green: 0.051, blue: 0.051, alpha: 1)
    static let foreground = NSColor(srgbRed: 0.941, green: 0.937, blue: 0.925, alpha: 1)
    static let defaultFontSize: CGFloat = 13

    /// The chosen font if it is installed, else SF Mono, Menlo, or the system monospace.
    static func font(named name: String?, size: CGFloat) -> NSFont {
        if let name, let f = NSFont(name: name, size: size) { return f }
        for fallback in ["SFMono-Regular", "Menlo-Regular"] {
            if let f = NSFont(name: fallback, size: size) { return f }
        }
        return NSFont.monospacedSystemFont(ofSize: size, weight: .regular)
    }
}

/// The terminal view, taking the click that brings the window forward as a click too. AppKit
/// spends the first click on a window in the background on activating it, so picking a row
/// from another app would take two clicks; this way the board gets that first one.
///
/// And it says when the pointer leaves it. A terminal reports where the pointer moves to and
/// has no word for it going away, so the board would take a pointer that had left the window
/// for one resting where it was last seen, and bring up the history of the pull request there
/// (board.py, the tip). As the pointer goes, the view reports one more move: to the place on
/// its own edge nearest where the pointer went out (PointerLeaving). The board shows no tip
/// for a pointer in its outermost cells.
final class FirstClickTerminalView: LocalProcessTerminalView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    /// A click on what Metal draws is a click on this view. Drawn with Metal, the terminal is a
    /// view of its own laid over this one, and AppKit would ask that one whether the first
    /// click counts: it says no. (The scroller and the find bar keep their clicks.)
    override func hitTest(_ point: NSPoint) -> NSView? {
        let hit = super.hitTest(point)
        return hit?.layer is CAMetalLayer ? self : hit
    }

    private let leaving = PointerLeaving()
    /// Tells `leaving` when the pointer goes out of this view, whatever size the window has
    /// by then and whether or not the app is in front. SwiftTerm keeps an area of its own,
    /// but lays it out once, when the board first asks for the pointer's moves, and not
    /// again when the window is resized.
    private var edge: NSTrackingArea?

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        guard edge == nil else { return }
        leaving.view = self
        let area = NSTrackingArea(rect: .zero, options: [.activeAlways, .mouseEnteredAndExited, .inVisibleRect],
                                  owner: leaving, userInfo: nil)
        addTrackingArea(area)
        edge = area
    }
}

/// Hears the pointer leave the terminal view, and has the view report where it went out.
/// It is not the view itself: what a view does when the pointer leaves is SwiftTerm's, and
/// SwiftTerm does not let that be changed from outside.
final class PointerLeaving: NSResponder {
    weak var view: TerminalView?

    /// The view reports a move as it would one the pointer made. SwiftTerm sends it on only
    /// when the board has asked for the pointer's moves, and only for a place inside the
    /// view: so the place reported is a point's width inside the edge.
    override func mouseExited(with event: NSEvent) {
        guard let view, let window = view.window else { return }
        let out = view.convert(event.locationInWindow, from: nil)
        let inside = view.bounds.insetBy(dx: 1, dy: 1)
        let edge = NSPoint(x: min(max(out.x, inside.minX), inside.maxX),
                           y: min(max(out.y, inside.minY), inside.maxY))
        guard let move = NSEvent.mouseEvent(with: .mouseMoved, location: view.convert(edge, to: nil),
                                            modifierFlags: [], timestamp: event.timestamp,
                                            windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                                            clickCount: 0, pressure: 0)
        else { return }
        view.mouseMoved(with: move)
    }

    override func mouseEntered(with event: NSEvent) {}
}

/// Hosts the Python TUI (agent-frolic-core, a PyInstaller build of main.py) inside a
/// SwiftTerm view and wires Sparkle for updates. Everything the board does still happens
/// in Python; this file only provides the window, the pty and the menus.
///
/// Sparkle reads the feed named in Info.plist (SUFeedURL: the appcast attached to the
/// newest GitHub release) once a day and on Check for Updates. Its own window offers the
/// update and shows that release's notes, which scripts/release.sh embeds in the appcast.
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation,
                         LocalProcessTerminalViewDelegate {
    /// The bundle's release number ("0.1.4"); the board gets it as AGENT_FROLIC_VERSION.
    private let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
    /// Shown until the board sets a title of its own (via OSC 0: the same words, then a hammer
    /// for each repository it watches) and whenever it clears it.
    private var defaultTitle: String {
        guard let v = version, !v.isEmpty else { return "🐓 agent-frolic" }
        return "🐓 agent-frolic v\(v)"
    }
    private var window: NSWindow!
    /// Draws the window's title in the middle of its bar, whenever it is set (CenteredTitle).
    private var centeredTitle: CenteredTitle?
    private var terminal: LocalProcessTerminalView!
    private var updater: SPUStandardUpdaterController?
    private var coreRunning = false
    /// Set by Restart Board; consumed when the old process has actually gone away.
    private var restartRequested = false
    /// Whether the board was last told that its window can be seen (tellSight). A board that
    /// was told nothing takes it that it can.
    private var toldInSight = true

    private let defaults = UserDefaults.standard
    private var fontSize: CGFloat {
        get { let v = defaults.double(forKey: "fontSize"); return v > 0 ? CGFloat(v) : Theme.defaultFontSize }
        set { defaults.set(Double(newValue), forKey: "fontSize") }
    }
    private var fontName: String? {
        get { defaults.string(forKey: "fontName") }
        set { defaults.set(newValue, forKey: "fontName") }
    }
    /// SwiftTerm's font smoothing (on = standard macOS rendering, off = thin strokes like iTerm2's setting).
    private var fontSmoothing: Bool {
        get { defaults.object(forKey: "fontSmoothing") as? Bool ?? true }
        set { defaults.set(newValue, forKey: "fontSmoothing") }
    }
    /// Whether the terminal is drawn with Metal, by the graphics chip (drawWithMetal). On, unless
    /// it was turned off in the View menu.
    private var metal: Bool {
        get { defaults.object(forKey: "metal") as? Bool ?? true }
        set { defaults.set(newValue, forKey: "metal") }
    }
    private var currentFont: NSFont { Theme.font(named: fontName, size: fontSize) }
    private weak var fontMenu: NSMenu?

    static let logDir = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Logs/agent-frolic")
    static let dataDir = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/agent-frolic")

    // MARK: - lifecycle

    func applicationDidFinishLaunching(_ note: Notification) {
        setupUpdater()
        buildMenus()
        makeWindow()
        // Page Up and Page Down reach the board without help from here: SwiftTerm keeps them
        // for its own scrollback only until the program asks for application cursor keys,
        // and the board asks for them while it runs (main.run).
        startCore()
    }

    /// Only a released copy updates itself. A `swift run` has no Info.plist, so no feed and
    /// no key to check an update against. And a copy assembled by scripts/build_app.sh
    /// outside a release is given no feed, so that one built to try a change does not offer
    /// to replace itself with the published release.
    private func setupUpdater() {
        guard !isDevelopmentRun, Bundle.main.object(forInfoDictionaryKey: "SUFeedURL") != nil else { return }
        updater = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    /// Closing the board's window ends the app, whatever else is open. Left to "after the
    /// last window closed" alone, the app lived on without a window whenever Sparkle's update
    /// window was open at that moment, and the board with it: still reading GitHub and
    /// holding its tunnel, with nothing on screen to show for it and no window to bring back.
    /// (On the next turn of the run loop, so that the window finishes closing first.)
    func windowWillClose(_ notification: Notification) {
        guard (notification.object as? NSWindow) === window else { return }
        DispatchQueue.main.async { NSApp.terminate(nil) }
    }

    func applicationWillTerminate(_ note: Notification) {
        if coreRunning { terminal.terminate() }
    }

    private func makeWindow() {
        // 160 cells wide at the default text size, which is room for every column of the
        // board; on a narrower screen macOS fits the window to it.
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 800),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable],
                         backing: .buffered, defer: false)
        w.title = defaultTitle
        // This object keeps the window (`window`, below), so closing it must not release it
        // as well: a window made in code is released when closed unless told otherwise.
        w.isReleasedWhenClosed = false
        centeredTitle = CenteredTitle(in: w)
        w.minSize = NSSize(width: 600, height: 300)
        w.tabbingMode = .disallowed
        w.backgroundColor = Theme.background
        w.delegate = self
        w.center()
        w.setFrameAutosaveName("agent-frolic.main")

        let t = FirstClickTerminalView(frame: w.contentView!.bounds)
        t.autoresizingMask = [.width, .height]
        t.processDelegate = self
        t.nativeBackgroundColor = Theme.background
        t.nativeForegroundColor = Theme.foreground
        t.font = currentFont
        t.fontSmoothing = fontSmoothing
        w.contentView?.addSubview(t)
        terminal = t
        window = w
        drawWithMetal(metal)                          // once the view is in a window, as SwiftTerm asks

        w.makeKeyAndOrderFront(nil)
        w.makeFirstResponder(t)
        NSApp.activate(ignoringOtherApps: true)
    }

    /// Has SwiftTerm draw with Metal, or the way it does by itself, with Core Graphics. That
    /// paints everything from the first row that changed to the last, on the processor: with
    /// one wheel turning among the cards and one in the list, nearly the whole window, eight
    /// times a second. With Metal it makes ready only the rows that changed, and the graphics
    /// chip puts them together. SwiftTerm calls it experimental, so the View menu has a way
    /// back; and where Metal cannot be had, the terminal goes on as it was.
    private func drawWithMetal(_ on: Bool) {
        do {
            try terminal.setUseMetal(on)
        } catch {
            NSLog("agent-frolic: the terminal is drawn without Metal: %@", String(describing: error))
        }
    }

    /// The window has gone out of everyone's sight, or come back.
    func windowDidChangeOcclusionState(_ notification: Notification) { tellSight() }

    /// Tells the board when nobody can see its window: minimized, hidden, wholly behind others,
    /// on another desktop, or on a screen that is off. It stops drawing then, which is most of
    /// the work it does, and goes on reading GitHub. SwiftTerm goes by the same state and paints
    /// nothing then, but the board cannot know that by itself. It is told with a key that no
    /// keyboard has, F34 or F35 as a terminal sends it (main.OUT_OF_SIGHT, main.IN_SIGHT).
    private func tellSight() {
        let inSight = window.occlusionState.contains(.visible)
        guard coreRunning, inSight != toldInSight else { return }
        toldInSight = inSight
        terminal.process.send(data: Array((inSight ? "\u{1b}[57398u" : "\u{1b}[57397u").utf8)[...])
    }

    // MARK: - the Python core

    /// True for `swift run` during development: only the assembled bundle has an
    /// Info.plist, and with it a bundle identifier.
    private var isDevelopmentRun: Bool { Bundle.main.bundleIdentifier == nil }

    private func coreExecutable() -> String? {
        // AGENT_FROLIC_CORE lets a `swift run` during development point at any executable.
        // The assembled app ignores it: the environment must not choose what the signed app runs.
        if isDevelopmentRun, let p = ProcessInfo.processInfo.environment["AGENT_FROLIC_CORE"], !p.isEmpty {
            return p
        }
        guard let res = Bundle.main.resourceURL else { return nil }
        let p = res.appendingPathComponent("agent-frolic-core/agent-frolic-core").path
        return FileManager.default.isExecutableFile(atPath: p) ? p : nil
    }

    private func childEnvironment() -> [String] {
        // TERM, COLORTERM=truecolor (Textual needs it for 24-bit color), LANG, HOME, USER...
        var env = Terminal.getEnvironmentVariables(termName: "xterm-256color", trueColor: true)
        // The board runs no other program, so the child only needs the PATH it was launched with.
        env.append("PATH=" + (ProcessInfo.processInfo.environment["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"))
        env.append("TERM_PROGRAM=agent-frolic")
        if let v = version {
            env.append("AGENT_FROLIC_VERSION=\(v)")
        }
        // The grange to ask in this run (settings.py), for a copy of the app started with one named.
        // The board reads it as it reads a typed one: an address and a port, or nothing.
        if let grange = ProcessInfo.processInfo.environment["AGENT_FROLIC_GRANGE"] {
            env.append("AGENT_FROLIC_GRANGE=\(grange)")
        }
        return env
    }

    private func startCore() {
        guard let exe = coreExecutable() else {
            terminal.feed(text: "\r\n  agent-frolic-core was not found inside the app bundle.\r\n")
            return
        }
        terminal.feed(text: "\u{1b}[2J\u{1b}[H")
        coreRunning = true
        toldInSight = true
        terminal.startProcess(executable: exe, args: [], environment: childEnvironment(), execName: "agent-frolic-core")
    }

    @objc func restartCore(_ sender: Any?) {
        guard coreRunning else { startCore(); return }
        // Only stop it here. The board exits cleanly on SIGTERM, and SwiftTerm ignores a
        // new startProcess until the old session has wound down, so the relaunch happens in
        // processTerminated once that is true.
        restartRequested = true
        terminal.terminate()
    }

    // MARK: - LocalProcessTerminalViewDelegate

    func sizeChanged(source: LocalProcessTerminalView, newCols: Int, newRows: Int) {}

    func setTerminalTitle(source: LocalProcessTerminalView, title: String) {
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            self.window.title = title.isEmpty ? self.defaultTitle : title
            // A board that sets its title is up and listening. One that was started while its
            // window was out of sight is told so now: nothing will change to tell it later.
            self.tellSight()
        }
    }

    func hostCurrentDirectoryUpdate(source: TerminalView, directory: String?) {}

    func processTerminated(source: TerminalView, exitCode: Int32?) {
        coreRunning = false
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            if self.restartRequested {       // Restart Board: the clean exit was ours
                self.restartRequested = false
                self.startCore()
                return
            }
            if exitCode == 0 {               // the user pressed q inside the board
                NSApp.terminate(nil)
                return
            }
            let code = exitCode.map(String.init) ?? "?"
            let log = Self.logDir.appendingPathComponent("agent-frolic.log").path
            self.terminal.feed(text: "\r\n\u{1b}[31m  agent-frolic-core exited with code \(code)\u{1b}[0m\r\n"
                               + "  details: \(log)\r\n  \u{2318}R restarts the board, \u{2318}Q quits.\r\n")
        }
    }

    // MARK: - menus

    private func buildMenus() {
        let bar = NSMenu()

        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About agent-frolic",
                        action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        // With no updater (a development run, or a copy that is not a release) the item has no
        // target and stays greyed out.
        let check = NSMenuItem(title: "Check for Updates…",
                               action: #selector(SPUStandardUpdaterController.checkForUpdates(_:)), keyEquivalent: "")
        check.target = updater
        appMenu.addItem(check)
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide agent-frolic", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: "Hide Others",
                                         action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(withTitle: "Show All", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit agent-frolic", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        bar.addItem(item("agent-frolic", appMenu))

        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        bar.addItem(item("Edit", edit))

        let view = NSMenu(title: "View")
        view.addItem(withTitle: "Bigger Text", action: #selector(biggerText(_:)), keyEquivalent: "+")
        view.addItem(withTitle: "Smaller Text", action: #selector(smallerText(_:)), keyEquivalent: "-")
        view.addItem(withTitle: "Default Text Size", action: #selector(resetText(_:)), keyEquivalent: "0")
        view.addItem(.separator())
        view.addItem(item("Font", buildFontMenu()))
        let smoothing = view.addItem(withTitle: "Font Smoothing", action: #selector(toggleSmoothing(_:)), keyEquivalent: "")
        smoothing.state = fontSmoothing ? .on : .off
        view.addItem(withTitle: "Draw with Metal", action: #selector(toggleMetal(_:)), keyEquivalent: "")
        bar.addItem(item("View", view))

        let board = NSMenu(title: "Board")
        board.addItem(withTitle: "Restart Board", action: #selector(restartCore(_:)), keyEquivalent: "r")
        board.addItem(.separator())
        board.addItem(withTitle: "Open Log Folder", action: #selector(openLogs(_:)), keyEquivalent: "")
        board.addItem(withTitle: "Reveal Settings File", action: #selector(revealSettings(_:)), keyEquivalent: "")
        bar.addItem(item("Board", board))

        let win = NSMenu(title: "Window")
        win.addItem(withTitle: "Minimize", action: #selector(NSWindow.miniaturize(_:)), keyEquivalent: "m")
        win.addItem(withTitle: "Zoom", action: #selector(NSWindow.zoom(_:)), keyEquivalent: "")
        bar.addItem(item("Window", win))
        NSApp.windowsMenu = win

        let help = NSMenu(title: "Help")
        help.addItem(withTitle: "agent-frolic on GitHub", action: #selector(openGitHub(_:)), keyEquivalent: "")
        // The notes of every release. An update installed automatically never shows
        // Sparkle's window, so this is where its notes can still be read.
        help.addItem(withTitle: "Release Notes", action: #selector(openReleaseNotes(_:)), keyEquivalent: "")
        bar.addItem(item("Help", help))
        NSApp.helpMenu = help

        NSApp.mainMenu = bar
    }

    private func item(_ title: String, _ menu: NSMenu) -> NSMenuItem {
        let i = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        i.submenu = menu
        return i
    }

    /// Every fixed-pitch family installed on this Mac, the current one checked.
    private func buildFontMenu() -> NSMenu {
        let menu = NSMenu(title: "Font")
        let manager = NSFontManager.shared
        let current = currentFont.familyName
        for family in manager.availableFontFamilies.sorted() {
            guard let f = manager.font(withFamily: family, traits: [], weight: 5, size: 13), f.isFixedPitch else { continue }
            let entry = NSMenuItem(title: family, action: #selector(chooseFont(_:)), keyEquivalent: "")
            entry.representedObject = f.fontName
            entry.state = family == current ? .on : .off
            menu.addItem(entry)
        }
        fontMenu = menu
        return menu
    }

    @objc func chooseFont(_ sender: NSMenuItem) {
        guard let name = sender.representedObject as? String else { return }
        fontName = name
        terminal.font = currentFont
        fontMenu?.items.forEach { $0.state = $0 === sender ? .on : .off }
    }

    @objc func toggleSmoothing(_ sender: NSMenuItem) {
        fontSmoothing.toggle()
        terminal.fontSmoothing = fontSmoothing
        if terminal.isUsingMetalRenderer {
            // Metal keeps every letter it has drawn and goes on using it, smoothed or not as it
            // was then. Turned off and on, it begins again with none.
            drawWithMetal(false)
            drawWithMetal(true)
        } else {
            terminal.needsDisplay = true
        }
        sender.state = fontSmoothing ? .on : .off
    }

    @objc func toggleMetal(_ sender: Any?) {
        metal = !terminal.isUsingMetalRenderer
        drawWithMetal(metal)
    }

    /// Asked as a menu opens. The check beside Draw with Metal says how the terminal is drawn,
    /// not what was asked for: the two differ where Metal cannot be had.
    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        if item.action == #selector(toggleMetal(_:)) { item.state = terminal.isUsingMetalRenderer ? .on : .off }
        return true
    }

    @objc func biggerText(_ sender: Any?) { setFontSize(fontSize + 1) }
    @objc func smallerText(_ sender: Any?) { setFontSize(max(8, fontSize - 1)) }
    @objc func resetText(_ sender: Any?) { setFontSize(Theme.defaultFontSize) }

    private func setFontSize(_ size: CGFloat) {
        fontSize = size
        terminal.font = currentFont   // SwiftTerm resizes the pty; Textual reflows
    }

    @objc func openLogs(_ sender: Any?) {
        try? FileManager.default.createDirectory(at: Self.logDir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(Self.logDir)
    }

    @objc func revealSettings(_ sender: Any?) {
        try? FileManager.default.createDirectory(at: Self.dataDir, withIntermediateDirectories: true)
        let file = Self.dataDir.appendingPathComponent("settings.json")
        if FileManager.default.fileExists(atPath: file.path) {
            NSWorkspace.shared.activateFileViewerSelecting([file])
        } else {
            NSWorkspace.shared.open(Self.dataDir)
        }
    }

    @objc func openGitHub(_ sender: Any?) {
        NSWorkspace.shared.open(URL(string: "https://github.com/djp3/agent-frolic")!)
    }

    @objc func openReleaseNotes(_ sender: Any?) {
        NSWorkspace.shared.open(URL(string: "https://github.com/djp3/agent-frolic/releases")!)
    }
}
