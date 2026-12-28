//
//  FeedChooserView.swift
//  NewsBlur
//
//  Window Light SwiftUI presentation for FeedChooserViewController (Mute Sites,
//  Organize Sites, Widget Sites, and Dashboard Sites).
//  Shared surface, header, close button, and card tokens live in WindowLightSheet.swift.
//

import SwiftUI
import UIKit

// MARK: - Mode & Sort Enums

/// FeedChooserView.swift mirrors FeedChooserOperation from FeedChooserViewController.h.
enum FeedChooserMode: Int {
    case muteSites = 0
    case organizeSites = 1
    case widgetSites = 2
    case dashboardSites = 3
}

/// FeedChooserView.swift mirrors FeedChooserSort from FeedChooserItem.h.
enum FeedChooserSortOption: Int, CaseIterable, Identifiable {
    case name = 0
    case subscribers = 1
    case frequency = 2
    case recency = 3
    case opens = 4

    var id: Int { rawValue }

    var title: String {
        switch self {
        case .name: return NBLocalization.text("Name")
        case .subscribers: return NBLocalization.text("Subscribers")
        case .frequency: return NBLocalization.text("Stories per Month")
        case .recency: return NBLocalization.text("Most Recent Story")
        case .opens: return NBLocalization.text("Number of Opens")
        }
    }
}

// MARK: - Objective-C Snapshot Models

/// FeedChooserView.swift: immutable snapshot of a feed or dashboard-folder row inside a section card.
@objcMembers
final class FeedChooserRowData: NSObject, Identifiable {
    let rowKey: String
    let identifier: String
    let faviconKey: String
    let folderIdentifier: String
    let title: String
    let detail: String
    let isFaded: Bool
    let isSocial: Bool
    let isSaved: Bool
    let isSearch: Bool
    let isFolderRow: Bool
    let rawFolderTitle: String

    var id: String { rowKey }

    @objc(initWithRowKey:identifier:faviconKey:folderIdentifier:title:detail:isFaded:isSocial:isSaved:isSearch:isFolderRow:rawFolderTitle:)
    init(
        rowKey: String,
        identifier: String,
        faviconKey: String,
        folderIdentifier: String,
        title: String,
        detail: String,
        isFaded: Bool,
        isSocial: Bool,
        isSaved: Bool,
        isSearch: Bool,
        isFolderRow: Bool,
        rawFolderTitle: String
    ) {
        self.rowKey = rowKey
        self.identifier = identifier
        self.faviconKey = faviconKey
        self.folderIdentifier = folderIdentifier
        self.title = title
        self.detail = detail
        self.isFaded = isFaded
        self.isSocial = isSocial
        self.isSaved = isSaved
        self.isSearch = isSearch
        self.isFolderRow = isFolderRow
        self.rawFolderTitle = rawFolderTitle
        super.init()
    }
}

/// FeedChooserView.swift: immutable snapshot of one grouped folder section card.
@objcMembers
final class FeedChooserSectionData: NSObject, Identifiable {
    let sectionIndex: Int
    let sectionKey: String
    let identifier: String
    let rawTitle: String
    let displayTitle: String
    let isTopLevel: Bool
    let isSelectableHeader: Bool
    let isFlatHeader: Bool
    let rows: [FeedChooserRowData]

    var id: String { sectionKey }

    @objc(initWithSectionIndex:sectionKey:identifier:rawTitle:displayTitle:isTopLevel:isSelectableHeader:isFlatHeader:rows:)
    init(
        sectionIndex: Int,
        sectionKey: String,
        identifier: String,
        rawTitle: String,
        displayTitle: String,
        isTopLevel: Bool,
        isSelectableHeader: Bool,
        isFlatHeader: Bool,
        rows: [FeedChooserRowData]
    ) {
        self.sectionIndex = sectionIndex
        self.sectionKey = sectionKey
        self.identifier = identifier
        self.rawTitle = rawTitle
        self.displayTitle = displayTitle
        self.isTopLevel = isTopLevel
        self.isSelectableHeader = isSelectableHeader
        self.isFlatHeader = isFlatHeader
        self.rows = rows
        super.init()
    }
}

/// FeedChooserView.swift: immutable move destination entry mirroring showMoveMenu in FeedChooserViewController.m.
@objcMembers
final class FeedChooserFolderOption: NSObject, Identifiable {
    let folderIndex: Int
    let identifier: String
    let rawTitle: String
    let displayTitle: String
    let depth: Int
    let isTopLevel: Bool

    var id: String { "\(folderIndex):\(identifier)" }

    @objc(initWithFolderIndex:identifier:rawTitle:displayTitle:depth:isTopLevel:)
    init(
        folderIndex: Int,
        identifier: String,
        rawTitle: String,
        displayTitle: String,
        depth: Int,
        isTopLevel: Bool
    ) {
        self.folderIndex = folderIndex
        self.identifier = identifier
        self.rawTitle = rawTitle
        self.displayTitle = displayTitle
        self.depth = depth
        self.isTopLevel = isTopLevel
        super.init()
    }
}

// MARK: - Objective-C / SwiftUI Bridge

/// FeedChooserView.swift: observable state and action bridge between FeedChooserViewController.m and SwiftUI.
@objc final class FeedChooserBridge: NSObject, ObservableObject {
    @Published fileprivate(set) var mode: FeedChooserMode = .muteSites
    @Published fileprivate(set) var titleText: String = ""
    @Published fileprivate(set) var sections: [FeedChooserSectionData] = []
    @Published fileprivate(set) var moveFolders: [FeedChooserFolderOption] = []
    @Published fileprivate(set) var selectedRowKeys: Set<String> = []
    @Published fileprivate(set) var selectedSectionIndex: Int = -1
    @Published fileprivate(set) var sort: FeedChooserSortOption = .name
    @Published fileprivate(set) var isAscending: Bool = false
    @Published fileprivate(set) var isFlat: Bool = false
    @Published fileprivate(set) var hasNoSites: Bool = false
    @Published fileprivate(set) var hasUnsavedChanges: Bool = false
    @Published fileprivate(set) var totalItemCount: Int = 0
    @Published fileprivate(set) var activeFeedCount: Int = 0
    @Published fileprivate(set) var mutedFeedCount: Int = 0
    @Published fileprivate(set) var selectedCount: Int = 0
    @Published fileprivate(set) var selectedDashboardLabel: String?
    @Published fileprivate(set) var canFinish: Bool = true
    @Published fileprivate(set) var scrollTargetId: String?
    @Published fileprivate(set) var isLoading: Bool = false
    @Published fileprivate(set) var isSaving: Bool = false
    @Published fileprivate(set) var statusMessage: String = ""
    @Published fileprivate(set) var errorMessage: String?
    @Published fileprivate(set) var themeRevision: Int = 0
    @Published fileprivate(set) var dataRevision: Int = 0

