//
//  DetailViewController.swift
//  NewsBlur
//
//  Created by David Sinclair on 2020-08-27.
//  Copyright © 2020 NewsBlur. All rights reserved.
//

import UIKit

/// Manages the detail column of the split view, with the feed detail and/or the story pages.
class DetailViewController: BaseViewController {
    private var retainedDiscoveryController: UIViewController?
    private var discoveryPaneNavigationController: UINavigationController?
    private var discoveryHiddenViews: [(UIView, Bool)] = []
    private var discoveryPreviewActive = false
    private var discoveryPreviousNavigationBarHidden: Bool?
    private var discoveryPreviousNavigationBackground: (UIView, UIColor?)?
    private var discoveryStatusBarBackground: UIView?
    private var discoveryPreviousSplitPresentation: (UISplitViewController.DisplayMode, UISplitViewController.SplitBehavior)?

    @objc var isDiscoverSitesVisible: Bool {
        if let navigation = discoveryPaneNavigationController { return navigation.parent === self }
        guard let controller = retainedDiscoveryController else { return false }
        return appDelegate.feedsNavigationController?.topViewController === controller
    }

    @objc var canReturnToDiscoverSites: Bool {
        guard let controller = retainedDiscoveryController, discoveryPreviewActive else { return false }
        return !isPhoneOrCompact || appDelegate.feedsNavigationController.viewControllers.contains { $0 === controller }
    }

    @available(iOS 15.0, *)
    @objc func showDiscoverSites(_ controller: DiscoverSitesViewController) {
        dismissDiscoverSites()
        controller.appDelegate = appDelegate
        retainedDiscoveryController = controller
        appDelegate.feedsViewController?.highlightDiscoverySelection()
        if isPhoneOrCompact {
            appDelegate.feedsNavigationController.pushViewController(controller, animated: true)
        } else {
            mountDiscoveryPane(controller)
        }
    }

    private func mountDiscoveryPane(_ controller: UIViewController) {
        finishDuoSourceEntrance()
        loadViewIfNeeded()
        guard discoveryPaneNavigationController == nil else { return }
        removeFromFeedsNavigation(viewController: controller)
        if let split = appDelegate.splitViewController {
            discoveryPreviousSplitPresentation = (split.preferredDisplayMode, split.preferredSplitBehavior)
            dismissFullscreenSidebarOverlayIfNeeded(animated: false)
        }
        let navigation = UINavigationController(rootViewController: controller)
        discoveryPaneNavigationController = navigation
        addChild(navigation)
        // DetailViewController.swift snapshots the underlying reader state, not the temporary hidden host used beside tiled Feeds.
        restoreReaderBesideStoryTitles()
        // DetailViewController.swift replaces both reader columns while retaining their navigation state.
        discoveryHiddenViews = view.subviews.map { ($0, $0.isHidden) }
        discoveryHiddenViews.forEach { $0.0.isHidden = true }
        navigation.view.frame = view.bounds
        navigation.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(navigation.view)
        navigation.didMove(toParent: self)
        if let parentNavigation = navigationController {
            discoveryPreviousNavigationBarHidden = parentNavigation.isNavigationBarHidden
            discoveryPreviousNavigationBackground = (parentNavigation.view, parentNavigation.view.backgroundColor)
            parentNavigation.setNavigationBarHidden(true, animated: false)
        }
        let statusBarHost = navigationController?.view ?? view!
        let statusBarBackground = UIView()
        statusBarBackground.accessibilityIdentifier = "discover-status-bar-background"
        statusBarBackground.isUserInteractionEnabled = false
        statusBarBackground.translatesAutoresizingMaskIntoConstraints = false
        statusBarHost.addSubview(statusBarBackground)
        NSLayoutConstraint.activate([
            statusBarBackground.topAnchor.constraint(equalTo: statusBarHost.topAnchor),
            statusBarBackground.leadingAnchor.constraint(equalTo: statusBarHost.leadingAnchor),
            statusBarBackground.trailingAnchor.constraint(equalTo: statusBarHost.trailingAnchor),
            statusBarBackground.bottomAnchor.constraint(equalTo: statusBarHost.safeAreaLayoutGuide.topAnchor)
        ])
        discoveryStatusBarBackground = statusBarBackground
        updateDiscoveryPaneTheme()
        if let split = appDelegate.splitViewController {
            split.preferredSplitBehavior = .tile
            split.preferredDisplayMode = .oneBesideSecondary
            split.show(.primary)
        }
    }

    private func unmountDiscoveryPane() {
        guard let navigation = discoveryPaneNavigationController else { return }
        navigation.willMove(toParent: nil)
        navigation.view.removeFromSuperview()
        navigation.removeFromParent()
        navigation.setViewControllers([], animated: false)
        discoveryPaneNavigationController = nil
        discoveryStatusBarBackground?.removeFromSuperview()
        discoveryStatusBarBackground = nil
        discoveryHiddenViews.forEach { $0.0.isHidden = $0.1 }
        discoveryHiddenViews.removeAll()
        if let hidden = discoveryPreviousNavigationBarHidden {
            navigationController?.setNavigationBarHidden(hidden, animated: false)
            discoveryPreviousNavigationBarHidden = nil
        }
        if let (backgroundView, color) = discoveryPreviousNavigationBackground {
            backgroundView.backgroundColor = color
            discoveryPreviousNavigationBackground = nil
        }
        if let previous = discoveryPreviousSplitPresentation, let split = appDelegate.splitViewController {
            split.preferredSplitBehavior = previous.1
            split.preferredDisplayMode = previous.0
            discoveryPreviousSplitPresentation = nil
        }
    }

