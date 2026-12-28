//
//  SplitViewController.swift
//  NewsBlur
//
//  Created by David Sinclair on 2020-08-27.
//  Copyright © 2020 NewsBlur. All rights reserved.
//

import UIKit

/// SplitViewController.swift absorbs background touches while a full-screen reader still needs a story selection.
private final class DuoEmptyReaderInteractionShield: UIControl {
    weak var splitController: SplitViewController?

    override func point(inside point: CGPoint, with event: UIEvent?) -> Bool {
        guard super.point(inside: point, with: event), let splitController else { return false }
        return splitController.blocksEmptyReaderInteraction(at: convert(point, to: splitController.view))
    }
}

/// SplitViewController.swift records the original touch before UIPanGestureRecognizer consumes its recognition threshold.
class FeedsSidebarResizePanGestureRecognizer: UIPanGestureRecognizer {
    private weak var touchCoordinateView: UIView?
    private var initialTouchLocation: CGPoint?
    var onTouchActiveChanged: ((Bool) -> Void)?

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        if initialTouchLocation == nil, let touch = touches.first, let coordinates = view?.superview {
            touchCoordinateView = coordinates
            initialTouchLocation = touch.location(in: coordinates)
            onTouchActiveChanged?(true)
        }
        super.touchesBegan(touches, with: event)
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesEnded(touches, with: event)
        if state == .possible || state == .failed || state == .cancelled {
            onTouchActiveChanged?(false)
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesCancelled(touches, with: event)
        if state == .possible || state == .failed || state == .cancelled {
            onTouchActiveChanged?(false)
        }
    }

    func touchDownLocation(in view: UIView) -> CGPoint? {
        guard let coordinates = touchCoordinateView, let location = initialTouchLocation else { return nil }
        return view.convert(location, from: coordinates)
    }

    override func reset() {
        super.reset()
        touchCoordinateView = nil
        initialTouchLocation = nil
        onTouchActiveChanged?(false)
    }
}

/// Subclass of `UISplitViewController` to enable customizations.
class SplitViewController: UISplitViewController {
    var readerNavigationController: UINavigationController? {
#if targetEnvironment(macCatalyst)
        if let container = macReaderContainer {
            return container.readerNavigationController
        }
#endif
        return viewController(for: .secondary) as? UINavigationController
    }

#if targetEnvironment(macCatalyst)
    private var macReaderContainer: MacReaderContainerViewController? {
        let secondary = viewController(for: .secondary)
        return (secondary as? MacReaderContainerViewController)
            ?? ((secondary as? UINavigationController)?.viewControllers.first as? MacReaderContainerViewController)
    }

    func installMacReaderChrome() {
        guard let reader = viewController(for: .secondary) as? UINavigationController else { return }
        setViewController(nil, for: .secondary)
        let container = MacReaderContainerViewController(reader: reader)
        let navigation = UINavigationController(rootViewController: container)
        navigation.setNavigationBarHidden(true, animated: false)
        let appearance = UINavigationBarAppearance()
        appearance.configureWithTransparentBackground()
        navigation.navigationBar.standardAppearance = appearance
        navigation.navigationBar.scrollEdgeAppearance = appearance
        MacReaderChrome.clearBackground(of: navigation.view)
        MacReaderChrome.clearBackground(of: navigation.navigationBar)
        setViewController(navigation, for: .secondary)
        primaryBackgroundStyle = .none
        MacReaderChrome.clearBackground(of: view)
        MacReaderChrome.clearBackground(of: view.window)
        updateTheme()
    }
#endif

    private var ownsCompactPhoneWidth = false
    private var previousPhoneWidthOverride: UIUserInterfaceSizeClass?
    private var isUpdatingPhoneWidthPolicy = false
    private let emptyReaderInteractionShield = DuoEmptyReaderInteractionShield()
    private weak var emptyReaderProtectionDetail: DetailViewController?