    private var errorDismissWorkItem: DispatchWorkItem?

    @objc var onToggleRow: ((String) -> Void)?
    @objc var onToggleSection: ((Int, [String]) -> Void)?
    @objc var onSelectSort: ((Int) -> Void)?
    @objc var onSelectAscending: ((Bool) -> Void)?
    @objc var onSelectFlat: ((Bool) -> Void)?
    @objc var onSelectAll: (() -> Void)?
    @objc var onSelectNone: (() -> Void)?
    @objc var onMoveToFolderIndex: ((Int) -> Void)?
    @objc var onConfirmDelete: (() -> Void)?
    @objc var onDone: (() -> Void)?
    @objc var onCancel: (() -> Void)?

    @objc override init() {
        super.init()
    }

    deinit {
        errorDismissWorkItem?.cancel()
    }

    @objc(configureWithOperation:)
    func configure(operationRawValue: Int) {
        mode = FeedChooserMode(rawValue: operationRawValue) ?? .muteSites
    }

    @objc(updateSections:moveFolders:sort:ascending:flat:hasNoSites:totalItemCount:)
    func updateSections(
        _ sections: [FeedChooserSectionData],
        moveFolders: [FeedChooserFolderOption],
        sort sortRawValue: Int,
        ascending: Bool,
        flat: Bool,
        hasNoSites: Bool,
        totalItemCount: Int
    ) {
        self.sections = sections
        self.moveFolders = moveFolders
        self.sort = FeedChooserSortOption(rawValue: sortRawValue) ?? .name
        self.isAscending = ascending
        self.isFlat = flat
        self.hasNoSites = hasNoSites
        self.totalItemCount = totalItemCount
        self.dataRevision &+= 1
    }

    @objc(updateSelectionWithRowKeys:selectedSectionIndex:title:selectedCount:activeCount:mutedCount:hasUnsavedChanges:canFinish:selectedDashboardLabel:)
    func updateSelection(
        rowKeys: [String],
        selectedSectionIndex: Int,
        title: String,
        selectedCount: Int,
        activeCount: Int,
        mutedCount: Int,
        hasUnsavedChanges: Bool,
        canFinish: Bool,
        selectedDashboardLabel: String?
    ) {
        self.selectedRowKeys = Set(rowKeys)
        self.selectedSectionIndex = selectedSectionIndex
        self.titleText = title
        self.selectedCount = selectedCount
        self.activeFeedCount = activeCount
        self.mutedFeedCount = mutedCount
        self.hasUnsavedChanges = hasUnsavedChanges
        self.canFinish = canFinish
        self.selectedDashboardLabel = selectedDashboardLabel
    }

    @objc(requestScrollToId:)
    func requestScroll(to id: String?) {
        self.scrollTargetId = id
    }

    @objc(updateLoading:saving:statusMessage:)
    func updateActivity(loading: Bool, saving: Bool, statusMessage: String) {
        self.isLoading = loading
        self.isSaving = saving
        self.statusMessage = statusMessage
    }

    @objc(showErrorMessage:)
    func showError(_ message: String?) {
        errorDismissWorkItem?.cancel()
        errorDismissWorkItem = nil
        errorMessage = (message?.isEmpty == false) ? message : nil

        guard errorMessage != nil else { return }
        let workItem = DispatchWorkItem { [weak self] in
            withAnimation(.easeOut(duration: 0.2)) {
                self?.errorMessage = nil
            }
        }
        errorDismissWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + 4.0, execute: workItem)
    }

    func dismissError() {
        errorDismissWorkItem?.cancel()
        errorDismissWorkItem = nil
        withAnimation(.easeOut(duration: 0.16)) {
            errorMessage = nil
        }
    }

    func consumeScrollTarget() {
        scrollTargetId = nil
    }

    @objc func refreshTheme() {
        themeRevision &+= 1
    }

    @objc func makeHostingController() -> UIViewController {
        let hostingController = UIHostingController(rootView: FeedChooserView(bridge: self))
        hostingController.view.backgroundColor = .clear
        return hostingController
    }
}

// MARK: - Theme & Language Observer

/// FeedChooserView.swift observes NewsBlur theme changes and runtime language changes without
/// resetting scroll position or search focus on unrelated UserDefaults updates.
private final class FeedChooserThemeObserver: ObservableObject {
    @Published private(set) var version: Int = 0

    private var observers: [NSObjectProtocol] = []
    private var lastTheme: String = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight

    init() {
        let center = NotificationCenter.default
        observers.append(
            center.addObserver(forName: UserDefaults.didChangeNotification, object: nil, queue: .main) { [weak self] _ in
                guard let self else { return }
                let currentTheme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
                guard currentTheme != self.lastTheme else { return }
                self.lastTheme = currentTheme
                self.version &+= 1
            }
        )
        observers.append(
            center.addObserver(forName: NBLocalization.changed, object: nil, queue: .main) { [weak self] _ in
                self?.version &+= 1
            }
        )
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }
}

// MARK: - Flattened Virtualized List Entry

/// FeedChooserView.swift flattens section headers and card rows directly into one LazyVStack
/// so accounts with 1,000+ feeds stay smoothly virtualized in both nested and flat modes.
private enum FeedChooserListEntry: Identifiable {
    case header(section: FeedChooserSectionData, visibleRowKeys: [String], isFirstSection: Bool)
    case row(row: FeedChooserRowData, sectionIndex: Int, isFirst: Bool, isLast: Bool)

    var id: String {
        switch self {
        case .header(let section, _, _):
            return section.sectionKey
        case .row(let row, _, _, _):
            return row.rowKey
        }
    }

    static func build(
        from sections: [FeedChooserSectionData],
        searchText: String,
        mode: FeedChooserMode,
        isFlat: Bool
    ) -> [FeedChooserListEntry] {
        let trimmed = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        var entries: [FeedChooserListEntry] = []
        var renderedSectionCount = 0

        for section in sections {
            let matchingRows: [FeedChooserRowData]
            if trimmed.isEmpty {
                matchingRows = section.rows
            } else if !section.isFlatHeader && !section.displayTitle.isEmpty &&
                        section.displayTitle.localizedCaseInsensitiveContains(trimmed) {
                matchingRows = section.rows
            } else {
                matchingRows = section.rows.filter { $0.title.localizedCaseInsensitiveContains(trimmed) }
            }

            guard !matchingRows.isEmpty else { continue }

            let isFirstSection = renderedSectionCount == 0
            renderedSectionCount += 1

            let showsHeader = !section.displayTitle.isEmpty && !(isFlat && mode != .dashboardSites)
            if showsHeader {
                entries.append(
                    .header(
                        section: section,
                        visibleRowKeys: matchingRows.map(\.rowKey),
                        isFirstSection: isFirstSection
                    )
                )
            }

            let rowCount = matchingRows.count
            for (idx, row) in matchingRows.enumerated() {
                entries.append(
                    .row(
                        row: row,
                        sectionIndex: section.sectionIndex,
                        isFirst: idx == 0,
                        isLast: idx == rowCount - 1
                    )
                )
            }
        }

        return entries
    }
}