    @objc func resetDiscoveryForAccountChange() {
        finishDuoSourceEntrance()
        expandedFeedsReveal = nil
        appDelegate.trainerViewController?.resetForAccountChange()
        duoFullscreenRequested = false
        hasPendingDuoFullscreenRestoration = false
        duoFullscreenPresentationBeforeBackground = nil
        compactCollapsePushedStoryStack = false
        openedStoryWhileCompact = false
        clearDuoFullscreenExpansionGuard()
        appDelegate.splitViewController?.updateDuoEmptyReaderProtection(for: self)
        duoPreviousSplitBehavior = nil
        if let previous = duoPreviousPresentsWithGesture {
            appDelegate.splitViewController?.presentsWithGesture = previous
        }
        duoPreviousPresentsWithGesture = nil
        if let previous = duoPreviousDisplayModeButtonVisibility {
            appDelegate.splitViewController?.displayModeButtonVisibility = previous
        }
        duoPreviousDisplayModeButtonVisibility = nil
        // DetailViewController.swift owns Discovery even while its preview reader is visible.
        if #available(iOS 15.0, *), let controller = retainedDiscoveryController as? DiscoverSitesViewController {
            controller.resetForAccountChange()
        }
        dismissDiscoverSites()
    }

    private func updateDiscoveryPaneTheme() {
        guard let navigation = discoveryPaneNavigationController else { return }
        ThemeManager.shared?.update(navigation)
        // DetailViewController.swift colors both navigation roots where the status-bar safe area is exposed.
        let color = navigation.navigationBar.backgroundColor ?? navigation.navigationBar.barTintColor
        navigation.view.backgroundColor = color
        navigationController?.view.backgroundColor = color
        discoveryStatusBarBackground?.backgroundColor = color
    }

    @objc func dismissDiscoverSites() {
        let hadDiscovery = retainedDiscoveryController != nil
        unmountDiscoveryPane()
        if let controller = retainedDiscoveryController { removeFromFeedsNavigation(viewController: controller) }
        retainedDiscoveryController = nil
        discoveryPreviewActive = false
        navigationItem.leftBarButtonItems?.removeAll { $0.accessibilityIdentifier == "discover-preview-back" }
        feedDetailViewController?.navigationItem.leftBarButtonItems?.removeAll { $0.accessibilityIdentifier == "discover-preview-back" }
        if hadDiscovery, !isPhoneOrCompact, topContainerView != nil { checkViewControllers() }
    }

    @objc func discoverSitesDidAppear(_ controller: UIViewController) {
        guard retainedDiscoveryController === controller, isDiscoverSitesVisible else { return }
        // DetailViewController.swift also observes the native compact Back gesture, not just its explicit return button.
        discoveryPreviewActive = false
        appDelegate.feedsViewController?.highlightDiscoverySelection()
    }

    @objc func beginDiscoverPreview() {
        guard retainedDiscoveryController != nil else { return }
        discoveryPreviewActive = true
        unmountDiscoveryPane()
        if !isPhoneOrCompact, topContainerView != nil { checkViewControllers() }
        addDiscoverPreviewBackButton()
    }

    @objc func returnToDiscoverSites() {
        guard let controller = retainedDiscoveryController else { return }
        discoveryPreviewActive = false
        appDelegate.feedsViewController?.highlightDiscoverySelection()
        if isPhoneOrCompact {
            appDelegate.feedsNavigationController.popToViewController(controller, animated: true)
        } else {
            mountDiscoveryPane(controller)
        }
    }

    @objc func addDiscoverPreviewBackButton() {
        guard canReturnToDiscoverSites, !isPhoneOrCompact else { return }
        let button = UIBarButtonItem(title: NBLocalization.text("Discover"), style: .plain, target: self, action: #selector(returnToDiscoverSites))
        button.accessibilityIdentifier = "discover-preview-back"
        var items = feedDetailNavigationItem.leftBarButtonItems ?? []
        items.removeAll { $0.accessibilityIdentifier == button.accessibilityIdentifier }
        feedDetailNavigationItem.leftBarButtonItems = [button] + items
    }
    /// Preference keys.
    enum Key {
        /// Style of the feed detail list layout.
        static let style = "story_titles_style"
        
        /// Behavior of the split controller.
        static let behavior = "split_behavior"

        static func duoFullscreenReader(forAccount username: String) -> String {
            "duo_fullscreen_reader.\(username)"
        }
        
        /// Position of the vertical divider between the views when in landscape orientation. Only used for `.left`layout.
        static let verticalDividerLandscapePosition = "story_titles_vertical_divider_landscape"
        
        /// Position of the vertical divider between the views when in portrait orientation. Only used for `.left` layout.
        static let verticalDividerPortraitPosition = "story_titles_vertical_divider_portrait"
        
        /// Position of the horizontal divider between the views when in landscape orientation. Only used for `.top` and `.bottom` layouts.
        static let horizontalDividerLandscapePosition = "story_titles_divider_horizontal"
        
        /// Position of the horizontal divider between the views when in portrait orientation. Only used for `.top` and `.bottom` layouts.
        static let horizontalDividerPortraitPosition = "story_titles_divider_vertical"
        
        /// Width of the feeds view, i.e. the primary split column.
        static let feedsWidth = "split_primary_width"
    }
    
    /// Preference values.
    enum LayoutValue {
        static let left = "titles_on_left"
        static let top = "titles_on_top"
        static let bottom = "titles_on_bottom"
        static let list = "titles_in_list"
        static let magazine = "titles_in_magazine"
        static let grid = "titles_in_grid"
    }
    
    /// How the feed detail and story pages are laid out.
    enum Layout {
        /// The feed detail is to the left of the story pages (and managed by the split view, not here).
        case left
        
        /// The feed detail is at the top, the story pages at the bottom.
        case top
        
        /// The story pages are at the top, the feed detail at the bottom.
        case bottom
        
        /// Using a list-style grid view for the story titles and story pages.
        case list
        
        /// Using a magazine-style grid view for the story titles and story pages.
        case magazine
        
        /// Using a grid-style grid view for the story titles and story pages.
        case grid
    }
    
    /// How the feed detail and story pages are laid out.
    var layout: Layout {
        get {
            // DetailViewController.swift keeps source preferences intact while fullscreen uses a primary titles overlay.
            if duoFullscreenRequested && supportsDuoFullscreenLayout { return .left }
            switch appDelegate.storiesCollection.activeStoryTitlesPosition {
                case LayoutValue.top:
                    return .top
                case LayoutValue.bottom:
                    return .bottom
                case LayoutValue.list:
                    return .list
                case LayoutValue.magazine:
                    return .magazine
                case LayoutValue.grid:
                    return .grid
                default:
                    return .left
            }
        }
        set {
            guard newValue != layout, let key = appDelegate.storiesCollection.storyTitlesPositionKey else {
                return
            }
            
            let previousPosition = UserDefaults.standard.string(forKey: key)
            let targetValue: String
            switch newValue {
                case .top:
                    targetValue = LayoutValue.top
                case .bottom:
                    targetValue = LayoutValue.bottom
                case .list:
                    targetValue = LayoutValue.list
                case .magazine:
                    targetValue = LayoutValue.magazine
                case .grid:
                    targetValue = LayoutValue.grid
                default:
                    targetValue = LayoutValue.left
            }
            UserDefaults.standard.set(targetValue, forKey: key)
            ReaderAppearance.syncLayoutOverrideForActiveFeed(positionValue: targetValue,
                                                             compactPhone: isPhone && isPhoneOrCompact,
                                                             previousPositionValue: previousPosition)
            
            exitDuoFullscreenIfNeeded(forExplicitPosition: targetValue)
            updateLayout(reload: true, fetchFeeds: true)
        }
    }
    
    /// Whether or not the feed detail is on the left; see also the following properties.
    @objc var storyTitlesOnLeft: Bool {
        return layout == .left
    }
    
    /// Whether or not the feed detail is on the top; see also the previous property.
    @objc var storyTitlesOnTop: Bool {
        return layout == .top
    }
    
    /// Whether or not using the list layout; see also the previous properties.
    @objc var storyTitlesInList: Bool {
        return layout == .list || storyTitlesInDashboard
    }
    
    /// Whether or not using the magazine layout; see also the previous properties.
    @objc var storyTitlesInMagazine: Bool {
        return layout == .magazine
    }
    
    /// Whether or not using the grid layout; see also the previous properties.
    @objc var storyTitlesInGrid: Bool {
        return layout == .grid
    }
    
    /// Whether or not using the list, magazine, or grid layout; see also the previous properties.
    @objc var storyTitlesInGridView: Bool {
        return [.list, .magazine, .grid].contains(layout) || storyTitlesInDashboard
    }
    
    /// Whether or not using the legacy list for non-grid layout.
    @objc var storyTitlesInLegacyTable: Bool {
        return !storyTitlesInGridView && style != .experimental
    }
    
    /// Whether or not showing the dashboard.
    @objc var storyTitlesInDashboard = false {
        didSet {
            if oldValue != storyTitlesInDashboard {
                ReaderAppearance.syncActiveTitlesArea()
                ReaderAppearance.refreshActiveScope()
            }
        }
    }
    
    /// Whether or not showing the feed list when tapped a story in the dashboard.
    @objc var storyTitlesFromDashboardStory = false
    
    /// Whether or not we are using compact size class, instead of regular size class. (A local property, instead of asking the OS, so it is updated when the split delegate handles the change.)
    @objc var isCompact = false {
        didSet {
            hasResolvedSplitLayout = true
            ReaderAppearance.syncActiveTitlesArea()
            if isCompact { finishDuoSourceEntrance() }
        }
    }

    private var hasResolvedSplitLayout = false

    /// Whether the reader uses a single navigation stack, including a closed regular-width-capable phone.
    @objc var isPhoneOrCompact: Bool {
        // DetailViewController.swift preserves conventional landscape-phone navigation while ignoring
        // stale detached-child landscape traits once the split host or scene is regular-height/vertical-bar.
        let splitOrSceneTraits = splitViewController?.traitCollection
            ?? viewIfLoaded?.window?.windowScene?.traitCollection
        let hasRegularOrVerticalBarHost = splitOrSceneTraits.map {
            $0.verticalSizeClass == .regular || Utilities.usesSystemVerticalBar($0)
        } ?? false
        if isPhone, traitCollection.verticalSizeClass == .compact,
           !Utilities.usesSystemVerticalBar(traitCollection),
           !hasRegularOrVerticalBarHost {
            return true
        }
        // DetailViewController.swift trusts split callbacks while UIKit is still updating the child traits.
        if hasResolvedSplitLayout { return isCompact }
        let horizontalSizeClass = splitViewController?.traitCollection.horizontalSizeClass
            ?? viewIfLoaded?.window?.windowScene?.traitCollection.horizontalSizeClass
            ?? traitCollection.horizontalSizeClass
        return horizontalSizeClass == .compact || (isPhone && horizontalSizeClass != .regular)
    }
    
    /// Whether or not the views were last set up for compact size class.
    private var wasCompact = false

    /// Preference values.
    enum StyleValue {
        static let standard = "standard"
        static let experimental = "experimental"
    }
    
    /// Style of the feed detail list layout.
    enum Style {
        /// The feed detail list uses the legacy table view.
        case standard
        
        /// The feed detail list uses the SwiftUI grid view.
        case experimental
    }
    
    /// Style of the feed detail list layout.
    var style: Style {
        get {
            switch UserDefaults.standard.string(forKey: Key.style) {
                case StyleValue.experimental:
                    return .experimental
                default:
                    return .standard
            }
        }
        set {
            guard newValue != style else {
                return
            }
            
            switch newValue {
                case .experimental:
                    UserDefaults.standard.set(StyleValue.experimental, forKey: Key.style)
                default:
                    UserDefaults.standard.set(StyleValue.standard, forKey: Key.style)
            }
            
            updateLayout(reload: true, fetchFeeds: true)
        }
    }
    
   /// Preference values.
    enum BehaviorValue {
        static let auto = "auto"
        static let tile = "tile"
        static let displace = "displace"
        static let overlay = "overlay"
    }
    
    /// How the split controller behaves.
    enum Behavior {
        /// The split controller figures out the best behavior.
        case auto
        
        /// The split controller arranges the views side-by-side.
        case tile
        
        /// The split controller pushes the detail view aside.
        case displace
        
        /// The split controller puts the left columns over the detail view.
        case overlay
    }
    
    /// How the split controller behaves.
    var behavior: Behavior {
        switch behaviorString {
        case BehaviorValue.tile:
            return .tile
        case BehaviorValue.displace:
            return .displace
        case BehaviorValue.overlay:
            return .overlay
        default:
            return .auto
        }
    }
    
    private var preferredBehaviorString: String {
        UserDefaults.standard.string(forKey: Key.behavior) ?? BehaviorValue.auto
    }

    /// The split controller behavior for the current reader presentation.
    @objc var behaviorString: String {
        let preference = preferredBehaviorString
        #if targetEnvironment(macCatalyst)
        if macNeedsFeedsOverlay { return BehaviorValue.overlay }
        #endif
        // DetailViewController.swift gives expanded phones the two-column iPad portrait reader without rewriting preferences.
        if isPhone, !isPhoneOrCompact, preference == BehaviorValue.auto || preference == BehaviorValue.tile {
            return BehaviorValue.displace
        }
        return preference
    }
    
    /// Position of the vertical divider between the views.
    var verticalDividerPosition: CGFloat {
        get {
            #if !targetEnvironment(macCatalyst)
            if isExpandedDuoLayout, isViewLoaded, let metrics = duoVerticalContainerMetrics() {
                return DuoFoldLayout.verticalDividerPosition(
                    containerWidth: metrics.width,
                    safeAreaMinX: metrics.safeMinX,
                    safeAreaWidth: metrics.safeWidth,
                    isBookFolded: foldObserver.state.isBookPosture,
                    creaseFrame: foldObserver.state.creaseFrame,
                    defaults: .standard
                )
            }
            #endif
            let key = isPortrait ? Key.verticalDividerPortraitPosition : Key.verticalDividerLandscapePosition
            let value = CGFloat(UserDefaults.standard.float(forKey: key))
            
            if value == 0 {
                return 400
            } else {
                return value
            }
        }
        set {
            #if !targetEnvironment(macCatalyst)
            if isExpandedDuoLayout, isViewLoaded, let metrics = duoVerticalContainerMetrics() {
                let key = DuoFoldLayout.verticalDividerKey(
                    containerWidth: metrics.width,
                    safeAreaMinX: metrics.safeMinX,
                    safeAreaWidth: metrics.safeWidth,
                    isBookFolded: foldObserver.state.isBookPosture,
                    creaseFrame: foldObserver.state.creaseFrame
                )
                UserDefaults.standard.set(Float(newValue), forKey: key)
                return
            }
            #endif
            guard newValue != verticalDividerPosition else {
                return
            }
            
            let key = isPortrait ? Key.verticalDividerPortraitPosition : Key.verticalDividerLandscapePosition
            
            UserDefaults.standard.set(Float(newValue), forKey: key)
        }
    }
    
    #if targetEnvironment(macCatalyst)
    var hasMacSplitReader: Bool {
        viewIfLoaded?.window != nil && !isPhoneOrCompact && !isDiscoverSitesVisible &&
            storyTitlesOnLeft && !storyTitlesInDashboard && hasVisibleStoryForSidebarLayout
    }

    private var macShowsTitlesOnly = false
    private var originalMacSecondaryWidth: CGFloat?
    private var macRestoreFeeds: Bool?

    private var macColumns: MacReaderColumns? {
        guard hasMacSplitReader, let split = splitViewController else { return nil }
        return MacReaderColumns(windowWidth: split.view.bounds.width, minimumFeeds: split.minimumPrimaryColumnWidth)
    }

    private var macNeedsFeedsOverlay: Bool { macColumns?.overlaysFeeds == true }
    private var macNeedsOnePane: Bool { macColumns?.hidesTitles == true }

    private func updateMacReaderWidths() {
        guard let split = splitViewController, let scene = view.window?.windowScene?.delegate as? SceneDelegate else { return }
        let preference = preferredBehaviorString
        let tiled = preference == BehaviorValue.auto || preference == BehaviorValue.tile
        let columns = macColumns
        let narrow = columns?.overlaysFeeds == true
        let active = columns != nil && !isTemporaryFullScreen
        let single = active && preference != BehaviorValue.overlay && columns?.hidesTitles == true
        if !single { macShowsTitlesOnly = false }
        if let titlebar = view.window?.windowScene?.titlebar {
            scene.toolbarDelegate.updateReaderToolbar(titlebar, narrow: narrow,
                                                       showsBack: single && !macShowsTitlesOnly)
        }

        // DetailViewController.swift keeps the preferred sidebar width and visibility through a temporary resize.
        if active && tiled && !narrow {
            if originalMacSecondaryWidth == nil { originalMacSecondaryWidth = split.minimumSecondaryColumnWidth }
            if split.minimumSecondaryColumnWidth < MacReaderColumns.minimumSecondary {
                split.minimumSecondaryColumnWidth = MacReaderColumns.minimumSecondary
            }
        } else if let saved = originalMacSecondaryWidth {
            originalMacSecondaryWidth = nil
            split.minimumSecondaryColumnWidth = saved
        }

        guard !isTemporaryFullScreen else { return }
        if active && narrow && preference != BehaviorValue.overlay {
            if macRestoreFeeds == nil {
                macRestoreFeeds = tiled && (split.preferredSplitBehavior == .overlay || split.preferredDisplayMode != .secondaryOnly)
                split.preferredSplitBehavior = .overlay
                split.preferredDisplayMode = .secondaryOnly
            }
        } else if let wasVisible = macRestoreFeeds {
            macRestoreFeeds = nil
            guard !isDiscoverSitesVisible, storyTitlesOnLeft else { return }
            if tiled {
                split.preferredSplitBehavior = .tile
                split.preferredDisplayMode = wasVisible ? .oneBesideSecondary : .secondaryOnly
            } else if preference == BehaviorValue.displace {
                split.preferredSplitBehavior = .displace
                split.preferredDisplayMode = .secondaryOnly
            }
        }
    }

    private func returnToMacArticleIfNeeded() {
        guard macShowsTitlesOnly else { return }
        macShowsTitlesOnly = false
        setStoryTitlesCollapsed(macNeedsOnePane, animated: false)
    }

    private func macTitleWidth(_ preferred: CGFloat) -> CGFloat {
        let available = view.safeAreaLayoutGuide.layoutFrame.width
        guard hasMacSplitReader, available > 0 else { return preferred }
        return MacReaderColumns.titleWidth(preferred, in: available)
    }
    #endif

    private let foldObserver = DuoFoldPostureObserver()
    private var lastDuoReaderContainerWidth: CGFloat = 0
    private var lastDuoReaderSafeArea: CGRect = .zero

    private var isExpandedDuoLayout: Bool {
        isPhone && !isPhoneOrCompact && splitViewController?.style != .tripleColumn
    }

    private func duoVerticalContainerMetrics() -> (width: CGFloat, safeMinX: CGFloat, safeWidth: CGFloat)? {
        if !showsStoryTitlesBesideTiledFeeds, view.bounds.width > 0 {
            let safeFrame = view.safeAreaLayoutGuide.layoutFrame
            lastDuoReaderContainerWidth = view.bounds.width
            lastDuoReaderSafeArea = safeFrame
            let safeWidth = safeFrame.width > 0 ? safeFrame.width : view.bounds.width
            return (view.bounds.width, safeFrame.minX, safeWidth)
        }
        // DetailViewController.swift preserves the full reader width while tiled Feeds temporarily narrows detail.view.
        if lastDuoReaderContainerWidth > 0 {
            let safeWidth = lastDuoReaderSafeArea.width > 0 ? lastDuoReaderSafeArea.width : lastDuoReaderContainerWidth
            return (lastDuoReaderContainerWidth, lastDuoReaderSafeArea.minX, safeWidth)
        }
        guard view.bounds.width > 0 else { return nil }
        let safeFrame = view.safeAreaLayoutGuide.layoutFrame
        let safeWidth = safeFrame.width > 0 ? safeFrame.width : view.bounds.width
        return (view.bounds.width, safeFrame.minX, safeWidth)
    }

    private var renderedVerticalDividerPosition: CGFloat {
        #if targetEnvironment(macCatalyst)
        return macTitleWidth(verticalDividerPosition)
        #else
        return verticalDividerPosition
        #endif
    }

    /// Forwards current Duo physical fold crease and book posture into `DuoPagedReaderViewController.swift`.
    @objc func syncFoldStateToDuoPagedReader() {
        guard let pagedVC = storyPagesViewController?.duoPagedReaderViewController else { return }
        let localCrease: CGRect?
        if let crease = foldObserver.state.creaseFrame, pagedVC.isViewLoaded, pagedVC.view.window != nil {
            localCrease = pagedVC.view.convert(crease, from: view)
        } else {
            localCrease = foldObserver.state.creaseFrame
        }
        pagedVC.updateFoldState(
            creaseFrame: localCrease,
            isBookFolded: foldObserver.state.isBookPosture
        )
    }

    private func applyDuoFoldDividerLayout(animated: Bool) {
        syncFoldStateToDuoPagedReader()
        storyPagesViewController?.updateDuoPagedReaderMode()
        updateDuoFullBleedChrome()
        guard isViewLoaded, isExpandedDuoLayout, !isDiscoverSitesVisible,
              !storyTitlesInGridView, !storyTitlesInDashboard,
              !isDraggingVerticalDivider, !isDraggingHorizontalDivider,
              verticalDividerViewLeadingConstraint != nil,
              horizontalDividerViewBottomConstraint != nil else { return }

        if layout == .left {
            guard !isTemporaryFullScreen, !isDuoFullscreenReader,
                  !areStoryTitlesCollapsed, !showsStoryTitlesBesideTiledFeeds,
                  leftContainerView?.isHidden == false else { return }
            let target = renderedVerticalDividerPosition
            guard abs(verticalDividerViewLeadingConstraint.constant - target) > 0.5 else { return }
            let apply = {
                self.verticalDividerViewLeadingConstraint.constant = target
                self.view.layoutIfNeeded()
                self.storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
            }
            if animated && view.window != nil {
                UIView.animate(withDuration: 0.28, delay: 0, options: [.beginFromCurrentState, .curveEaseInOut], animations: apply)
            } else {
                verticalDividerViewLeadingConstraint.constant = target
                view.setNeedsLayout()
            }
        } else if layout == .top || layout == .bottom {
            let target = horizontalDividerPosition
            guard abs(horizontalDividerViewBottomConstraint.constant - target) > 0.5 else { return }
            let apply = {
                self.horizontalDividerViewBottomConstraint.constant = target
                self.view.layoutIfNeeded()
                self.storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
            }
            if animated && view.window != nil {
                UIView.animate(withDuration: 0.28, delay: 0, options: [.beginFromCurrentState, .curveEaseInOut], animations: apply)
            } else {
                horizontalDividerViewBottomConstraint.constant = target
                view.setNeedsLayout()
            }
        }
    }

    /// Position of the horizontal divider between the views.
    var horizontalDividerPosition: CGFloat {
        get {
            #if !targetEnvironment(macCatalyst)
            if isExpandedDuoLayout, isViewLoaded, view.bounds.height > 0 {
                return DuoFoldLayout.horizontalDividerPosition(
                    containerHeight: view.bounds.height,
                    isTitlesOnTop: layout == .top,
                    isTabletopFolded: foldObserver.state.isTabletopPosture,
                    creaseFrame: foldObserver.state.creaseFrame,
                    defaults: .standard
                )
            }
            #endif
            let key = isPortrait ? Key.horizontalDividerPortraitPosition : Key.horizontalDividerLandscapePosition
            let value = CGFloat(UserDefaults.standard.float(forKey: key))
            
            if value == 0 {
                return 200
            } else {
                return value
            }
        }
        set {
            #if !targetEnvironment(macCatalyst)
            if isExpandedDuoLayout, isViewLoaded, view.bounds.height > 0 {
                let key = DuoFoldLayout.horizontalDividerKey(
                    containerHeight: view.bounds.height,
                    isTabletopFolded: foldObserver.state.isTabletopPosture,
                    creaseFrame: foldObserver.state.creaseFrame
                )
                UserDefaults.standard.set(Float(newValue), forKey: key)
                return
            }
            #endif
            guard newValue != horizontalDividerPosition else {
                return
            }
            
            let key = isPortrait ? Key.horizontalDividerPortraitPosition : Key.horizontalDividerLandscapePosition
            
            UserDefaults.standard.set(Float(newValue), forKey: key)
        }
    }
    
    /// Width of the feeds view, i.e. the primary split column.
    var feedsWidth: CGFloat {
        get {
            let value = CGFloat(UserDefaults.standard.float(forKey: Key.feedsWidth))
            
            if value == 0 {
                return 320
            } else {
                return value
            }
        }
        set {
            guard newValue != feedsWidth else {
                return
            }
            
            UserDefaults.standard.set(Float(newValue), forKey: Key.feedsWidth)
        }
    }
    
    /// Left container view.
    @IBOutlet weak var leftContainerView: UIView!
    
    /// Top container view.
    @IBOutlet weak var topContainerView: UIView!
    
    /// Bottom container view.
    @IBOutlet weak var bottomContainerView: UIView!
    
    /// Draggable vertical divider view.
    @IBOutlet weak var verticalDividerView: UIView!
    
    /// Draggable horizontal divider view.
    @IBOutlet weak var horizontalDividerView: UIView!
    
    /// Vertical divider view leading constraint.
    @IBOutlet weak var verticalDividerViewLeadingConstraint: NSLayoutConstraint!
    
    /// Top container view top constraint. May need to adjust this for fullscreen on iPhone.
    @IBOutlet weak var topContainerTopConstraint: NSLayoutConstraint!
    
    /// Horizontal divider view bottom constraint.
    @IBOutlet weak var horizontalDividerViewBottomConstraint: NSLayoutConstraint!
    
    /// The navigation controller managed by the split view controller, that encloses the immediate navigation controller of the detail view when in compact layout.
    @objc var parentNavigationController: UINavigationController? {
        return navigationController?.parent as? UINavigationController
    }
    
    /// The navigation item to use for the feed detail view controller.
    @objc var feedDetailNavigationItem: UINavigationItem {
        if isPhoneOrCompact || isDuoFullscreenReader {
            return feedDetailViewController?.navigationItem ?? navigationItem
        } else {
            return navigationItem
        }
    }
    
    /// The navigation item to use for the story pages view controller.
    @objc var storiesNavigationItem: UINavigationItem {
        if isPhoneOrCompact {
            return storyPagesViewController?.navigationItem ?? navigationItem
        } else {
            return navigationItem
        }
    }
    
    /// The feed detail view controller.
    @objc var feedDetailViewController: FeedDetailViewController?
    
    /// Whether or not a grid view-based layout was used the last time checking the view controllers.
    var wasGridView = false
    
    /// An instance of the story pages view controller for list layouts.
    lazy var listStoryPagesViewController = StoryPagesViewController()
    
    /// A separate instance of the story pages view controller for use in a grid view-based layout.
    lazy var gridStoryPagesViewController = StoryPagesViewController()
    
    /// The story pages view controller, that manages the previous, current, and next story view controllers.
    @objc var storyPagesViewController: StoryPagesViewController?
    
    /// Returns the currently displayed story view controller, or `nil` if none.
    @objc var currentStoryController: StoryDetailViewController? {
        return storyPagesViewController?.currentPage
    }

    private var fullscreenSidebarPresentationState = FullscreenSidebarPresentation.fullscreen
    private var expandedFeedsReveal: (id: UUID, behavior: String)?
    private var fullscreenSidebarSupplementaryNavigationController: UINavigationController?
    private weak var fullscreenSidebarOverlayFeedDetailController: FeedDetailViewController?
    private var duoFullscreenRequested = false
    private var isUpdatingDuoFullscreenSidebar = false
    private var duoPreviousSplitBehavior: UISplitViewController.SplitBehavior?
    private var duoPreviousPresentsWithGesture: Bool?
    private var duoPreviousDisplayModeButtonVisibility: UISplitViewController.DisplayModeButtonVisibility?
    private var hasPendingDuoFullscreenRestoration = false
    private var isPreservingDuoFullscreenAcrossExpansion = false
    private var duoFullscreenExpansionGuardToken: UInt = 0

    private func clearDuoFullscreenExpansionGuard() {
        isPreservingDuoFullscreenAcrossExpansion = false
        duoFullscreenExpansionGuardToken &+= 1
    }

    private func beginDuoFullscreenExpansionGuard() {
        isPreservingDuoFullscreenAcrossExpansion = true
        duoFullscreenExpansionGuardToken &+= 1
        let token = duoFullscreenExpansionGuardToken
        if let split = appDelegate?.splitViewController,
           let coordinator = split.transitionCoordinator,
           !coordinator.isInteractive {
            coordinator.animate(alongsideTransition: nil) { [weak self, weak split] _ in
                guard let self, let split, self.duoFullscreenExpansionGuardToken == token else { return }
                self.finishDuoFullscreenExpansionIfNeeded(in: split)
            }
        }
        // DetailViewController.swift holds the guard across UIKit's full fold-open animation
        // rather than disarming on the first run-loop tick before late overlay callbacks arrive.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.55) { [weak self] in
            guard let self, self.duoFullscreenExpansionGuardToken == token else { return }
            if let split = self.appDelegate?.splitViewController {
                if let coordinator = split.transitionCoordinator {
                    if coordinator.isInteractive {
                        self.clearDuoFullscreenExpansionGuard()
                        return
                    }
                    coordinator.animate(alongsideTransition: nil) { [weak self, weak split] _ in
                        guard let self, let split, self.duoFullscreenExpansionGuardToken == token else { return }
                        self.finishDuoFullscreenExpansionIfNeeded(in: split)
                        self.clearDuoFullscreenExpansionGuard()
                    }
                    return
                }
                self.finishDuoFullscreenExpansionIfNeeded(in: split)
            }
            self.clearDuoFullscreenExpansionGuard()
        }
    }

    /// Reconciles Duo full-screen `.secondaryOnly` presentation when UIKit finishes expanding or animating a fold-open transition.
    func finishDuoFullscreenExpansionIfNeeded(in split: UISplitViewController) {
        guard isPreservingDuoFullscreenAcrossExpansion else { return }
        guard appDelegate?.detailViewController === self,
              isDuoFullscreenReader,
              !isCompact,
              fullscreenSidebarPresentationState == .fullscreen,
              hasVisibleStoryForSidebarLayout else {
            clearDuoFullscreenExpansionGuard()
            return
        }
        reassertDuoFullscreenPrimaryHidden(in: split)
    }

    private func reassertDuoFullscreenPrimaryHidden(in split: UISplitViewController) {
        guard appDelegate?.detailViewController === self,
              isDuoFullscreenReader,
              !isCompact,
              fullscreenSidebarPresentationState == .fullscreen,
              hasVisibleStoryForSidebarLayout else { return }
        if split.displayMode != .secondaryOnly {
            updateDuoFullscreenSplitBehavior()
            UIView.performWithoutAnimation {
                split.hide(.primary)
            }
        }
        if !split.isCollapsed && split.displayMode == .secondaryOnly {
            // DetailViewController.swift prepares Story Titles on the hidden primary stack once
            // expanded full-screen settles on .secondaryOnly, even when UIKit emitted
            // willChangeTo(.secondaryOnly) before displayModeForExpandingToProposedDisplayMode:.
            prepareDuoTitlesAfterSidebarDismissal()
        }
        storyPagesViewController?.updateDuoPagedReaderMode()
        storyPagesViewController?.duoPagedReaderViewController?.reassertActiveSpreadLayout()
        updateDuoFullBleedChrome()
        (split as? SplitViewController)?.updateDuoFullBleedChrome()
    }

    private var supportsDuoFullscreenLayout: Bool {
        isPhone && !isPhoneOrCompact && appDelegate.splitViewController?.style == .doubleColumn && !isDiscoverSitesVisible
    }

    @objc var canToggleDuoFullscreenReader: Bool {
        supportsDuoFullscreenLayout && (duoFullscreenRequested || storyTitlesOnLeft)
    }

    @objc var isDuoFullscreenReader: Bool { duoFullscreenRequested && canToggleDuoFullscreenReader }

    /// True when Story Titles are visibly split beside/above/below the story pane in the same
    /// screen (so split 1-up paged mode keeps Story Titles and the system status bar untouched).
    @objc var areStoryTitlesVisibleBesideStory: Bool {
        guard !isPhoneOrCompact,
              !isDuoFullscreenReader,
              !isTemporaryFullScreen,
              !storyTitlesInGridView,
              !storyTitlesInDashboard,
              !isDiscoverSitesVisible else {
            return false
        }
        if storyTitlesOnLeft {
            guard let left = leftContainerView else { return false }
            return !left.isHidden && left.alpha > 0.01
        }
        return layout == .top || layout == .bottom
    }
    @objc var isBrowsingDuoSources: Bool {
        supportsDuoFullscreenLayout && !isDuoFullscreenReader && storyTitlesOnLeft &&
            !hasVisibleStoryForSidebarLayout
    }
    @objc var preservesExpandedFeedsReveal: Bool {
        supportsDuoFullscreenLayout && !isDuoFullscreenReader && storyTitlesOnLeft && isFeedShown &&
            expandedFeedsReveal?.behavior == behaviorString
    }
    @objc var isBrowsingDuoFullscreenSources: Bool {
        isDuoFullscreenReader && fullscreenSidebarPresentationState != .fullscreen
    }

    @objc var requiresDuoFullscreenSidebar: Bool {
        isDuoFullscreenReader && !hasVisibleStoryForSidebarLayout
    }

    @objc(restoreDuoFullscreenReaderForAccount:)
    func restoreDuoFullscreenReader(forAccount username: String?) -> Bool {
        guard isPhone, appDelegate.splitViewController?.style == .doubleColumn,
              let username, !username.isEmpty,
              UserDefaults.standard.bool(forKey: Key.duoFullscreenReader(forAccount: username)) else { return false }
        // DetailViewController.swift restores only the account's layout preference without overwriting
        // saved split defaults or clobbering an already-open story or selected Story Titles list.
        if !duoFullscreenRequested {
            duoPreviousSplitBehavior = appDelegate.splitViewController?.preferredSplitBehavior
            duoPreviousPresentsWithGesture = appDelegate.splitViewController?.presentsWithGesture
            duoPreviousDisplayModeButtonVisibility = appDelegate.splitViewController?.displayModeButtonVisibility
        }
        duoFullscreenRequested = true
        let hasActiveStory = hasVisibleStoryForSidebarLayout
        let hasExplicitDestination = hasActiveStory || isFeedShown || hasSelectedDuoSidebarSource ||
            appDelegate.pendingNotificationStory != nil ||
            appDelegate.pendingDailyBriefingStoryHash != nil ||
            appDelegate.inFindingStoryMode ||
            appDelegate.tryFeedFeedId != nil
        if !hasExplicitDestination {
            fullscreenSidebarPresentationState = .feeds
            hasPendingDuoFullscreenRestoration = true
            completeDuoFullscreenRestorationIfNeeded()
        } else if hasActiveStory {
            fullscreenSidebarPresentationState = .fullscreen
            hasPendingDuoFullscreenRestoration = false
        } else if hasSelectedDuoSidebarSource &&
                    (isFeedShown || appDelegate.feedsNavigationController?.topViewController === feedDetailViewController) {
            fullscreenSidebarPresentationState = .storyTitles
            hasPendingDuoFullscreenRestoration = false
        } else {
            hasPendingDuoFullscreenRestoration = false
        }
        return isDuoFullscreenReader
    }

    private func completeDuoFullscreenRestorationIfNeeded() {
        guard hasPendingDuoFullscreenRestoration, isDuoFullscreenReader,
              viewIfLoaded?.window != nil else { return }
        hasPendingDuoFullscreenRestoration = false
        guard !hasVisibleStoryForSidebarLayout, !isFeedShown, !hasSelectedDuoSidebarSource,
              appDelegate.pendingNotificationStory == nil, appDelegate.pendingDailyBriefingStoryHash == nil,
              !appDelegate.inFindingStoryMode, appDelegate.tryFeedFeedId == nil else { return }
        // DetailViewController.swift reveals restored Feeds once attached, after UIKit's initial secondary-only callback, without overriding an explicit destination.
        applyDuoFullscreenSidebar(.feeds, animated: false)
    }

    // DetailViewController.swift keeps Duo's primary navigation independent of the retained secondary reader.
    @objc(showDuoFullscreenFeeds:) func showDuoFullscreenFeeds(_ sender: Any?) {
        applyDuoFullscreenSidebar(.feeds, animated: true)
    }

    @objc func updateDuoFullscreenSplitBehavior() {
        guard isDuoFullscreenReader, let split = appDelegate.splitViewController else { return }
        let mode: UISplitViewController.DisplayMode = fullscreenSidebarPresentationState == .fullscreen ? .secondaryOnly : .oneOverSecondary
        if split.preferredDisplayMode != mode { split.preferredDisplayMode = mode }
        if split.preferredSplitBehavior != .overlay { split.preferredSplitBehavior = .overlay }
        // DetailViewController.swift already provides Sidebar in the native reader rail; enabling gestures must not add another button over the article.
        split.displayModeButtonVisibility = .never
        split.presentsWithGesture = !requiresDuoFullscreenSidebar
        feedDetailViewController?.updateDuoFullscreenSidebarGestures()
        split.updateDuoEmptyReaderProtection(for: self)
    }

    private var hasSelectedDuoSidebarSource: Bool {
        appDelegate.storiesCollection?.activeFeed != nil || appDelegate.storiesCollection?.activeFolder != nil
    }

    private func mountDuoFullscreenTitles(animated: Bool = false) {
        // DetailViewController.swift keeps the native overlay rooted at Feeds until there is a source for its story list.
        guard isDuoFullscreenReader, hasSelectedDuoSidebarSource, let titles = feedDetailViewController,
              let feeds = appDelegate.feedsViewController,
              let navigation = appDelegate.feedsNavigationController else { return }
        if titles.parent !== navigation {
            remove(viewController: titles)
        }
        // DetailViewController.swift configures the incoming feed title and bar buttons BEFORE pushing
        // so UIKit animates the final navigation bar state cleanly during the slide transition.
        titles.navigationItem.titleView = appDelegate.makeFeedTitle(appDelegate.storiesCollection.activeFeed)
        if let split = appDelegate.splitViewController {
            titles.updateSidebarButton(for: split.displayMode)
        }
        var didAnimatePush = false
        if navigation.topViewController !== titles {
            // Animate the push when visibly moving from Feeds to Story Titles inside Duo's primary overlay.
            let shouldAnimatePush = animated &&
                UIView.areAnimationsEnabled &&
                navigation.viewIfLoaded?.window != nil &&
                navigation.topViewController === feeds
            if shouldAnimatePush {
                didAnimatePush = true
                navigation.pushViewController(titles, animated: true)
            } else {
                navigation.setViewControllers([feeds, titles], animated: false)
            }
        }
        if navigation.isNavigationBarHidden {
            navigation.setNavigationBarHidden(false, animated: didAnimatePush)
        }
        if let compactNav = navigation as? CompactPhoneNavigationController {
            compactNav.updateFullscreenTitleRendering()
        }
        if let coordinator = navigation.transitionCoordinator {
            coordinator.animate(alongsideTransition: nil) { [weak titles, weak navigation] context in
                guard let titles, let navigation, !context.isCancelled,
                      navigation.topViewController === titles else { return }
                titles.ensureStoryTitlesPresentedIfVisible(allowDuringTransitionCompletion: true)
            }
            // DetailViewController.swift also ensures Story Titles rows present if UIKit completes
            // a primary overlay push without firing viewDidAppear or transition completion.
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) { [weak titles, weak navigation] in
                guard let titles, let navigation,
                      navigation.topViewController === titles,
                      navigation.transitionCoordinator == nil else { return }
                titles.ensureStoryTitlesPresentedIfVisible()
            }
        } else if navigation.viewIfLoaded?.window != nil, navigation.topViewController === titles {
            titles.ensureStoryTitlesPresentedIfVisible()
        }
    }

    @objc func syncDuoFullscreenSidebarTopController() {
        // DetailViewController.swift keeps sidebar presentation state accurate after interactive pop gestures
        // without waiting for a fold/close-open cycle to resync the split view controller.
        guard isDuoFullscreenReader, !isUpdatingDuoFullscreenSidebar,
              !isPreservingDuoFullscreenAcrossExpansion,
              let split = appDelegate.splitViewController,
              !split.isCollapsed, !split.isFeedsListHidden,
              let navigation = appDelegate.feedsNavigationController else { return }
        if navigation.topViewController === appDelegate.feedsViewController {
            fullscreenSidebarPresentationState = .feeds
        } else if navigation.topViewController === feedDetailViewController, hasSelectedDuoSidebarSource {
            fullscreenSidebarPresentationState = .storyTitles
        }
    }

    private func applyDuoFullscreenSidebar(_ requestedPresentation: FullscreenSidebarPresentation, animated: Bool) {
        guard isDuoFullscreenReader, !isUpdatingDuoFullscreenSidebar,
              let split = appDelegate.splitViewController else { return }
        let presentation: FullscreenSidebarPresentation
        if requestedPresentation == .fullscreen && requiresDuoFullscreenSidebar {
            presentation = hasSelectedDuoSidebarSource ? .storyTitles : .feeds
        } else if requestedPresentation == .storyTitles && !hasSelectedDuoSidebarSource {
            presentation = .feeds
        } else {
            presentation = requestedPresentation
        }
        hasPendingDuoFullscreenRestoration = false
        duoFullscreenPresentationBeforeBackground = nil
        clearDuoFullscreenExpansionGuard()
        isUpdatingDuoFullscreenSidebar = true
        defer { isUpdatingDuoFullscreenSidebar = false }
        if presentation != .fullscreen {
            appDelegate.trainerViewController?.captureRetainedStoryContext()
        }
        let primaryAlreadyVisible = !split.isFeedsListHidden &&
            appDelegate.feedsNavigationController?.viewIfLoaded?.window != nil
        fullscreenSidebarPresentationState = presentation
        restoreReaderBesideStoryTitles()
        setStoryTitlesCollapsed(true, animated: false)
        updateDuoFullscreenSplitBehavior()
        if presentation == .storyTitles {
            mountDuoFullscreenTitles(animated: animated && primaryAlreadyVisible)
        } else if presentation == .feeds {
            appDelegate.feedsNavigationController.popToRootViewController(animated: animated)
        }
        let change = {
            if presentation == .fullscreen {
                split.hide(.primary)
            } else if !primaryAlreadyVisible {
                split.show(.primary)
            }
        }
        if animated { change() } else { UIView.performWithoutAnimation(change) }
        if presentation != .storyTitles {
            feedDetailViewController?.updateSidebarButton(for: split.displayMode)
        }
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        storyPagesViewController?.viewIfLoaded?.setNeedsLayout()
        navigationController?.view.setNeedsLayout()
    }

    private func toggleDuoFullscreenReader() {
        clearDuoFullscreenExpansionGuard()
        finishDuoSourceEntrance()
        // DetailViewController.swift animates the existing reader host rather than replacing its loaded document during the column change.
        view.layoutIfNeeded()
        UIView.animate(withDuration: ReaderMotion.reduceMotion ? 0 : 0.25,
                       delay: 0, options: [.beginFromCurrentState, .allowUserInteraction, .curveEaseInOut]) {
            self.applyDuoFullscreenReaderToggle()
            self.view.layoutIfNeeded()
        }
    }

    private func applyDuoFullscreenReaderToggle() {
        hasPendingDuoFullscreenRestoration = false
        duoFullscreenPresentationBeforeBackground = nil
        expandedFeedsReveal = nil
        if !duoFullscreenRequested {
            duoPreviousSplitBehavior = appDelegate.splitViewController?.preferredSplitBehavior
            duoPreviousPresentsWithGesture = appDelegate.splitViewController?.presentsWithGesture
            duoPreviousDisplayModeButtonVisibility = appDelegate.splitViewController?.displayModeButtonVisibility
        }
        duoFullscreenRequested.toggle()
        if let username = appDelegate.activeUsername, !username.isEmpty {
            UserDefaults.standard.set(duoFullscreenRequested, forKey: Key.duoFullscreenReader(forAccount: username))
        }
        if isDuoFullscreenReader {
            fullscreenSidebarPresentationState = .fullscreen
            mountDuoFullscreenTitles()
            applyDuoFullscreenSidebar(.fullscreen, animated: true)
            syncFoldStateToDuoPagedReader()
            storyPagesViewController?.updateDuoPagedReaderMode()
        } else {
            if let split = appDelegate.splitViewController {
                split.preferredDisplayMode = .secondaryOnly
                if let behavior = duoPreviousSplitBehavior { split.preferredSplitBehavior = behavior }
                split.hide(.primary)
            }
            duoPreviousSplitBehavior = nil
            fullscreenSidebarPresentationState = .storyTitles
            if storyTitlesOnLeft {
                if let titles = feedDetailViewController { add(viewController: titles, to: leftContainerView, compactPush: false) }
                setStoryTitlesCollapsed(false, animated: false)
            } else {
                checkViewControllers()
            }
            navigationItem.titleView = appDelegate.makeFeedTitle(appDelegate.storiesCollection.activeFeed)
            feedDetailViewController?.updateDuoFullscreenSidebarGestures()
            if let previous = duoPreviousPresentsWithGesture {
                appDelegate.splitViewController?.presentsWithGesture = previous
            }
            duoPreviousPresentsWithGesture = nil
            if let previous = duoPreviousDisplayModeButtonVisibility {
                appDelegate.splitViewController?.displayModeButtonVisibility = previous
            }
            duoPreviousDisplayModeButtonVisibility = nil
            appDelegate.splitViewController?.updateDuoEmptyReaderProtection(for: self)
            feedDetailViewController?.updateSidebarButton(for: appDelegate.splitViewController.displayMode)
            storyPagesViewController?.updateStoryTitleNavigationButtons()
            storyPagesViewController?.updateDuoPagedReaderMode()
            storyPagesViewController?.viewIfLoaded?.setNeedsLayout()
            navigationController?.view.setNeedsLayout()
        }
    }

    /// DetailViewController.swift exits Duo Fullscreen Reader when the user explicitly selects a non-left
    /// story titles layout (List, Magazine, Grid, Top, or Bottom), while keeping Duo Fullscreen active for
    /// Split (`titles_on_left`) and passive feed switches.
    @objc(exitDuoFullscreenIfNeededForExplicitPosition:)
    func exitDuoFullscreenIfNeeded(forExplicitPosition positionValue: String?) {
        guard isDuoFullscreenReader, let positionValue else { return }
        guard [LayoutValue.list,
               LayoutValue.magazine,
               LayoutValue.grid,
               LayoutValue.top,
               LayoutValue.bottom].contains(positionValue) else { return }

        clearDuoFullscreenExpansionGuard()
        finishDuoSourceEntrance()
        hasPendingDuoFullscreenRestoration = false
        duoFullscreenPresentationBeforeBackground = nil
        preCollapseDuoFullscreenPresentation = nil
        expandedFeedsReveal = nil

        duoFullscreenRequested = false
        if let username = appDelegate.activeUsername, !username.isEmpty {
            UserDefaults.standard.set(false, forKey: Key.duoFullscreenReader(forAccount: username))
        }

        if let split = appDelegate.splitViewController {
            split.preferredDisplayMode = .secondaryOnly
            if let behavior = duoPreviousSplitBehavior {
                split.preferredSplitBehavior = behavior
            }
            if !split.isFeedsListHidden || split.displayMode != .secondaryOnly {
                UIView.performWithoutAnimation {
                    split.hide(.primary)
                }
            }
        }
        duoPreviousSplitBehavior = nil

        fullscreenSidebarPresentationState = .storyTitles
        if let titles = feedDetailViewController {
            removeFromFeedsNavigation(viewController: titles)
        }

        navigationItem.titleView = appDelegate.makeFeedTitle(appDelegate.storiesCollection?.activeFeed)
        feedDetailViewController?.updateDuoFullscreenSidebarGestures()
        if let previous = duoPreviousPresentsWithGesture {
            appDelegate.splitViewController?.presentsWithGesture = previous
        }
        duoPreviousPresentsWithGesture = nil
        if let previous = duoPreviousDisplayModeButtonVisibility {
            appDelegate.splitViewController?.displayModeButtonVisibility = previous
        }
        duoPreviousDisplayModeButtonVisibility = nil
        appDelegate.splitViewController?.updateDuoEmptyReaderProtection(for: self)
        if let split = appDelegate.splitViewController {
            feedDetailViewController?.updateSidebarButton(for: split.displayMode)
        }
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        if let pages = storyPagesViewController, pages !== listStoryPagesViewController {
            pages.updateDuoPagedReaderMode()
        }
        listStoryPagesViewController.updateDuoPagedReaderMode()
        updateDuoFullBleedChrome()
        appDelegate.splitViewController?.updateDuoFullBleedChrome()
        storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
        storyPagesViewController?.viewIfLoaded?.setNeedsLayout()
        navigationController?.view.setNeedsLayout()
    }

    @objc var areStoryTitlesCollapsed: Bool {
        // FeedDetailObjCViewController.m must route Dashboard's Sidebar button to Feeds, not an absent title column.
        guard storyTitlesOnLeft, !storyTitlesInDashboard, !isPhoneOrCompact else {
            return false
        }
        if isDuoFullscreenReader { return true }

        if !tiledFeedTitlesConstraints.isEmpty { return false }

        if shouldUseNativeFullscreenSidebarOverlay {
            return fullscreenSidebarPresentationState == .fullscreen
        }

        return leftContainerView.isHidden || verticalDividerViewLeadingConstraint.constant <= 0
    }

    @objc var isUsingNativeFullscreenSidebar: Bool {
        isDuoFullscreenReader || shouldUseNativeFullscreenSidebarOverlay
    }

    @objc var fullscreenSidebarPresentation: FullscreenSidebarPresentation {
        fullscreenSidebarPresentationState
    }

    /// Whether the detail is in temporary full-screen mode (overriding the column layout).
    @objc var isTemporaryFullScreen = false

    /// The display mode to restore when exiting temporary full-screen.
    private var preFullScreenDisplayMode: UISplitViewController.DisplayMode?
    private var preFullScreenSplitBehavior: UISplitViewController.SplitBehavior?

    @objc var hasVisibleStoryForSidebarLayout: Bool {
        appDelegate.activeStory != nil ||
            currentStoryController?.activeStory != nil ||
            (storyPagesViewController?.isDuoPagedReaderActive == true &&
             storyPagesViewController?.duoPagedReaderViewController?.activeStoryController?.activeStory != nil)
    }

    private var shouldShowStoryInCompactNavigation: Bool {
        hasVisibleStoryForSidebarLayout || isStoryShown
    }

    private struct CompactCollapseRestoration {
        let generation: UInt
        let collection: StoriesCollection
        let feedID: String?
        let folder: String?
        let fetchID: UInt
        let showFeed: Bool
        let showStory: Bool
        let page: StoryDetailViewController?
        let fromDuoPagedReader: Bool
        let storyHash: String?
        let story: [AnyHashable: Any]?
    }
    private var compactCollapseGeneration: UInt = 0
    private var pendingCompactCollapseRestoration: CompactCollapseRestoration?
    private var preCollapseDuoFullscreenPresentation: FullscreenSidebarPresentation?
    private var compactCollapsePushedStoryStack = false
    private var openedStoryWhileCompact = false
    private var duoFullscreenPresentationBeforeBackground: FullscreenSidebarPresentation?

    func beginCompactNavigationRestoration(showFeed: Bool, showStory: Bool) -> UInt {
        cancelCompactNavigationRestoration()
        compactCollapsePushedStoryStack = false
        openedStoryWhileCompact = false
        guard let collection = appDelegate.storiesCollection else { return compactCollapseGeneration }
        if !isCompact {
            preCollapseDuoFullscreenPresentation = isDuoFullscreenReader ? fullscreenSidebarPresentationState : nil
        }
        let pagedActive = storyPagesViewController?.isDuoPagedReaderActive == true
            ? storyPagesViewController?.duoPagedReaderViewController?.activeStoryController
            : nil
        let page = pagedActive ?? currentStoryController
        let story = appDelegate.activeStory ?? (page?.activeStory as? [AnyHashable: Any])
        pendingCompactCollapseRestoration = CompactCollapseRestoration(
            generation: compactCollapseGeneration, collection: collection,
            feedID: collection.activeFeed?["id"].map { String(describing: $0) },
            folder: collection.activeFolder, fetchID: feedDetailViewController?.fetchRequestId ?? 0,
            showFeed: showFeed, showStory: showStory, page: page,
            fromDuoPagedReader: pagedActive != nil,
            storyHash: story?["story_hash"] as? String, story: story
        )
        return compactCollapseGeneration
    }

    /// Captures the active Duo fullscreen sidebar state before scene deactivation or background snapshotting.
    @objc func captureDuoStateBeforeDeactivation() {
        guard isViewLoaded else { return }
        if isDuoFullscreenReader && !isCompact {
            // DetailViewController.swift retains the initial pre-deactivation presentation so background snapshot transitions cannot overwrite it.
            if duoFullscreenPresentationBeforeBackground == nil {
                duoFullscreenPresentationBeforeBackground = fullscreenSidebarPresentationState
            }
        } else if !isCompact {
            duoFullscreenPresentationBeforeBackground = nil
        }
    }

    @objc func cancelCompactNavigationRestoration() {
        compactCollapseGeneration &+= 1
        pendingCompactCollapseRestoration = nil
    }

    private func isCurrentCompactCollapse(_ restoration: CompactCollapseRestoration) -> Bool {
        guard restoration.generation == compactCollapseGeneration,
              restoration.collection === appDelegate.storiesCollection,
              restoration.feedID == appDelegate.storiesCollection.activeFeed?["id"].map({ String(describing: $0) }),
              restoration.folder == appDelegate.storiesCollection.activeFolder,
              restoration.fetchID == (feedDetailViewController?.fetchRequestId ?? 0),
              !isDiscoverSitesVisible else { return false }
        guard restoration.showStory else { return true }
        guard let hash = restoration.storyHash else { return false }
        let activeHash = appDelegate.activeStory?["story_hash"] as? String
        if let page = restoration.page,
           (currentStoryController === page ||
            storyPagesViewController?.duoPagedReaderViewController?.activeStoryController === page),
           page.activeStoryId == hash {
            // DetailViewController.swift tolerates only the transient nil selection cleared by compact titles appearance.
            return activeHash == nil || activeHash == hash
        }
        // DetailViewController.swift preserves the migrated scrolling currentPage after Duo 2-up
        // deactivates during split collapse without exempting a replaced non-Duo scrolling page.
        if restoration.fromDuoPagedReader, currentStoryController?.activeStoryId == hash {
            return activeHash == nil || activeHash == hash
        }
        // DetailViewController.swift preserves Duo 2-up story restoration even after compact collapse hid the paged controller.
        if let pagedHash = storyPagesViewController?.duoPagedReaderViewController?.activeStoryHash,
           pagedHash == hash {
            return activeHash == nil || activeHash == hash
        }
        return false
    }

    @objc func preservesArticleDuringSplitCollapse(_ article: StoryDetailViewController) -> Bool {
        guard let restoration = pendingCompactCollapseRestoration,
              restoration.showStory,
              (restoration.page === article ||
               (restoration.fromDuoPagedReader && currentStoryController === article)) else { return false }
        return isCurrentCompactCollapse(restoration)
    }

    func completeCompactNavigationRestoration(generation: UInt, split: UISplitViewController) {
        // DetailViewController.swift waits until UIKit's DidCollapse callback has returned from its final stack mutation.
        DispatchQueue.main.async { [weak self, weak split] in
            guard let self, let split,
                  let restoration = self.pendingCompactCollapseRestoration,
                  restoration.generation == generation else { return }
            guard self.isCompact, split.isCollapsed, self.isCurrentCompactCollapse(restoration) else {
                self.cancelCompactNavigationRestoration()
                return
            }
            if restoration.showStory && self.appDelegate.activeStory == nil {
                self.appDelegate.activeStory = restoration.story
            }
            self.restoreCompactNavigationAfterSplitCollapse(showFeed: restoration.showFeed, showStory: restoration.showStory)
            self.cancelCompactNavigationRestoration()
        }
    }
    
    /// Moves the feed detail and story pages (as appropriate) onto the feeds navigation stack. Called when collapsing to a compact size class.
    func collapseToSingleColumn() {
        clearDuoFullscreenExpansionGuard()
        expandedFeedsReveal = nil
        let discoveryWasVisible = isDiscoverSitesVisible
        unmountDiscoveryPane()
        isCompact = true
        if let controller = retainedDiscoveryController {
            var controllers: [UIViewController] = [appDelegate.feedsViewController, controller]
            if !discoveryWasVisible {
                if let feedDetailViewController {
                    remove(viewController: feedDetailViewController)
                    controllers.append(feedDetailViewController)
                }
                if shouldShowStoryInCompactNavigation, let storyPagesViewController {
                    remove(viewController: storyPagesViewController)
                    controllers.append(storyPagesViewController)
                }
            }
            appDelegate.feedsNavigationController.setViewControllers(controllers, animated: false)
            if discoveryWasVisible { return }
        }
        
        checkViewControllers()
    }

    func restoreCompactNavigationAfterSplitCollapse(showFeed: Bool, showStory: Bool) {
        guard !isDiscoverSitesVisible else { return }
        guard isCompact, showFeed || showStory else {
            return
        }

        guard let nav = appDelegate.feedsNavigationController,
              let feedsViewController = appDelegate.feedsViewController else {
            return
        }

        var controllers = discoveryNavigationPrefix(in: nav) ?? [feedsViewController]

        if (showFeed || showStory), let feedDetailViewController {
            if feedDetailViewController.parent !== nav {
                remove(viewController: feedDetailViewController)
            }
            controllers.append(feedDetailViewController)
        }

        if showStory, let storyPagesViewController {
            if storyPagesViewController.parent !== nav {
                remove(viewController: storyPagesViewController)
            }
            controllers.append(storyPagesViewController)
        }

        let currentControllers = nav.viewControllers.map { ObjectIdentifier($0) }
        let desiredControllers = controllers.map { ObjectIdentifier($0) }
        if currentControllers != desiredControllers {
            nav.setViewControllers(controllers, animated: false)
        }

        if showStory, let storyPagesViewController {
            if nav.topViewController === storyPagesViewController {
                compactCollapsePushedStoryStack = true
            }
            refreshRestoredStoryPageWhenLaidOut(storyPagesViewController)
        }
    }

    private func refreshRestoredStoryPageWhenLaidOut(_ storyPagesViewController: StoryPagesViewController, attempt: Int = 0) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { [weak self, weak storyPagesViewController] in
            guard let self, self.isCompact, let storyPagesViewController,
                  let navigation = self.appDelegate.feedsNavigationController,
                  storyPagesViewController.parent === navigation,
                  navigation.topViewController === storyPagesViewController else {
                return
            }

            navigation.view.setNeedsLayout()
            navigation.view.layoutIfNeeded()
            storyPagesViewController.view.setNeedsLayout()
            storyPagesViewController.view.layoutIfNeeded()

            let hasUsableBounds = storyPagesViewController.view.bounds.width > 0 && storyPagesViewController.view.bounds.height > 0
            if !hasUsableBounds && attempt < 20 {
                self.refreshRestoredStoryPageWhenLaidOut(storyPagesViewController, attempt: attempt + 1)
                return
            }

            storyPagesViewController.updatePage(
                withActiveStory: self.appDelegate.storiesCollection.locationOfActiveStory(),
                updateFeedDetail: false
            )
            storyPagesViewController.refreshPages()
            storyPagesViewController.reorientPages()
            storyPagesViewController.currentPage.view.isHidden = false
        }
    }
    
    /// Moves the feed detail and story pages (as appropriate) to the detail view. Called when expanding to a regular size class.
    func expandToTwoColumns() {
        clearDuoFullscreenExpansionGuard()
        let pendingRestoration = pendingCompactCollapseRestoration
        let hadPendingStoryRestoration = (pendingRestoration?.showStory == true)
        let hadCurrentPendingStoryRestoration = pendingRestoration.map {
            $0.showStory && isCurrentCompactCollapse($0)
        } ?? false
        let top = appDelegate.feedsNavigationController?.topViewController
        let pushedCompactStoryStack = compactCollapsePushedStoryStack
        compactCollapsePushedStoryStack = false
        let openedCompactStory = openedStoryWhileCompact
        openedStoryWhileCompact = false
        let savedDuoPresentation = preCollapseDuoFullscreenPresentation ?? duoFullscreenPresentationBeforeBackground
        preCollapseDuoFullscreenPresentation = nil
        duoFullscreenPresentationBeforeBackground = nil
        cancelCompactNavigationRestoration()
        if let controller = retainedDiscoveryController,
           discoveryPaneNavigationController == nil,
           !appDelegate.feedsNavigationController.viewControllers.contains(where: { $0 === controller }) {
            // DetailViewController.swift must inspect the compact stack before expansion removes it.
            // Native Back can dismiss Discover without going through dismissDiscoverSites().
            dismissDiscoverSites()
        }
        isCompact = false
        let discoveryWasVisible = isDiscoverSitesVisible
        if isDuoFullscreenReader {
            if appDelegate.activeStory == nil && top !== feedDetailViewController {
                if hadCurrentPendingStoryRestoration {
                    // DetailViewController.swift restores the pre-collapse story when compact titles cleared activeStory during collapse.
                    appDelegate.activeStory = pendingRestoration?.story
                } else if savedDuoPresentation == .fullscreen &&
                            (hadPendingStoryRestoration || !pushedCompactStoryStack || top === storyPagesViewController),
                          let paged = storyPagesViewController?.duoPagedReaderViewController,
                          paged.activeStoryLocation >= 0,
                          let pagedStory = paged.activeStoryController?.activeStory as? [AnyHashable: Any] {
                    appDelegate.activeStory = pagedStory
                }
            }
            if savedDuoPresentation == .fullscreen &&
                hasVisibleStoryForSidebarLayout &&
                top !== feedDetailViewController &&
                (hadPendingStoryRestoration || !pushedCompactStoryStack ||
                 top === storyPagesViewController ||
                 (top === appDelegate.feedsViewController && appDelegate.activeStory != nil)) {
                // DetailViewController.swift preserves full-screen 2-up reading across app-switch and
                // fold-close/reopen cycles unless the user navigated back through Story Titles while compact.
                fullscreenSidebarPresentationState = .fullscreen
            } else if (openedCompactStory || savedDuoPresentation == nil) &&
                        appDelegate.activeStory != nil &&
                        hasVisibleStoryForSidebarLayout &&
                        top !== feedDetailViewController {
                // DetailViewController.swift preserves full-screen reading when unfolding from an
                // outer-display story even if UIKit already popped feedsNavigationController to Feeds.
                fullscreenSidebarPresentationState = .fullscreen
            } else if savedDuoPresentation == .storyTitles &&
                        hasSelectedDuoSidebarSource &&
                        (top === feedDetailViewController ||
                         (top == nil && pendingRestoration?.showFeed == true)) {
                fullscreenSidebarPresentationState = .storyTitles
            } else {
                fullscreenSidebarPresentationState = top === appDelegate.feedsViewController ? .feeds :
                    (top === feedDetailViewController ? .storyTitles : .fullscreen)
            }
            if fullscreenSidebarPresentationState != .feeds {
                // DetailViewController.swift cancels deferred cold-launch Feeds restoration once
                // compact navigation already moved to Story Titles or a full-screen story.
                hasPendingDuoFullscreenRestoration = false
            }
        }
        let keepDuoFullscreenTitles = isDuoFullscreenReader &&
            fullscreenSidebarPresentationState == .storyTitles &&
            hasSelectedDuoSidebarSource && !discoveryWasVisible
        // DetailViewController.swift suppresses synchronous viewDidAppear sidebar sync while
        // programmatically popping the compact stack and remounting expanded controllers.
        let previousUpdatingDuoFullscreenSidebar = isUpdatingDuoFullscreenSidebar
        isUpdatingDuoFullscreenSidebar = true
        defer { isUpdatingDuoFullscreenSidebar = previousUpdatingDuoFullscreenSidebar }
        if !keepDuoFullscreenTitles {
            // DetailViewController.swift preserves Story Titles on the primary overlay stack when
            // expanding Duo from compact Story Titles so Feeds does not transiently become top.
            appDelegate.feedsNavigationController.popToRootViewController(animated: false)
        }
        if discoveryWasVisible, let controller = retainedDiscoveryController {
            mountDiscoveryPane(controller)
            return
        }
        
        checkViewControllers()
        addDiscoverPreviewBackButton()
        if isDuoFullscreenReader {
            if fullscreenSidebarPresentationState == .storyTitles && hasSelectedDuoSidebarSource {
                // DetailViewController.swift mounts Story Titles before updating split behavior so
                // the expanded title view, sidebar button, nav bar, and rows are ready immediately.
                mountDuoFullscreenTitles(animated: false)
            }
            updateDuoFullscreenSplitBehavior()
            if fullscreenSidebarPresentationState == .fullscreen && hasVisibleStoryForSidebarLayout {
                // DetailViewController.swift guards full-screen 2-up mode across the full fold-open
                // transition and splitViewControllerDidExpand so late overlay callbacks cannot lock Feeds open.
                beginDuoFullscreenExpansionGuard()
            }
            storyPagesViewController?.updateDuoPagedReaderMode()
            storyPagesViewController?.duoPagedReaderViewController?.reassertActiveSpreadLayout()
            updateDuoFullBleedChrome()
            appDelegate.splitViewController?.updateDuoFullBleedChrome()
            storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
        }
    }

    /// Reasserts Duo 2-up paged mode, full-bleed chrome, and sidebar state when returning from another app.
    @objc func restoreDuoPagedReaderAfterActivation() {
        guard isViewLoaded else { return }
        let savedBeforeBackground = duoFullscreenPresentationBeforeBackground
        if !isCompact {
            // DetailViewController.swift retains the pre-background presentation while closed in
            // compact mode so reopening Duo later still remembers full-screen 2-up reading.
            duoFullscreenPresentationBeforeBackground = nil
        }
        guard isDuoFullscreenReader else {
            if storyPagesViewController?.isDuoPagedReaderActive == true {
                storyPagesViewController?.updateDuoPagedReaderMode()
                storyPagesViewController?.duoPagedReaderViewController?.reassertActiveSpreadLayout()
                updateDuoFullBleedChrome()
                appDelegate.splitViewController?.updateDuoFullBleedChrome()
                storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
            }
            return
        }
        let restoredFullscreen = savedBeforeBackground == .fullscreen && !isCompact && hasVisibleStoryForSidebarLayout
        if restoredFullscreen {
            fullscreenSidebarPresentationState = .fullscreen
        }
        if fullscreenSidebarPresentationState == .fullscreen,
           hasVisibleStoryForSidebarLayout,
           let split = appDelegate.splitViewController {
            let needsHide = split.displayMode != .secondaryOnly
            if restoredFullscreen || needsHide {
                updateDuoFullscreenSplitBehavior()
            }
            if needsHide {
                UIView.performWithoutAnimation {
                    split.hide(.primary)
                }
            }
        }
        storyPagesViewController?.updateDuoPagedReaderMode()
        storyPagesViewController?.duoPagedReaderViewController?.reassertActiveSpreadLayout()
        updateDuoFullBleedChrome()
        appDelegate.splitViewController?.updateDuoFullBleedChrome()
        storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
    }

    private func discoveryNavigationPrefix(in navigation: UINavigationController) -> [UIViewController]? {
        // DetailViewController.swift retains the live discovery screen while preview readers move between columns.
        guard #available(iOS 15.0, *),
              let index = navigation.viewControllers.lastIndex(where: { $0 is DiscoverSitesViewController }) else {
            return nil
        }
        return Array(navigation.viewControllers.prefix(through: index))
    }
    
    /// Prepare the views.
    @objc func checkLayout() {
        checkViewControllers()
    }
    
    /// Posted after `updateLayout(reload:fetchFeeds:)` finishes so Style controls stay in sync with the active layout.
    static let layoutDidChangeNotification = Notification.Name("DetailViewControllerLayoutDidChange")

    /// Updates the layout; call this when the layout is changed in the preferences.
    @objc(updateLayoutWithReload:fetchFeeds:) func updateLayout(reload: Bool, fetchFeeds: Bool) {
        ReaderAppearance.syncActiveTitlesArea()
        appDelegate.fontDescriptorTitleSize = nil
        checkViewControllers()
        
        if fetchFeeds {
            appDelegate.feedsViewController.loadOfflineFeeds(false)
        }
        
        if reload {
            feedDetailViewController?.reloadWithSizing()
        }

        ReaderStyleButton.refreshValues()
        NotificationCenter.default.post(name: Self.layoutDidChangeNotification, object: self)
    }
    
    /// Update the theme.
    @objc override func updateTheme() {
        super.updateTheme()
        
        guard let manager = ThemeManager.shared else {
            return
        }
        
        manager.update(navigationController)
        updateDiscoveryPaneTheme()
        if #available(iOS 15.0, *), let discovery = retainedDiscoveryController as? DiscoverSitesViewController {
            discovery.updateTheme()
        }
        manager.update(fullscreenSidebarSupplementaryNavigationController)
        manager.updateBackground(of: view)
        
        view.backgroundColor = navigationController?.navigationBar.barTintColor
        navigationController?.navigationBar.barStyle = manager.isDarkTheme ? .black : .default
        updateDuoFullBleedChrome()

        (verticalDividerView as? DividerView)?.updateTheme()
        (horizontalDividerView as? DividerView)?.updateTheme()
        
        tidyNavigationController()
    }
    
    /// Moves the story pages controller to a Grid layout cell content (automatically removing it from the previous parent).
    func prepareStoriesForGridView() {
        guard !isPhoneOrCompact, let storyPagesViewController else {
            return
        }

        remove(viewController: storyPagesViewController)

        let location = appDelegate.storiesCollection.locationOfActiveStory()
        let activeHash = appDelegate.activeStory?["story_hash"] as? String
        let currentPage = storyPagesViewController.currentPage
        if location >= 0,
           currentPage?.pageIndex != location || currentPage?.activeStoryId != activeHash {
            storyPagesViewController.updatePage(withActiveStory: location, updateFeedDetail: false)
        }

        adjustForAutoscroll()

        storyPagesViewController.currentPage?.webView?.scrollView.isScrollEnabled = false
        storyPagesViewController.nextPage?.webView?.scrollView.isScrollEnabled = false
        storyPagesViewController.previousPage?.webView?.scrollView.isScrollEnabled = false
        storyPagesViewController.scrollView?.isScrollEnabled = storyPagesViewController.isHorizontal
        storyPagesViewController.updateDuoPagedReaderMode()
    }
    
    /// Moves the story pages controller to the appropriate container in the detail controller (automatically removing it from the previous parent).
    @objc func moveStoriesToDetailContainer() {
        guard let storyPagesViewController else {
            return
        }
        
        let isTop = layout == .top
        let appropriateContainerView = isTop ? bottomContainerView : topContainerView
        
        if isCompact || storyPagesViewController.view.superview != appropriateContainerView {
            add(viewController: storyPagesViewController, to: appropriateContainerView, compactPush: shouldShowStoryInCompactNavigation)
            
            adjustForAutoscroll()
            
            if !storyPagesViewController.isDuoPagedReaderActive {
                storyPagesViewController.currentPage?.webView?.scrollView.isScrollEnabled = true
                storyPagesViewController.nextPage?.webView?.scrollView.isScrollEnabled = true
                storyPagesViewController.previousPage?.webView?.scrollView.isScrollEnabled = true
                storyPagesViewController.scrollView?.isScrollEnabled = true
            }
        }
    }
    
    /// Adjusts the container when autoscrolling. Only applies to iPhone.
    @objc func adjustForAutoscroll() {
        adjustTopConstraint()
        updateTheme()
    }
    
    @objc(showColumn:animated:) func show(column: UISplitViewController.Column, animated: Bool) {
        if column == .primary {
            clearDuoFullscreenExpansionGuard()
        } else if column == .secondary {
            #if targetEnvironment(macCatalyst)
            returnToMacArticleIfNeeded()
            #endif
            finishDuoSourceEntrance()
            expandedFeedsReveal = nil
        }
        if isDuoFullscreenReader {
            if column == .primary { applyDuoFullscreenSidebar(.feeds, animated: animated) }
            return
        }
        clearDuoFullscreenExpansionGuard()
        if isCompact {
            if column == .primary {
                openedStoryWhileCompact = false
                preCollapseDuoFullscreenPresentation = nil
                duoFullscreenPresentationBeforeBackground = nil
                cancelCompactNavigationRestoration()
                appDelegate.feedsNavigationController.popToRootViewController(animated: animated)
            } else {
                if !shouldShowStoryInCompactNavigation {
                    openedStoryWhileCompact = false
                    removeFromFeedsNavigation(viewController: storyPagesViewController)
                }

                // DetailViewController.swift keeps discovery or other source screens beneath the reader.
                if isFeedShown, let feedDetailViewController,
                   !appDelegate.feedsNavigationController.viewControllers.contains(where: { $0 === feedDetailViewController }) {
                    remove(viewController: feedDetailViewController)
                    appDelegate.feedsNavigationController.pushViewController(feedDetailViewController, animated: animated)
                }
                
                if shouldShowStoryInCompactNavigation, let storyPagesViewController {
                    openedStoryWhileCompact = true
                    if !appDelegate.feedsNavigationController.viewControllers.contains(where: { $0 === storyPagesViewController }) {
                        remove(viewController: storyPagesViewController)
                        appDelegate.feedsNavigationController.pushViewController(storyPagesViewController, animated: animated)
                    }
                }
            }
        } else {
            guard let splitViewController = appDelegate.splitViewController else {
                return
            }
            
            if column == .primary {
                if supportsDuoFullscreenLayout && storyTitlesOnLeft && isFeedShown {
                    expandedFeedsReveal = (UUID(), behaviorString)
                }
                rememberReaderWidthBeforeTiledFeeds()
                // DetailViewController.swift must not queue secondaryOnly while explicitly revealing the primary column.
                var preferredBehavior: UISplitViewController.SplitBehavior
                if isDiscoverSitesVisible || isBrowsingDuoSources {
                    preferredBehavior = .tile
                } else if !storyTitlesOnLeft {
                    preferredBehavior = behavior == .overlay ? .overlay : .displace
                } else {
                    let size = splitViewController.view.bounds.size
                    switch StorySplitBehaviorDecision.preferredBehavior(
                        for: behaviorString,
                        width: size.width,
                        height: size.height,
                        isMac: appDelegate.isMac
                    ) {
                    case .tile: preferredBehavior = .tile
                    case .overlay: preferredBehavior = .overlay
                    case .displace: preferredBehavior = .displace
                    }
                }

                // DetailViewController.swift uses an overlay because a double-column split cannot displace its secondary.
                // Tiling Feeds would squeeze the secondary's existing title and article panes into three columns.
                if isPhone, splitViewController.style == .doubleColumn, preferredBehavior == .displace {
                    preferredBehavior = .overlay
                }

                // DetailViewController.swift cancels a pending layout hide even when UIKit still reports the primary as visible.
                let hasSupplementaryColumn = splitViewController.style == .tripleColumn
                switch preferredBehavior {
                case .tile:
                    splitViewController.preferredDisplayMode = hasSupplementaryColumn ? .twoBesideSecondary : .oneBesideSecondary
                case .overlay:
                    splitViewController.preferredDisplayMode = hasSupplementaryColumn ? .twoOverSecondary : .oneOverSecondary
                default:
                    splitViewController.preferredDisplayMode = hasSupplementaryColumn ? .twoDisplaceSecondary : .oneBesideSecondary
                }
                // DetailViewController.swift applies behavior last because UIKit infers tile when setting oneBesideSecondary.
                splitViewController.preferredSplitBehavior = preferredBehavior
            }

            if column == .secondary, showsStoryTitlesBesideTiledFeeds {
                revealsStoryTitlesAfterTiledFeeds = true
                splitViewController.hide(.primary)
            }
            splitViewController.show(column)
            updateResolvedFeedSidebarLayout()
        }
    }

    @objc var showsStoryTitlesBesideTiledFeeds: Bool {
        #if targetEnvironment(macCatalyst)
        if macShowsTitlesOnly && macNeedsOnePane { return true }
        #endif
        if isDuoFullscreenReader { return false }
        guard let split = appDelegate.splitViewController else { return false }
        return StorySplitBehaviorDecision.shouldShowStoryTitlesBesideTiledFeeds(
            isPhone: isPhone, isCompact: isPhoneOrCompact,
            isDoubleColumn: split.style == .doubleColumn,
            isDiscoverSitesVisible: isDiscoverSitesVisible, storyTitlesOnLeft: storyTitlesOnLeft,
            displayMode: splitPreferredDisplayMode(for: split.displayMode)
        )
    }

    private var revealsStoryTitlesAfterTiledFeeds = false
    private var tiledFeedOriginalConstraints: [NSLayoutConstraint] = []
    private var tiledFeedTitlesConstraints: [NSLayoutConstraint] = []
    private var tiledFeedReaderWasHidden = false
    private var lastReadingColumnWidth: CGFloat = 0

    private func rememberReaderWidthBeforeTiledFeeds() {
        guard tiledFeedTitlesConstraints.isEmpty, let reader = topContainerView,
              !reader.isHidden, reader.bounds.width > 0 else { return }
        lastReadingColumnWidth = reader.bounds.width
    }

    private func showTitlesBesideTiledFeeds() {
        guard let titles = leftContainerView, let reader = topContainerView,
              let divider = verticalDividerView else { return }
        let needsPresentationUpdate = tiledFeedTitlesConstraints.isEmpty || titles.isHidden || titles.alpha != 1 ||
            !divider.isHidden || divider.alpha != 0
        if tiledFeedTitlesConstraints.isEmpty {
            let originals = view.constraints.filter { constraint in
                guard constraint.isActive else { return false }
                let first = constraint.firstItem as? UIView
                let second = constraint.secondItem as? UIView
                let titlesToDivider = (first === titles && second === divider) || (first === divider && second === titles)
                let readerToDivider = (first === reader && second === divider) || (first === divider && second === reader)
                return (titlesToDivider || readerToDivider) &&
                    [.leading, .trailing].contains(constraint.firstAttribute) &&
                    [.leading, .trailing].contains(constraint.secondAttribute)
            }
            guard originals.count == 2 else { return }
            let readerWidth = lastReadingColumnWidth > 0 ? lastReadingColumnWidth : reader.bounds.width
            guard readerWidth > 0 else { return }
            tiledFeedReaderWasHidden = reader.isHidden
            reader.isHidden = true
            // DetailViewController.swift retains the original constraints and article viewport while titles fill the native secondary.
            tiledFeedOriginalConstraints = originals
            tiledFeedTitlesConstraints = [
                titles.trailingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.trailingAnchor),
                reader.widthAnchor.constraint(equalToConstant: readerWidth)
            ]
            NSLayoutConstraint.deactivate(originals)
            NSLayoutConstraint.activate(tiledFeedTitlesConstraints)
        }
        guard needsPresentationUpdate else { return }
        titles.isHidden = false
        titles.alpha = 1
        divider.isHidden = true
        divider.alpha = 0
        appDelegate.feedDetailViewController.updateSidebarButton(for: appDelegate.splitViewController.displayMode)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        view.layoutIfNeeded()
        storyPagesViewController?.viewIfLoaded?.setNeedsLayout()
        storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
    }

    private func restoreReaderBesideStoryTitles() {
        guard !tiledFeedTitlesConstraints.isEmpty else { return }
        NSLayoutConstraint.deactivate(tiledFeedTitlesConstraints)
        NSLayoutConstraint.activate(tiledFeedOriginalConstraints)
        tiledFeedTitlesConstraints.removeAll()
        tiledFeedOriginalConstraints.removeAll()
        topContainerView.isHidden = tiledFeedReaderWasHidden
        appDelegate.feedDetailViewController.updateSidebarButton(for: appDelegate.splitViewController.displayMode)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        storyPagesViewController?.viewIfLoaded?.setNeedsLayout()
    }

    func updateResolvedFeedSidebarLayout() {
        guard isViewLoaded,
              leftContainerView != nil, verticalDividerView != nil,
              verticalDividerViewLeadingConstraint != nil else { return }
        if !showsStoryTitlesBesideTiledFeeds { restoreReaderBesideStoryTitles() }
        guard isPhone, !isPhoneOrCompact else { return }
        if revealsStoryTitlesAfterTiledFeeds, appDelegate.splitViewController.isFeedsListHidden {
            // DetailViewController.swift preserves an explicit title reveal across UIKit's pending sidebar dismissal.
            revealsStoryTitlesAfterTiledFeeds = false
            fullscreenSidebarPresentationState = .storyTitles
        }
        // DetailViewController.swift follows UIKit's resolved mode when a partial fold forces tiling despite an overlay preference.
        performStoryAutoCollapseIfNeeded()
    }

    @objc func collapseFeedListIfNeededForStory() {
        DispatchQueue.main.async {
            self.performStoryAutoCollapseIfNeeded()
        }
    }

    @objc func resetStoryTitlesRevealOverride() {
        // DetailViewController.swift ignores a legacy layout reset queued before fullscreen took ownership of the sidebar.
        guard !isDuoFullscreenReader, !preservesExpandedFeedsReveal, !isBrowsingDuoSources else { return }
        guard !preservesTiledListSidebar else { return }
        let size = view.bounds.size.width > 0 ? view.bounds.size : UIScreen.main.bounds.size
        guard StorySplitBehaviorDecision.shouldResetTemporarySidebarReveal(
            for: behaviorString,
            width: size.width,
            height: size.height,
            isMac: appDelegate.isMac
        ) else {
            return
        }

        dismissFullscreenSidebarOverlayIfNeeded(animated: false)
    }

    @objc(toggleStoryTitles:) func toggleStoryTitles(_ sender: Any?) {
        if isDuoFullscreenReader {
            applyDuoFullscreenSidebar(fullscreenSidebarPresentationState == .fullscreen ? .storyTitles : .fullscreen, animated: true)
            return
        }
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return
        }

        if showsStoryTitlesBesideTiledFeeds {
            revealsStoryTitlesAfterTiledFeeds = true
            appDelegate.splitViewController.hide(.primary)
            return
        }

        resetTemporaryFullScreenIfNeeded()

        if shouldUseNativeFullscreenSidebarOverlay {
            let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterSidebarTap(
                fullscreenSidebarPresentationState
            )
            applyFullscreenSidebarPresentation(nextPresentation, sender: sender)
            return
        }

        fullscreenSidebarPresentationState = .storyTitles
        setStoryTitlesCollapsed(false, animated: true)
    }

    @objc(showStoryTitlesFromKeyboard:) func showStoryTitlesFromKeyboard(_ sender: Any?) {
        #if targetEnvironment(macCatalyst)
        if macNeedsOnePane && !isTemporaryFullScreen && preferredBehaviorString != BehaviorValue.overlay {
            macShowsTitlesOnly = true
            if splitViewController?.displayMode != .secondaryOnly { splitViewController?.hide(.primary) }
            showTitlesBesideTiledFeeds()
            return
        }
        #endif
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.storyTitles, animated: true); return }
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return
        }

        if showsStoryTitlesBesideTiledFeeds {
            revealsStoryTitlesAfterTiledFeeds = true
            appDelegate.splitViewController.hide(.primary)
            return
        }

        resetTemporaryFullScreenIfNeeded()

        let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterKeyboardReveal(
            fullscreenSidebarPresentationState
        )
        applyKeyboardSidebarPresentation(nextPresentation, sender: sender)
    }

    @objc(hideStoryTitlesFromKeyboard:) func hideStoryTitlesFromKeyboard(_ sender: Any?) {
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.fullscreen, animated: true); return }
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return
        }

        let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterKeyboardHide(
            fullscreenSidebarPresentationState
        )
        applyKeyboardSidebarPresentation(nextPresentation, sender: sender)
    }

    @objc(revealStoryTitlesFromLeadingEdgeGesture:) func revealStoryTitlesFromLeadingEdgeGesture(_ sender: Any?) {
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.storyTitles, animated: true); return }
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return
        }

        resetTemporaryFullScreenIfNeeded()

        let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterLeadingEdgeReveal(
            fullscreenSidebarPresentationState
        )
        guard nextPresentation != fullscreenSidebarPresentationState else {
            return
        }

        if shouldUseNativeFullscreenSidebarOverlay {
            applyFullscreenSidebarPresentation(nextPresentation, sender: sender)
            return
        }

        fullscreenSidebarPresentationState = nextPresentation
        setStoryTitlesCollapsed(nextPresentation == .fullscreen, animated: true)
    }

    @objc override func toggleTemporaryFullScreen(_ sender: Any?) {
        guard !isPhoneOrCompact else { return }
        if canToggleDuoFullscreenReader { toggleDuoFullscreenReader(); return }

        if isTemporaryFullScreen {
            exitTemporaryFullScreen(animated: true)
        } else {
            enterTemporaryFullScreen(animated: true)
        }
    }

    private func enterTemporaryFullScreen(animated: Bool) {
        guard let splitViewController = appDelegate.splitViewController, !isTemporaryFullScreen else { return }

        preFullScreenDisplayMode = splitViewController.displayMode
        preFullScreenSplitBehavior = splitViewController.splitBehavior
        isTemporaryFullScreen = true

        let change = {
            splitViewController.preferredSplitBehavior = .overlay
            splitViewController.preferredDisplayMode = .secondaryOnly
            if splitViewController.displayMode != .secondaryOnly {
                splitViewController.hide(.primary)
            }
        }

        if animated {
            UIView.animate(withDuration: 0.2, animations: change)
        } else {
            change()
        }

        if storyTitlesOnLeft {
            setStoryTitlesCollapsed(true, animated: animated)
        }

        storyPagesViewController?.updateDuoPagedReaderMode()
        updateDuoFullBleedChrome()
        appDelegate.splitViewController?.updateDuoFullBleedChrome()
        storyPagesViewController?.updateDuoStatusBarAppearance(animated: animated)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        updateFullScreenToolbarItem()
    }

    private func exitTemporaryFullScreen(animated: Bool) {
        guard isTemporaryFullScreen else { return }

        isTemporaryFullScreen = false
        preFullScreenDisplayMode = nil
        preFullScreenSplitBehavior = nil

        if animated {
            UIView.animate(withDuration: 0.5) {
                self.appDelegate.updateSplitBehavior(true)
            }
        } else {
            appDelegate.updateSplitBehavior(true)
        }
        updateLayout(reload: false, fetchFeeds: false)
        storyPagesViewController?.updateDuoPagedReaderMode()
        updateDuoFullBleedChrome()
        appDelegate.splitViewController?.updateDuoFullBleedChrome()
        storyPagesViewController?.updateDuoStatusBarAppearance(animated: animated)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
        updateFullScreenToolbarItem()
    }

    @objc func resetTemporaryFullScreenIfNeeded() {
        guard isTemporaryFullScreen else { return }
        exitTemporaryFullScreen(animated: false)
    }

    private func updateFullScreenToolbarItem() {
        #if targetEnvironment(macCatalyst)
        updateMacReaderWidths()
        if let sceneDelegate = view.window?.windowScene?.delegate as? SceneDelegate {
            sceneDelegate.toolbarDelegate.updateFullScreenIcon(isFullScreen: isTemporaryFullScreen)
        }
        #endif
    }

    @objc func dismissFullscreenSidebarOverlayAfterStorySelection() {
        #if targetEnvironment(macCatalyst)
        returnToMacArticleIfNeeded()
        #endif
        finishDuoSourceEntrance()
        expandedFeedsReveal = nil
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.fullscreen, animated: true); return }
        if showsStoryTitlesBesideTiledFeeds {
            revealsStoryTitlesAfterTiledFeeds = true
            appDelegate.splitViewController.hide(.primary)
            return
        }
        let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterStorySelection(
            fullscreenSidebarPresentationState
        )

        guard shouldUseNativeFullscreenSidebarOverlay else {
            let size = view.bounds.size.width > 0 ? view.bounds.size : UIScreen.main.bounds.size
            let shouldCollapse = StoryAutoCollapseDecision.shouldCollapse(
                isPhone: isPhone && isPhoneOrCompact,
                isCompact: isCompact,
                hasActiveStory: hasVisibleStoryForSidebarLayout,
                behavior: StoryAutoCollapseBehavior(rawValue: behaviorString) ?? .auto,
                size: size,
                isMac: appDelegate.isMac
            )
            if shouldCollapse {
                fullscreenSidebarPresentationState = nextPresentation
                setStoryTitlesCollapsed(true, animated: true)
            }
            return
        }

        applyFullscreenSidebarPresentation(nextPresentation, sender: nil)
    }

    @objc func restoreStoryKeyboardFocusIfNeeded() {
        guard hasVisibleStoryForSidebarLayout else {
            return
        }

        DispatchQueue.main.async {
            _ = self.storyPagesViewController?.becomeFirstResponder()
        }
    }

    @objc func dismissFullscreenSidebarOverlayAfterFeedSelection() {
        // FeedsViewController.swift loads dashboard modules through this hook without selecting a reader source.
        guard !storyTitlesInDashboard else { return }
        finishDuoSourceEntrance()
        expandedFeedsReveal = nil
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.storyTitles, animated: true); return }
        if isBrowsingDuoSources {
            // DetailViewController.swift keeps source browsing beside Feeds until a story is explicitly selected.
            appDelegate.updateSplitBehavior(false)
            if UIView.areAnimationsEnabled,
               viewIfLoaded?.window != nil, let titles = feedDetailViewController,
               titles.isLegacyTable, let collection = titles.storiesCollection {
                // NewsBlurAppDelegate.m resets the source before this hook, so this generation belongs to the new selection.
                pendingDuoSourceEntrance = (ObjectIdentifier(titles), ObjectIdentifier(collection), titles.fetchRequestId)
            }
            return
        }
        let prefersNativeFullscreenSidebarOverlay = shouldPreferNativeFullscreenSidebarOverlay
        let nextPresentation = FullscreenSidebarPresentationDecision.presentationAfterFeedSelection(
            fullscreenSidebarPresentationState,
            usesNativeFullscreenSidebar: prefersNativeFullscreenSidebarOverlay
        )

        guard prefersNativeFullscreenSidebarOverlay else {
            fullscreenSidebarPresentationState = nextPresentation
            setStoryTitlesCollapsed(nextPresentation == .fullscreen, animated: true)
            return
        }

        guard shouldUseNativeFullscreenSidebarOverlay else {
            fullscreenSidebarPresentationState = nextPresentation
            return
        }

        applyFullscreenSidebarPresentation(nextPresentation, sender: nil)
    }

    private var duoSourceEntrance: (animator: UIViewPropertyAnimator, view: UIView,
                                   transform: CATransform3D, alpha: CGFloat)?
    private var pendingDuoSourceEntrance: (titles: ObjectIdentifier, collection: ObjectIdentifier, fetchID: UInt)?

    private func finishDuoSourceEntrance() {
        pendingDuoSourceEntrance = nil
        guard let entrance = duoSourceEntrance else { return }
        duoSourceEntrance = nil
        if entrance.animator.state == .active { entrance.animator.stopAnimation(true) }
        UIView.performWithoutAnimation {
            entrance.view.layer.sublayerTransform = entrance.transform
            entrance.view.alpha = entrance.alpha
        }
    }

    func storyTitlesDidReload(_ titles: FeedDetailViewController) {
        guard let pending = pendingDuoSourceEntrance, pending.titles == ObjectIdentifier(titles) else { return }
        guard isBrowsingDuoSources, feedDetailViewController === titles,
              let collection = titles.storiesCollection,
              pending.collection == ObjectIdentifier(collection), pending.fetchID == titles.fetchRequestId,
              UIView.areAnimationsEnabled else {
            finishDuoSourceEntrance()
            return
        }
        guard collection.storyLocationsCount > 0 else {
            if titles.pageFinished && !titles.pageFetching { finishDuoSourceEntrance() }
            return
        }
        guard let table = titles.storyTitlesTable, table.window != nil, !table.isHidden else { return }
        // FeedDetailViewController.swift calls after reloadTable; commit the selected source's real cells before consuming its entrance.
        table.layoutIfNeeded()
        let hasCurrentRows = table.visibleCells.contains { cell in
            guard let cell = cell as? FeedDetailTableCell, let path = table.indexPath(for: cell) else { return false }
            let location = titles.storyLocation(for: path)
            guard location >= 0, location < collection.storyLocationsCount,
                  let hash = titles.getStoryAtLocation(location)?["story_hash"] as? String else { return false }
            return cell.storyHash == hash
        }
        guard hasCurrentRows else { return }
        pendingDuoSourceEntrance = nil
        animateDuoSourceEntrance()
    }

    private func animateDuoSourceEntrance() {
        guard isBrowsingDuoSources, UIView.areAnimationsEnabled,
              viewIfLoaded?.window != nil else { return }
        // DetailViewController.swift animates only explicit source selections after native column geometry settles; fetch/layout updates never replay it.
        appDelegate.splitViewController?.view.layoutIfNeeded()
        guard let titles = leftContainerView, !titles.isHidden, titles.alpha > 0,
              showsStoryTitlesBesideTiledFeeds else { return }
        let originalTransform = titles.layer.sublayerTransform
        let originalAlpha = titles.alpha
        // DetailViewController.swift keeps the clipping container stationary while its title content enters from beneath Feeds.
        if !ReaderMotion.reduceMotion {
            titles.layer.sublayerTransform = CATransform3DTranslate(originalTransform, -24, 0, 0)
        }
        titles.alpha = originalAlpha * 0.72
        let animator = UIViewPropertyAnimator(duration: 0.28, curve: .easeOut) {
            titles.layer.sublayerTransform = originalTransform
            titles.alpha = originalAlpha
        }
        duoSourceEntrance = (animator, titles, originalTransform, originalAlpha)
        animator.addCompletion { [weak self, weak animator] _ in
            guard let self, let animator, self.duoSourceEntrance?.animator === animator else { return }
            self.finishDuoSourceEntrance()
        }
        animator.startAnimation()
    }

    @objc(syncFullscreenSidebarPresentationForDisplayMode:)
    func syncFullscreenSidebarPresentation(for displayMode: UISplitViewController.DisplayMode) {
        if displayMode == .secondaryOnly { clearExpandedFeedsRevealAfterDismissal() }
        if isDuoFullscreenReader {
            if isPreservingDuoFullscreenAcrossExpansion &&
                appDelegate.splitViewController?.transitionCoordinator?.isInteractive == true {
                // DetailViewController.swift immediately yields the expansion guard when the user
                // interactively edge-swipes the sidebar open.
                clearDuoFullscreenExpansionGuard()
            }
            if displayMode != .secondaryOnly &&
                isPreservingDuoFullscreenAcrossExpansion &&
                fullscreenSidebarPresentationState == .fullscreen &&
                !requiresDuoFullscreenSidebar {
                // DetailViewController.swift ignores late primary-overlay callbacks emitted
                // while UIKit expands Duo back into full-screen 2-up reading.
                if let split = appDelegate.splitViewController {
                    if split.preferredDisplayMode != .secondaryOnly {
                        split.preferredDisplayMode = .secondaryOnly
                    }
                    if split.transitionCoordinator == nil {
                        let token = duoFullscreenExpansionGuardToken
                        DispatchQueue.main.async { [weak self, weak split] in
                            guard let self, let split,
                                  self.duoFullscreenExpansionGuardToken == token,
                                  self.isPreservingDuoFullscreenAcrossExpansion,
                                  split.transitionCoordinator == nil else { return }
                            self.reassertDuoFullscreenPrimaryHidden(in: split)
                        }
                    }
                }
                feedDetailViewController?.updateSidebarButton(for: displayMode)
                storyPagesViewController?.updateStoryTitleNavigationButtons()
                appDelegate.splitViewController?.updateDuoEmptyReaderProtection(for: self)
                return
            }
            if !isUpdatingDuoFullscreenSidebar {
                // DetailViewController.swift keeps source navigation available until a story selection gives the reader content.
                if displayMode == .secondaryOnly && !requiresDuoFullscreenSidebar {
                    fullscreenSidebarPresentationState = .fullscreen
                } else {
                    fullscreenSidebarPresentationState = hasSelectedDuoSidebarSource &&
                        appDelegate.feedsNavigationController.topViewController === feedDetailViewController ? .storyTitles : .feeds
                }
            }
            if displayMode == .secondaryOnly { prepareDuoTitlesAfterSidebarDismissal() }
            feedDetailViewController?.updateSidebarButton(for: displayMode)
            storyPagesViewController?.updateStoryTitleNavigationButtons()
            appDelegate.splitViewController?.updateDuoEmptyReaderProtection(for: self)
            return
        }
        if !shouldUseNativeFullscreenSidebarOverlay {
            clearFullscreenSidebarSupplementaryControllerIfNeeded()
            switch displayMode {
            case .oneBesideSecondary, .oneOverSecondary, .twoBesideSecondary, .twoOverSecondary, .twoDisplaceSecondary:
                fullscreenSidebarPresentationState = .feeds
            default:
                fullscreenSidebarPresentationState = areStoryTitlesCollapsed ? .fullscreen : .storyTitles
            }
            fullscreenSidebarOverlayFeedDetailController?.updateSidebarButton(for: displayMode)
            appDelegate.feedDetailViewController.updateSidebarButton(for: displayMode)
            storyPagesViewController?.updateStoryTitleNavigationButtons()
            return
        }

        let presentation = FullscreenSidebarPresentationDecision.presentation(
            for: splitPreferredDisplayMode(for: displayMode)
        )
        fullscreenSidebarPresentationState = presentation

        if presentation == .fullscreen {
            scheduleFullscreenSidebarSupplementaryCleanup()
        } else {
            _ = ensureFullscreenSidebarSupplementaryController()
        }

        fullscreenSidebarOverlayFeedDetailController?.updateSidebarButton(for: displayMode)
        appDelegate.feedDetailViewController.updateSidebarButton(for: displayMode)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
    }

    private func prepareDuoTitlesAfterSidebarDismissal() {
        guard let split = appDelegate?.splitViewController else { return }
        // DetailViewController.swift prepares the next native edge reveal only after the primary has actually disappeared.
        let prepareTitles = { [weak self, weak split] in
            guard let self, let split, let app = self.appDelegate,
                  app.detailViewController === self, app.splitViewController === split,
                  let navigation = app.feedsNavigationController, let feeds = app.feedsViewController,
                  self.isDuoFullscreenReader, !self.isUpdatingDuoFullscreenSidebar,
                  self.fullscreenSidebarPresentationState == .fullscreen,
                  split.displayMode == .secondaryOnly,
                  navigation.topViewController === feeds else { return }
            self.mountDuoFullscreenTitles()
        }
        if let coordinator = split.transitionCoordinator {
            coordinator.animate(alongsideTransition: nil) { context in
                guard !context.isCancelled else { return }
                prepareTitles()
            }
        } else {
            DispatchQueue.main.async(execute: prepareTitles)
        }
    }

    private func clearExpandedFeedsRevealAfterDismissal() {
        guard let reveal = expandedFeedsReveal, let split = appDelegate.splitViewController else { return }
        // DetailViewController.swift receives willChange callbacks, so an outgoing or cancelled hide must not revoke a newer Feeds tap.
        let clearReveal = { [weak self, weak split] in
            guard let self, let split, self.appDelegate.splitViewController === split,
                  self.expandedFeedsReveal?.id == reveal.id,
                  split.displayMode == .secondaryOnly else { return }
            self.expandedFeedsReveal = nil
        }
        if let coordinator = split.transitionCoordinator {
            coordinator.animate(alongsideTransition: nil) { context in
                if !context.isCancelled { clearReveal() }
            }
        } else {
            DispatchQueue.main.async(execute: clearReveal)
        }
    }

    @objc(applyFullscreenSidebarPresentation:sender:)
    func applyFullscreenSidebarPresentation(
        _ presentation: FullscreenSidebarPresentation,
        sender: Any?
    ) {
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(presentation, animated: true); return }
        let _ = sender

        guard shouldUseNativeFullscreenSidebarOverlay,
              let splitViewController = appDelegate.splitViewController else {
            if presentation == .fullscreen {
                dismissFullscreenSidebarOverlayIfNeeded(animated: true)
            }
            return
        }

        let previousPresentation = fullscreenSidebarPresentationState
        if presentation != .fullscreen {
            guard ensureFullscreenSidebarSupplementaryController() != nil else {
                return
            }
        }

        switch presentation {
        case .fullscreen:
            dismissFullscreenSidebarOverlayIfNeeded(animated: true)
        case .storyTitles:
            fullscreenSidebarPresentationState = .storyTitles
            if previousPresentation == .feeds {
                splitViewController.hide(.primary)
            } else {
                splitViewController.show(.supplementary)
            }
        case .feeds:
            fullscreenSidebarPresentationState = .feeds
            splitViewController.show(.primary)
        }

        fullscreenSidebarOverlayFeedDetailController?.updateSidebarButton(for: splitViewController.displayMode)
        appDelegate.feedDetailViewController.updateSidebarButton(for: splitViewController.displayMode)
        storyPagesViewController?.updateStoryTitleNavigationButtons()
    }

    private func performStoryAutoCollapseIfNeeded() {
        guard !isDiscoverSitesVisible else { return }
        if isDuoFullscreenReader { setStoryTitlesCollapsed(true, animated: false); return }
        guard storyTitlesOnLeft else {
            let size = view.bounds.size.width > 0 ? view.bounds.size : UIScreen.main.bounds.size
            let shouldCollapse = StoryAutoCollapseDecision.shouldCollapse(
                isPhone: isPhone && isPhoneOrCompact,
                isCompact: isCompact,
                hasActiveStory: hasVisibleStoryForSidebarLayout,
                behavior: StoryAutoCollapseBehavior(rawValue: behaviorString) ?? .auto,
                size: size,
                isMac: appDelegate.isMac
            )
            if shouldCollapse {
                dismissFullscreenSidebarOverlayIfNeeded(animated: false)
            }
            return
        }

        if shouldUseNativeFullscreenSidebarOverlay {
            if let splitViewController,
               FullscreenSidebarPresentationDecision.needsNativeDisplayModeUpdate(
                for: fullscreenSidebarPresentationState,
                currentDisplayMode: splitPreferredDisplayMode(for: splitViewController.displayMode)
               ) {
                if fullscreenSidebarPresentationState == .fullscreen {
                    dismissFullscreenSidebarOverlayIfNeeded(animated: false)
                } else {
                    applyFullscreenSidebarPresentation(fullscreenSidebarPresentationState, sender: nil)
                }
            }
            setStoryTitlesCollapsed(true, animated: false)
            return
        }

        clearFullscreenSidebarSupplementaryControllerIfNeeded()

        if isTemporaryFullScreen {
            setStoryTitlesCollapsed(true, animated: false)
            return
        }

        #if targetEnvironment(macCatalyst)
        if macNeedsFeedsOverlay && preferredBehaviorString != BehaviorValue.overlay {
            setStoryTitlesCollapsed(macNeedsOnePane, animated: false)
            return
        }
        #endif
        let baseShouldCollapse = StoryAutoCollapseDecision.shouldCollapse(
            isPhone: isPhone && isPhoneOrCompact,
            isCompact: isCompact,
            hasActiveStory: hasVisibleStoryForSidebarLayout,
            behavior: StoryAutoCollapseBehavior(rawValue: behaviorString) ?? .auto,
            size: view.bounds.size,
            isMac: appDelegate.isMac
        )
        let shouldCollapse = StoryAutoCollapseDecision.resolvedShouldCollapse(
            baseShouldCollapse: baseShouldCollapse,
            fullscreenSidebarPresentation: fullscreenSidebarPresentationState,
            usesNativeFullscreenSidebar: false,
            isTemporaryFullScreen: isTemporaryFullScreen
        )

        setStoryTitlesCollapsed(shouldCollapse, animated: true)
    }

    private func applyKeyboardSidebarPresentation(
        _ presentation: FullscreenSidebarPresentation,
        sender: Any?
    ) {
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(presentation, animated: true); return }
        if shouldUseNativeFullscreenSidebarOverlay {
            if presentation != fullscreenSidebarPresentationState {
                applyFullscreenSidebarPresentation(presentation, sender: sender)
            }
            restoreStoryKeyboardFocusIfNeeded()
            return
        }

        fullscreenSidebarPresentationState = presentation

        switch presentation {
        case .fullscreen:
            dismissFullscreenSidebarOverlayIfNeeded(animated: true)
        case .storyTitles:
            if let splitViewController {
                if splitViewController.displayMode == .secondaryOnly {
                    // DetailViewController.swift reveals embedded titles below; only triple-column splits have a supplementary column.
                    if splitViewController.style == .tripleColumn {
                        splitViewController.show(.supplementary)
                    }
                } else if splitViewController.displayMode != .oneBesideSecondary
                            && splitViewController.displayMode != .oneOverSecondary {
                    splitViewController.hide(.primary)
                }
                appDelegate.feedDetailViewController.updateSidebarButton(for: splitViewController.displayMode)
            }
            setStoryTitlesCollapsed(false, animated: true)
        case .feeds:
            break
        }

        storyPagesViewController?.updateStoryTitleNavigationButtons()
        restoreStoryKeyboardFocusIfNeeded()
    }

    private var isAdjustingStoryTitleColumns = false

    private var collapsedVerticalDividerLeadingConstant: CGFloat {
        // DetailViewController.swift offsets left safe-area/sidebar insets only when immersive
        // full-bleed paged mode owns the full width (never while Story Titles are split on the left).
        storyPagesViewController?.isPagedChromeImmersive == true ? (-view.safeAreaInsets.left - 1) : 0
    }

    private func setStoryTitlesCollapsed(_ requestedCollapse: Bool, animated: Bool) {
        // DetailViewController.swift's layout callbacks must not reopen the standalone column while Dashboard owns the titles.
        guard !storyTitlesInDashboard else { return }
        if !showsStoryTitlesBesideTiledFeeds { restoreReaderBesideStoryTitles() }
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return
        }

        guard !isAdjustingStoryTitleColumns else { return }
        isAdjustingStoryTitleColumns = true
        defer { isAdjustingStoryTitleColumns = false }
        if showsStoryTitlesBesideTiledFeeds {
            showTitlesBesideTiledFeeds()
            return
        }
        let shouldCollapse = requestedCollapse
        let shouldAnimate = animated

        let collapsedLeadingConstant = collapsedVerticalDividerLeadingConstant
        let targetLeadingConstant = shouldCollapse ? collapsedLeadingConstant : renderedVerticalDividerPosition
        let targetAlpha: CGFloat = shouldCollapse ? 0 : 1

        guard verticalDividerViewLeadingConstraint.constant != targetLeadingConstant
                || leftContainerView.isHidden != shouldCollapse
                || verticalDividerView.isHidden != shouldCollapse
                || leftContainerView.alpha != targetAlpha
                || verticalDividerView.alpha != targetAlpha else {
            return
        }

        if !shouldCollapse {
            leftContainerView.isHidden = false
            verticalDividerView.isHidden = false
        }

        if shouldAnimate { view.layoutIfNeeded() }

        let animations = {
            self.verticalDividerViewLeadingConstraint.constant = targetLeadingConstant
            self.leftContainerView.alpha = targetAlpha
            self.verticalDividerView.alpha = targetAlpha
            // DetailViewController.swift makes the next tap follow the new layout as soon as its model frames change.
            self.appDelegate.feedDetailViewController.updateSidebarButton(for: self.appDelegate.splitViewController.displayMode)
            self.storyPagesViewController?.updateStoryTitleNavigationButtons()
            self.view.layoutIfNeeded()
            self.rememberReaderWidthBeforeTiledFeeds()
            self.storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
        }

        let completion: (Bool) -> Void = { _ in
            // DetailViewController.swift ignores an outgoing column animation after tiled Feeds has taken over the title pane.
            guard !self.showsStoryTitlesBesideTiledFeeds,
                  self.verticalDividerViewLeadingConstraint.constant == targetLeadingConstant,
                  self.leftContainerView.alpha == targetAlpha else { return }
            self.leftContainerView.isHidden = shouldCollapse
            self.verticalDividerView.isHidden = shouldCollapse
            self.storyPagesViewController?.updateDuoPagedReaderMode()
            self.updateDuoFullBleedChrome()
            self.appDelegate.splitViewController?.updateDuoFullBleedChrome()
            self.storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
        }

        if shouldAnimate {
            UIView.animate(withDuration: 0.2, animations: animations, completion: completion)
        } else {
            animations()
            completion(true)
        }
    }
    
    override var prefersStatusBarHidden: Bool {
        storyPagesViewController?.prefersDuoStatusBarHidden ?? super.prefersStatusBarHidden
    }

    override var preferredStatusBarUpdateAnimation: UIStatusBarAnimation {
        .fade
    }

    override var preferredScreenEdgesDeferringSystemGestures: UIRectEdge {
        []
    }

    override var prefersHomeIndicatorAutoHidden: Bool {
        false
    }

    override func viewDidLoad() {
        super.viewDidLoad()

        leftContainerView.clipsToBounds = true
        (verticalDividerView as? DividerView)?.onDoubleTapReset = { [weak self] in
            self?.resetVerticalDividerToDefault()
        }
        (horizontalDividerView as? DividerView)?.onDoubleTapReset = { [weak self] in
            self?.resetHorizontalDividerToDefault()
        }
        foldObserver.attach(to: view) { [weak self] _, animated in
            self?.applyDuoFoldDividerLayout(animated: animated)
        }
        updateLayout(reload: false, fetchFeeds: false)
    }
    
    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        completeDuoFullscreenRestorationIfNeeded()
        
        adjustTopConstraint()
    }

    override func viewWillTransition(to size: CGSize, with coordinator: UIViewControllerTransitionCoordinator) {
        finishDuoSourceEntrance()
        super.viewWillTransition(to: size, with: coordinator)
        
        if self.verticalDividerView == nil {
            return
        }
        
        if !storyTitlesInDashboard, [.left].contains(layout) {
            coordinator.animate { context in
                self.verticalDividerViewLeadingConstraint.constant = (self.isTemporaryFullScreen || self.isDuoFullscreenReader)
                    ? self.collapsedVerticalDividerLeadingConstant
                    : self.renderedVerticalDividerPosition
            }
        } else if !storyTitlesInDashboard, [.top, .bottom].contains(layout) {
            coordinator.animate { context in
                self.horizontalDividerViewBottomConstraint.constant = self.horizontalDividerPosition
            }
        }
        
        coordinator.animate { context in
            self.adjustTopConstraint()
        }

        coordinator.animate(alongsideTransition: nil) { _ in
            self.collapseFeedListIfNeededForStory()
        }
    }
    
    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        #if targetEnvironment(macCatalyst)
        updateMacReaderWidths()
        #endif
        if isDiscoverSitesVisible {
            // DetailViewController.swift keeps UIKit's navigation wrapper from covering the themed status area.
            if let background = discoveryStatusBarBackground {
                background.superview?.bringSubviewToFront(background)
            }
            return
        }

        if isPhone, !isPhoneOrCompact {
            adjustTopConstraint()
            foldObserver.refresh(in: view, allowAnimation: false)
            applyDuoFoldDividerLayout(animated: false)
        }
        
        let currentFeedsWidth = splitViewController?.primaryColumnWidth ?? 320
        
        // SplitViewController.swift saves explicit divider drags. Keep the preferred width through temporary layout clamps
        // and never overwrite it with the full closed width while collapsed.
        if !isCompact, splitViewController?.isCollapsed != true,
           (splitViewController as? SplitViewController)?.preservesPreferredSidebarWidth != true,
           currentFeedsWidth != feedsWidth {
            feedsWidth = currentFeedsWidth
        }
        performStoryAutoCollapseIfNeeded()
        if !showsStoryTitlesBesideTiledFeeds { rememberReaderWidthBeforeTiledFeeds() }
        storyPagesViewController?.updateStoryTitleNavigationButtons()
    }

    override func viewSafeAreaInsetsDidChange() {
        super.viewSafeAreaInsetsDidChange()
        if isPhone, !isPhoneOrCompact {
            adjustTopConstraint()
            foldObserver.refresh(in: view, allowAnimation: false)
            applyDuoFoldDividerLayout(animated: false)
        }
    }
    
    /// Extends `topContainerView` and backing surfaces 100% edge-to-edge in the exact story paper theme
    /// color while full-screen immersive paged mode is active; leaves split layouts with Story Titles untouched.
    @objc func updateDuoFullBleedChrome() {
        guard isViewLoaded else { return }
        let isImmersivePaged = (storyPagesViewController?.isPagedChromeImmersive == true)
        UIView.performWithoutAnimation {
            if isImmersivePaged {
                let paper = DuoPagedReaderPreferences.paperColor()
                view.backgroundColor = paper
                navigationController?.view.backgroundColor = paper
                if (isDuoFullscreenReader || isTemporaryFullScreen || !areStoryTitlesVisibleBesideStory),
                   storyTitlesOnLeft,
                   let leading = verticalDividerViewLeadingConstraint {
                    let targetLeading = collapsedVerticalDividerLeadingConstant
                    if abs(leading.constant - targetLeading) > 0.5 {
                        leading.constant = targetLeading
                    }
                }
                if !isPhoneOrCompact, let top = topContainerTopConstraint {
                    let targetTop = -view.safeAreaLayoutGuide.layoutFrame.minY
                    if abs(top.constant - targetTop) > 0.5 {
                        top.constant = targetTop
                    }
                }
            } else {
                let navColor = navigationController?.navigationBar.barTintColor
                if let navColor {
                    view.backgroundColor = navColor
                    navigationController?.view.backgroundColor = navColor
                }
                if (isDuoFullscreenReader || isTemporaryFullScreen),
                   storyTitlesOnLeft,
                   let leading = verticalDividerViewLeadingConstraint,
                   abs(leading.constant) > 0.5 {
                    leading.constant = 0
                }
            }
        }
        if !isImmersivePaged && !isCompact {
            adjustTopConstraint()
        }
    }

    private func adjustTopConstraint() {
        guard let topConstraint = topContainerTopConstraint else { return }
        // DetailViewController.swift stops adjusting the departed split column once compact navigation owns the reader.
        if isCompact, storyPagesViewController?.parent !== self {
            return
        }
        if storyPagesViewController?.isPagedChromeImmersive == true {
            updateDuoFullBleedChrome()
            return
        }
        guard let window = view.window, let scene = window.windowScene else {
            return
        }

        if isPhone, !isPhoneOrCompact, storyTitlesOnLeft, !isDiscoverSitesVisible {
            // MainInterface.storyboard ties this host to the shared safe area; the article must not follow the left title bar's minimization.
            let protectedTop = window.bounds.minY + window.safeAreaInsets.top
            let articleTop = view.convert(CGPoint(x: window.bounds.minX, y: protectedTop), from: window).y
            let compensation = view.safeAreaLayoutGuide.layoutFrame.minY - articleTop
            if abs(topConstraint.constant - compensation) > 0.5 {
                topConstraint.constant = compensation
            }
            return
        }
        
        if !isPhoneOrCompact {
            if scene.traitCollection.horizontalSizeClass == .compact {
                topContainerTopConstraint.constant = -50
            } else {
                topContainerTopConstraint.constant = 0
            }
        } else if let controller = storyPagesViewController, !controller.isNavigationBarHidden {
            let navigationHeight = navigationController?.navigationBar.frame.height ?? 0
            let adjustment: CGFloat = view.safeAreaInsets.top > 25 ? 5 : 0
            
            topContainerTopConstraint.constant = -(navigationHeight - adjustment)
        } else {
            topContainerTopConstraint.constant = 0
        }
    }
    
    private var isDraggingVerticalDivider = false
    private var isDraggingHorizontalDivider = false
    private var dividerTouchStartPoint: CGPoint?

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = touches.first else {
            super.touchesBegan(touches, with: event)
            return
        }

        // DetailViewController.swift ignores hidden dividers so a hidden bottom horizontal divider
        // never matches touches near the Home Indicator edge.
        if !verticalDividerView.isHidden && touch.view === verticalDividerView {
            dividerTouchStartPoint = touch.location(in: view)
            (verticalDividerView as? DividerView)?.isHighlighted = true
        } else if !horizontalDividerView.isHidden && touch.view === horizontalDividerView {
            dividerTouchStartPoint = touch.location(in: view)
            (horizontalDividerView as? DividerView)?.isHighlighted = true
        } else {
            super.touchesBegan(touches, with: event)
        }
    }

    private func verticalDividerPosition(at point: CGPoint) -> CGFloat? {
        let position = point.x - leftContainerView.frame.minX
        #if targetEnvironment(macCatalyst)
        if hasMacSplitReader {
            let width = view.effectiveUserInterfaceLayoutDirection == .rightToLeft
                ? leftContainerView.frame.maxX - point.x : position
            let constrained = macTitleWidth(width)
            // DetailViewController.swift keeps the saved width when the divider cannot move.
            return constrained == verticalDividerViewLeadingConstraint.constant ? nil : constrained
        }
        #endif
        guard position > 150, position < view.frame.width - leftContainerView.frame.minX - 150 else { return nil }
        return position
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        let touch = touches.first

        guard let point = touch?.location(in: view) else {
            super.touchesMoved(touches, with: event)
            return
        }

        // DetailViewController.swift guards divider hit checks with !isHidden so a hidden bottom
        // horizontal divider at bottomConstraint = -6 never intercepts Home Bar swipes.
        let isVerticalVisible = !verticalDividerView.isHidden
        let isHorizontalVisible = !horizontalDividerView.isHidden
        let isInsideVertical = isVerticalVisible && verticalDividerView.frame.contains(point)
        let isInsideHorizontal = isHorizontalVisible && horizontalDividerView.frame.contains(point)

        if (isVerticalVisible && touch?.view == verticalDividerView) || isInsideVertical || isDraggingVerticalDivider {
            // Require 2pt of movement (matching CrabigatorApp.swift) so taps/double-taps never jitter the split.
            if !isDraggingVerticalDivider, let start = dividerTouchStartPoint, abs(point.x - start.x) < 2 {
                return
            }
            isDraggingVerticalDivider = true

            guard let position = verticalDividerPosition(at: point) else { return }

            verticalDividerPosition = position
            verticalDividerViewLeadingConstraint.constant = position
        } else if (isHorizontalVisible && touch?.view == horizontalDividerView) || isInsideHorizontal || isDraggingHorizontalDivider {
            if !isDraggingHorizontalDivider, let start = dividerTouchStartPoint, abs(point.y - start.y) < 2 {
                return
            }
            isDraggingHorizontalDivider = true

            let position = view.frame.height - point.y

            guard position > 150, position < view.frame.height - 200 else {
                return
            }

            horizontalDividerPosition = position
            horizontalDividerViewBottomConstraint.constant = position
        } else {
            super.touchesMoved(touches, with: event)
            return
        }

        view.setNeedsLayout()
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        let wasHighlighted = isDraggingVerticalDivider || isDraggingHorizontalDivider ||
            dividerTouchStartPoint != nil ||
            (verticalDividerView as? DividerView)?.isHighlighted == true ||
            (horizontalDividerView as? DividerView)?.isHighlighted == true
        dividerTouchStartPoint = nil
        if wasHighlighted {
            isDraggingVerticalDivider = false
            isDraggingHorizontalDivider = false
            (verticalDividerView as? DividerView)?.isHighlighted = false
            (horizontalDividerView as? DividerView)?.isHighlighted = false
        } else {
            super.touchesEnded(touches, with: event)
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        let wasHighlighted = isDraggingVerticalDivider || isDraggingHorizontalDivider ||
            dividerTouchStartPoint != nil ||
            (verticalDividerView as? DividerView)?.isHighlighted == true ||
            (horizontalDividerView as? DividerView)?.isHighlighted == true
        dividerTouchStartPoint = nil
        if wasHighlighted {
            isDraggingVerticalDivider = false
            isDraggingHorizontalDivider = false
            (verticalDividerView as? DividerView)?.isHighlighted = false
            (horizontalDividerView as? DividerView)?.isHighlighted = false
        } else {
            super.touchesCancelled(touches, with: event)
        }
    }

    private func resetVerticalDividerToDefault() {
        guard layout == .left, !isTemporaryFullScreen, !isDuoFullscreenReader,
              verticalDividerViewLeadingConstraint != nil else { return }
        if isExpandedDuoLayout {
            let safeFrame = view.safeAreaLayoutGuide.layoutFrame
            let key = DuoFoldLayout.verticalDividerKey(
                containerWidth: view.bounds.width,
                safeAreaMinX: safeFrame.minX,
                safeAreaWidth: safeFrame.width,
                isBookFolded: foldObserver.state.isBookPosture,
                creaseFrame: foldObserver.state.creaseFrame
            )
            UserDefaults.standard.removeObject(forKey: key)
        } else {
            UserDefaults.standard.removeObject(forKey: isPortrait ? Key.verticalDividerPortraitPosition : Key.verticalDividerLandscapePosition)
        }
        let target = renderedVerticalDividerPosition
        let apply = {
            self.verticalDividerViewLeadingConstraint.constant = target
            self.view.layoutIfNeeded()
            self.storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
        }
        if ReaderMotion.reduceMotion {
            apply()
        } else {
            UIView.animate(withDuration: 0.24, delay: 0, usingSpringWithDamping: 0.88, initialSpringVelocity: 0.2, options: [.beginFromCurrentState, .allowUserInteraction], animations: apply)
        }
    }

    private func resetHorizontalDividerToDefault() {
        guard (layout == .top || layout == .bottom),
              horizontalDividerViewBottomConstraint != nil else { return }
        if isExpandedDuoLayout {
            let key = DuoFoldLayout.horizontalDividerKey(
                containerHeight: view.bounds.height,
                isTabletopFolded: foldObserver.state.isTabletopPosture,
                creaseFrame: foldObserver.state.creaseFrame
            )
            UserDefaults.standard.removeObject(forKey: key)
        } else {
            UserDefaults.standard.removeObject(forKey: isPortrait ? Key.horizontalDividerPortraitPosition : Key.horizontalDividerLandscapePosition)
        }
        let target = horizontalDividerPosition
        let apply = {
            self.horizontalDividerViewBottomConstraint.constant = target
            self.view.layoutIfNeeded()
            self.storyPagesViewController?.viewIfLoaded?.layoutIfNeeded()
        }
        if ReaderMotion.reduceMotion {
            apply()
        } else {
            UIView.animate(withDuration: 0.24, delay: 0, usingSpringWithDamping: 0.88, initialSpringVelocity: 0.2, options: [.beginFromCurrentState, .allowUserInteraction], animations: apply)
        }
    }
}