    func updateDuoEmptyReaderProtection(for detail: DetailViewController) {
        emptyReaderProtectionDetail = detail
        updateDuoEmptyReaderProtection()
    }

    private func updateDuoEmptyReaderProtection() {
        guard isViewLoaded else { return }
        guard !isCollapsed, emptyReaderProtectionDetail?.appDelegate?.splitViewController === self,
              emptyReaderProtectionDetail?.requiresDuoFullscreenSidebar == true else {
            emptyReaderInteractionShield.removeFromSuperview()
            return
        }
        emptyReaderInteractionShield.splitController = self
        emptyReaderInteractionShield.accessibilityIdentifier = "duo-empty-reader-interaction-shield"
        emptyReaderInteractionShield.isAccessibilityElement = false
        emptyReaderInteractionShield.frame = view.bounds
        if emptyReaderInteractionShield.superview !== view {
            view.addSubview(emptyReaderInteractionShield)
        }
        view.bringSubviewToFront(emptyReaderInteractionShield)
        if feedsDividerView.superview === view { view.bringSubviewToFront(feedsDividerView) }
    }

    fileprivate func blocksEmptyReaderInteraction(at point: CGPoint) -> Bool {
        guard !isCollapsed, displayMode == .oneOverSecondary,
              emptyReaderProtectionDetail?.appDelegate?.splitViewController === self,
              emptyReaderProtectionDetail?.requiresDuoFullscreenSidebar == true,
              !hasPresentedController(in: self),
              let primaryFrame = primaryColumnFrame else { return false }
        if primaryFrame.contains(point) { return false }
        return view.bounds.contains(point)
    }

    private func hasPresentedController(in controller: UIViewController) -> Bool {
        controller.presentedViewController != nil || controller.children.contains { hasPresentedController(in: $0) }
    }

    func updatePhoneWidthPolicy(for traits: UITraitCollection) {
        guard !isUpdatingPhoneWidthPolicy else { return }
        isUpdatingPhoneWidthPolicy = true
        defer { isUpdatingPhoneWidthPolicy = false }

        let needsCompactWidth = traits.userInterfaceIdiom == .phone && traits.verticalSizeClass == .compact &&
            !Utilities.usesSystemVerticalBar(traits)
        if needsCompactWidth {
            guard !ownsCompactPhoneWidth else { return }
            previousPhoneWidthOverride = traitOverrides.contains(UITraitHorizontalSizeClass.self)
                ? traitOverrides.horizontalSizeClass : nil
            ownsCompactPhoneWidth = true
            // SplitViewController.swift keeps conventional landscape phones in UIKit's real collapsed navigation, not a squeezed expanded reader.
            traitOverrides.horizontalSizeClass = .compact
        } else if ownsCompactPhoneWidth {
            ownsCompactPhoneWidth = false
            if let previousPhoneWidthOverride {
                traitOverrides.horizontalSizeClass = previousPhoneWidthOverride
            } else {
                traitOverrides.remove(UITraitHorizontalSizeClass.self)
            }
            previousPhoneWidthOverride = nil
        }
    }

    @objc var isFeedsListHidden: Bool {
        // SplitViewController.swift distinguishes a primary overlay from a triple split's supplementary column.
        if style == .tripleColumn {
            return [.secondaryOnly, .oneBesideSecondary, .oneOverSecondary].contains(displayMode)
        }
        return displayMode == .secondaryOnly
    }

    /// Draggable divider between the feeds list and detail columns.
    private let feedsDividerView = DividerView(frame: .zero)

    /// Whether the user is currently dragging the feeds divider.
    private var isDraggingFeedsDivider = false
    private var feedsDividerDragStart = CGPoint.zero
    private var feedsDividerInitialWidth: CGFloat = 0
    private var duoPrimaryWidthLimits: (minimum: CGFloat, maximum: CGFloat)?
    private var hasManagedDuoSidebarWidth = false
    private var isUpdatingDuoSidebarWidth = false
    private let foldObserver = DuoFoldPostureObserver()

