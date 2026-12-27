// WindowChrome.swift supplies the AppKit backdrop for the Catalyst reader window.
import AppKit

@objc(NBWindowChrome)
final class WindowChrome: NSObject {
    private weak var window: NSWindow?
    private let backdrop = NSVisualEffectView()
    private let tint = NSView()
    private var appearanceOptions = NSDictionary()
    private var teamStatusItem: NSStatusItem?
    private var appearanceObservation: NSKeyValueObservation?

    override init() {
        super.init()
        // WindowChrome.swift waits for Catalyst to create its NSWindow after SceneDelegate.swift connects the scene.
        NotificationCenter.default.addObserver(self, selector: #selector(windowDidUpdate(_:)),
                                               name: NSWindow.didUpdateNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(windowsDidFinishRestoring),
                                               name: NSApplication.didFinishRestoringWindowsNotification, object: nil)
        // WindowChrome.swift watches NSApplication.effectiveAppearance so Auto mode tracks live macOS Light/Dark changes.
        appearanceObservation = NSApplication.shared.observe(\.effectiveAppearance, options: [.new]) { _, _ in
            DispatchQueue.main.async {
                NotificationCenter.default.post(name: Notification.Name("NewsBlurMacSystemAppearanceDidChange"), object: nil)
            }
        }
    }

    @objc func isSystemDark() -> NSNumber {
        // WindowChrome.swift queries NSApplication.effectiveAppearance so a pinned NSWindow.appearance cannot mask macOS's real appearance.
        NSNumber(value: NSApplication.shared.effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua)
    }

    @objc private func windowsDidFinishRestoring() {
        // WindowChrome.swift bridges AppKit restoration completion to SceneDelegate.swift without importing AppKit into Catalyst.
        let readerWindow = window ?? NSApplication.shared.windows.first { $0.toolbar?.identifier == "main" }
        var userInfo: [String: Any] = [:]
        if let readerWindow, let mainDisplay = NSScreen.screens.first {
            userInfo["systemFrame"] = NSValue(rect: systemFrame(readerWindow.frame, relativeTo: mainDisplay))
        }
        NotificationCenter.default.post(name: Notification.Name("NewsBlurMacDidFinishRestoringWindows"), object: nil, userInfo: userInfo)
    }

    @objc private func windowDidUpdate(_ notification: Notification) {
        guard let window = notification.object as? NSWindow, window.toolbar?.identifier == "main",
              backdrop.window !== window else { return }
        self.window = window
        updateAppearance(appearanceOptions)
    }

    @objc(usableDisplayFrameForSystemFrame:)
    func usableDisplayFrame(forSystemFrame value: NSValue) -> NSValue? {
        guard let mainDisplay = NSScreen.screens.first else { return nil }
        let target = value.rectValue
        let intersecting = NSScreen.screens.map { screen in
            let overlap = systemFrame(screen.frame, relativeTo: mainDisplay).intersection(target)
            return (screen, overlap.isNull ? 0 : overlap.width * overlap.height)
        }.max { $0.1 < $1.1 }
        let screen = intersecting.flatMap { $0.1 > 0 ? $0.0 : nil } ?? window?.screen ?? NSScreen.main ?? mainDisplay
        return NSValue(rect: systemFrame(screen.visibleFrame, relativeTo: mainDisplay))
    }

    private func systemFrame(_ rect: CGRect, relativeTo mainDisplay: NSScreen) -> CGRect {
        // WindowChrome.swift converts AppKit's bottom-left screen coordinates to SceneDelegate.swift's top-left system coordinates.
        CGRect(x: rect.minX, y: mainDisplay.frame.maxY - rect.maxY, width: rect.width, height: rect.height)
    }

    @objc func updateAppearance(_ options: NSDictionary) {
        appearanceOptions = options
        // WindowChrome.swift identifies the reader by SceneDelegate.swift's toolbar, excluding sheets and auxiliary windows.
        guard let window = window ?? NSApplication.shared.windows.first(where: {
            $0.toolbar?.identifier == "main"
        }), let content = window.contentView else { return }
        self.window = window

        let auto = options["auto"] as? Bool ?? false
        let dark = options["dark"] as? Bool ?? false
        let warm = options["warm"] as? Bool ?? false
        // WindowChrome.swift clears NSWindow.appearance in Auto mode so Catalyst inherits macOS's live appearance.
        window.appearance = auto ? nil : NSAppearance(named: dark ? .darkAqua : .aqua)
        window.isOpaque = false
        window.backgroundColor = .clear
        window.titlebarAppearsTransparent = true
        window.titlebarSeparatorStyle = .none
        window.toolbar?.showsBaselineSeparator = false
        window.styleMask.insert(.fullSizeContentView)

        if backdrop.superview !== content {
            backdrop.material = .sidebar
            backdrop.blendingMode = .behindWindow
            backdrop.state = .active
            backdrop.autoresizingMask = [.width, .height]
            content.addSubview(backdrop, positioned: .below, relativeTo: nil)
            tint.wantsLayer = true
            tint.autoresizingMask = [.width, .height]
            backdrop.addSubview(tint)
        }
        backdrop.frame = content.bounds
        tint.frame = backdrop.bounds
        tint.layer?.backgroundColor = (warm
            ? NSColor(red: 0.85, green: 0.68, blue: 0.43, alpha: 0.13)
            : NSColor.clear).cgColor
    }