private extension DetailViewController {
    var shouldPreferNativeFullscreenSidebarOverlay: Bool {
        guard storyTitlesOnLeft, !isPhoneOrCompact else {
            return false
        }

        guard splitViewController?.style == .tripleColumn else {
            return false
        }

        let size = view.bounds.size.width > 0 ? view.bounds.size : UIScreen.main.bounds.size
        return StorySplitBehaviorDecision.preferredBehavior(
            for: behaviorString,
            width: size.width,
            height: size.height,
            isMac: appDelegate.isMac
        ) == .overlay
    }

    var shouldUseNativeFullscreenSidebarOverlay: Bool {
        shouldPreferNativeFullscreenSidebarOverlay && hasVisibleStoryForSidebarLayout
    }

    func splitPreferredDisplayMode(
        for displayMode: UISplitViewController.DisplayMode
    ) -> StorySplitPreferredDisplayMode {
        switch displayMode {
        case .oneBesideSecondary:
            return .oneBesideSecondary
        case .oneOverSecondary:
            return .oneOverSecondary
        case .twoBesideSecondary:
            return .twoBesideSecondary
        case .twoOverSecondary:
            return .twoOverSecondary
        case .twoDisplaceSecondary:
            return .twoDisplaceSecondary
        default:
            return .secondaryOnly
        }
    }