    private var hasMacSplitReader: Bool {
        #if targetEnvironment(macCatalyst)
        (readerNavigationController?.viewControllers.first as? DetailViewController)?.hasMacSplitReader == true
        #else
        false
        #endif
    }

    /// SplitViewController.swift saves explicit divider drags even when window or fold changes cap the rendered width.
    var preservesPreferredSidebarWidth: Bool {
        hasMacSplitReader || (hasManagedDuoSidebarWidth && traitCollection.userInterfaceIdiom == .phone)
    }

    /// Preference key for the feeds column width.
    private static let feedsWidthKey = "split_primary_width"

    /// Update the theme of the split view controller.
    @objc func updateTheme() {
#if targetEnvironment(macCatalyst)
        headerView.backgroundColor = .clear
        MacReaderChrome.clearBackground(of: viewIfLoaded)
        macReaderContainer?.updateTheme()
        MacReaderChrome.updateTheme()
#else
        headerView.backgroundColor = ThemeManager.color(fromRGB: [0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222])
#endif
        feedsDividerView.updateTheme()
        updateDuoFullBleedChrome()
        setNeedsStatusBarAppearanceUpdate()
        // SplitViewController.swift carries theme changes to the Listen mini player and sheets.
        ListenStoryBridge.themeDidChange()
    }

    @objc func updateDuoFullBleedChrome() {
        guard isViewLoaded else { return }
        let detail = readerNavigationController?.viewControllers.first as? DetailViewController
        let compactPages = (NewsBlurAppDelegate.shared()?.feedsNavigationController?.topViewController as? StoryPagesObjCViewController)
        let isImmersivePaged = (detail?.storyPagesViewController?.isPagedChromeImmersive == true) ||
            (compactPages?.isPagedChromeImmersive == true)
        if isImmersivePaged {
            headerView.isHidden = true
            view.backgroundColor = DuoPagedReaderPreferences.paperColor()
        } else {
            headerView.isHidden = false
            #if !targetEnvironment(macCatalyst)
            headerView.backgroundColor = ThemeManager.color(fromRGB: [0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222])
            view.backgroundColor = headerView.backgroundColor
            #endif
        }
    }

    override var preferredStatusBarStyle: UIStatusBarStyle {
        return ThemeManager.shared.isDarkTheme ? .lightContent : .darkContent
    }

    override var childForStatusBarStyle: UIViewController? {
        return nil
    }

    override var childForStatusBarHidden: UIViewController? {
        return nil
    }

    override var prefersStatusBarHidden: Bool {
        if let compactPages = NewsBlurAppDelegate.shared()?.feedsNavigationController?.topViewController as? StoryPagesObjCViewController,
           compactPages.prefersDuoStatusBarHidden {
            return true
        }
        if let detail = readerNavigationController?.viewControllers.first as? DetailViewController,
           let pages = detail.storyPagesViewController,
           pages.prefersDuoStatusBarHidden {
            return true
        }
        return super.prefersStatusBarHidden
    }

    /// Returns true while reading chrome-free in expanded Duo immersive paged mode (HUD hidden),
    /// allowing `Utilities.m` to disable Duo's vertical bar on iOS 27.1+ without hiding the HUD toolbar.
    @objc var prefersDuoVerticalBarDisabled: Bool {
        guard !isCollapsed else { return false }
        guard let detail = readerNavigationController?.viewControllers.first as? DetailViewController,
              let pages = detail.storyPagesViewController else {
            return false
        }
        return pages.prefersDuoStatusBarHidden &&
            (pages.duoPagedReaderViewController?.isHUDVisible == false)
    }

    override var preferredStatusBarUpdateAnimation: UIStatusBarAnimation {
        return .fade
    }

    // SplitViewController.swift never defers screen-edge system gestures or auto-hides the Home Indicator
    // so bottom Home Bar swipes always succeed on the first attempt.
    override var preferredScreenEdgesDeferringSystemGestures: UIRectEdge {
        return []
    }