    // WindowChrome.swift manages the optional macOS NSStatusBar dropdown for team folders (TeamMacMenuBar.swift).
    @objc(updateTeamMenuBar:)
    func updateTeamMenuBar(_ payload: NSDictionary) {
        let enabled = (payload["enabled"] as? NSNumber)?.boolValue ?? false
        let teamName = (payload["teamName"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let totalUnread = max(0, (payload["totalUnread"] as? NSNumber)?.intValue ?? 0)
        let folders = payload["folders"] as? [[String: Any]] ?? []

        guard enabled, !teamName.isEmpty else {
            if let statusItem = teamStatusItem {
                NSStatusBar.system.removeStatusItem(statusItem)
                teamStatusItem = nil
            }
            return
        }

        let statusItem = teamStatusItem ?? NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        teamStatusItem = statusItem

        let toolTip = (payload["toolTip"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? (totalUnread > 0 ? "\(teamName), \(totalUnread) unread" : teamName)
        if let button = statusItem.button {
            let symbol = NSImage(systemSymbolName: "person.2.fill", accessibilityDescription: teamName)
            symbol?.isTemplate = true
            button.image = symbol
            button.imagePosition = .imageLeading
            button.title = totalUnread > 0 ? " \(totalUnread)" : ""
            button.toolTip = toolTip
        }

        let menu = NSMenu()
        let headerTitle = totalUnread > 0 ? "\(teamName) (\(totalUnread))" : teamName
        let headerItem = NSMenuItem(title: headerTitle, action: nil, keyEquivalent: "")
        headerItem.isEnabled = false
        menu.addItem(headerItem)
        menu.addItem(.separator())

        for folder in folders {
            guard let path = folder["path"] as? String, !path.isEmpty,
                  let title = folder["title"] as? String else { continue }
            let depth = max(0, (folder["depth"] as? NSNumber)?.intValue ?? 0)
            let unread = max(0, (folder["unreadCount"] as? NSNumber)?.intValue ?? 0)
            let itemTitle = unread > 0 ? "\(title) (\(unread))" : title
            let item = NSMenuItem(title: itemTitle, action: #selector(openTeamFolderFromStatusBar(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = path
            item.indentationLevel = depth
            let symbolName = depth == 0 ? "person.2.fill" : "folder"
            if let icon = NSImage(systemSymbolName: symbolName, accessibilityDescription: title) {
                icon.isTemplate = true
                item.image = icon
            }
            menu.addItem(item)
        }

        menu.addItem(.separator())

        let openTeamSettingsTitle = (payload["openTeamSettingsTitle"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? "Open Team Settings…"
        let settingsItem = NSMenuItem(title: openTeamSettingsTitle, action: #selector(openTeamSettingsFromStatusBar(_:)), keyEquivalent: "")
        settingsItem.target = self
        if let gear = NSImage(systemSymbolName: "gearshape", accessibilityDescription: openTeamSettingsTitle) {
            gear.isTemplate = true
            settingsItem.image = gear
        }
        menu.addItem(settingsItem)

        let openNewsBlurTitle = (payload["openNewsBlurTitle"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? "Open NewsBlur"
        let openAppItem = NSMenuItem(title: openNewsBlurTitle, action: #selector(openNewsBlurFromStatusBar(_:)), keyEquivalent: "")
        openAppItem.target = self
        menu.addItem(openAppItem)

        statusItem.menu = menu
    }

    private func activateReaderWindow() {
        NSApplication.shared.activate(ignoringOtherApps: true)
        let readerWindow = window ?? NSApplication.shared.windows.first { $0.toolbar?.identifier == "main" }
        readerWindow?.makeKeyAndOrderFront(nil)
    }

    @objc private func openTeamFolderFromStatusBar(_ sender: NSMenuItem) {
        guard let path = sender.representedObject as? String, !path.isEmpty else { return }
        activateReaderWindow()
        NotificationCenter.default.post(
            name: Notification.Name("NewsBlurMacOpenTeamFolder"),
            object: nil,
            userInfo: ["path": path]
        )
    }

    @objc private func openTeamSettingsFromStatusBar(_ sender: NSMenuItem) {
        activateReaderWindow()
        NotificationCenter.default.post(
            name: Notification.Name("NewsBlurMacOpenTeamSettings"),
            object: nil
        )
    }

    @objc private func openNewsBlurFromStatusBar(_ sender: NSMenuItem) {
        activateReaderWindow()
        NotificationCenter.default.post(
            name: Notification.Name("NewsBlurMacOpenApp"),
            object: nil
        )
    }
}