    @discardableResult
    func ensureFullscreenSidebarSupplementaryController() -> FeedDetailViewController? {
        guard shouldUseNativeFullscreenSidebarOverlay,
              let splitViewController else {
            return nil
        }

        if let controller = fullscreenSidebarOverlayFeedDetailController,
           let navigationController = fullscreenSidebarSupplementaryNavigationController {
            controller.storiesCollection = appDelegate.storiesCollection
            controller.changedLayout()
            controller.reload()
            splitViewController.setViewController(navigationController, for: .supplementary)
            return controller
        }

        guard let controller = Storyboards.shared.controller(withIdentifier: .feedDetail) as? FeedDetailViewController else {
            return nil
        }

        controller.storiesCollection = appDelegate.storiesCollection
        _ = controller.view
        controller.changedLayout()
        controller.reload()

        let navigationController = UINavigationController(rootViewController: controller)
        navigationController.navigationBar.prefersLargeTitles = false
        ThemeManager.shared?.update(navigationController)

        splitViewController.setViewController(navigationController, for: .supplementary)

        fullscreenSidebarOverlayFeedDetailController = controller
        fullscreenSidebarSupplementaryNavigationController = navigationController

        return controller
    }

    func clearFullscreenSidebarSupplementaryControllerIfNeeded() {
        guard fullscreenSidebarSupplementaryNavigationController != nil
                || fullscreenSidebarOverlayFeedDetailController != nil else {
            return
        }

        splitViewController?.setViewController(nil, for: .supplementary)
        fullscreenSidebarSupplementaryNavigationController = nil
        fullscreenSidebarOverlayFeedDetailController = nil
    }