    override var prefersHomeIndicatorAutoHidden: Bool {
        return false
    }

    override var childForScreenEdgesDeferringSystemGestures: UIViewController? {
        return nil
    }

    override var childForHomeIndicatorAutoHidden: UIViewController? {
        return nil
    }

    private let headerView = UIView()

    override func viewDidLoad() {
        super.viewDidLoad()

        registerForTraitChanges([UITraitUserInterfaceIdiom.self, UITraitVerticalSizeClass.self,
                                UITraitHorizontalSizeClass.self]) { (controller: SplitViewController, _) in
            controller.updatePhoneWidthPolicy(for: controller.traitCollection)
        }
        updatePhoneWidthPolicy(for: traitCollection)

        headerView.translatesAutoresizingMaskIntoConstraints = false

        updateTheme()

        view.insertSubview(headerView, at: 0)

        NSLayoutConstraint.activate([
            headerView.topAnchor.constraint(equalTo: view.topAnchor),
            headerView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            headerView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            headerView.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor)
        ])

        // Set up primary column width constraints for draggable resizing.
        minimumPrimaryColumnWidth = 250
        maximumPrimaryColumnWidth = 700
        let savedWidth = CGFloat(UserDefaults.standard.float(forKey: Self.feedsWidthKey))
        if savedWidth > 0 {
            preferredPrimaryColumnWidth = savedWidth
        }

        // Add draggable divider between feeds and detail columns.
        // Hide the drawn line since UISplitViewController already draws a column separator.
        feedsDividerView.showsLine = false
        feedsDividerView.backdropStyle = primaryColumnIsOnLeft ? .feedsSidebar : .feedsSidebarReversed
        feedsDividerView.isAccessibilityElement = true
        feedsDividerView.accessibilityIdentifier = "feeds-sidebar-resize-handle"
        feedsDividerView.accessibilityLabel = NBLocalization.text("Resize sidebar")
        feedsDividerView.accessibilityHint = NBLocalization.text("Drag to change the feed and story list width. Double-tap to reset.")
        feedsDividerView.onDoubleTapReset = { [weak self] in
            self?.resetFeedsDividerWidthToDefault()
        }
        view.addSubview(feedsDividerView)

        // Use a pan gesture on the divider view itself so it captures the drag
        // before the system's NSSplitView (on Catalyst) can intercept it.
        let pan = FeedsSidebarResizePanGestureRecognizer(target: self, action: #selector(handleFeedsDividerPan(_:)))
        pan.onTouchActiveChanged = { [weak self] active in
            guard let self else { return }
            if active {
                self.feedsDividerView.isHighlighted = true
            } else if !self.isDraggingFeedsDivider {
                self.feedsDividerView.isHighlighted = false
            }
        }
        feedsDividerView.addGestureRecognizer(pan)

        foldObserver.attach(to: view) { [weak self] _, animated in
            self?.handleDuoFoldStateChange(animated: animated)
        }
    }

    override func viewWillLayoutSubviews() {
        // SplitViewController.swift also observes native side-bar capability changes when a fold keeps the same size classes.
        updatePhoneWidthPolicy(for: traitCollection)
        super.viewWillLayoutSubviews()
        if isExpandedDuoSplit {
            foldObserver.refresh(in: view, allowAnimation: false)
        }
        updateDuoSidebarWidthPolicy()
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        if isExpandedDuoSplit {
            foldObserver.refresh(in: view, allowAnimation: false)
        }
        updateDuoSidebarWidthPolicy()

        // SplitViewController.swift reconciles embedded panes after UIKit resolves the actual fold-dependent display mode.
        let detailNavigation = readerNavigationController
        (detailNavigation?.viewControllers.first as? DetailViewController)?.updateResolvedFeedSidebarLayout()
        updateFeedsDividerPosition()
        updateDuoEmptyReaderProtection()
        updateDuoFullBleedChrome()
    }