// MARK: - Main Sheet View

struct FeedChooserView: View {
    @ObservedObject var bridge: FeedChooserBridge
    @StateObject private var themeObserver = FeedChooserThemeObserver()
    @Environment(\.colorScheme) private var colorScheme

    @State private var searchText: String = ""
    @State private var entries: [FeedChooserListEntry] = []
    @State private var showingMoveSheet: Bool = false
    @State private var showingDeleteAlert: Bool = false
    @FocusState private var isSearchFocused: Bool

    private var combinedThemeRevision: Int {
        themeObserver.version &+ bridge.themeRevision
    }

    private var headerSubtitle: String? {
        guard !bridge.isLoading, !bridge.hasNoSites else { return nil }
        switch bridge.mode {
        case .muteSites:
            guard bridge.totalItemCount > 0 else { return nil }
            return NBLocalization.plural("%@ feeds", groupedCount: bridge.totalItemCount)
        case .organizeSites:
            if bridge.selectedCount > 0 {
                return NBLocalization.plural("%@ feeds selected", groupedCount: bridge.selectedCount)
            }
            guard bridge.totalItemCount > 0 else { return nil }
            return NBLocalization.plural("%@ feeds", groupedCount: bridge.totalItemCount)
        case .widgetSites:
            guard bridge.totalItemCount > 0 else { return nil }
            return NBLocalization.plural("%@ feeds", groupedCount: bridge.totalItemCount)
        case .dashboardSites:
            if let label = bridge.selectedDashboardLabel, !label.isEmpty {
                return label
            }
            return nil
        }
    }

    private var deleteConfirmationTitle: String {
        let count = bridge.selectedCount
        if count == 1 {
            return NBLocalization.text("Delete selected site?")
        }
        // FeedChooserView.swift asks with the interface language's plural rules for more than one site.
        return NBLocalization.plural("Delete %@ sites?", groupedCount: count)
    }

    private var primaryButtonTitle: String {
        switch bridge.mode {
        case .muteSites:
            return bridge.hasUnsavedChanges ? NBLocalization.text("Save") : NBLocalization.text("Done")
        case .organizeSites, .widgetSites, .dashboardSites:
            return NBLocalization.text("Done")
        }
    }

    private var primaryButtonEnabled: Bool {
        !bridge.isLoading && !bridge.isSaving && bridge.canFinish
    }