    func scheduleFullscreenSidebarSupplementaryCleanup() {
        guard fullscreenSidebarPresentationState == .fullscreen else {
            return
        }

        if let coordinator = splitViewController?.transitionCoordinator {
            coordinator.animate(alongsideTransition: nil) { _ in
                guard self.fullscreenSidebarPresentationState == .fullscreen else {
                    return
                }
                self.clearFullscreenSidebarSupplementaryControllerIfNeeded()
            }
        } else {
            DispatchQueue.main.async {
                guard self.fullscreenSidebarPresentationState == .fullscreen else {
                    return
                }
                self.clearFullscreenSidebarSupplementaryControllerIfNeeded()
            }
        }
    }

    func dismissFullscreenSidebarOverlayIfNeeded(animated: Bool) {
        expandedFeedsReveal = nil
        if isDuoFullscreenReader { applyDuoFullscreenSidebar(.fullscreen, animated: animated); return }
        let shouldDismissNativeOverlay = shouldUseNativeFullscreenSidebarOverlay
            && splitViewController?.displayMode != .secondaryOnly
        guard fullscreenSidebarPresentationState != .fullscreen
                || fullscreenSidebarSupplementaryNavigationController != nil
                || shouldDismissNativeOverlay else {
            return
        }

        if !shouldUseNativeFullscreenSidebarOverlay {
            fullscreenSidebarPresentationState = .fullscreen

            if let splitViewController, splitViewController.displayMode != .secondaryOnly {
                let dismissFeeds = {
                    splitViewController.hide(.primary)
                }

                if animated {
                    dismissFeeds()
                } else {
                    UIView.performWithoutAnimation {
                        dismissFeeds()
                    }
                }
            }

            setStoryTitlesCollapsed(true, animated: animated)
            return
        }

        fullscreenSidebarPresentationState = .fullscreen

        guard let splitViewController else {
            clearFullscreenSidebarSupplementaryControllerIfNeeded()
            return
        }

        let dismissOverlay = {
            splitViewController.hide(.supplementary)
        }

        if splitViewController.displayMode == .secondaryOnly {
            clearFullscreenSidebarSupplementaryControllerIfNeeded()
        } else if animated {
            dismissOverlay()
            scheduleFullscreenSidebarSupplementaryCleanup()
        } else {
            UIView.performWithoutAnimation {
                dismissOverlay()
            }
            clearFullscreenSidebarSupplementaryControllerIfNeeded()
        }

        fullscreenSidebarOverlayFeedDetailController?.updateSidebarButton(for: splitViewController.displayMode)
        appDelegate.feedDetailViewController.updateSidebarButton(for: splitViewController.displayMode)
    }