    override func viewWillTransition(to size: CGSize, with coordinator: UIViewControllerTransitionCoordinator) {
        super.viewWillTransition(to: size, with: coordinator)

        coordinator.animate(alongsideTransition: { _ in
            // StoryAutoCollapseDecision.swift leaves Mac pane selection to the reader, including a hidden sidebar.
            guard !self.hasMacSplitReader else { return }
            NewsBlurAppDelegate.shared?.updateSplitBehavior(false)
        })

        coordinator.animate(alongsideTransition: { _ in
            self.updateFeedsDividerPosition()
        }, completion: { _ in
            // SplitViewController.swift reasserts full-screen Duo reading if UIKit settled the fold-open transition with Feeds visible.
            (self.readerNavigationController?.viewControllers.first as? DetailViewController)?
                .finishDuoFullscreenExpansionIfNeeded(in: self)
        })
    }

    // MARK: - Feeds divider

    private var isExpandedDuoSplit: Bool {
        !isCollapsed && style == .doubleColumn && traitCollection.userInterfaceIdiom == .phone &&
            (Utilities.usesSystemVerticalBar(traitCollection) ||
             (traitCollection.horizontalSizeClass == .regular && traitCollection.verticalSizeClass != .compact))
    }

    private var activeFeedsWidthKey: String {
        guard isExpandedDuoSplit else { return Self.feedsWidthKey }
        return DuoFoldLayout.feedsWidthKey(isBookFolded: foldObserver.state.isBookPosture)
    }

    private func handleDuoFoldStateChange(animated: Bool) {
        guard isViewLoaded, isExpandedDuoSplit, !isDraggingFeedsDivider else { return }
        let previousWidth = preferredPrimaryColumnWidth
        let shouldAnimate = animated && !isFeedsListHidden && view.window != nil
        if shouldAnimate {
            UIView.animate(withDuration: 0.28, delay: 0, options: [.beginFromCurrentState, .curveEaseInOut]) {
                self.updateDuoSidebarWidthPolicy()
                self.view.setNeedsLayout()
                self.view.layoutIfNeeded()
                self.updateFeedsDividerPosition()
            }
        } else {
            // SplitViewController.swift avoids calling layoutIfNeeded() on the non-animated path because
            // foldObserver.refresh can run inside viewWillLayoutSubviews / viewDidLayoutSubviews.
            updateDuoSidebarWidthPolicy()
            view.setNeedsLayout()
            updateFeedsDividerPosition()
        }
        if abs(preferredPrimaryColumnWidth - previousWidth) > 0.5 {
            (readerNavigationController?.viewControllers.first as? DetailViewController)?.updateResolvedFeedSidebarLayout()
        }
    }

    private func updateDuoSidebarWidthPolicy() {
        guard !isUpdatingDuoSidebarWidth else { return }
        isUpdatingDuoSidebarWidth = true
        defer { isUpdatingDuoSidebarWidth = false }

        guard isExpandedDuoSplit else {
            if let limits = duoPrimaryWidthLimits {
                duoPrimaryWidthLimits = nil
                setPrimaryWidthLimits(minimum: limits.minimum, maximum: limits.maximum)
            }
            return
        }

        hasManagedDuoSidebarWidth = true
        if duoPrimaryWidthLimits == nil {
            duoPrimaryWidthLimits = (minimumPrimaryColumnWidth, maximumPrimaryColumnWidth)
        }
        guard let limits = duoPrimaryWidthLimits else { return }
        var minimumSecondaryWidth: CGFloat = 200
        if !Utilities.usesSystemVerticalBar(traitCollection) {
            // SplitViewController.swift reserves room for Duo Open Portrait's top-right status cutout
            // so a wide landscape sidebar width never crushes tiled Story Titles' horizontal bar or bottom pills.
            let trailingOcclusion = Utilities.occlusionReservedRegions(in: view)
                .map(\.cgRectValue)
                .filter { !$0.isEmpty && $0.minY < 100 && $0.midX >= view.bounds.midX }
                .map { max(0, view.bounds.maxX - $0.minX) }
                .max() ?? 0
            minimumSecondaryWidth += trailingOcclusion
        }
        let maximumWidth = max(limits.minimum, min(limits.maximum, view.bounds.width - minimumSecondaryWidth))
        guard maximumWidth > 0 else { return }
        let width = DuoFoldLayout.feedsSidebarWidth(
            containerWidth: view.bounds.width,
            primaryOnLeft: primaryColumnIsOnLeft,
            isBookFolded: foldObserver.state.isBookPosture,
            creaseFrame: foldObserver.state.creaseFrame,
            minimumWidth: limits.minimum,
            maximumWidth: maximumWidth,
            defaults: .standard
        )

        // SplitViewController.swift uses public bounds because Duo retains its default width when only the preferred width changes.
        // Keep the original drag limits separately, and reread the active posture preference so folds and test cleanup stay accurate.
        if preferredPrimaryColumnWidth != width { preferredPrimaryColumnWidth = width }
        setPrimaryWidthLimits(minimum: width, maximum: width)
    }