    var body: some View {
        let rev = combinedThemeRevision
        ZStack {
            VStack(spacing: 0) {
                WindowLightSheetHeader(
                    title: bridge.titleText,
                    subtitle: headerSubtitle,
                    closeAccessibilityId: "feed-chooser-close-button",
                    onClose: { bridge.onCancel?() },
                    trailing: { optionsMenuButton }
                )
                .accessibilityIdentifier("feed-chooser-header")

                searchBar
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 2)
                    .padding(.bottom, 10)

                if let errorMessage = bridge.errorMessage {
                    errorBanner(errorMessage)
                        .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                        .padding(.bottom, 10)
                        .transition(.opacity.combined(with: .move(edge: .top)))
                }

                contentArea(themeRevision: rev)

                footerBar
            }
            .background(WindowLightSheetPalette.background.ignoresSafeArea())

            if bridge.isSaving {
                savingOverlay
                    .transition(.opacity)
            }
        }
        .onAppear {
            rebuildEntries()
        }
        .onChange(of: bridge.dataRevision) { _, _ in
            rebuildEntries()
        }
        .onChange(of: searchText) { _, _ in
            rebuildEntries()
        }
        .onChange(of: colorScheme) { _, _ in
            bridge.refreshTheme()
        }
        .sheet(isPresented: $showingMoveSheet) {
            FeedChooserMoveFolderSheet(
                folders: bridge.moveFolders,
                selectedCount: bridge.selectedCount,
                themeRevision: rev,
                onSelectFolder: { folderIndex in
                    showingMoveSheet = false
                    bridge.onMoveToFolderIndex?(folderIndex)
                },
                onDismiss: {
                    showingMoveSheet = false
                }
            )
            .presentationDetents([.medium, .large])
            .presentationDragIndicator(.visible)
        }
        .alert(deleteConfirmationTitle, isPresented: $showingDeleteAlert) {
            Button(NBLocalization.text("Delete"), role: .destructive) {
                bridge.onConfirmDelete?()
            }
            Button(NBLocalization.text("Cancel"), role: .cancel) {}
        }
        .animation(.easeOut(duration: 0.16), value: bridge.errorMessage != nil)
        .animation(.easeOut(duration: 0.16), value: bridge.isSaving)
    }

    private func rebuildEntries() {
        entries = FeedChooserListEntry.build(
            from: bridge.sections,
            searchText: searchText,
            mode: bridge.mode,
            isFlat: bridge.isFlat
        )
    }

    // MARK: - Options Menu Button

    private var sortBinding: Binding<FeedChooserSortOption> {
        Binding(
            get: { bridge.sort },
            set: { newValue in
                bridge.onSelectSort?(newValue.rawValue)
            }
        )
    }

    private var ascendingBinding: Binding<Bool> {
        Binding(
            get: { bridge.isAscending },
            set: { newValue in
                bridge.onSelectAscending?(newValue)
            }
        )
    }

    private var flatBinding: Binding<Bool> {
        Binding(
            get: { bridge.isFlat },
            set: { newValue in
                bridge.onSelectFlat?(newValue)
            }
        )
    }

    private var optionsMenuButton: some View {
        Menu {
            Section(NBLocalization.text("Order")) {
                Picker(NBLocalization.text("Order"), selection: sortBinding) {
                    ForEach(FeedChooserSortOption.allCases) { option in
                        Text(option.title).tag(option)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }

            Section {
                Picker(NBLocalization.text("Order"), selection: ascendingBinding) {
                    Label(NBLocalization.text("Ascending"), systemImage: "arrow.up").tag(true)
                    Label(NBLocalization.text("Descending"), systemImage: "arrow.down").tag(false)
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }

            Section(NBLocalization.text("Layout")) {
                Picker(NBLocalization.text("Layout"), selection: flatBinding) {
                    Label(NBLocalization.text("Nested"), systemImage: "folder").tag(false)
                    Label(NBLocalization.text("Flat"), systemImage: "list.bullet").tag(true)
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }

            if bridge.mode == .muteSites {
                Section(NBLocalization.text("Actions")) {
                    Button {
                        bridge.onSelectAll?()
                    } label: {
                        Label(NBLocalization.text("Mute All"), systemImage: "speaker.slash")
                    }
                    Button {
                        bridge.onSelectNone?()
                    } label: {
                        Label(NBLocalization.text("Unmute All"), systemImage: "speaker.wave.2")
                    }
                }
            } else if bridge.mode != .dashboardSites {
                Section(NBLocalization.text("Actions")) {
                    Button {
                        bridge.onSelectAll?()
                    } label: {
                        Label(NBLocalization.text("Select All"), systemImage: "checkmark.circle.fill")
                    }
                    Button {
                        bridge.onSelectNone?()
                    } label: {
                        Label(NBLocalization.text("Select None"), systemImage: "circle")
                    }
                }
            }
        } label: {
            ZStack {
                Circle()
                    .fill(WindowLightSheetPalette.closeFill)
                    .frame(
                        width: WindowLightSheetMetrics.closeCircleSize,
                        height: WindowLightSheetMetrics.closeCircleSize
                    )
                Image(systemName: "ellipsis")
                    .font(.system(size: 13, weight: .bold))
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
            }
            .frame(
                width: WindowLightSheetMetrics.minTapSize,
                height: WindowLightSheetMetrics.minTapSize
            )
            .contentShape(Circle())
        }
        // Keep the 44pt hit targets flush with zero overlap while optically pairing the 30pt circles.
        .padding(.trailing, -8)
        .disabled(bridge.isLoading || bridge.isSaving)
        .accessibilityLabel(NBLocalization.text("Options"))
        .accessibilityIdentifier("feed-chooser-options-button")
    }

    // MARK: - Search Bar

    private var searchBar: some View {
        HStack(spacing: 9) {
            Image(systemName: "magnifyingglass")
                .font(.system(size: 14, weight: .medium))
                .foregroundColor(
                    isSearchFocused
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.textTertiary
                )

            TextField(NBLocalization.text("Search sites and folders"), text: $searchText)
                .font(.system(size: 15))
                .foregroundColor(WindowLightSheetPalette.textPrimary)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled(true)
                .submitLabel(.search)
                .focused($isSearchFocused)
                .accessibilityIdentifier("feed-chooser-search-field")

            if !searchText.isEmpty {
                Button {
                    searchText = ""
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 16))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                        .frame(width: 40, height: 40)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(NBLocalization.text("Clear search"))
                .accessibilityIdentifier("feed-chooser-search-clear")
            }
        }
        .padding(.leading, 13)
        .padding(.trailing, searchText.isEmpty ? 13 : 2)
        .frame(height: WindowLightSheetMetrics.controlHeight)
        .windowLightCard(
            cornerRadius: WindowLightSheetMetrics.cardCornerRadius,
            strokeColor: isSearchFocused
                ? WindowLightSheetPalette.primaryAction
                : WindowLightSheetPalette.border,
            strokeWidth: isSearchFocused ? 1.5 : 0.75
        )
    }

    // MARK: - Error Banner

    private func errorBanner(_ message: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 13))
                .foregroundColor(WindowLightSheetPalette.errorForeground)

            Text(message)
                .font(.system(size: 13, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.errorForeground)
                .lineLimit(3)
                .frame(maxWidth: .infinity, alignment: .leading)

            Button {
                bridge.dismissError()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundColor(WindowLightSheetPalette.errorForeground)
                    .frame(width: 28, height: 28)
                    .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(NBLocalization.text("Close"))
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(
            RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                .fill(WindowLightSheetPalette.errorBackground)
        )
        .overlay(
            RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                .stroke(WindowLightSheetPalette.errorForeground.opacity(0.2), lineWidth: 0.75)
        )
    }

    // MARK: - Scrollable Content Area

    @ViewBuilder
    private func contentArea(themeRevision: Int) -> some View {
        if bridge.isLoading && bridge.sections.isEmpty {
            VStack(spacing: 12) {
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.textSecondary))
                if !bridge.statusMessage.isEmpty {
                    Text(bridge.statusMessage)
                        .font(.system(size: 13.5, weight: .medium))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if bridge.hasNoSites {
            emptyState(
                symbol: "tray",
                message: NBLocalization.plural("You are subscribed to %@ sites", groupedCount: 0),
                showsClearSearch: false
            )
        } else if entries.isEmpty && !searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            emptyState(
                symbol: "magnifyingglass",
                message: NBLocalization.text("No matching sites"),
                showsClearSearch: true
            )
        } else if entries.isEmpty {
            emptyState(
                symbol: "tray",
                message: NBLocalization.text("No matching sites"),
                showsClearSearch: false
            )
        } else {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(entries) { entry in
                            switch entry {
                            case .header(let section, let visibleRowKeys, let isFirstSection):
                                let hasSelectedVisibleRow = visibleRowKeys.contains {
                                    bridge.selectedRowKeys.contains($0)
                                }
                                FeedChooserSectionHeaderView(
                                    section: section,
                                    mode: bridge.mode,
                                    visibleCount: visibleRowKeys.count,
                                    hasSelectedRow: hasSelectedVisibleRow,
                                    isSelectedSection: bridge.selectedSectionIndex == section.sectionIndex,
                                    isFirstSection: isFirstSection,
                                    themeRevision: themeRevision,
                                    onTap: {
                                        bridge.onToggleSection?(section.sectionIndex, visibleRowKeys)
                                    }
                                )
                                .id(section.sectionKey)

                            case .row(let row, _, let isFirst, let isLast):
                                FeedChooserRowView(
                                    row: row,
                                    mode: bridge.mode,
                                    isSelected: bridge.selectedRowKeys.contains(row.rowKey),
                                    isFirst: isFirst,
                                    isLast: isLast,
                                    themeRevision: themeRevision,
                                    onTap: {
                                        bridge.onToggleRow?(row.rowKey)
                                    }
                                )
                                .id(row.rowKey)
                            }
                        }
                    }
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 2)
                    .padding(.bottom, 18)
                }
                .scrollDismissesKeyboard(.interactively)
                .onAppear {
                    performPendingScroll(using: proxy)
                }
                .onChange(of: bridge.scrollTargetId) { _, _ in
                    performPendingScroll(using: proxy)
                }
            }
        }
    }

    private func performPendingScroll(using proxy: ScrollViewProxy) {
        guard let target = bridge.scrollTargetId, !target.isEmpty else { return }
        DispatchQueue.main.async {
            proxy.scrollTo(target, anchor: .center)
            bridge.consumeScrollTarget()
        }
    }

    private func emptyState(symbol: String, message: String, showsClearSearch: Bool) -> some View {
        VStack(spacing: 12) {
            Image(systemName: symbol)
                .font(.system(size: 28, weight: .regular))
                .foregroundColor(WindowLightSheetPalette.textTertiary)

            Text(message)
                .font(.system(size: 14.5, weight: .medium))
                .foregroundColor(WindowLightSheetPalette.textSecondary)
                .multilineTextAlignment(.center)

            if showsClearSearch {
                Button {
                    searchText = ""
                } label: {
                    Text(NBLocalization.text("Clear search"))
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.primaryAction)
                        .padding(.horizontal, 14)
                        .frame(height: 36)
                        .windowLightCard(cornerRadius: WindowLightSheetMetrics.controlCornerRadius)
                }
                .buttonStyle(WindowLightPressButtonStyle())
            }
        }
        .padding(.horizontal, 32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: - Docked Footer Bar

    private var footerBar: some View {
        VStack(spacing: 0) {
            Rectangle()
                .fill(WindowLightSheetPalette.separator)
                .frame(height: 0.75)

            HStack(spacing: 8) {
                footerLeadingContent

                Spacer(minLength: 8)

                primaryCTAButton
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
            .padding(.top, 10)
            .padding(.bottom, 12)
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea(edges: .bottom))
    }

    @ViewBuilder
    private var footerLeadingContent: some View {
        switch bridge.mode {
        case .muteSites:
            if !bridge.isLoading && bridge.totalItemCount > 0 {
                HStack(spacing: 8) {
                    HStack(spacing: 5) {
                        Circle()
                            .fill(WindowLightSheetPalette.primaryAction)
                            .frame(width: 7, height: 7)
                        Text(NBLocalization.formattedCount(bridge.activeFeedCount))
                            .font(.system(size: 13, weight: .semibold))
                            .monospacedDigit()
                            .foregroundColor(WindowLightSheetPalette.textPrimary)
                        Text(NBLocalization.text("On"))
                            .font(.system(size: 13, weight: .regular))
                            .foregroundColor(WindowLightSheetPalette.textSecondary)
                    }

                    Text("·")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)

                    HStack(spacing: 5) {
                        Circle()
                            .fill(WindowLightSheetPalette.textTertiary)
                            .frame(width: 7, height: 7)
                        Text(NBLocalization.formattedCount(bridge.mutedFeedCount))
                            .font(.system(size: 13, weight: .semibold))
                            .monospacedDigit()
                            .foregroundColor(WindowLightSheetPalette.textPrimary)
                        Text(NBLocalization.text("Muted"))
                            .font(.system(size: 13, weight: .regular))
                            .foregroundColor(WindowLightSheetPalette.textSecondary)
                    }
                }
                .lineLimit(1)
                .minimumScaleFactor(0.82)
            }

        case .organizeSites:
            if bridge.selectedCount > 0 {
                HStack(spacing: 8) {
                    Button {
                        showingMoveSheet = true
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "folder")
                                .font(.system(size: 13, weight: .semibold))
                            Text(NBLocalization.text("Move"))
                                .font(.system(size: 14, weight: .semibold))
                                .lineLimit(1)
                                .minimumScaleFactor(0.82)
                        }
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .padding(.horizontal, 13)
                        .frame(height: WindowLightSheetMetrics.controlHeight)
                        .windowLightCard(cornerRadius: WindowLightSheetMetrics.controlCornerRadius)
                    }
                    .buttonStyle(WindowLightPressButtonStyle())
                    .disabled(bridge.isSaving)
                    .accessibilityIdentifier("feed-chooser-move-button")

                    Button {
                        showingDeleteAlert = true
                    } label: {
                        let shape = RoundedRectangle(
                            cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
                            style: .continuous
                        )
                        HStack(spacing: 5) {
                            Image(systemName: "trash")
                                .font(.system(size: 13, weight: .semibold))
                            Text(NBLocalization.text("Delete"))
                                .font(.system(size: 14, weight: .semibold))
                                .lineLimit(1)
                                .minimumScaleFactor(0.82)
                        }
                        .foregroundColor(WindowLightSheetPalette.errorForeground)
                        .padding(.horizontal, 13)
                        .frame(height: WindowLightSheetMetrics.controlHeight)
                        .background(shape.fill(WindowLightSheetPalette.errorBackground))
                        .overlay(
                            shape.stroke(
                                WindowLightSheetPalette.errorForeground.opacity(0.22),
                                lineWidth: 0.75
                            )
                        )
                        .contentShape(shape)
                    }
                    .buttonStyle(WindowLightPressButtonStyle())
                    .disabled(bridge.isSaving)
                    .accessibilityIdentifier("feed-chooser-delete-button")
                }
                .transition(.opacity)
            } else if bridge.totalItemCount > 0 {
                Text(NBLocalization.plural("%@ feeds", groupedCount: bridge.totalItemCount))
                    .font(.system(size: 13, weight: .medium))
                    .monospacedDigit()
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
                    .lineLimit(1)
            }

        case .widgetSites:
            Text(
                bridge.selectedCount > 0
                    ? NBLocalization.plural("%@ feeds selected", groupedCount: bridge.selectedCount)
                    : NBLocalization.text("No Widget Sites")
            )
            .font(.system(size: 13, weight: .medium))
            .monospacedDigit()
            .foregroundColor(WindowLightSheetPalette.textSecondary)
            .lineLimit(1)
            .minimumScaleFactor(0.85)

        case .dashboardSites:
            if let label = bridge.selectedDashboardLabel, !label.isEmpty {
                Text(label)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundColor(WindowLightSheetPalette.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.tail)
            }
        }
    }

    private var primaryCTAButton: some View {
        let enabled = primaryButtonEnabled
        let shape = RoundedRectangle(
            cornerRadius: WindowLightSheetMetrics.controlCornerRadius,
            style: .continuous
        )
        return Button {
            bridge.onDone?()
        } label: {
            HStack(spacing: 6) {
                if bridge.isSaving && bridge.mode == .muteSites {
                    ProgressView()
                        .progressViewStyle(CircularProgressViewStyle(tint: .white))
                        .scaleEffect(0.78)
                }
                Text(primaryButtonTitle)
                    .font(.system(size: 14.5, weight: .semibold))
                    .lineLimit(1)
            }
            .foregroundColor(enabled ? .white : WindowLightSheetPalette.disabledActionForeground)
            .padding(.horizontal, 20)
            .frame(minWidth: 78)
            .frame(height: WindowLightSheetMetrics.controlHeight)
            .fixedSize(horizontal: true, vertical: false)
            .background(
                shape.fill(
                    enabled
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.disabledActionBackground
                )
                .shadow(
                    color: enabled ? WindowLightSheetPalette.primaryActionShadow : .clear,
                    radius: 5,
                    x: 0,
                    y: 2
                )
            )
            .contentShape(shape)
        }
        .buttonStyle(WindowLightPressButtonStyle())
        .disabled(!enabled)
        .accessibilityIdentifier("feed-chooser-done-button")
    }

    // MARK: - Saving Overlay

    private var savingOverlay: some View {
        ZStack {
            Color.black.opacity(WindowLightSheetPalette.isDark ? 0.36 : 0.14)
                .ignoresSafeArea()

            HStack(spacing: 12) {
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: WindowLightSheetPalette.primaryAction))
                Text(bridge.statusMessage.isEmpty ? NBLocalization.text("Updating...") : bridge.statusMessage)
                    .font(.system(size: 14.5, weight: .semibold))
                    .foregroundColor(WindowLightSheetPalette.textPrimary)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        }
    }
}