    private var preservesTiledListSidebar: Bool {
        guard UIDevice.current.userInterfaceIdiom == .pad, !appDelegate.isMac, !isPhoneOrCompact,
              layout == .list, !storyTitlesInDashboard, !isTemporaryFullScreen, !isDiscoverSitesVisible,
              let split = appDelegate.splitViewController,
              split.displayMode == .oneBesideSecondary || split.displayMode == .twoBesideSecondary else {
            return false
        }

        // DetailViewController.swift resolves Auto using the whole split, before Feeds takes its share of the width.
        let size = split.view.bounds.size
        return StorySplitBehaviorDecision.usesTiledSidebarLayout(
            for: behaviorString, width: size.width, height: size.height, isMac: appDelegate.isMac
        )
    }

    func checkViewControllers() {
        guard isViewLoaded else {
            return
        }
        if !isBrowsingDuoSources { finishDuoSourceEntrance() }
        if !showsStoryTitlesBesideTiledFeeds { restoreReaderBesideStoryTitles() }
        if isDiscoverSitesVisible { return }

        let isTop = layout == .top
        
#if targetEnvironment(macCatalyst)
        splitViewController?.primaryBackgroundStyle = .sidebar
        splitViewController?.minimumPrimaryColumnWidth = 250
        splitViewController?.maximumPrimaryColumnWidth = 700
        splitViewController?.preferredPrimaryColumnWidth = feedsWidth
#endif
        
        if isCompact, let feedDetailViewController {
            if !shouldShowStoryInCompactNavigation {
                remove(viewController: storyPagesViewController)
            }
            
            if !feedDetailViewController.isFeedShown {
                remove(viewController: feedDetailViewController)
            }
        }
        
        resetControllersIfCompactStateChanged()

        if (storyTitlesInGridView || layout != .left) && !preservesTiledListSidebar {
            dismissFullscreenSidebarOverlayIfNeeded(animated: false)
        }
        
        if !storyTitlesInGridView {
            if let existing = storyPagesViewController, !wasGridView {
                // DetailViewController.swift preserves an already-installed list story pager across
                // compact collapse/expand rather than replacing it with a fresh lazy instance.
                listStoryPagesViewController = existing
            }
            storyPagesViewController = listStoryPagesViewController
            _ = storyPagesViewController?.view
            
            if !isCompact {
                moveStoriesToDetailContainer()
            }
        } else {
            let previousStoryPages = storyPagesViewController
            storyPagesViewController = gridStoryPagesViewController
            _ = storyPagesViewController?.view
            if previousStoryPages !== gridStoryPagesViewController {
                previousStoryPages?.updateDuoPagedReaderMode()
            }
        }
        
        if storyTitlesInGridView {
            if feedDetailViewController == nil || !wasGridView {
                addResetFeedDetail(to: topContainerView)
                
                if storyTitlesInDashboard, let feedDetailViewController, feedDetailViewController.storyCache.dashboardAll.isEmpty {
                    feedDetailViewController.storyCache.prepareDashboard()
                    
                    DispatchQueue.main.async {
                        self.appDelegate.feedsViewController.loadDashboard()
                    }
                }
            } else {
                add(viewController: feedDetailViewController, to: topContainerView, compactPush: isFeedShown)
            }
            
            // DetailViewController.swift aligns topContainerView flush at x = 0 (MainInterface.storyboard
            // constrains topContainerView.leading = verticalDividerView.trailing - 4 with a 5pt divider).
            verticalDividerViewLeadingConstraint.constant = -1
            leftContainerView?.isHidden = true
            verticalDividerView?.isHidden = true
            // MainInterface.storyboard has a 5-point divider and 1-point gap; this keeps the reader at the host's bottom edge.
            horizontalDividerViewBottomConstraint.constant = -6
            horizontalDividerView?.isHidden = true
            wasGridView = true
            // DetailViewController.swift clears full-bleed paged chrome, hidden status bar, and negative
            // top constraint left behind when transitioning from Split or Duo 2-up Fullscreen into Grid/List/Magazine.
            updateDuoFullBleedChrome()
            appDelegate.splitViewController?.updateDuoFullBleedChrome()
            storyPagesViewController?.updateDuoStatusBarAppearance(animated: false)
            adjustTopConstraint()
        } else if layout == .left {
            if feedDetailViewController == nil {
                addResetFeedDetail(to: leftContainerView)
            } else if !isDuoFullscreenReader && feedDetailViewController?.view.superview != leftContainerView {
                add(viewController: feedDetailViewController, to: leftContainerView, compactPush: isFeedShown)
            }
            
            if wasGridView && !isPhoneOrCompact {
                DispatchQueue.main.async {
                    self.appDelegate.loadStoryDetailView()
                }
            }
            
            let primaryShowingFeeds = appDelegate.splitViewController?.isFeedsListHidden == false &&
                appDelegate.feedsNavigationController?.topViewController === appDelegate.feedsViewController
            if isDuoFullscreenReader && fullscreenSidebarPresentationState != .feeds && !primaryShowingFeeds {
                mountDuoFullscreenTitles()
            }
            verticalDividerViewLeadingConstraint.constant = (isTemporaryFullScreen || isDuoFullscreenReader)
                ? collapsedVerticalDividerLeadingConstant
                : renderedVerticalDividerPosition
            if isTemporaryFullScreen || isDuoFullscreenReader {
                leftContainerView.alpha = 0
                leftContainerView.isHidden = true
                verticalDividerView.alpha = 0
                verticalDividerView.isHidden = true
            } else {
                leftContainerView?.alpha = 1
                leftContainerView?.isHidden = false
                verticalDividerView?.alpha = 1
                verticalDividerView?.isHidden = false
            }
            horizontalDividerViewBottomConstraint.constant = -6
            horizontalDividerView?.isHidden = true
            appDelegate.updateSplitBehavior(true)
            wasGridView = false
        } else {
            let appropriateContainerView: UIView = isTop ? topContainerView : bottomContainerView
            
            if feedDetailViewController == nil || wasGridView {
                addResetFeedDetail(to: appropriateContainerView)
            } else if isCompact || feedDetailViewController?.view.superview != appropriateContainerView {
                add(viewController: feedDetailViewController, to: appropriateContainerView, compactPush: isFeedShown)
            }
            
            // DetailViewController.swift aligns topContainerView and bottomContainerView flush at x = 0.
            verticalDividerViewLeadingConstraint.constant = -1
            leftContainerView?.isHidden = true
            verticalDividerView?.isHidden = true
            (horizontalDividerView as? DividerView)?.backdropStyle = isTop ? .storySplit : .storySplitReversed
            horizontalDividerViewBottomConstraint.constant = horizontalDividerPosition
            horizontalDividerView?.isHidden = false
            
            appDelegate.updateSplitBehavior(true)
            wasGridView = false
        }
        
        if !storyTitlesInGridView, isCompact, shouldShowStoryInCompactNavigation {
            moveStoriesToDetailContainer()
        }
        
        wasCompact = isCompact
        
        feedDetailViewController?.changedLayout()
    }
    