    private func setPrimaryWidthLimits(minimum: CGFloat, maximum: CGFloat) {
        // SplitViewController.swift avoids an intermediate minimum greater than the maximum when shrinking.
        if minimumPrimaryColumnWidth > minimum { minimumPrimaryColumnWidth = minimum }
        if maximumPrimaryColumnWidth != maximum { maximumPrimaryColumnWidth = maximum }
        if minimumPrimaryColumnWidth != minimum { minimumPrimaryColumnWidth = minimum }
    }

    private var resizesDuoPrimaryOverlay: Bool {
        isExpandedDuoSplit && displayMode == .oneOverSecondary
    }

    private var primaryColumnFrame: CGRect? {
        guard let primary = viewController(for: .primary)?.viewIfLoaded,
              primary.window === view.window, !primary.isHidden, primary.bounds.width > 0 else { return nil }
        return primary.convert(primary.bounds, to: view)
    }

    private var primaryColumnIsOnLeft: Bool {
        (primaryEdge == .leading) == (view.effectiveUserInterfaceLayoutDirection == .leftToRight)
    }

    private func updateFeedsDividerPosition() {
        let shouldShow: Bool
        if isCollapsed {
            shouldShow = false
        } else {
            switch displayMode {
            case .oneBesideSecondary, .twoBesideSecondary:
                shouldShow = true
            case .oneOverSecondary:
                // SplitViewController.swift enables the native primary handle for expanded Duo overlays without changing iPad overlay behavior.
                shouldShow = resizesDuoPrimaryOverlay
            default:
                shouldShow = false
            }
        }
        feedsDividerView.isHidden = !shouldShow

        guard shouldShow, let primaryFrame = primaryColumnFrame,
              view.bounds.intersects(primaryFrame) else {
            feedsDividerView.isHidden = true
            return
        }

        let safeTop = max(view.safeAreaInsets.top, primaryFrame.minY)
        let dividerWidth: CGFloat = 5
        let edge = primaryColumnIsOnLeft ? primaryFrame.maxX : primaryFrame.minX

        // SplitViewController.swift follows UIKit's rendered column, including during a drag that UIKit clamps.
        feedsDividerView.backdropStyle = primaryColumnIsOnLeft ? .feedsSidebar : .feedsSidebarReversed
        feedsDividerView.frame = CGRect(
            x: edge - dividerWidth / 2,
            y: safeTop,
            width: dividerWidth,
            height: max(0, min(view.bounds.maxY, primaryFrame.maxY) - safeTop)
        )
        feedsDividerView.setNeedsLayout()

        view.bringSubviewToFront(feedsDividerView)
    }

    // MARK: - Feeds divider drag via gesture recognizer