// MARK: - Section Header View

private struct FeedChooserSectionHeaderView: View {
    let section: FeedChooserSectionData
    let mode: FeedChooserMode
    let visibleCount: Int
    let hasSelectedRow: Bool
    let isSelectedSection: Bool
    let isFirstSection: Bool
    let themeRevision: Int
    let onTap: () -> Void

    private var isInteractive: Bool {
        if mode == .dashboardSites {
            return section.isSelectableHeader && !section.isFlatHeader
        }
        return true
    }

    private var actionPillTitle: String? {
        switch mode {
        case .muteSites:
            return hasSelectedRow ? NBLocalization.text("Unmute All") : NBLocalization.text("Mute All")
        case .organizeSites, .widgetSites:
            return hasSelectedRow ? NBLocalization.text("Select None") : NBLocalization.text("Select All")
        case .dashboardSites:
            return nil
        }
    }

    var body: some View {
        let _ = themeRevision
        Group {
            if isInteractive {
                Button(action: onTap) {
                    headerLabel
                }
                .buttonStyle(.plain)
                .accessibilityLabel(
                    String(format: NBLocalization.text("%@ folder"), section.displayTitle)
                )
                .accessibilityAddTraits(isSelectedSection ? .isSelected : [])
            } else {
                headerLabel
            }
        }
        .padding(.top, isFirstSection ? 2 : WindowLightSheetMetrics.sectionHeaderTop)
        .padding(.bottom, 5)
    }