    func addResetFeedDetail(to containerView: UIView?) {
        remove(viewController: feedDetailViewController)
        
        feedDetailViewController = Storyboards.shared.controller(withIdentifier: .feedDetail) as? FeedDetailViewController
        feedDetailViewController?.resetFeedDetail()
        feedDetailViewController?.storiesCollection = appDelegate.storiesCollection
        
        add(viewController: feedDetailViewController, to: containerView, compactPush: isFeedShown)
    }
    
    func add(viewController: UIViewController?, to containerView: UIView?, compactPush: Bool) {
        guard let viewController, let containerView else {
            return
        }
        
        if isCompact {
            remove(viewController: viewController)
            
            if compactPush {
                appDelegate.feedsNavigationController.pushViewController(viewController, animated: false)
            }
            
            return
        }
        
        if viewController.parent !== self {
            // DetailViewController.swift completes the departing navigation handoff before mounting the expanded column.
            remove(viewController: viewController)
            addChild(viewController)
        } else if viewController.view.superview === containerView {
            return
        } else {
            viewController.view.removeFromSuperview()
        }

        containerView.addSubview(viewController.view)
        
        viewController.view.translatesAutoresizingMaskIntoConstraints = false
        viewController.view.leadingAnchor.constraint(equalTo: containerView.leadingAnchor).isActive = true
        viewController.view.trailingAnchor.constraint(equalTo: containerView.trailingAnchor).isActive = true
        viewController.view.topAnchor.constraint(equalTo: containerView.topAnchor).isActive = true
        viewController.view.bottomAnchor.constraint(equalTo: containerView.bottomAnchor).isActive = true

        if viewController.parent === self {
            viewController.didMove(toParent: self)
        }
    }
    