    @objc private func handleFeedsDividerPan(_ gesture: UIPanGestureRecognizer) {
        switch gesture.state {
        case .began:
            guard !feedsDividerView.isHidden, let primaryFrame = primaryColumnFrame else { return }
            isDraggingFeedsDivider = true
            let location = gesture.location(in: view)
            let translation = gesture.translation(in: view)
            // SplitViewController.swift keeps touch-down in the stationary split view, rather than the moving divider.
            feedsDividerDragStart = (gesture as? FeedsSidebarResizePanGestureRecognizer)?.touchDownLocation(in: view)
                ?? CGPoint(x: location.x - translation.x, y: location.y - translation.y)
            feedsDividerInitialWidth = primaryFrame.width
            feedsDividerView.isHighlighted = true
            applyFeedsDividerWidth(at: location)

        case .changed:
            guard isDraggingFeedsDivider else { return }
            applyFeedsDividerWidth(at: gesture.location(in: view))

        case .ended, .cancelled, .failed:
            guard isDraggingFeedsDivider else { return }
            if gesture.state == .ended { applyFeedsDividerWidth(at: gesture.location(in: view)) }
            isDraggingFeedsDivider = false
            feedsDividerView.isHighlighted = false
            view.setNeedsLayout()
            view.layoutIfNeeded()
            updateFeedsDividerPosition()
            persistRenderedPrimaryWidth()

        default:
            break
        }
    }

    private func applyFeedsDividerWidth(at point: CGPoint) {
        let direction: CGFloat = primaryColumnIsOnLeft ? 1 : -1
        let requestedWidth = feedsDividerInitialWidth + (point.x - feedsDividerDragStart.x) * direction
        let limits = duoPrimaryWidthLimits ?? (minimum: minimumPrimaryColumnWidth, maximum: maximumPrimaryColumnWidth)
        var secondary: CGFloat = 200
        #if targetEnvironment(macCatalyst)
        if hasMacSplitReader { secondary = max(secondary, minimumSecondaryColumnWidth) }
        #endif
        let maximumWidth = min(limits.maximum, view.bounds.width - secondary)
        guard maximumWidth >= limits.minimum else { return }
        let newWidth = min(max(requestedWidth, limits.minimum), maximumWidth)
        if hasMacSplitReader && newWidth == primaryColumnFrame?.width { return }

        UIView.performWithoutAnimation {
            if isExpandedDuoSplit {
                UserDefaults.standard.set(Float(newWidth), forKey: activeFeedsWidthKey)
                updateDuoSidebarWidthPolicy()
            } else {
                preferredPrimaryColumnWidth = newWidth
            }
            view.setNeedsLayout()
            view.layoutIfNeeded()
        }
        updateFeedsDividerPosition()
        persistRenderedPrimaryWidth()
    }

    private func persistRenderedPrimaryWidth() {
        guard let primaryFrame = primaryColumnFrame else { return }
        if hasMacSplitReader, primaryFrame.width == feedsDividerInitialWidth,
           preferredPrimaryColumnWidth != primaryFrame.width { return }
        UserDefaults.standard.set(Float(primaryFrame.width), forKey: activeFeedsWidthKey)
    }

    private func resetFeedsDividerWidthToDefault() {
        UserDefaults.standard.removeObject(forKey: activeFeedsWidthKey)
        let animate = {
            if self.isExpandedDuoSplit {
                self.updateDuoSidebarWidthPolicy()
            } else {
                self.preferredPrimaryColumnWidth = UISplitViewController.automaticDimension
            }
            self.view.setNeedsLayout()
            self.view.layoutIfNeeded()
            self.updateFeedsDividerPosition()
        }
        if ReaderMotion.reduceMotion {
            animate()
        } else {
            UIView.animate(withDuration: 0.24, delay: 0, usingSpringWithDamping: 0.88, initialSpringVelocity: 0.2, options: [.beginFromCurrentState, .allowUserInteraction], animations: animate)
        }
    }

    // Can do menu validation here.
//    override func canPerformAction(_ action: Selector, withSender sender: Any?) -> Bool {
//        print("canPerformAction: \(action) with \(sender ?? "nil")")
//        return true
//    }
}