    private var headerLabel: some View {
        HStack(spacing: 6) {
            FeedChooserFolderIconView(
                rawTitle: section.rawTitle,
                identifier: section.identifier,
                isTopLevel: section.isTopLevel,
                isSelected: isSelectedSection,
                size: 15,
                themeRevision: themeRevision
            )

            Text(section.displayTitle)
                .font(.system(size: 12.5, weight: .semibold))
                .foregroundColor(
                    isSelectedSection
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.textSecondary
                )
                .lineLimit(1)
                .truncationMode(.middle)

            Text(NBLocalization.formattedCount(visibleCount))
                .font(.system(size: 11.5, weight: .medium))
                .monospacedDigit()
                .foregroundColor(WindowLightSheetPalette.textTertiary)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)

            Spacer(minLength: 8)

            if let pillTitle = actionPillTitle {
                let emphasizeGreen = (mode == .muteSites && hasSelectedRow)
                Text(pillTitle)
                    .font(.system(size: 11, weight: .semibold))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                    .foregroundColor(
                        emphasizeGreen
                            ? WindowLightSheetPalette.primaryAction
                            : WindowLightSheetPalette.textSecondary
                    )
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(
                        Capsule()
                            .fill(
                                emphasizeGreen
                                    ? WindowLightSheetPalette.primaryAction.opacity(
                                        WindowLightSheetPalette.isDark ? 0.18 : 0.11
                                    )
                                    : WindowLightSheetPalette.recessed
                            )
                    )
                    .overlay(
                        Capsule()
                            .stroke(
                                emphasizeGreen
                                    ? WindowLightSheetPalette.primaryAction.opacity(0.28)
                                    : WindowLightSheetPalette.border,
                                lineWidth: 0.75
                            )
                    )
            } else if mode == .dashboardSites && section.isSelectableHeader {
                Image(systemName: isSelectedSection ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 18, weight: isSelectedSection ? .semibold : .regular))
                    .foregroundColor(
                        isSelectedSection
                            ? WindowLightSheetPalette.primaryAction
                            : WindowLightSheetPalette.borderStrong
                    )
            }
        }
        .padding(.horizontal, WindowLightSheetMetrics.headerTitleInset)
        .frame(minHeight: 32)
        .contentShape(Rectangle())
    }
}

// MARK: - Feed Row View

private struct FeedChooserRowView: View {
    let row: FeedChooserRowData
    let mode: FeedChooserMode
    let isSelected: Bool
    let isFirst: Bool
    let isLast: Bool
    let themeRevision: Int
    let onTap: () -> Void

    private var isMuted: Bool {
        mode == .muteSites && isSelected
    }

    private var rowFillColor: Color {
        if mode != .muteSites && isSelected {
            return WindowLightSheetPalette.primaryAction.opacity(
                WindowLightSheetPalette.isDark ? 0.14 : 0.065
            )
        }
        return .clear
    }

    var body: some View {
        let _ = themeRevision
        let radius = WindowLightSheetMetrics.cardCornerRadius
        let rowShape = UnevenRoundedRectangle(
            topLeadingRadius: isFirst ? radius : 0,
            bottomLeadingRadius: isLast ? radius : 0,
            bottomTrailingRadius: isLast ? radius : 0,
            topTrailingRadius: isFirst ? radius : 0,
            style: .continuous
        )

        Button(action: onTap) {
            HStack(spacing: 10) {
                FeedChooserFaviconView(
                    faviconKey: row.faviconKey,
                    isSocial: row.isSocial,
                    isSaved: row.isSaved,
                    isSearch: row.isSearch,
                    isFolderRow: row.isFolderRow,
                    rawFolderTitle: row.rawFolderTitle,
                    folderIdentifier: row.identifier,
                    isSelected: isSelected && mode == .dashboardSites,
                    isDimmed: isMuted,
                    themeRevision: themeRevision
                )

                Text(row.title)
                    .font(.system(size: 14.5, weight: isSelected && mode == .dashboardSites ? .semibold : .medium))
                    .foregroundColor(
                        isMuted
                            ? WindowLightSheetPalette.textTertiary
                            : WindowLightSheetPalette.textPrimary
                    )
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(maxWidth: .infinity, alignment: .leading)

                if !row.detail.isEmpty {
                    Text(row.detail)
                        .font(.system(size: 12, weight: .regular))
                        .monospacedDigit()
                        .foregroundColor(
                            (isMuted || row.isFaded)
                                ? WindowLightSheetPalette.textTertiary
                                : WindowLightSheetPalette.textSecondary
                        )
                        .lineLimit(1)
                        .truncationMode(.tail)
                }

                trailingControl
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 9)
            .frame(minHeight: WindowLightSheetMetrics.minTapSize)
            .background(
                ZStack {
                    WindowLightSheetPalette.surface
                    rowFillColor
                }
                .clipShape(rowShape)
                .shadow(
                    color: isLast ? WindowLightSheetPalette.shadow : .clear,
                    radius: WindowLightSheetPalette.isDark ? 3 : 2,
                    x: 0,
                    y: 1
                )
            )
            .overlay(
                FeedChooserGroupedCardBorder(isFirst: isFirst, isLast: isLast, radius: radius)
            )
            .overlay(alignment: .bottom) {
                if !isLast {
                    Rectangle()
                        .fill(WindowLightSheetPalette.separator)
                        .frame(height: 0.5)
                        .padding(.leading, 40)
                        .padding(.trailing, 12)
                }
            }
            .contentShape(rowShape)
        }
        .buttonStyle(.plain)
        .animation(.easeOut(duration: 0.14), value: isSelected)
        .accessibilityElement(children: .combine)
        .accessibilityValue(accessibilityValueText)
        .accessibilityAddTraits(mode != .muteSites && isSelected ? .isSelected : [])
    }