    func remove(viewController: UIViewController?) {
        guard let viewController else {
            return
        }
        
        removeFromFeedsNavigation(viewController: viewController)
        
        viewController.willMove(toParent: nil)
        viewController.viewIfLoaded?.removeFromSuperview()
        viewController.removeFromParent()
        // DetailViewController.swift returns root-view sizing to UIKit after removing the old column's constraints.
        viewController.viewIfLoaded?.translatesAutoresizingMaskIntoConstraints = true
    }
    
    func removeFromFeedsNavigation(viewController: UIViewController?) {
        guard let viewController, let nav = appDelegate.feedsNavigationController else {
            return
        }
        
        var controllers = nav.viewControllers
        
        if let idx = controllers.firstIndex(where: { $0 === viewController }) {
            controllers.remove(at: idx)
            nav.setViewControllers(controllers, animated: false)
        }
    }
    
    func resetControllersIfCompactStateChanged() {
        guard SplitCollapseColumnDecision.shouldResetControllers(
            compactStateChanged: isCompact != wasCompact,
            hasFeed: isFeedShown || feedDetailViewController?.isFeedShown == true,
            hasStory: hasVisibleStoryForSidebarLayout || isStoryShown
        ) else {
            return
        }

        feedDetailViewController = nil
        storyPagesViewController = nil

        listStoryPagesViewController = StoryPagesViewController()
        gridStoryPagesViewController = StoryPagesViewController()
    }

    /// The status bar portion of the navigation controller isn't the right color, due to a white subview bleeding through the visual effect view. This somewhat hacky function will correct that.
    func tidyNavigationController() {
        guard let visualEffectSubviews = navigationController?.navigationBar.subviews.first?.subviews.first?.subviews, visualEffectSubviews.count == 3, visualEffectSubviews[1].alpha == 1 else {
            return
        }
        
        navigationController?.navigationBar.subviews.first?.backgroundColor = UINavigationBar.appearance().backgroundColor
    }
}