    private var accessibilityValueText: String {
        if mode == .muteSites {
            return isMuted ? NBLocalization.text("Muted") : NBLocalization.text("On")
        }
        return ""
    }

    @ViewBuilder
    private var trailingControl: some View {
        switch mode {
        case .muteSites:
            let active = !isMuted
            Text(active ? NBLocalization.text("On") : NBLocalization.text("Off"))
                .textCase(.uppercase)
                .font(.system(size: 10.5, weight: .bold))
                .tracking(0.35)
                .foregroundColor(active ? .white : WindowLightSheetPalette.textTertiary)
                .padding(.horizontal, 10)
                .frame(minWidth: 44)
                .frame(height: 24)
                .background(
                    Capsule()
                        .fill(
                            active
                                ? WindowLightSheetPalette.primaryAction
                                : WindowLightSheetPalette.recessed
                        )
                )
                .overlay(
                    Capsule()
                        .stroke(
                            active ? Color.clear : WindowLightSheetPalette.border,
                            lineWidth: 0.75
                        )
                )

        case .organizeSites, .widgetSites:
            ZStack {
                if isSelected {
                    Circle()
                        .fill(WindowLightSheetPalette.primaryAction)
                    Image(systemName: "checkmark")
                        .font(.system(size: 10.5, weight: .bold))
                        .foregroundColor(.white)
                } else {
                    Circle()
                        .stroke(WindowLightSheetPalette.borderStrong, lineWidth: 1.5)
                }
            }
            .frame(width: 21, height: 21)

        case .dashboardSites:
            if isSelected {
                Image(systemName: "checkmark.circle.fill")
                    .font(.system(size: 19, weight: .semibold))
                    .foregroundColor(WindowLightSheetPalette.primaryAction)
            }
        }
    }
}

// MARK: - Grouped Card Border Overlay

/// FeedChooserView.swift draws only the exterior card edges for virtualized rows so adjacent rows
/// share one continuous rounded hairline frame with zero doubled internal strokes.
private struct FeedChooserGroupedCardBorder: View {
    let isFirst: Bool
    let isLast: Bool
    let radius: CGFloat

    var body: some View {
        let strokeColor = WindowLightSheetPalette.border
        let lineWidth: CGFloat = 0.75

        if isFirst && isLast {
            RoundedRectangle(cornerRadius: radius, style: .continuous)
                .strokeBorder(strokeColor, lineWidth: lineWidth)
        } else if isFirst {
            UnevenRoundedRectangle(
                topLeadingRadius: radius,
                bottomLeadingRadius: 0,
                bottomTrailingRadius: 0,
                topTrailingRadius: radius,
                style: .continuous
            )
            .strokeBorder(strokeColor, lineWidth: lineWidth)
            .padding(.bottom, -1)
            .clipped()
        } else if isLast {
            UnevenRoundedRectangle(
                topLeadingRadius: 0,
                bottomLeadingRadius: radius,
                bottomTrailingRadius: radius,
                topTrailingRadius: 0,
                style: .continuous
            )
            .strokeBorder(strokeColor, lineWidth: lineWidth)
            .padding(.top, -1)
            .clipped()
        } else {
            HStack(spacing: 0) {
                Rectangle()
                    .fill(strokeColor)
                    .frame(width: lineWidth)
                Spacer(minLength: 0)
                Rectangle()
                    .fill(strokeColor)
                    .frame(width: lineWidth)
            }
        }
    }
}

// MARK: - Icons & Favicons

private struct FeedChooserFolderIconView: View {
    let rawTitle: String
    let identifier: String
    let isTopLevel: Bool
    let isSelected: Bool
    let size: CGFloat
    let themeRevision: Int

    private var customImage: UIImage? {
        guard !rawTitle.isEmpty,
              let folderIcons = NewsBlurAppDelegate.shared()?.dictFolderIcons,
              let iconData = folderIcons[rawTitle] as? [AnyHashable: Any] else {
            return nil
        }
        return CustomIconRenderer.renderIcon(iconData, size: CGSize(width: size, height: size))
    }

    private var symbolName: String {
        if identifier == "river:blurblogs" || identifier == "dash:river_blurblogs" {
            return "bubble.left.and.bubble.right.fill"
        } else if identifier == "saved_searches" || identifier == "dash:saved_searches" {
            return "magnifyingglass"
        } else if identifier == "saved_stories" || identifier == "dash:saved_stories" {
            return "bookmark.fill"
        } else if identifier.hasPrefix("trending:") {
            return "flame.fill"
        } else if identifier == "river:everything" {
            return "newspaper.fill"
        } else if identifier == "dash:feeds" {
            return "list.bullet"
        } else if isTopLevel {
            return "tray.full.fill"
        } else {
            return "folder.fill"
        }
    }

    var body: some View {
        let _ = themeRevision
        if let customImage {
            Image(uiImage: customImage)
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: size, height: size)
        } else {
            Image(systemName: symbolName)
                .font(.system(size: size * 0.82, weight: .semibold))
                .foregroundColor(
                    isSelected
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.textSecondary
                )
                .frame(width: size, height: size)
        }
    }
}

private struct FeedChooserFaviconView: View {
    let faviconKey: String
    let isSocial: Bool
    let isSaved: Bool
    let isSearch: Bool
    let isFolderRow: Bool
    let rawFolderTitle: String
    let folderIdentifier: String
    let isSelected: Bool
    let isDimmed: Bool
    let themeRevision: Int

    private var resolvedFavicon: UIImage? {
        guard !faviconKey.isEmpty,
              let appDelegate = NewsBlurAppDelegate.shared(),
              let image = appDelegate.getFavicon(faviconKey, isSocial: isSocial, isSaved: isSaved) else {
            return nil
        }
        if !isSocial && !isSaved, let world = UIImage(named: "world.png"), image === world {
            return nil
        }
        if isSaved, let tag = UIImage(named: "tag.png"), image === tag {
            return nil
        }
        return image
    }

    private var fallbackSymbol: String {
        if isSearch {
            return "magnifyingglass"
        } else if isSocial {
            return "person.crop.circle.fill"
        } else if isSaved {
            return "tag.fill"
        } else {
            return "globe"
        }
    }

    var body: some View {
        let _ = themeRevision
        Group {
            if isFolderRow {
                FeedChooserFolderIconView(
                    rawTitle: rawFolderTitle,
                    identifier: folderIdentifier,
                    isTopLevel: rawFolderTitle.isEmpty || folderIdentifier == "river:everything",
                    isSelected: isSelected,
                    size: 18,
                    themeRevision: themeRevision
                )
            } else if let image = resolvedFavicon {
                Image(uiImage: image)
                    .resizable()
                    .interpolation(.high)
                    .aspectRatio(contentMode: .fill)
                    .frame(width: 18, height: 18)
                    .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 4, style: .continuous)
                            .stroke(WindowLightSheetPalette.border, lineWidth: 0.5)
                    )
            } else {
                ZStack {
                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                        .fill(WindowLightSheetPalette.recessed)
                    Image(systemName: fallbackSymbol)
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                }
                .frame(width: 18, height: 18)
                .overlay(
                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                        .stroke(WindowLightSheetPalette.border, lineWidth: 0.5)
                )
            }
        }
        .opacity(isDimmed ? 0.45 : 1.0)
    }
}

// MARK: - Move Destination Folder Sheet (Organize Sites)

private struct FeedChooserMoveFolderSheet: View {
    let folders: [FeedChooserFolderOption]
    let selectedCount: Int
    let themeRevision: Int
    let onSelectFolder: (Int) -> Void
    let onDismiss: () -> Void

    @State private var filterText: String = ""
    @FocusState private var isFilterFocused: Bool

    private var visibleFolders: [FeedChooserFolderOption] {
        let trimmed = filterText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return folders }
        return folders.filter {
            $0.displayTitle.localizedCaseInsensitiveContains(trimmed) ||
                $0.rawTitle.localizedCaseInsensitiveContains(trimmed)
        }
    }

    var body: some View {
        let _ = themeRevision
        let radius = WindowLightSheetMetrics.cardCornerRadius
        let displayed = visibleFolders

        VStack(spacing: 0) {
            WindowLightSheetHeader(
                title: NBLocalization.text("Move To"),
                subtitle: NBLocalization.plural("%@ feeds selected", groupedCount: selectedCount),
                closeAccessibilityId: "feed-chooser-move-close-button",
                onClose: onDismiss
            )

            if folders.count > 10 {
                HStack(spacing: 9) {
                    Image(systemName: "magnifyingglass")
                        .font(.system(size: 14, weight: .medium))
                        .foregroundColor(
                            isFilterFocused
                                ? WindowLightSheetPalette.primaryAction
                                : WindowLightSheetPalette.textTertiary
                        )

                    TextField(NBLocalization.text("Search sites and folders"), text: $filterText)
                        .font(.system(size: 15))
                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled(true)
                        .focused($isFilterFocused)

                    if !filterText.isEmpty {
                        Button {
                            filterText = ""
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .font(.system(size: 16))
                                .foregroundColor(WindowLightSheetPalette.textTertiary)
                                .frame(width: 40, height: 40)
                                .contentShape(Circle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(NBLocalization.text("Clear search"))
                    }
                }
                .padding(.leading, 13)
                .padding(.trailing, filterText.isEmpty ? 13 : 2)
                .frame(height: WindowLightSheetMetrics.controlHeight)
                .windowLightCard(
                    cornerRadius: radius,
                    strokeColor: isFilterFocused
                        ? WindowLightSheetPalette.primaryAction
                        : WindowLightSheetPalette.border,
                    strokeWidth: isFilterFocused ? 1.5 : 0.75
                )
                .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                .padding(.bottom, 10)
            }

            if displayed.isEmpty {
                VStack(spacing: 10) {
                    Image(systemName: "magnifyingglass")
                        .font(.system(size: 24, weight: .regular))
                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                    Text(NBLocalization.text("No matching sites"))
                        .font(.system(size: 14, weight: .medium))
                        .foregroundColor(WindowLightSheetPalette.textSecondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(Array(displayed.enumerated()), id: \.element.id) { index, option in
                            let isFirst = index == 0
                            let isLast = index == displayed.count - 1
                            let indent = CGFloat(max(0, option.depth - 1)) * 18
                            let rowShape = UnevenRoundedRectangle(
                                topLeadingRadius: isFirst ? radius : 0,
                                bottomLeadingRadius: isLast ? radius : 0,
                                bottomTrailingRadius: isLast ? radius : 0,
                                topTrailingRadius: isFirst ? radius : 0,
                                style: .continuous
                            )

                            Button {
                                onSelectFolder(option.folderIndex)
                            } label: {
                                HStack(spacing: 10) {
                                    if option.depth > 1 {
                                        Image(systemName: "arrow.turn.down.right")
                                            .font(.system(size: 11, weight: .medium))
                                            .foregroundColor(WindowLightSheetPalette.textTertiary)
                                            .padding(.leading, max(0, indent - 18))
                                    }

                                    FeedChooserFolderIconView(
                                        rawTitle: option.rawTitle,
                                        identifier: option.identifier,
                                        isTopLevel: option.isTopLevel,
                                        isSelected: false,
                                        size: 17,
                                        themeRevision: themeRevision
                                    )

                                    Text(option.displayTitle)
                                        .font(.system(size: 15, weight: option.isTopLevel ? .semibold : .medium))
                                        .foregroundColor(WindowLightSheetPalette.textPrimary)
                                        .lineLimit(1)
                                        .truncationMode(.tail)

                                    Spacer(minLength: 8)

                                    Image(systemName: "chevron.right")
                                        .font(.system(size: 11, weight: .semibold))
                                        .foregroundColor(WindowLightSheetPalette.textTertiary)
                                }
                                .padding(.horizontal, 14)
                                .frame(minHeight: WindowLightSheetMetrics.minTapSize)
                                .background(
                                    WindowLightSheetPalette.surface
                                        .clipShape(rowShape)
                                        .shadow(
                                            color: isLast ? WindowLightSheetPalette.shadow : .clear,
                                            radius: WindowLightSheetPalette.isDark ? 3 : 2,
                                            x: 0,
                                            y: 1
                                        )
                                )
                                .overlay(
                                    FeedChooserGroupedCardBorder(
                                        isFirst: isFirst,
                                        isLast: isLast,
                                        radius: radius
                                    )
                                )
                                .overlay(alignment: .bottom) {
                                    if !isLast {
                                        Rectangle()
                                            .fill(WindowLightSheetPalette.separator)
                                            .frame(height: 0.5)
                                            .padding(.leading, 41 + indent)
                                            .padding(.trailing, 14)
                                    }
                                }
                                .contentShape(rowShape)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 4)
                    .padding(.bottom, 20)
                }
                .scrollDismissesKeyboard(.interactively)
            }
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
    }
}
