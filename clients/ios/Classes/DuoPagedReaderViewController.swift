//
//  DuoPagedReaderViewController.swift
//  NewsBlur
//
//  iPhone Duo full-screen 2-up paginated book reader with continuous story flow,
//  horizontal & vertical interactive page turns, Kindle edge taps, customizable footers,
//  and tap-to-fade chrome + spread scrubber HUD.
//

import UIKit
import UIKit.UIGestureRecognizerSubclass
import WebKit

/// Passively tracks the maximum distance a finger traveled from touch-down so a swipe that is
/// pulled back to its starting point inside an edge tap zone (even below `UIPanGestureRecognizer`'s
/// recognition threshold) is never misread as a page-turning tap on lift-off.
private final class DuoTouchExcursionRecognizer: UIGestureRecognizer {
    static let dragExcursionThreshold: CGFloat = 10.0

    var onExcursionDetected: (() -> Void)?
    private var initialLocation: CGPoint?
    private var maxExcursion: CGFloat = 0
    private var didNotifyExcursion: Bool = false
    private var lastExcursionTimestamp: TimeInterval = 0

    override init(target: Any?, action: Selector?) {
        super.init(target: target, action: action)
        cancelsTouchesInView = false
        delaysTouchesBegan = false
        delaysTouchesEnded = false
    }

    func hadDragExcursionRecently(within window: TimeInterval, now: TimeInterval = CACurrentMediaTime()) -> Bool {
        maxExcursion > Self.dragExcursionThreshold || (now - lastExcursionTimestamp) < window
    }

    func noteSimulatedDragExcursion(now: TimeInterval = CACurrentMediaTime()) {
        maxExcursion = Self.dragExcursionThreshold + 4
        lastExcursionTimestamp = now
        onExcursionDetected?()
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesBegan(touches, with: event)
        if let touch = touches.first, let view {
            initialLocation = touch.location(in: view)
            maxExcursion = 0
            didNotifyExcursion = false
        }
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesMoved(touches, with: event)
        guard let start = initialLocation, let touch = touches.first, let view else { return }
        let current = touch.location(in: view)
        let dist = hypot(current.x - start.x, current.y - start.y)
        if dist > maxExcursion {
            maxExcursion = dist
        }
        if maxExcursion > Self.dragExcursionThreshold {
            lastExcursionTimestamp = CACurrentMediaTime()
            if !didNotifyExcursion {
                didNotifyExcursion = true
                onExcursionDetected?()
            }
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesEnded(touches, with: event)
        if maxExcursion > Self.dragExcursionThreshold {
            lastExcursionTimestamp = CACurrentMediaTime()
        }
        initialLocation = nil
        maxExcursion = 0
        didNotifyExcursion = false
        state = .failed
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) {
        super.touchesCancelled(touches, with: event)
        if maxExcursion > Self.dragExcursionThreshold {
            lastExcursionTimestamp = CACurrentMediaTime()
        }
        initialLocation = nil
        maxExcursion = 0
        didNotifyExcursion = false
        state = .failed
    }

    override func reset() {
        super.reset()
        initialLocation = nil
        maxExcursion = 0
        didNotifyExcursion = false
    }
}

/// Hosts a live 2-up spread using zero-reflow clip containers so same-story spreads and
/// cross-story boundary spreads ([Story A end | Story B start]) align pixel-for-pixel,
/// with the cold-pressed watercolor paper texture bound directly to each spread sheet.
final class DuoSpreadMountView: UIView {
    let fullSpreadClipView = UIView()
    let leftClipView = UIView()
    let rightClipView = UIView()
    let creaseSeparatorView = UIView()
    let paperTextureOverlayView = DuoPaperTextureOverlayView()

    override init(frame: CGRect) {
        super.init(frame: frame)
        isOpaque = true
        backgroundColor = DuoPagedReaderPreferences.paperColor()
        clipsToBounds = true

        fullSpreadClipView.clipsToBounds = true
        fullSpreadClipView.backgroundColor = .clear
        addSubview(fullSpreadClipView)

        leftClipView.clipsToBounds = true
        leftClipView.backgroundColor = .clear
        addSubview(leftClipView)

        rightClipView.clipsToBounds = true
        rightClipView.backgroundColor = .clear
        addSubview(rightClipView)

        creaseSeparatorView.isUserInteractionEnabled = false
        creaseSeparatorView.alpha = 0
        addSubview(creaseSeparatorView)

        paperTextureOverlayView.isUserInteractionEnabled = false
        addSubview(paperTextureOverlayView)
    }

    required init?(coder: NSCoder) {
        fatalError("DuoSpreadMountView in DuoPagedReaderViewController.swift is constructed programmatically")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        paperTextureOverlayView.frame = bounds
    }

    func applyTheme() {
        backgroundColor = DuoPagedReaderPreferences.paperColor()
        paperTextureOverlayView.applyThemeAndIntensity()
    }

    func applyGeometry(_ geometry: DuoPagedSpreadGeometry, isBookFolded: Bool, showsSpineLine: Bool = true) {
        fullSpreadClipView.frame = geometry.spreadFrame
        leftClipView.frame = geometry.leftPageFrame
        rightClipView.frame = geometry.rightPageFrame
        let gutterShadowWidth: CGFloat = 1.0 / max(1.0, window?.screen.scale ?? UIScreen.main.scale)
        creaseSeparatorView.frame = CGRect(
            x: geometry.creaseCenterX - gutterShadowWidth * 0.5,
            y: geometry.spreadFrame.minY,
            width: gutterShadowWidth,
            height: geometry.spreadFrame.height
        )
        let isDark = ThemeManager.shared?.effectiveTheme == ThemeStyleDark || ThemeManager.shared?.effectiveTheme == ThemeStyleMedium
        creaseSeparatorView.backgroundColor = isDark
            ? UIColor.white.withAlphaComponent(0.08)
            : UIColor.black.withAlphaComponent(0.07)
        creaseSeparatorView.alpha = (geometry.isSinglePage || isBookFolded || !showsSpineLine) ? 0.0 : 1.0
        paperTextureOverlayView.frame = bounds
        bringSubviewToFront(paperTextureOverlayView)
    }
}

/// Manages pooled live paginated `StoryDetailViewController` instances, continuous 2-up spreads
/// across stories, interactive horizontal/vertical swiping, edge taps, and chrome-free reading.
@objcMembers
final class DuoPagedReaderViewController: UIViewController {
    private final class PooledStoryEntry {
        let controller: StoryDetailViewController
        var storyLocation: Int = -1
        var storyHash: String = ""
        var pageCount: Int = 1
        var wordCount: Int = 0
        var hasMeasuredPages: Bool = false
        var pendingRestoreFraction: CGFloat?

        init(controller: StoryDetailViewController) {
            self.controller = controller
        }
    }

    weak var pagesController: StoryPagesObjCViewController?

    /// Active paged layout mode (`.singlePage` 1-up or `.twoUpSpread` 2-up).
    private(set) var layoutMode: DuoPagedLayoutMode = .twoUpSpread

    /// Number of visible columns per page turn (`1` in 1-up, `2` in 2-up).
    var pagesPerSpread: Int {
        layoutMode == .singlePage ? 1 : 2
    }

    /// Whether the HUD (top/side toolbar + bottom scrubber) is currently faded in.
    private(set) var isHUDVisible: Bool = false

    /// Current active story location in `StoriesCollection` (follows left page by default,
    /// or right page if the user tapped on Story B in a boundary spread).
    private(set) var activeStoryLocation: Int = -1

    /// Current page index within the active story (0-based), preserved across background/orientation transitions.
    var activePageIndexInStory: Int {
        guard let spread = currentSpread else { return 0 }
        return spread.slot(for: focusedSide).pageIndexInStory
    }

    /// Story hash for the currently displayed active 2-up story.
    var activeStoryHash: String? {
        guard activeStoryLocation >= 0 else { return nil }
        return entry(forLocation: activeStoryLocation)?.storyHash
    }

    /// Current active story's 0...1 reading progress fraction (used when handing back to continuous scroll).
    var activeReadingFraction: CGFloat {
        guard let spread = currentSpread else { return 0 }
        let slot = spread.slot(for: focusedSide)
        return slot.readingFraction
    }

    /// Current active pooled `StoryDetailViewController` (used by StoryPages actions like Share/Original/Text).
    var activeStoryController: StoryDetailViewController? {
        guard activeStoryLocation >= 0 else { return nil }
        return entry(forLocation: activeStoryLocation)?.controller
    }

    /// Returns true if `page` is currently mounted on either the left or right half of the visible spread.
    @objc(isVisiblePageController:)
    func isVisiblePageController(_ page: StoryDetailObjCViewController) -> Bool {
        guard let spread = currentSpread,
              let entry = pool.first(where: { $0.controller === page }) else {
            return false
        }
        return spread.visibleStoryLocations.contains(entry.storyLocation)
    }

    // MARK: - Views

    /// Staging host placed behind `paperBackgroundView` so WebKit lays out & measures neighboring stories
    /// at full priority without being visible on screen.
    private let stagingHostView = UIView()
    private let paperBackgroundView = UIView()
    /// Backdrop paper texture revealed only during rubber-band overscroll at feed edges; the live
    /// page texture lives inside `activeSpreadMount` so it stays glued to the text on every turn.
    private let backdropPaperTextureView = DuoPaperTextureOverlayView()
    private let spreadStageContainer = UIView()
    let activeSpreadMount = DuoSpreadMountView()
    private let footerBarView = DuoPagedFooterBarView()
    private let scrubberHUDView = DuoPagedScrubberHUDView()
    private let storySkipPillView = DuoStorySkipPillView()

    // MARK: - State

    /// Buffered live story pool size on iPhone Duo: keeps the visible spread plus 3 stories ahead
    /// (4+ pre-rendered pages ready to go, even across short single-page stories) and 2 stories behind.
    static let storyBufferPoolSize = 7
    private let maxPoolSize = DuoPagedReaderViewController.storyBufferPoolSize
    private var pool: [PooledStoryEntry] = []
    private var currentSpread: DuoBookSpread?
    private var focusedSide: DuoBookSide = .left
    private var geometry = DuoPagedSpreadGeometry.compute(containerSize: .zero, safeAreaInsets: .zero, creaseFrame: nil, showsFooter: true)
    private var lastAppliedLayoutSize: CGSize = .zero
    private var lastCreaseFrame: CGRect?
    private var isBookFolded: Bool = false
    /// Remembers Duo's vertical side rail width so both left and right outer margins stay
    /// symmetrically clear of the side actions with zero reflow when the rail hides or fades in.
    private var rememberedVerticalRailInset: CGFloat = 64
    private var selectionFadeCoverView: UIView?
    private var pendingSelectionFadeLocation: Int?
    private var selectionFadeGeneration: UInt = 0

    // MARK: - Interactive Transition State

    private var pagePanGesture: UIPanGestureRecognizer!
    private var marginTapGesture: UITapGestureRecognizer!
    private var edgeSkipLongPressGesture: UILongPressGestureRecognizer!
    private var touchExcursionRecognizer: DuoTouchExcursionRecognizer!
    private struct CachedSpreadSnapshot {
        let spread: DuoBookSpread
        let geometry: DuoPagedSpreadGeometry
        let appearanceSignature: String
        let image: UIImage
        let timestamp: CFTimeInterval
    }

    private var outgoingSnapshotView: UIView?
    private var turnTransitionView: DuoPagedTurnTransitionView?
    private var outgoingSpreadImage: UIImage?
    private var pendingInteractiveIncomingImage: UIImage?
    private var cachedSpreadSnapshot: CachedSpreadSnapshot?
    private var activeInteractiveTurnStyle: DuoPagedTurnAnimation = .swipe
    private var activeGrabCrossFraction: CGFloat = 0.5
    private var transitionTargetSpread: DuoBookSpread?
    private var transitionDirection: Int = 0 // +1 = forward, -1 = backward
    private var isAnimatingTurn: Bool = false
    private var activeTurnAnimator: UIViewPropertyAnimator?
    private var didSlideToastDuringTurn: Bool = false
    private var mountCompletionGeneration: UInt = 0
    private var lastPanEndedTimestamp: TimeInterval = 0
    /// Monotonically incremented whenever a page pan begins/ends, a finger travels > 10pt,
    /// or an edge long-press begins, invalidating any in-flight async JS story tap.
    private(set) var panGeneration: UInt = 0

    // MARK: - Story-Skip Gesture State (Edge Hold & Deep-Pull Detent)

    private var isEdgeHoldSkipActive: Bool = false
    private var edgeHoldDirection: Int = 0
    private var edgeHoldTargetLocation: Int?
    private var edgeHoldConfirmed: Bool = false
    private var deepPullStorySkipEngaged: Bool = false
    private var deepPullNormalTargetSpread: DuoBookSpread?
    private var deepPullTargetStoryLocation: Int?
    private let skipDetentFeedback = UIImpactFeedbackGenerator(style: .medium)
    private let skipCancelFeedback = UIImpactFeedbackGenerator(style: .light)

    /// Exposed to `StoryDetailObjCViewController.m` so WebView single-taps require Duo page pans to fail.
    var pagePanGestureRecognizer: UIPanGestureRecognizer? {
        pagePanGesture
    }

    /// True while a page turn, edge-hold skip, or interactive drag is active or just ended/cancelled,
    /// preventing cancelled swipes or edge holds from also firing a tap page turn.
    var shouldSuppressStoryTap: Bool {
        if isAnimatingTurn || isEdgeHoldSkipActive || outgoingSnapshotView != nil || turnTransitionView != nil {
            return true
        }
        if let pan = pagePanGesture,
           pan.state == .began || pan.state == .changed || pan.state == .ended {
            return true
        }
        if let edgeHold = edgeSkipLongPressGesture,
           edgeHold.state == .began || edgeHold.state == .changed || edgeHold.state == .ended {
            return true
        }
        let now = CACurrentMediaTime()
        if (now - lastPanEndedTimestamp) < 0.25 {
            return true
        }
        if let tracker = touchExcursionRecognizer,
           tracker.hadDragExcursionRecently(within: 0.25, now: now) {
            return true
        }
        return false
    }

    /// Returns true when `point` falls inside the bottom Home Indicator exclusion zone.
    func isInBottomHomeIndicatorZone(_ point: CGPoint, in targetView: UIView? = nil) -> Bool {
        // DuoPagedReaderViewController.swift checks touch Y against the view's bottom Home Bar clearance.
        guard isViewLoaded, let rootView = view else { return false }
        let hostView = targetView ?? rootView
        let checkY: CGFloat
        let containerHeight: CGFloat
        if hostView === rootView || !hostView.isDescendant(of: rootView) {
            checkY = point.y
            containerHeight = hostView.bounds.height
        } else {
            checkY = rootView.convert(point, from: hostView).y
            containerHeight = rootView.bounds.height
        }
        return DuoPagedHomeIndicatorDecision.isInBottomHomeIndicatorZone(
            pointY: checkY,
            containerHeight: containerHeight,
            bottomSafeAreaInset: rootView.safeAreaInsets.bottom
        )
    }

    /// Returns true when `pointInWebView` falls inside the left or right 16% page-turn edge zone
    /// while edge-tap page turning is enabled, allowing `StoryDetailObjCViewController.m` to skip
    /// UIKit's ~350ms double-tap timeout on edge taps while keeping double-tap in the center 68%.
    @objc(isInEdgeTapZoneAtPoint:from:)
    func isInEdgeTapZone(at pointInWebView: CGPoint, from page: StoryDetailViewController) -> Bool {
        guard DuoPagedReaderPreferences.isEdgeTapEnabled(),
              view.bounds.width > 0,
              let webView = page.webView else {
            return false
        }
        let pointInSelf = view.convert(pointInWebView, from: webView)
        if !footerBarView.isHidden, footerBarView.hitTest(pointInSelf, with: nil) != nil {
            return false
        }
        if isHUDVisible, scrubberHUDView.hitTest(pointInSelf, with: nil) != nil {
            return false
        }
        return DuoPagedSkipDecision.isPointInEdgeZone(xRatio: pointInSelf.x / view.bounds.width)
    }

    var isStorySkipPillVisibleForTesting: Bool {
        storySkipPillView.isShowing
    }

    var lastCapturedOutgoingSpreadImageForTesting: UIImage?
    var lastCapturedIncomingSpreadImageForTesting: UIImage?

    var preloadedStoryLocationsForTesting: [Int] {
        pool.map(\.storyLocation).filter { $0 >= 0 }.sorted()
    }

    @objc(isAlreadyShowingStoryAtLocation:)
    func isAlreadyShowingStory(atLocation location: Int) -> Bool {
        currentSpread != nil && activeStoryLocation == location
    }

    func noteSimulatedCancelledPanEndForTesting() {
        panGeneration &+= 1
        lastPanEndedTimestamp = CACurrentMediaTime()
    }

    func noteSimulatedTouchDragExcursionForTesting() {
        touchExcursionRecognizer?.noteSimulatedDragExcursion()
    }

    // MARK: - Helpers

    private var appDelegate: NewsBlurAppDelegate? {
        NewsBlurAppDelegate.shared()
    }

    private var isHorizontal: Bool {
        // DuoPagedReaderViewController.swift keeps inline Grid/Magazine/List cards horizontal so
        // vertical drags continue scrolling the outer feed grid cleanly.
        if pagesController?.isInlineGridStoryPager == true {
            return true
        }
        return pagesController?.isHorizontal ?? true
    }

    private var totalStories: Int {
        Int(appDelegate?.storiesCollection?.storyLocationsCount ?? 0)
    }

    // MARK: - Lifecycle

    override var preferredScreenEdgesDeferringSystemGestures: UIRectEdge {
        []
    }

    override var prefersHomeIndicatorAutoHidden: Bool {
        false
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.accessibilityIdentifier = "duo-paged-reader-view"
        view.clipsToBounds = true

        stagingHostView.isUserInteractionEnabled = false
        stagingHostView.accessibilityElementsHidden = true
        stagingHostView.clipsToBounds = true
        view.addSubview(stagingHostView)

        paperBackgroundView.isOpaque = true
        paperBackgroundView.isUserInteractionEnabled = false
        view.addSubview(paperBackgroundView)

        backdropPaperTextureView.isUserInteractionEnabled = false
        paperBackgroundView.addSubview(backdropPaperTextureView)

        spreadStageContainer.backgroundColor = .clear
        spreadStageContainer.clipsToBounds = true
        view.addSubview(spreadStageContainer)

        spreadStageContainer.addSubview(activeSpreadMount)

        footerBarView.onCycleSide = { [weak self] side in
            guard let self else { return }
            if side == .left {
                DuoPagedReaderPreferences.cycleLeftFooter()
            } else {
                DuoPagedReaderPreferences.cycleRightFooter()
            }
            self.refreshFooters()
        }
        footerBarView.onSelectMetric = { [weak self] side, metric in
            guard let self else { return }
            if side == .left {
                DuoPagedReaderPreferences.setLeftFooterMetric(metric)
            } else {
                DuoPagedReaderPreferences.setRightFooterMetric(metric)
            }
            self.refreshFooters()
        }
        footerBarView.onToggleFooterEnabled = { [weak self] enabled in
            DuoPagedReaderPreferences.setFooterEnabled(enabled)
            self?.relayoutForGeometryChange(forceRepaginate: true)
        }
        view.addSubview(footerBarView)

        scrubberHUDView.alpha = 0
        scrubberHUDView.isHidden = true
        scrubberHUDView.onScrubSpread = { [weak self] spreadIdx in
            self?.scrubActiveStory(toSpreadIndex: spreadIdx)
        }
        scrubberHUDView.onJumpBack = { [weak self] originIdx in
            self?.scrubActiveStory(toSpreadIndex: originIdx)
        }
        scrubberHUDView.onPreviousStory = { [weak self] in
            self?.jumpToPreviousStory()
        }
        scrubberHUDView.onNextStory = { [weak self] in
            self?.jumpToNextStory()
        }
        view.addSubview(scrubberHUDView)
        view.addSubview(storySkipPillView)

        pagePanGesture = UIPanGestureRecognizer(target: self, action: #selector(handlePagePan(_:)))
        pagePanGesture.maximumNumberOfTouches = 1
        pagePanGesture.delegate = self
        spreadStageContainer.addGestureRecognizer(pagePanGesture)

        edgeSkipLongPressGesture = UILongPressGestureRecognizer(target: self, action: #selector(handleEdgeSkipLongPress(_:)))
        edgeSkipLongPressGesture.minimumPressDuration = 0.35
        edgeSkipLongPressGesture.allowableMovement = 14
        edgeSkipLongPressGesture.cancelsTouchesInView = true
        edgeSkipLongPressGesture.delegate = self
        spreadStageContainer.addGestureRecognizer(edgeSkipLongPressGesture)

        touchExcursionRecognizer = DuoTouchExcursionRecognizer(target: nil, action: nil)
        touchExcursionRecognizer.delegate = self
        touchExcursionRecognizer.onExcursionDetected = { [weak self] in
            self?.panGeneration &+= 1
        }
        spreadStageContainer.addGestureRecognizer(touchExcursionRecognizer)

        marginTapGesture = UITapGestureRecognizer(target: self, action: #selector(handleMarginTap(_:)))
        marginTapGesture.numberOfTapsRequired = 1
        marginTapGesture.delegate = self
        marginTapGesture.require(toFail: pagePanGesture)
        spreadStageContainer.addGestureRecognizer(marginTapGesture)

        NotificationCenter.default.addObserver(
            self,
            selector: #selector(preferencesDidChange(_:)),
            name: DuoPagedReaderPreferences.didChangeNotification,
            object: nil
        )

        applyTheme()
    }

    deinit {
        NotificationCenter.default.removeObserver(self)
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        let bounds = view.bounds
        guard bounds.width > 0, bounds.height > 0 else { return }

        // DuoPagedReaderViewController.swift lays out its static hosts without implicit animation
        // so opening from the Story Titles overlay never animates frames from (0, 0) / top-center.
        UIView.performWithoutAnimation {
            stagingHostView.frame = bounds
            paperBackgroundView.frame = bounds
            backdropPaperTextureView.frame = bounds
            spreadStageContainer.frame = bounds
            footerBarView.frame = bounds
            scrubberHUDView.frame = bounds
            storySkipPillView.frame = bounds

            if !isAnimatingTurn && outgoingSnapshotView == nil && turnTransitionView == nil {
                activeSpreadMount.frame = bounds
            }

            relayoutForGeometryChange(forceRepaginate: false)
        }
    }

    // MARK: - Activation & External Navigation

    /// Opens a story tapped from the Story Titles list already positioned at full-screen 2-up geometry,
    /// performing a clean in-place crossfade once the destination spread is ready instead of any
    /// corner or top-center frame expansion.
    @objc(openStoryFromSelectionAtLocation:animated:)
    func openStoryFromSelection(atLocation location: Int, animated: Bool) {
        loadViewIfNeeded()
        guard totalStories > 0, location >= 0, location < totalStories else { return }

        let shouldFade = animated && !ReaderMotion.reduceMotion
        let hadVisibleSpread = currentSpread != nil && !activeSpreadMount.isHidden && activeSpreadMount.alpha > 0.01
        // DuoPagedReaderViewController.swift only snapshots the outgoing spread when it actually has
        // measured pages so an unpainted or unmeasured sheet is never frozen as the crossfade cover.
        let hadMeasuredVisibleSpread = hadVisibleSpread &&
            (currentSpread.flatMap { entry(forLocation: $0.left.storyLocation)?.hasMeasuredPages } == true)
        var cover: UIView?
        if shouldFade, hadMeasuredVisibleSpread,
           let snapshot = activeSpreadMount.snapshotView(afterScreenUpdates: false) {
            snapshot.frame = spreadStageContainer.bounds
            snapshot.backgroundColor = Self.currentPaperColor()
            snapshot.isUserInteractionEnabled = false
            cover = snapshot
        }

        openStory(atLocation: location, restoreFraction: 0, hideHUD: true)

        guard shouldFade else { return }

        selectionFadeGeneration &+= 1
        let token = selectionFadeGeneration
        if let cover {
            spreadStageContainer.insertSubview(cover, aboveSubview: activeSpreadMount)
            selectionFadeCoverView = cover
        }

        let targetEntry = entry(forLocation: location)
        if targetEntry?.hasMeasuredPages == true {
            UIView.performWithoutAnimation {
                activeSpreadMount.alpha = 0
            }
            revealSelectionSpread(token: token)
        } else {
            // Keep the already-positioned spread hidden over the themed paper ground until WebKit
            // finishes laying out both columns (with a safety timeout long enough for cold font warmup),
            // then fade cleanly in place.
            pendingSelectionFadeLocation = location
            UIView.performWithoutAnimation {
                activeSpreadMount.alpha = 0
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.50) { [weak self] in
                guard let self, self.selectionFadeGeneration == token,
                      self.pendingSelectionFadeLocation != nil else { return }
                self.pendingSelectionFadeLocation = nil
                self.revealSelectionSpread(token: token)
            }
        }
    }

    private func revealSelectionSpread(token: UInt) {
        guard selectionFadeGeneration == token else { return }
        let cover = selectionFadeCoverView
        UIView.animate(
            withDuration: 0.20,
            delay: 0,
            options: [.beginFromCurrentState, .curveEaseOut, .allowUserInteraction]
        ) {
            self.activeSpreadMount.alpha = 1
            cover?.alpha = 0
        } completion: { [weak self, weak cover] _ in
            cover?.removeFromSuperview()
            if self?.selectionFadeCoverView === cover {
                self?.selectionFadeCoverView = nil
            }
        }
    }

    private func cancelSelectionFade() {
        selectionFadeGeneration &+= 1
        pendingSelectionFadeLocation = nil
        selectionFadeCoverView?.removeFromSuperview()
        selectionFadeCoverView = nil
        activeSpreadMount.layer.removeAllAnimations()
        activeSpreadMount.alpha = 1
    }

    /// Switches cleanly between 1-up (`.singlePage`) and 2-up (`.twoUpSpread`) while preserving the
    /// reader's exact active story and reading progress fraction.
    @objc(applyLayoutMode:)
    func applyLayoutMode(_ mode: DuoPagedLayoutMode) {
        guard mode.isEnabled, mode != layoutMode else { return }
        let savedSlot = currentSpread?.slot(for: focusedSide)
        let savedLocation = savedSlot?.storyLocation ?? activeStoryLocation
        let savedFraction = savedSlot?.readingFraction ?? 0

        cancelActiveTurnIfNeeded()
        cachedSpreadSnapshot = nil
        layoutMode = mode
        guard isViewLoaded else { return }

        recomputeGeometry()
        for entry in pool where entry.storyLocation >= 0 {
            entry.hasMeasuredPages = false
            entry.pendingRestoreFraction = (entry.storyLocation == savedLocation && savedFraction > 0.01)
                ? savedFraction
                : nil
            applyPaginationMetrics(to: entry.controller)
        }

        if savedLocation >= 0, savedLocation < totalStories,
           let anchored = DuoBookStreamModel.spreadAnchored(
                atStoryLocation: savedLocation,
                pageIndex: savedSlot?.pageIndexInStory ?? 0,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
           ) {
            focusedSide = .left
            currentSpread = anchored
            if let right = anchored.right, right.storyLocation != savedLocation {
                _ = ensureEntryLoaded(forLocation: right.storyLocation)
            }
            mountCurrentSpread()
            syncActiveStoryAndMarkRead(fromUserInteraction: false)
            preloadNeighborsAroundCurrentSpread()
            refreshFooters()
            refreshScrubber(resetOrigin: true)
        } else {
            refreshFooters()
        }
    }

    /// Opens or jumps to `storyLocation` in paged mode, optionally restoring a 0...1 continuous-scroll fraction.
    func openStory(atLocation location: Int, restoreFraction: CGFloat = 0, hideHUD: Bool = true) {
        loadViewIfNeeded()
        guard totalStories > 0, location >= 0, location < totalStories else { return }

        cancelActiveTurnIfNeeded()
        cachedSpreadSnapshot = nil
        recomputeGeometry()

        let existingEntry = entry(forLocation: location)
        let spread: DuoBookSpread?
        if let existingEntry, existingEntry.hasMeasuredPages {
            spread = DuoBookStreamModel.spreadForScrollFraction(
                restoreFraction,
                storyLocation: location,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
        } else {
            spread = DuoBookStreamModel.spreadAnchored(
                atStoryLocation: location,
                pageIndex: 0,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
        }

        guard let spread else { return }
        focusedSide = .left
        currentSpread = spread

        let targetEntry = ensureEntryLoaded(forLocation: location)
        if restoreFraction > 0.01 && !targetEntry.hasMeasuredPages {
            targetEntry.pendingRestoreFraction = restoreFraction
        } else {
            targetEntry.pendingRestoreFraction = nil
        }

        if let right = spread.right, right.storyLocation != location {
            _ = ensureEntryLoaded(forLocation: right.storyLocation)
        }

        mountCurrentSpread()
        syncActiveStoryAndMarkRead(fromUserInteraction: false)
        preloadNeighborsAroundCurrentSpread()
        refreshFooters()
        refreshScrubber(resetOrigin: true)

        if hideHUD {
            setHUDVisible(false, animated: false)
        }
    }

    /// Navigates to `storyLocation` using the same smooth slide turn animation as swiping when `animated`
    /// is true and a spread is already visible (used by Duo sidebar arrows, scrubber arrows, and keyboard shortcuts).
    @objc(navigateToStoryAtLocation:animated:hideHUD:)
    func navigateToStory(atLocation location: Int, animated: Bool, hideHUD: Bool) {
        loadViewIfNeeded()
        guard totalStories > 0, location >= 0, location < totalStories else { return }

        guard animated,
              !ReaderMotion.reduceMotion,
              currentSpread != nil,
              activeStoryLocation >= 0,
              location != activeStoryLocation else {
            openStory(atLocation: location, restoreFraction: 0, hideHUD: hideHUD)
            return
        }

        cancelActiveTurnIfNeeded()
        recomputeGeometry()
        _ = ensureEntryLoaded(forLocation: location)

        guard let target = DuoBookStreamModel.spreadAnchored(
            atStoryLocation: location,
            pageIndex: 0,
            pagesPerSpread: pagesPerSpread,
            totalStories: totalStories,
            pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
        ) else {
            openStory(atLocation: location, restoreFraction: 0, hideHUD: hideHUD)
            return
        }

        if hideHUD && isHUDVisible {
            setHUDVisible(false, animated: true)
        }
        let forward = location > activeStoryLocation
        performAnimatedTurn(to: target, forward: forward, animated: true)
    }

    /// Updates crease geometry from `DetailViewController`'s `DuoFoldPostureObserver`.
    func updateFoldState(creaseFrame: CGRect?, isBookFolded: Bool) {
        let changed = self.isBookFolded != isBookFolded || !Self.rectApproxEqual(lastCreaseFrame, creaseFrame)
        self.lastCreaseFrame = creaseFrame
        self.isBookFolded = isBookFolded
        guard changed, isViewLoaded else { return }
        relayoutForGeometryChange(forceRepaginate: false)
    }

    /// Restores an exact `(storyLocation, pageIndex)` spread (e.g. after returning from another app or
    /// a transient portrait/compact snapshot) without resetting back to Page 1.
    @objc(restoreStoryAtLocation:pageIndex:fallbackFraction:hideHUD:)
    func restoreStory(atLocation location: Int,
                      pageIndex: Int,
                      fallbackFraction: CGFloat,
                      hideHUD: Bool) {
        loadViewIfNeeded()
        guard totalStories > 0, location >= 0, location < totalStories else { return }

        cancelActiveTurnIfNeeded()
        cachedSpreadSnapshot = nil
        recomputeGeometry()

        let existingEntry = entry(forLocation: location)
        if let current = currentSpread,
           current.slot(for: focusedSide).storyLocation == location,
           current.slot(for: focusedSide).pageIndexInStory == pageIndex,
           existingEntry?.hasMeasuredPages == true {
            mountCurrentSpread()
            syncActiveStoryAndMarkRead(fromUserInteraction: false)
            refreshFooters()
            refreshScrubber(resetOrigin: true)
            if hideHUD { setHUDVisible(false, animated: false) }
            return
        }

        if let existingEntry, existingEntry.hasMeasuredPages,
           let anchored = DuoBookStreamModel.spreadAnchored(
                atStoryLocation: location,
                pageIndex: min(max(0, pageIndex), max(0, existingEntry.pageCount - 1)),
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
           ) {
            focusedSide = .left
            currentSpread = anchored
            existingEntry.pendingRestoreFraction = nil
            mountCurrentSpread()
            syncActiveStoryAndMarkRead(fromUserInteraction: false)
            preloadNeighborsAroundCurrentSpread()
            refreshFooters()
            refreshScrubber(resetOrigin: true)
            if hideHUD { setHUDVisible(false, animated: false) }
            return
        }

        openStory(atLocation: location, restoreFraction: fallbackFraction, hideHUD: hideHUD)
    }

    /// Reasserts 2-up spread geometry, locked WKWebView scroll views, and chrome state after returning
    /// from another app or recovering from background transitions.
    @objc func reassertActiveSpreadLayout() {
        guard isViewLoaded, !view.isHidden else { return }
        cancelActiveTurnIfNeeded()
        cachedSpreadSnapshot = nil
        recomputeGeometry()
        for entry in pool where entry.storyLocation >= 0 {
            resetWebViewScrollOrigin(entry.controller)
            applyPaginationMetrics(to: entry.controller)
        }
        if currentSpread != nil {
            mountCurrentSpread()
            refreshFooters()
            refreshScrubber(resetOrigin: false)
        }
        setHUDVisible(isHUDVisible, animated: false)
    }

    /// Releases HUD chrome override and cleans up transient animation views when leaving 2-up paged mode.
    func deactivateAndRestoreChrome() {
        cancelActiveTurnIfNeeded()
        setHUDVisible(true, animated: false)
    }

    /// Resets all pooled pages when the feed/folder changes.
    func resetAllPages() {
        cancelActiveTurnIfNeeded()
        cachedSpreadSnapshot = nil
        currentSpread = nil
        activeStoryLocation = -1
        focusedSide = .left
        for entry in pool {
            entry.storyLocation = -1
            entry.storyHash = ""
            entry.pageCount = 1
            entry.wordCount = 0
            entry.hasMeasuredPages = false
            entry.pendingRestoreFraction = nil
            entry.controller.activeStory = nil
            entry.controller.clearStory()
            entry.controller.hideStory()
            entry.controller.pageIndex = -2
            entry.controller.view.removeFromSuperview()
        }
        refreshFooters()
    }

    /// Synchronizes pooled stories after `StoriesCollection` adds or re-indexes stories (e.g. next API page loaded).
    func handleStoryListUpdated() {
        guard let spread = currentSpread, totalStories > 0 else { return }
        // Re-resolve each pooled story's location by hash so indices never drift after realtime inserts.
        for entry in pool where !entry.storyHash.isEmpty {
            let newLoc = Int(appDelegate?.storiesCollection?.location(ofStoryId: entry.storyHash) ?? -1)
            if newLoc >= 0 {
                entry.storyLocation = newLoc
                entry.controller.pageIndex = newLoc
            }
        }
        if let leftEntry = entry(forLocation: spread.left.storyLocation) {
            let updated = DuoBookStreamModel.reconcile(
                current: spread,
                updatedStoryLocation: leftEntry.storyLocation,
                previousPageCount: spread.left.totalPagesInStory,
                newPageCount: leftEntry.pageCount,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
            if updated != spread {
                currentSpread = updated
                mountCurrentSpread()
            }
        }
        preloadNeighborsAroundCurrentSpread()
        refreshFooters()
        refreshScrubber(resetOrigin: false)
    }

    /// Called by `StoryPagesObjCViewController` so UIKit's native leading-edge overlay gesture wins before our page pan.
    func requireFailure(of nativeEdgeGesture: UIGestureRecognizer) {
        loadViewIfNeeded()
        pagePanGesture.require(toFail: nativeEdgeGesture)
    }

    // MARK: - Story Actions & Live Style Updates

    private func applyPaperBackground(to controller: StoryDetailViewController) {
        // DuoPagedReaderViewController.swift keeps every pooled story view and its WKWebView backing
        // surfaces synced to the active paper color so pre-paint frames never flash white.
        let paper = Self.currentPaperColor()
        controller.view.backgroundColor = paper
        if let webView = controller.webView {
            webView.isOpaque = false
            webView.backgroundColor = paper
            webView.scrollView.backgroundColor = paper
            if #available(iOS 15.0, *) {
                webView.underPageBackgroundColor = paper
            }
        }
    }

    func applyTheme() {
        cachedSpreadSnapshot = nil
        let paper = Self.currentPaperColor()
        view.backgroundColor = paper
        paperBackgroundView.backgroundColor = paper
        backdropPaperTextureView.applyThemeAndIntensity()
        activeSpreadMount.applyTheme()
        footerBarView.applyTheme()
        scrubberHUDView.applyTheme()
        storySkipPillView.applyTheme()
        activeSpreadMount.applyGeometry(geometry, isBookFolded: isBookFolded, showsSpineLine: DuoPagedReaderPreferences.showsSpineLine())
        for entry in pool {
            entry.controller.updateStoryTheme()
            applyPaperBackground(to: entry.controller)
        }
    }

    func updateStoriesDirection() {
        for entry in pool {
            entry.controller.updateStoryDirection()
        }
        remeasureAllPooledPages()
    }

    func setFontStyle(_ fontStyle: String) {
        cachedSpreadSnapshot = nil
        for entry in pool {
            entry.controller.setFontStyle(fontStyle)
            resetWebViewScrollOrigin(entry.controller)
        }
        remeasureAllPooledPages()
    }

    func changeFontSize(_ fontSize: String) {
        cachedSpreadSnapshot = nil
        for entry in pool {
            entry.controller.changeFontSize(fontSize)
            resetWebViewScrollOrigin(entry.controller)
        }
        remeasureAllPooledPages()
    }

    func changeLineSpacing(_ lineSpacing: String) {
        cachedSpreadSnapshot = nil
        for entry in pool {
            entry.controller.changeLineSpacing(lineSpacing)
            resetWebViewScrollOrigin(entry.controller)
        }
        remeasureAllPooledPages()
    }

    func applyReaderAppearance() {
        cachedSpreadSnapshot = nil
        let script = "\(ReaderAppearance.storyBodyClassScript) if (typeof newsblurMarkLeadImage === 'function') { newsblurMarkLeadImage(); } window.scrollTo(0, 0); if (document.documentElement) { document.documentElement.scrollTop = 0; } if (document.body) { document.body.scrollTop = 0; } if (typeof newsblurScheduleDuoPaginationMeasure === 'function') { newsblurScheduleDuoPaginationMeasure(40); setTimeout(function() { window.scrollTo(0, 0); newsblurMeasureDuoPages(); }, 220); }"
        for entry in pool {
            resetWebViewScrollOrigin(entry.controller)
            entry.controller.webView?.evaluateJavaScript(script, completionHandler: nil)
        }
    }

    private func resetWebViewScrollOrigin(_ controller: StoryDetailViewController) {
        guard let scrollView = controller.webView?.scrollView else { return }
        scrollView.isScrollEnabled = false
        if scrollView.contentInset != .zero {
            scrollView.contentInset = .zero
        }
        if scrollView.contentOffset != .zero {
            scrollView.setContentOffset(.zero, animated: false)
        }
    }

    func refreshHeaders() {
        cachedSpreadSnapshot = nil
        for entry in pool where !entry.storyHash.isEmpty {
            let idx = Int(appDelegate?.storiesCollection?.index(ofStoryId: entry.storyHash) ?? -1)
            if idx >= 0 {
                entry.controller.setActiveStoryAt(idx)
                entry.controller.refreshHeader()
                entry.controller.refreshSideOptions()
            }
        }
        refreshFooters()
    }

    @objc func refreshSideOptionsAndRemeasure() {
        cachedSpreadSnapshot = nil
        for entry in pool where !entry.storyHash.isEmpty {
            entry.controller.refreshSideOptions()
        }
        remeasureAllPooledPages()
    }

    func toggleTextViewForActiveStory() {
        cachedSpreadSnapshot = nil
        for entry in pool where entry.storyLocation >= 0 {
            entry.hasMeasuredPages = false
            entry.controller.showTextOrStoryView()
        }
    }

    func changedScrollOrientation() {
        cancelActiveTurnIfNeeded()
        refreshScrubber(resetOrigin: false)
    }

    // MARK: - Keyboard & Programmatic Page Turns

    func turnToNextSpread(animated: Bool = true) {
        guard !isAnimatingTurn, let current = currentSpread else { return }
        guard let next = DuoBookStreamModel.nextSpread(
            from: current,
            pagesPerSpread: pagesPerSpread,
            totalStories: totalStories,
            pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
        ) else {
            bounceAtBoundary(forward: true)
            return
        }
        if isHUDVisible {
            setHUDVisible(false, animated: true)
        }
        performAnimatedTurn(to: next, forward: true, animated: animated)
    }

    func turnToPreviousSpread(animated: Bool = true) {
        guard !isAnimatingTurn, let current = currentSpread else { return }
        guard let prev = DuoBookStreamModel.previousSpread(
            from: current,
            pagesPerSpread: pagesPerSpread,
            totalStories: totalStories,
            pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
        ) else {
            bounceAtBoundary(forward: false)
            return
        }
        if isHUDVisible {
            setHUDVisible(false, animated: true)
        }
        performAnimatedTurn(to: prev, forward: false, animated: animated)
    }

    func jumpToNextStory() {
        guard activeStoryLocation >= 0 else { return }
        let nextLoc = activeStoryLocation + 1
        guard nextLoc < totalStories else {
            bounceAtBoundary(forward: true)
            return
        }
        navigateToStory(atLocation: nextLoc, animated: true, hideHUD: false)
    }

    func jumpToPreviousStory() {
        guard activeStoryLocation > 0 else {
            bounceAtBoundary(forward: false)
            return
        }
        navigateToStory(atLocation: activeStoryLocation - 1, animated: true, hideHUD: false)
    }

    // MARK: - Tap Routing from StoryDetailObjCViewController

    /// Called on any touch inside a pooled story's `WKWebView` so tapping Story B on a boundary spread
    /// promotes Story B to be the active story (for Save/Share/Text/Listen/Story Titles highlight).
    func noteInteraction(in page: StoryDetailViewController) {
        cachedSpreadSnapshot = nil
        guard let spread = currentSpread, spread.isCrossStoryBoundary, let right = spread.right else { return }
        let side: DuoBookSide
        if let entry = pool.first(where: { $0.controller === page }) {
            if entry.storyLocation == right.storyLocation {
                side = .right
            } else if entry.storyLocation == spread.left.storyLocation {
                side = .left
            } else {
                return
            }
        } else {
            return
        }
        if focusedSide != side {
            focusedSide = side
            syncActiveStoryAndMarkRead(fromUserInteraction: true)
            refreshFooters()
            refreshScrubber(resetOrigin: true)
        }
    }

    /// Called from `StoryDetailObjCViewController.continueTapAtPoint:` after links, images, highlights,
    /// and Listen paragraph taps have been ruled out.
    func handleBlankTap(at pointInWebView: CGPoint, from page: StoryDetailViewController) {
        guard let webView = page.webView else { return }
        let pointInSelf = view.convert(pointInWebView, from: webView)
        handleTapAction(at: pointInSelf)
    }

    @objc private func handleMarginTap(_ gesture: UITapGestureRecognizer) {
        guard gesture.state == .ended, !shouldSuppressStoryTap else { return }
        let pointInSelf = gesture.location(in: view)
        handleTapAction(at: pointInSelf)
    }

    private func handleTapAction(at pointInSelf: CGPoint) {
        guard view.bounds.width > 0 else { return }

        // Ignore stray taps while a turn animation is running or right after a pan/drag ended or cancelled.
        if shouldSuppressStoryTap {
            return
        }

        // Ignore taps inside the footer or scrubber overlay bars (those own their own actions).
        if !footerBarView.isHidden, footerBarView.hitTest(pointInSelf, with: nil) != nil {
            return
        }
        if isHUDVisible, scrubberHUDView.hitTest(pointInSelf, with: nil) != nil {
            return
        }

        let xRatio = pointInSelf.x / view.bounds.width
        let rightToLeft = NBLocalization.isRightToLeft
        let edgeTapEnabled = DuoPagedReaderPreferences.isEdgeTapEnabled()

        if edgeTapEnabled, let dir = DuoPagedSkipDecision.edgeDirection(xRatio: xRatio, rightToLeft: rightToLeft) {
            if dir > 0 {
                turnToNextSpread(animated: true)
            } else {
                turnToPreviousSpread(animated: true)
            }
        } else {
            setHUDVisible(!isHUDVisible, animated: true)
        }
    }

    // MARK: - Edge Long-Press Story Skip (~0.35s Hold -> Preview Pill -> Lift to Jump)

    @objc private func handleEdgeSkipLongPress(_ gesture: UILongPressGestureRecognizer) {
        guard let spread = currentSpread, view.bounds.width > 0 else { return }
        let location = gesture.location(in: view)
        let xRatio = location.x / view.bounds.width
        let rightToLeft = NBLocalization.isRightToLeft

        switch gesture.state {
        case .began:
            guard let dir = DuoPagedSkipDecision.edgeDirection(xRatio: xRatio, rightToLeft: rightToLeft) else {
                gesture.isEnabled = false
                gesture.isEnabled = true
                return
            }
            isEdgeHoldSkipActive = true
            panGeneration &+= 1
            if isHUDVisible {
                setHUDVisible(false, animated: true)
            }
            edgeHoldDirection = dir
            let targetLoc = DuoPagedSkipDecision.targetStoryLocation(
                from: spread,
                direction: dir,
                totalStories: totalStories
            )
            edgeHoldTargetLocation = targetLoc
            edgeHoldConfirmed = (targetLoc != nil)
            // Pre-warm the skip destination (and its immediate neighbor in case it's a 1-page story)
            // while the user reads the preview pill so release has both pages ready with zero flash.
            if let targetLoc {
                _ = ensureEntryLoaded(forLocation: targetLoc)
                if targetLoc + 1 < totalStories {
                    _ = ensureEntryLoaded(forLocation: targetLoc + 1)
                }
            }
            skipDetentFeedback.prepare()
            skipDetentFeedback.impactOccurred()
            showStorySkipPreviewPill(direction: dir, targetLocation: targetLoc, cancelled: false)

        case .changed:
            guard isEdgeHoldSkipActive else { return }
            guard let targetLoc = edgeHoldTargetLocation else { return }
            let stillInEdge = DuoPagedSkipDecision.isPointInEdgeHoldConfirmationZone(
                xRatio: xRatio,
                direction: edgeHoldDirection,
                rightToLeft: rightToLeft
            )
            if stillInEdge != edgeHoldConfirmed {
                edgeHoldConfirmed = stillInEdge
                if stillInEdge {
                    skipDetentFeedback.impactOccurred(intensity: 0.75)
                } else {
                    skipCancelFeedback.impactOccurred(intensity: 0.45)
                }
                showStorySkipPreviewPill(direction: edgeHoldDirection, targetLocation: targetLoc, cancelled: !stillInEdge)
            }

        case .ended:
            let shouldJump = isEdgeHoldSkipActive && edgeHoldConfirmed
            let targetLoc = edgeHoldTargetLocation
            let dir = edgeHoldDirection
            clearEdgeHoldSkipState()
            panGeneration &+= 1
            lastPanEndedTimestamp = CACurrentMediaTime()
            if shouldJump, let targetLoc {
                navigateToStory(atLocation: targetLoc, animated: true, hideHUD: true)
            } else if targetLoc == nil, dir != 0 {
                bounceAtBoundary(forward: dir > 0)
            }

        case .cancelled, .failed:
            clearEdgeHoldSkipState()
            panGeneration &+= 1
            lastPanEndedTimestamp = CACurrentMediaTime()

        default:
            break
        }
    }

    private func clearEdgeHoldSkipState() {
        isEdgeHoldSkipActive = false
        edgeHoldDirection = 0
        edgeHoldTargetLocation = nil
        edgeHoldConfirmed = false
        storySkipPillView.hide(animated: true)
    }

    private func showStorySkipPreviewPill(direction: Int, targetLocation: Int?, cancelled: Bool) {
        let forward = direction > 0
        if cancelled {
            storySkipPillView.show(
                eyebrow: NBLocalization.text("Release to cancel"),
                storyTitle: targetLocation.map { storyPreviewTitle(forLocation: $0) } ?? "",
                forward: forward,
                cancelled: true,
                atBoundary: false
            )
            return
        }
        guard let targetLocation else {
            storySkipPillView.show(
                eyebrow: forward ? NBLocalization.text("End of feed") : NBLocalization.text("First story"),
                storyTitle: "",
                forward: forward,
                cancelled: false,
                atBoundary: true
            )
            return
        }
        let eyebrow = forward
            ? NBLocalization.text("Release for next story")
            : NBLocalization.text("Release for previous story")
        storySkipPillView.show(
            eyebrow: eyebrow,
            storyTitle: storyPreviewTitle(forLocation: targetLocation),
            forward: forward,
            cancelled: false,
            atBoundary: false
        )
    }

    private func storyPreviewTitle(forLocation location: Int) -> String {
        guard let app = appDelegate,
              let collection = app.storiesCollection,
              location >= 0, location < totalStories else {
            return ""
        }
        let idx = Int(collection.index(fromLocation: location))
        guard idx >= 0,
              let stories = collection.activeFeedStories as? [[AnyHashable: Any]],
              idx < stories.count else {
            return String(format: NBLocalization.text("Story %ld"), location + 1)
        }
        let rawTitle = (stories[idx]["story_title"] as? String) ?? ""
        let decoded = (rawTitle as NSString).decodingHTMLEntities() ?? rawTitle
        let trimmed = decoded.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? String(format: NBLocalization.text("Story %ld"), location + 1) : trimmed
    }

    // MARK: - HUD (Chrome-Free <-> Fade In Rail + Scrubber)

    func setHUDVisible(_ visible: Bool, animated: Bool) {
        isHUDVisible = visible
        if visible {
            scrubberHUDView.isHidden = false
            refreshScrubber(resetOrigin: true)
        }

        let duration: TimeInterval = (animated && !ReaderMotion.reduceMotion) ? 0.22 : 0.0
        self.pagesController?.applyDuoPagedHUDVisible(visible, animated: duration > 0)
        if self.pagesController?.isPagedChromeImmersive == true {
            self.pagesController?.updateDuoStatusBarAppearance(animated: duration > 0)
        }

        let applyScrubber = {
            self.scrubberHUDView.alpha = visible ? 1.0 : 0.0
        }
        let finish: (Bool) -> Void = { _ in
            if !self.isHUDVisible {
                self.scrubberHUDView.isHidden = true
            }
        }

        if duration > 0 {
            UIView.animate(withDuration: duration, delay: 0, options: [.beginFromCurrentState, .curveEaseInOut], animations: applyScrubber, completion: finish)
        } else {
            applyScrubber()
            finish(true)
        }
    }

    // MARK: - Pagination Callback from JS

    func receivePaginationMessage(from page: StoryDetailViewController, pageCount: Int, wordCount: Int) {
        guard let entry = pool.first(where: { $0.controller === page }), entry.storyLocation >= 0 else { return }
        let clampedCount = max(1, pageCount)
        let previousCount = entry.pageCount
        let firstMeasurement = !entry.hasMeasuredPages
        entry.pageCount = clampedCount
        entry.wordCount = max(0, wordCount)
        entry.hasMeasuredPages = true

        guard let spread = currentSpread else { return }

        // If this entry had a pending continuous-scroll fraction to restore on entry, snap to that spread now.
        if let pendingFraction = entry.pendingRestoreFraction, entry.storyLocation == spread.left.storyLocation {
            entry.pendingRestoreFraction = nil
            if let restored = DuoBookStreamModel.spreadForScrollFraction(
                pendingFraction,
                storyLocation: entry.storyLocation,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            ) {
                currentSpread = restored
                mountCurrentSpread()
                syncActiveStoryAndMarkRead(fromUserInteraction: false)
                preloadNeighborsAroundCurrentSpread()
                refreshFooters()
                refreshScrubber(resetOrigin: true)
                return
            }
        }

        if firstMeasurement || previousCount != clampedCount {
            if spread.visibleStoryLocations.contains(entry.storyLocation) {
                cachedSpreadSnapshot = nil
            }
            let reconciled = DuoBookStreamModel.reconcile(
                current: spread,
                updatedStoryLocation: entry.storyLocation,
                previousPageCount: previousCount,
                newPageCount: clampedCount,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
            if reconciled != spread {
                currentSpread = reconciled
                if !isAnimatingTurn && outgoingSnapshotView == nil && turnTransitionView == nil {
                    mountCurrentSpread()
                    syncActiveStoryAndMarkRead(fromUserInteraction: false)
                }
            }
            preloadNeighborsAroundCurrentSpread()
            refreshFooters()
            refreshScrubber(resetOrigin: false)
        }

        if let pendingLoc = pendingSelectionFadeLocation, pendingLoc == entry.storyLocation {
            pendingSelectionFadeLocation = nil
            let token = selectionFadeGeneration
            // DuoPagedReaderViewController.swift waits 2 WebKit animation frames when a loaded visible
            // WKWebView is about to fade in so its dark GPU tile is composited before alpha ramps 0 -> 1;
            // synthetic tests without a loaded WebView document still reveal synchronously.
            if entry.controller.hasStory,
               let webView = entry.controller.webView,
               !webView.isHidden {
                let offsetX = CGFloat(currentSpread?.left.pageIndexInStory ?? 0) * geometry.pageStride
                entry.controller.applyDuoPagedColumnOffsetX(offsetX, waitFrames: 2, forceWait: true) { [weak self] in
                    self?.revealSelectionSpread(token: token)
                }
            } else {
                revealSelectionSpread(token: token)
            }
        }
    }

    // MARK: - Geometry & Layout

    /// Returns true when the system vertical reader toolbar sits on the physical left edge.
    private var verticalRailUsesLeftEdge: Bool {
        let traits = view.window != nil ? traitCollection : (pagesController?.traitCollection ?? traitCollection)
        let isRightToLeft: Bool
        switch traits.layoutDirection {
        case .rightToLeft:
            isRightToLeft = true
        case .leftToRight:
            isRightToLeft = false
        case .unspecified:
            isRightToLeft = view.effectiveUserInterfaceLayoutDirection == .rightToLeft
        @unknown default:
            isRightToLeft = view.effectiveUserInterfaceLayoutDirection == .rightToLeft
        }
#if !targetEnvironment(macCatalyst) && compiler(>=6.4)
        if #available(iOS 27.1, *) {
            switch traits.verticalBarEdge {
            case .leading:
                return !isRightToLeft
            case .trailing, .unspecified:
                return isRightToLeft
            @unknown default:
                return isRightToLeft
            }
        }
#endif
        return isRightToLeft
    }

    /// Samples only the edge hosting the vertical reader toolbar while the primary sidebar overlay
    /// is hidden and idle so left-edge Story Titles swipes never pollute `rememberedVerticalRailInset`.
    private func observedVerticalRailInset() -> CGFloat {
        let splitViewController = appDelegate?.splitViewController
        guard splitViewController?.isFeedsListHidden != false,
              splitViewController?.transitionCoordinator == nil else {
            return 0
        }
        let sampleLeft = verticalRailUsesLeftEdge
        let selfInset = sampleLeft ? view.safeAreaInsets.left : view.safeAreaInsets.right
        let pagesInset = sampleLeft
            ? (pagesController?.viewIfLoaded?.safeAreaInsets.left ?? 0)
            : (pagesController?.viewIfLoaded?.safeAreaInsets.right ?? 0)
        return max(selfInset, pagesInset)
    }

    private func recomputeGeometry() {
        let bounds = view.bounds
        let isImmersive = pagesController?.isPagedChromeImmersive ?? true
        let isInlineCard = pagesController?.isInlineGridStoryPager ?? false
        let windowSafe = view.window?.safeAreaInsets ?? UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0)
        let usesVerticalRail = pagesController?.usesVerticalReaderToolbar ?? false
        // DuoPagedReaderViewController.swift observes the system vertical side rail width only on its
        // own edge while the sidebar overlay is hidden so symmetric outer margins stay stable during swipes.
        if usesVerticalRail && pagesPerSpread >= 2 {
            let observedRail = observedVerticalRailInset()
            if observedRail > 20 && observedRail <= 100 {
                rememberedVerticalRailInset = max(rememberedVerticalRailInset, min(88, observedRail))
            }
        }
        let minimumOuterMargin: CGFloat = (usesVerticalRail && pagesPerSpread >= 2)
            ? max(rememberedVerticalRailInset + 12, 76)
            : 36

        let effectiveSafeArea: UIEdgeInsets
        if isImmersive {
            if pagesPerSpread == 1 {
                // In immersive 1-up (regular iPhone / closed Duo / iPad fullscreen), honor horizontal
                // hardware safe areas (e.g. Dynamic Island in landscape) alongside top and bottom cutouts.
                effectiveSafeArea = windowSafe
            } else {
                effectiveSafeArea = UIEdgeInsets(top: windowSafe.top, left: 0, bottom: windowSafe.bottom, right: 0)
            }
        } else {
            // In split panes below a navigation bar or inline Grid/Magazine/List cards, the top chrome
            // already clears the status bar and cutout.
            let bottomSafe: CGFloat = isInlineCard ? 0 : view.safeAreaInsets.bottom
            effectiveSafeArea = UIEdgeInsets(top: 0, left: 0, bottom: bottomSafe, right: 0)
        }

        let showsFooter = DuoPagedReaderPreferences.isFooterEnabled()
        let pageWidth = DuoPagedReaderPreferences.pageWidth()
        let centerGap = DuoPagedReaderPreferences.centerGap()
        let showsStatusBar = isImmersive ? DuoPagedReaderPreferences.showsStatusBar() : false
        let next = DuoPagedSpreadGeometry.compute(
            containerSize: bounds.size,
            safeAreaInsets: effectiveSafeArea,
            creaseFrame: pagesPerSpread >= 2 ? lastCreaseFrame : nil,
            showsFooter: showsFooter,
            minimumOuterMargin: minimumOuterMargin,
            pageWidth: pageWidth,
            centerGap: centerGap,
            showsStatusBar: showsStatusBar,
            pagesPerSpread: pagesPerSpread
        )
        geometry = next
        UIView.performWithoutAnimation {
            activeSpreadMount.applyGeometry(next, isBookFolded: isBookFolded, showsSpineLine: DuoPagedReaderPreferences.showsSpineLine())
            footerBarView.applyGeometry(next)
        }
    }

    private func relayoutForGeometryChange(forceRepaginate: Bool) {
        let oldGeometry = geometry
        recomputeGeometry()
        guard geometry.isValid else { return }

        let sizeChanged = abs(oldGeometry.columnWidth - geometry.columnWidth) > 0.5 ||
            abs(oldGeometry.columnHeight - geometry.columnHeight) > 0.5 ||
            abs(oldGeometry.columnGap - geometry.columnGap) > 0.5

        if sizeChanged || forceRepaginate {
            cachedSpreadSnapshot = nil
            lastAppliedLayoutSize = view.bounds.size
            for entry in pool where entry.storyLocation >= 0 {
                applyPaginationMetrics(to: entry.controller)
            }
            if !isAnimatingTurn && outgoingSnapshotView == nil && turnTransitionView == nil {
                mountCurrentSpread()
            }
        }
        refreshFooters()
    }

    private func applyPaginationMetrics(to controller: StoryDetailViewController) {
        controller.duoPagedMode = true
        controller.duoPagedPagesPerSpread = pagesPerSpread
        controller.duoPagedPageSize = CGSize(width: geometry.columnWidth, height: geometry.columnHeight)
        controller.duoPagedColumnGap = geometry.columnGap
        controller.view.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
        controller.webView?.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
        let script = String(
            format: "if (typeof newsblurApplyDuoPagination === 'function') { newsblurApplyDuoPagination(%.2f, %.2f, %.2f); }",
            Double(geometry.columnWidth),
            Double(geometry.columnHeight),
            Double(geometry.columnGap)
        )
        controller.webView?.evaluateJavaScript(script, completionHandler: nil)
    }

    private func remeasureAllPooledPages() {
        let script = "if (typeof newsblurScheduleDuoPaginationMeasure === 'function') { newsblurScheduleDuoPaginationMeasure(40); setTimeout(function() { newsblurMeasureDuoPages(); }, 220); }"
        for entry in pool where entry.storyLocation >= 0 {
            entry.controller.webView?.evaluateJavaScript(script, completionHandler: nil)
        }
    }

    // MARK: - Pool Management & Preloading

    private func pageCount(forLocation location: Int) -> Int {
        guard let existing = entry(forLocation: location) else {
            // Assume a full spread (2 in 2-up, 1 in 1-up) until WebKit reports actual page count so an
            // unmeasured multi-page story never briefly flashes the next story in the right-hand column.
            return pagesPerSpread
        }
        return existing.hasMeasuredPages ? existing.pageCount : pagesPerSpread
    }

    private func entry(forLocation location: Int) -> PooledStoryEntry? {
        pool.first { $0.storyLocation == location }
    }

    @discardableResult
    private func ensureEntryLoaded(forLocation location: Int) -> PooledStoryEntry {
        if let existing = entry(forLocation: location) {
            return existing
        }

        let recycled: PooledStoryEntry
        if pool.count < maxPoolSize {
            let vc = StoryDetailViewController(pageIndex: location)
            vc.duoPagedMode = true
            vc.duoPagedPagesPerSpread = pagesPerSpread
            vc.duoPagedPageSize = CGSize(
                width: geometry.columnWidth > 0 ? geometry.columnWidth : 320,
                height: geometry.columnHeight > 0 ? geometry.columnHeight : 500
            )
            vc.duoPagedColumnGap = geometry.columnGap > 0 ? geometry.columnGap : 24
            vc.duoPagedOwner = self
            vc.configureDuoPagedTapGesture()
            addChild(vc)
            UIView.performWithoutAnimation {
                vc.view.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
                applyPaperBackground(to: vc)
                stagingHostView.addSubview(vc.view)
                vc.view.layoutIfNeeded()
            }
            vc.didMove(toParent: self)
            let newEntry = PooledStoryEntry(controller: vc)
            pool.append(newEntry)
            recycled = newEntry
        } else {
            // Evict the entry farthest from the current and incoming spreads (never evict a visible story).
            let protectedLocations = Set(
                (currentSpread?.visibleStoryLocations ?? []) +
                (transitionTargetSpread?.visibleStoryLocations ?? [])
            )
            let anchor = currentSpread?.left.storyLocation ?? location
            recycled = pool
                .filter { !protectedLocations.contains($0.storyLocation) }
                .max { abs($0.storyLocation - anchor) < abs($1.storyLocation - anchor) }
                ?? pool[0]
        }

        loadStory(atLocation: location, into: recycled)
        return recycled
    }

    private func loadStory(atLocation location: Int, into entry: PooledStoryEntry) {
        guard let collection = appDelegate?.storiesCollection,
              location >= 0, location < totalStories else { return }
        let storyIndex = Int(collection.index(fromLocation: location))
        guard storyIndex >= 0,
              let stories = collection.activeFeedStories as? [[AnyHashable: Any]],
              storyIndex < stories.count else { return }

        let story = stories[storyIndex]
        let hash = (story["story_hash"] as? String) ?? ""

        entry.storyLocation = location
        entry.storyHash = hash
        entry.pageCount = 1
        entry.wordCount = 0
        entry.hasMeasuredPages = false
        entry.pendingRestoreFraction = nil

        let vc = entry.controller
        vc.duoPagedMode = true
        vc.duoPagedPagesPerSpread = pagesPerSpread
        vc.duoPagedPageSize = CGSize(
            width: geometry.columnWidth > 0 ? geometry.columnWidth : 320,
            height: geometry.columnHeight > 0 ? geometry.columnHeight : 500
        )
        vc.duoPagedColumnGap = geometry.columnGap > 0 ? geometry.columnGap : 24
        vc.duoPagedOwner = self
        vc.configureDuoPagedTapGesture()
        vc.pageIndex = location
        vc.setActiveStoryAt(storyIndex)

        UIView.performWithoutAnimation {
            if vc.view.superview == nil {
                stagingHostView.addSubview(vc.view)
            }
            vc.view.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
            vc.webView?.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
            applyPaperBackground(to: vc)
        }
        vc.clearStory()
        vc.initStory()
        vc.drawFeedGradient()
        vc.drawStory()
        vc.showTextOrStoryView()
    }

    private func preloadNeighborsAroundCurrentSpread() {
        guard let spread = currentSpread, totalStories > 0 else { return }
        let leftLoc = spread.left.storyLocation
        let rightLoc = spread.right?.storyLocation ?? leftLoc

        // Buffer 3 stories ahead (4+ pre-rendered pages ready for taps, swipes, and story skips)
        // plus 2 stories behind for instant backward reading.
        var desired: [Int] = [
            leftLoc,
            rightLoc,
            rightLoc + 1,
            rightLoc + 2,
            rightLoc + 3,
            leftLoc - 1,
            leftLoc - 2,
        ]
        desired = desired.filter { $0 >= 0 && $0 < totalStories }

        var seen = Set<Int>()
        for loc in desired where seen.insert(loc).inserted {
            if seen.count > maxPoolSize { break }
            _ = ensureEntryLoaded(forLocation: loc)
        }

        // Proactively fetch the next API page of stories well before the lookahead buffer runs out.
        if rightLoc >= totalStories - 4,
           let feedDetail = appDelegate?.feedDetailViewController,
           !feedDetail.pageFinished {
            feedDetail.fetchNextPage(nil)
        }
    }

    // MARK: - Spread Mounting

    private func mountCurrentSpread(waitFrames: Int = 2, completion: (() -> Void)? = nil) {
        guard let spread = currentSpread else {
            completion?()
            return
        }
        mount(spread: spread, into: activeSpreadMount, waitFrames: waitFrames, completion: completion)
    }

    private func mount(spread: DuoBookSpread,
                       into host: DuoSpreadMountView,
                       waitFrames: Int = 2,
                       completion: (() -> Void)? = nil) {
        guard geometry.isValid else {
            completion?()
            return
        }
        let leftEntry = ensureEntryLoaded(forLocation: spread.left.storyLocation)
        let rightEntry: PooledStoryEntry? = spread.right.map { ensureEntryLoaded(forLocation: $0.storyLocation) }

        let prevFullHidden = host.fullSpreadClipView.isHidden
        let prevLeftHidden = host.leftClipView.isHidden
        let prevRightHidden = host.rightClipView.isHidden

        // Return any non-mounted pooled controllers cleanly to the offscreen staging host.
        let mountedControllers: Set<ObjectIdentifier> = {
            var set: Set<ObjectIdentifier> = [ObjectIdentifier(leftEntry.controller)]
            if let rightEntry { set.insert(ObjectIdentifier(rightEntry.controller)) }
            return set
        }()
        UIView.performWithoutAnimation {
            host.applyGeometry(geometry, isBookFolded: isBookFolded, showsSpineLine: DuoPagedReaderPreferences.showsSpineLine())
            host.paperTextureOverlayView.setPhaseOffset(forSpreadSeed: Self.spreadTextureSeed(for: spread))
            for entry in pool where !mountedControllers.contains(ObjectIdentifier(entry.controller)) {
                if entry.controller.view.superview !== stagingHostView {
                    stagingHostView.addSubview(entry.controller.view)
                    entry.controller.view.frame = CGRect(origin: .zero, size: geometry.spreadFrame.size)
                }
            }
        }

        let stride = geometry.pageStride
        let group = completion != nil ? DispatchGroup() : nil

        if spread.isSameStory, spread.right != nil {
            let hostChanged = prevFullHidden || !prevLeftHidden || !prevRightHidden
            UIView.performWithoutAnimation {
                host.fullSpreadClipView.isHidden = false
                host.leftClipView.isHidden = true
                host.rightClipView.isHidden = true
            }

            group?.enter()
            attach(leftEntry.controller, to: host.fullSpreadClipView, columnOffset: CGFloat(spread.left.pageIndexInStory) * stride, waitFrames: waitFrames, forceWait: hostChanged) {
                group?.leave()
            }
        } else {
            let nextRightHidden = (rightEntry == nil)
            let hostChanged = !prevFullHidden || prevLeftHidden || (prevRightHidden != nextRightHidden)
            UIView.performWithoutAnimation {
                host.fullSpreadClipView.isHidden = true
                host.leftClipView.isHidden = false
                host.rightClipView.isHidden = nextRightHidden
            }

            group?.enter()
            attach(leftEntry.controller, to: host.leftClipView, columnOffset: CGFloat(spread.left.pageIndexInStory) * stride, waitFrames: waitFrames, forceWait: hostChanged) {
                group?.leave()
            }
            if let right = spread.right, let rightEntry {
                group?.enter()
                attach(rightEntry.controller, to: host.rightClipView, columnOffset: CGFloat(right.pageIndexInStory) * stride, waitFrames: waitFrames, forceWait: hostChanged) {
                    group?.leave()
                }
            }
        }

        UIView.performWithoutAnimation {
            host.layoutIfNeeded()
        }

        if let group, let completion {
            mountCompletionGeneration &+= 1
            let token = mountCompletionGeneration
            group.notify(queue: .main) { [weak self] in
                guard let self, self.mountCompletionGeneration == token else { return }
                completion()
            }
        }
    }

    private func attach(_ controller: StoryDetailViewController,
                        to clipView: UIView,
                        columnOffset: CGFloat,
                        waitFrames: Int = 2,
                        forceWait: Bool = false,
                        completion: (() -> Void)? = nil) {
        let spreadSize = geometry.spreadFrame.size
        let didReparent = (controller.view.superview !== clipView)
        UIView.performWithoutAnimation {
            if didReparent {
                clipView.addSubview(controller.view)
            }
            controller.view.frame = CGRect(origin: .zero, size: spreadSize)
            if let webView = controller.webView {
                webView.frame = CGRect(origin: .zero, size: spreadSize)
                webView.scrollView.isScrollEnabled = false
                webView.scrollView.contentInset = .zero
                webView.scrollView.setContentOffset(.zero, animated: false)
            }
            controller.view.layoutIfNeeded()
        }
        // Always commit at least 1 animation frame after reparenting or clip-view visibility swaps so
        // incoming spread snapshots never capture the previous spread's right-hand page.
        controller.applyDuoPagedColumnOffsetX(columnOffset, waitFrames: waitFrames, forceWait: didReparent || forceWait, completion: completion)
    }

    // MARK: - Active Story & Mark-as-Read Synchronization

    private func syncActiveStoryAndMarkRead(fromUserInteraction: Bool) {
        guard let spread = currentSpread, let app = appDelegate, let collection = app.storiesCollection else { return }

        // Mark every story visible on this spread as read immediately (including Story B on the right half).
        for loc in DuoBookStreamModel.storyLocationsToMarkRead(for: spread) {
            let idx = Int(collection.index(fromLocation: loc))
            if idx >= 0, let stories = collection.activeFeedStories as? [[AnyHashable: Any]], idx < stories.count {
                let story = stories[idx]
                app.feedDetailViewController?.markStoryReadIfNeeded(story, isScrolling: false)
            }
        }
        app.feedDetailViewController?.redrawUnreadStory()

        let nextActiveLoc = DuoBookStreamModel.activeStoryLocation(for: spread, focusedSide: focusedSide)
        let changed = (nextActiveLoc != activeStoryLocation)
        activeStoryLocation = nextActiveLoc

        let activeIdx = Int(collection.index(fromLocation: nextActiveLoc))
        guard activeIdx >= 0,
              let stories = collection.activeFeedStories as? [[AnyHashable: Any]],
              activeIdx < stories.count else { return }
        let newActiveStory = stories[activeIdx]

        if changed {
            if let prevStory = app.activeStory, let prevHash = prevStory["story_hash"] as? String {
                let seconds = ReadTimeTracker.shared.getAndResetReadTime(storyHash: prevHash)
                if seconds > 0 {
                    ReadTimeTracker.shared.queueReadTime(storyHash: prevHash, seconds: seconds)
                }
            }

            app.activeStory = newActiveStory
            if let hash = newActiveStory["story_hash"] as? String {
                collection.pushReadStory(hash)
                ReadTimeTracker.shared.startTracking(storyHash: hash)
            }
            app.changeActiveFeedDetailRow()
            pagesController?.setNextPreviousButtons()
            pagesController?.setTextButton(activeStoryController)
            pagesController?.updateStoryTitleNavigationButtons()
            syncToastForActiveStory(animatedDismiss: !didSlideToastDuringTurn)
        } else if fromUserInteraction {
            app.activeStory = newActiveStory
            pagesController?.setTextButton(activeStoryController)
            pagesController?.updateStoryTitleNavigationButtons()
        }
        didSlideToastDuringTurn = false
    }

    private func activeToastCard() -> ReaderToastCardView? {
        guard let host = pagesController?.viewIfLoaded else { return nil }
        return ReaderToastCardView.existingToast(in: host)
    }

    private func transitionCrossesStoryForToast(_ target: DuoBookSpread?) -> Bool {
        guard let target else { return false }
        return target.left.storyLocation != activeStoryLocation
    }

    /// Binds floating toasts to the currently active story: dismisses the previous story's toast
    /// when moving to a new story, and surfaces a live fetching toast if the new story is still loading Text View.
    private func syncToastForActiveStory(animatedDismiss: Bool) {
        guard let host = pagesController?.viewIfLoaded else { return }
        if activeStoryController?.isFetchingText == true {
            ReaderToastCardView.hide(in: host, animated: false)
            pagesController?.showFetchingTextNotifier()
        } else {
            ReaderToastCardView.hide(in: host, animated: animatedDismiss)
        }
    }

    // MARK: - Footers & Scrubber Updates

    private func refreshFooters() {
        guard let spread = currentSpread else {
            footerBarView.update(leftContext: nil, rightContext: nil)
            return
        }
        let leftCtx = footerContext(for: spread.left)
        let rightCtx = geometry.isSinglePage ? leftCtx : spread.right.flatMap { footerContext(for: $0) }
        footerBarView.update(leftContext: leftCtx, rightContext: rightCtx)
    }

    private func footerContext(for slot: DuoBookPageSlot) -> DuoPagedFooterContext? {
        guard let app = appDelegate, let collection = app.storiesCollection else { return nil }
        let idx = Int(collection.index(fromLocation: slot.storyLocation))
        guard idx >= 0,
              let stories = collection.activeFeedStories as? [[AnyHashable: Any]],
              idx < stories.count else { return nil }

        let story = stories[idx]
        let feed = app.feedMetadata(forStory: story, preferActiveFeeds: false)
        let title = (story["story_title"] as? String) ?? ""
        let feedName = (feed?["feed_title"] as? String) ?? ""
        let entry = entry(forLocation: slot.storyLocation)
        let minutes: Int
        if let entry, entry.wordCount > 0 {
            minutes = max(1, Int((Double(entry.wordCount) / 240.0).rounded()))
        } else {
            minutes = StoryHeaderLayout.readingMinutes(html: story["story_content"] as? String)
        }

        return DuoPagedFooterContext(
            pageIndexInStory: slot.pageIndexInStory,
            totalPagesInStory: slot.totalPagesInStory,
            totalReadingMinutes: minutes,
            unreadCount: max(0, Int(app.unreadCount())),
            storyPositionInFeed: slot.storyLocation + 1,
            totalStoriesInFeed: max(1, totalStories),
            storyTitle: title,
            feedName: feedName
        )
    }

    private func refreshScrubber(resetOrigin: Bool) {
        guard let spread = currentSpread, activeStoryLocation >= 0 else { return }
        let activePages = pageCount(forLocation: activeStoryLocation)
        let totalSpreads = DuoBookStreamModel.spreadCount(forPageCount: activePages, pagesPerSpread: pagesPerSpread)
        let spreadIdx = DuoBookStreamModel.spreadIndexInStory(for: spread, storyLocation: activeStoryLocation, pagesPerSpread: pagesPerSpread)
        let canPrev = activeStoryLocation > 0
        let canNext = activeStoryLocation + 1 < totalStories

        if resetOrigin {
            scrubberHUDView.beginSession(
                spreadIndex: spreadIdx,
                totalSpreads: totalSpreads,
                canGoPreviousStory: canPrev,
                canGoNextStory: canNext
            )
        } else {
            scrubberHUDView.update(
                spreadIndex: spreadIdx,
                totalSpreads: totalSpreads,
                canGoPreviousStory: canPrev,
                canGoNextStory: canNext
            )
        }
    }

    private func scrubActiveStory(toSpreadIndex spreadIndex: Int) {
        guard activeStoryLocation >= 0,
              let target = DuoBookStreamModel.spreadForScrubber(
                spreadIndex: spreadIndex,
                inStoryLocation: activeStoryLocation,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
              ) else { return }
        focusedSide = .left
        cachedSpreadSnapshot = nil
        currentSpread = target
        mountCurrentSpread()
        syncActiveStoryAndMarkRead(fromUserInteraction: false)
        preloadNeighborsAroundCurrentSpread()
        refreshFooters()
    }

    // MARK: - Interactive Swipe, Curl & Book Flip Turn Animations

    @objc private func handlePagePan(_ gesture: UIPanGestureRecognizer) {
        guard currentSpread != nil, !isAnimatingTurn else { return }
        let translation = gesture.translation(in: spreadStageContainer)
        let velocity = gesture.velocity(in: spreadStageContainer)
        let location = gesture.location(in: spreadStageContainer)
        let horizontal = isHorizontal
        let rightToLeft = horizontal && NBLocalization.isRightToLeft

        // Normalize drag delta so negative = advancing forward to next spread, positive = stepping backward.
        let rawDelta = horizontal ? translation.x : translation.y
        let rawVelocity = horizontal ? velocity.x : velocity.y
        let normalizedDelta = rightToLeft ? -rawDelta : rawDelta
        let normalizedVelocity = rightToLeft ? -rawVelocity : rawVelocity
        let axisLength = horizontal ? spreadStageContainer.bounds.width : spreadStageContainer.bounds.height
        guard axisLength > 0 else { return }

        let crossLength = horizontal ? spreadStageContainer.bounds.height : spreadStageContainer.bounds.width
        let crossCoord = horizontal ? location.y : location.x
        let grabCross = crossLength > 0 ? min(1, max(0, crossCoord / crossLength)) : 0.5

        switch gesture.state {
        case .began:
            panGeneration &+= 1
            if isHUDVisible {
                setHUDVisible(false, animated: true)
            }
            let initialDir = normalizedDelta <= 0 ? 1 : -1
            activeGrabCrossFraction = grabCross
            // Reset recognition-threshold translation so the spread starts tracking smoothly from 0pt with no jump.
            gesture.setTranslation(.zero, in: spreadStageContainer)
            beginInteractiveTurn(initialDirection: initialDir, axisLength: axisLength, horizontal: horizontal, rightToLeft: rightToLeft)

        case .changed:
            activeGrabCrossFraction = grabCross
            turnTransitionView?.updateGrabCrossFraction(grabCross)
            // Require crossing past origin by a 24pt deadzone before flipping to the opposite turn direction,
            // so pulling a forward drag back past 0 to cancel never accidentally turns to the previous page.
            let deadzone = DuoPagedTurnDecision.directionSwitchDeadzone
            if transitionDirection == 1, normalizedDelta > deadzone {
                switchInteractiveTurnDirection(to: -1, axisLength: axisLength, horizontal: horizontal, rightToLeft: rightToLeft)
            } else if transitionDirection == -1, normalizedDelta < -deadzone {
                switchInteractiveTurnDirection(to: 1, axisLength: axisLength, horizontal: horizontal, rightToLeft: rightToLeft)
            }
            // Clamp slight cancel overshoot within the deadzone to 0 so the page rests cleanly at origin.
            let clampedNormalizedDelta: CGFloat
            if transitionDirection == 1 {
                clampedNormalizedDelta = min(0, normalizedDelta)
            } else {
                clampedNormalizedDelta = max(0, normalizedDelta)
            }
            let clampedRawDelta = rightToLeft ? -clampedNormalizedDelta : clampedNormalizedDelta
            updateDeepPullStorySkipDetent(
                clampedNormalizedDelta: clampedNormalizedDelta,
                normalizedVelocity: normalizedVelocity,
                axisLength: axisLength
            )
            applyInteractiveTranslation(rawDelta: clampedRawDelta, normalizedDelta: clampedNormalizedDelta, axisLength: axisLength, horizontal: horizontal, rightToLeft: rightToLeft)

        case .ended, .cancelled, .failed:
            panGeneration &+= 1
            lastPanEndedTimestamp = CACurrentMediaTime()
            storySkipPillView.hide(animated: true)
            let clampedNormalizedDelta: CGFloat = (transitionDirection == 1) ? min(0, normalizedDelta) : max(0, normalizedDelta)
            let signedDelta = (transitionDirection == 1) ? -clampedNormalizedDelta : clampedNormalizedDelta
            let signedVelocity = (transitionDirection == 1) ? -normalizedVelocity : normalizedVelocity
            let completed: Bool
            if gesture.state == .ended, deepPullStorySkipEngaged {
                if DuoPagedSkipDecision.shouldCommitDeepPullSkip(
                    wasEngaged: true,
                    signedDelta: signedDelta,
                    signedVelocity: signedVelocity,
                    axisLength: axisLength
                ), transitionTargetSpread != nil {
                    completed = true
                } else {
                    // User retreated below detent while releasing: restore the normal 1-page target.
                    transitionTargetSpread = deepPullNormalTargetSpread
                    if let normalTarget = deepPullNormalTargetSpread {
                        swapInteractiveDestinationSpread(to: normalTarget)
                    }
                    completed = transitionTargetSpread != nil && DuoPagedTurnDecision.shouldCommitTurn(
                        signedDelta: signedDelta,
                        signedVelocity: signedVelocity,
                        axisLength: axisLength
                    )
                }
            } else if gesture.state == .ended, transitionTargetSpread != nil {
                completed = DuoPagedTurnDecision.shouldCommitTurn(
                    signedDelta: signedDelta,
                    signedVelocity: signedVelocity,
                    axisLength: axisLength
                )
            } else {
                completed = false
            }
            deepPullStorySkipEngaged = false
            deepPullTargetStoryLocation = nil
            deepPullNormalTargetSpread = nil
            let clampedRawDelta = rightToLeft ? -clampedNormalizedDelta : clampedNormalizedDelta
            finishInteractiveTurn(
                completed: completed,
                rawDelta: clampedRawDelta,
                rawVelocity: rawVelocity,
                normalizedDelta: clampedNormalizedDelta,
                normalizedVelocity: normalizedVelocity,
                axisLength: axisLength,
                horizontal: horizontal,
                rightToLeft: rightToLeft
            )

        default:
            break
        }
    }

    private func beginInteractiveTurn(initialDirection: Int, axisLength: CGFloat, horizontal: Bool, rightToLeft: Bool) {
        // Cancel any pending post-cancellation snapshot removal before starting a new drag.
        mountCompletionGeneration &+= 1
        didSlideToastDuringTurn = false
        deepPullStorySkipEngaged = false
        deepPullNormalTargetSpread = nil
        deepPullTargetStoryLocation = nil
        storySkipPillView.hide(animated: false)
        skipDetentFeedback.prepare()
        activeInteractiveTurnStyle = ReaderMotion.reduceMotion ? .swipe : DuoPagedReaderPreferences.turnAnimation()

        if activeInteractiveTurnStyle == .swipe {
            if outgoingSnapshotView == nil,
               let snapshot = activeSpreadMount.snapshotView(afterScreenUpdates: false) {
                snapshot.frame = spreadStageContainer.bounds
                // Opaque paper backing prevents any underlying WebView offset change from bleeding through margins.
                snapshot.backgroundColor = Self.currentPaperColor()
                snapshot.isUserInteractionEnabled = false
                spreadStageContainer.addSubview(snapshot)
                outgoingSnapshotView = snapshot
            }
            outgoingSnapshotView?.transform = .identity
        } else {
            // Capture the current spread (with page-bound watercolor texture baked in) once for the curl/flip overlay.
            pendingInteractiveIncomingImage = nil
            let outgoing = captureCurrentOutgoingSpreadImage()
            outgoingSpreadImage = outgoing
            lastCapturedOutgoingSpreadImageForTesting = outgoing
            if outgoingSnapshotView == nil,
               let snapshot = activeSpreadMount.snapshotView(afterScreenUpdates: false) {
                snapshot.frame = spreadStageContainer.bounds
                snapshot.backgroundColor = Self.currentPaperColor()
                snapshot.isUserInteractionEnabled = false
                snapshot.isHidden = true
                spreadStageContainer.addSubview(snapshot)
                outgoingSnapshotView = snapshot
            }
        }

        transitionDirection = 0
        switchInteractiveTurnDirection(to: initialDirection, axisLength: axisLength, horizontal: horizontal, rightToLeft: rightToLeft)
    }

    private func switchInteractiveTurnDirection(to direction: Int, axisLength: CGFloat, horizontal: Bool, rightToLeft: Bool) {
        guard let current = currentSpread else { return }
        transitionDirection = direction
        let target: DuoBookSpread?
        if direction == 1 {
            target = DuoBookStreamModel.nextSpread(
                from: current,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
        } else {
            target = DuoBookStreamModel.previousSpread(
                from: current,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            )
        }
        transitionTargetSpread = target
        deepPullNormalTargetSpread = target
        deepPullStorySkipEngaged = false
        deepPullTargetStoryLocation = nil
        storySkipPillView.hide(animated: true)

        if activeInteractiveTurnStyle == .swipe {
            let sign: CGFloat = rightToLeft ? -1 : 1
            let startOffset: CGFloat = (direction == 1 ? axisLength : -axisLength) * sign
            // Move activeSpreadMount offscreen BEFORE mutating its WebView offset so no wrong frame ever peeks.
            activeSpreadMount.transform = horizontal
                ? CGAffineTransform(translationX: startOffset, y: 0)
                : CGAffineTransform(translationX: 0, y: startOffset)

            if let target {
                mount(spread: target, into: activeSpreadMount)
                activeSpreadMount.isHidden = false
            } else {
                activeSpreadMount.isHidden = true
            }
            return
        }

        // Curl or Book flip mode.
        activeSpreadMount.transform = .identity
        activeSpreadMount.isHidden = false

        guard let target, let outgoingImage = outgoingSpreadImage else {
            // At feed boundary: fall back to clean rubber-band resistance on the outgoing snapshot.
            turnTransitionView?.stopSpringAnimation()
            turnTransitionView?.removeFromSuperview()
            turnTransitionView = nil
            outgoingSnapshotView?.isHidden = false
            outgoingSnapshotView?.transform = .identity
            return
        }

        outgoingSnapshotView?.isHidden = true
        pendingInteractiveIncomingImage = nil
        let placeholder = makePlaceholderSpreadImage(for: target)
        let forward = (direction == 1)

        if let existing = turnTransitionView {
            existing.updateDirection(forward: forward, incomingImage: placeholder)
        } else {
            let transitionView = makeTurnTransitionView(
                style: activeInteractiveTurnStyle,
                outgoingImage: outgoingImage,
                incomingImage: placeholder,
                forward: forward,
                horizontal: horizontal,
                rightToLeft: rightToLeft,
                grabCrossFraction: activeGrabCrossFraction
            )
            spreadStageContainer.addSubview(transitionView)
            turnTransitionView = transitionView
        }

        // Mount the incoming spread underneath the opaque curl/flip view and snapshot WebKit directly
        // so the GPU transition displays the freshly-composited incoming columns instead of a stale IOSurface.
        let activeTransitionView = turnTransitionView
        mount(spread: target, into: activeSpreadMount, waitFrames: 2) { [weak self, weak activeTransitionView] in
            guard let self,
                  let transitionView = activeTransitionView,
                  self.turnTransitionView === transitionView,
                  self.transitionTargetSpread == target else { return }
            self.captureSpreadImageAsync(for: target, in: self.activeSpreadMount) { [weak self, weak transitionView] incomingImage in
                guard let self,
                      let transitionView,
                      self.turnTransitionView === transitionView,
                      self.transitionTargetSpread == target,
                      let incomingImage else { return }
                self.pendingInteractiveIncomingImage = incomingImage
                self.lastCapturedIncomingSpreadImageForTesting = incomingImage
                transitionView.updateIncomingImage(incomingImage)
            }
        }
    }

    private func updateDeepPullStorySkipDetent(clampedNormalizedDelta: CGFloat,
                                               normalizedVelocity: CGFloat,
                                               axisLength: CGFloat) {
        guard let current = currentSpread else { return }
        guard let eligibleTargetLoc = DuoPagedSkipDecision.deepPullTargetStoryLocation(
            from: current,
            normalTarget: deepPullNormalTargetSpread,
            direction: transitionDirection,
            totalStories: totalStories
        ) else {
            if deepPullStorySkipEngaged {
                deepPullStorySkipEngaged = false
                deepPullTargetStoryLocation = nil
                storySkipPillView.hide(animated: true)
            }
            return
        }

        let signedDelta = (transitionDirection == 1) ? -clampedNormalizedDelta : clampedNormalizedDelta
        let signedVelocity = (transitionDirection == 1) ? -normalizedVelocity : normalizedVelocity
        let nextEngaged = DuoPagedSkipDecision.nextDeepPullEngagedState(
            wasEngaged: deepPullStorySkipEngaged,
            signedDelta: signedDelta,
            signedVelocity: signedVelocity,
            axisLength: axisLength
        )
        guard nextEngaged != deepPullStorySkipEngaged else { return }

        deepPullStorySkipEngaged = nextEngaged
        if nextEngaged {
            deepPullTargetStoryLocation = eligibleTargetLoc
            skipDetentFeedback.impactOccurred()
            showStorySkipPreviewPill(direction: transitionDirection, targetLocation: eligibleTargetLoc, cancelled: false)
            _ = ensureEntryLoaded(forLocation: eligibleTargetLoc)
            if let skipSpread = DuoBookStreamModel.spreadAnchored(
                atStoryLocation: eligibleTargetLoc,
                pageIndex: 0,
                pagesPerSpread: pagesPerSpread,
                totalStories: totalStories,
                pageCountForStory: { [weak self] loc in self?.pageCount(forLocation: loc) ?? (self?.pagesPerSpread ?? 2) }
            ) {
                transitionTargetSpread = skipSpread
                swapInteractiveDestinationSpread(to: skipSpread)
            }
        } else {
            deepPullTargetStoryLocation = nil
            skipCancelFeedback.impactOccurred(intensity: 0.45)
            storySkipPillView.hide(animated: true)
            transitionTargetSpread = deepPullNormalTargetSpread
            if let normalTarget = deepPullNormalTargetSpread {
                swapInteractiveDestinationSpread(to: normalTarget)
            }
        }
    }

    private func swapInteractiveDestinationSpread(to spread: DuoBookSpread) {
        if activeInteractiveTurnStyle == .swipe {
            mount(spread: spread, into: activeSpreadMount, waitFrames: 1)
            activeSpreadMount.isHidden = false
            return
        }
        pendingInteractiveIncomingImage = nil
        let activeTransitionView = turnTransitionView
        mount(spread: spread, into: activeSpreadMount, waitFrames: 2) { [weak self, weak activeTransitionView] in
            guard let self,
                  let transitionView = activeTransitionView,
                  self.turnTransitionView === transitionView,
                  self.transitionTargetSpread == spread else { return }
            self.captureSpreadImageAsync(for: spread, in: self.activeSpreadMount) { [weak self, weak transitionView] incomingImage in
                guard let self,
                      let transitionView,
                      self.turnTransitionView === transitionView,
                      self.transitionTargetSpread == spread,
                      let incomingImage else { return }
                self.pendingInteractiveIncomingImage = incomingImage
                self.lastCapturedIncomingSpreadImageForTesting = incomingImage
                transitionView.updateIncomingImage(incomingImage)
            }
        }
    }

    private func applyInteractiveTranslation(rawDelta: CGFloat,
                                             normalizedDelta: CGFloat,
                                             axisLength: CGFloat,
                                             horizontal: Bool,
                                             rightToLeft: Bool) {
        let sign: CGFloat = rightToLeft ? -1 : 1
        if transitionTargetSpread == nil {
            // Rubber-band resistance at the start or end of the feed.
            let damped = rawDelta * 0.28
            outgoingSnapshotView?.isHidden = false
            outgoingSnapshotView?.transform = horizontal
                ? CGAffineTransform(translationX: damped, y: 0)
                : CGAffineTransform(translationX: 0, y: damped)
            if let toast = activeToastCard() {
                toast.transform = .identity
                toast.alpha = 1
            }
            return
        }

        if activeInteractiveTurnStyle != .swipe, let transitionView = turnTransitionView {
            let progressScale = axisLength * (activeInteractiveTurnStyle == .bookFlip ? 0.72 : 0.85)
            let signedDelta = (transitionDirection == 1) ? -normalizedDelta : normalizedDelta
            let progress = min(1.0, max(0.0, signedDelta / max(1.0, progressScale)))
            transitionView.setProgress(progress)

            if let toast = activeToastCard() {
                if transitionCrossesStoryForToast(transitionTargetSpread) {
                    toast.transform = .identity
                    toast.alpha = max(0, 1 - progress * 2.2)
                } else {
                    toast.transform = .identity
                    toast.alpha = 1
                }
            }
            return
        }

        let startOffset: CGFloat = (transitionDirection == 1 ? axisLength : -axisLength) * sign
        if horizontal {
            outgoingSnapshotView?.transform = CGAffineTransform(translationX: rawDelta, y: 0)
            activeSpreadMount.transform = CGAffineTransform(translationX: startOffset + rawDelta, y: 0)
        } else {
            outgoingSnapshotView?.transform = CGAffineTransform(translationX: 0, y: rawDelta)
            activeSpreadMount.transform = CGAffineTransform(translationX: 0, y: startOffset + rawDelta)
        }

        // Slide and fade any active toast with the outgoing story when crossing a story boundary.
        if let toast = activeToastCard() {
            if transitionCrossesStoryForToast(transitionTargetSpread) {
                let progress = min(1, abs(rawDelta) / max(1, axisLength * 0.45))
                toast.transform = horizontal
                    ? CGAffineTransform(translationX: rawDelta, y: 0)
                    : CGAffineTransform(translationX: 0, y: rawDelta)
                toast.alpha = max(0, 1 - progress)
            } else {
                toast.transform = .identity
                toast.alpha = 1
            }
        }
    }

    private func finishInteractiveTurn(completed: Bool,
                                       rawDelta: CGFloat,
                                       rawVelocity: CGFloat,
                                       normalizedDelta: CGFloat,
                                       normalizedVelocity: CGFloat,
                                       axisLength: CGFloat,
                                       horizontal: Bool,
                                       rightToLeft: Bool) {
        let willCommit = completed && transitionTargetSpread != nil
        let crossesStory = transitionCrossesStoryForToast(transitionTargetSpread)

        // Curl or Book flip interactive completion / snap-back.
        if activeInteractiveTurnStyle != .swipe, let transitionView = turnTransitionView {
            isAnimatingTurn = true
            let progressScale = axisLength * (activeInteractiveTurnStyle == .bookFlip ? 0.72 : 0.85)
            let signedVelocity = (transitionDirection == 1) ? -normalizedVelocity : normalizedVelocity
            let progressVelocity = signedVelocity / max(1.0, progressScale)
            let targetProgress: CGFloat = willCommit ? 1.0 : 0.0
            let remaining = abs(targetProgress - transitionView.progress)
            let baseDuration: TimeInterval = (activeInteractiveTurnStyle == .curl ? 0.24 : 0.22) + 0.14 * Double(remaining)
            let toast = activeToastCard()

            transitionView.animate(
                to: targetProgress,
                initialProgressVelocity: progressVelocity,
                durationHint: baseDuration,
                onProgress: { progress in
                    if let toast, crossesStory {
                        toast.alpha = max(0, 1 - progress * 2.2)
                    }
                },
                completion: { [weak self, weak transitionView] _ in
                    guard let self else { return }
                    self.isAnimatingTurn = false
                    self.outgoingSnapshotView?.removeFromSuperview()
                    self.outgoingSnapshotView = nil
                    self.outgoingSpreadImage = nil

                    if willCommit, let committed = self.transitionTargetSpread {
                        self.didSlideToastDuringTurn = crossesStory && (toast != nil)
                        self.activeSpreadMount.transform = .identity
                        self.activeSpreadMount.isHidden = false
                        self.currentSpread = committed
                        self.focusedSide = .left
                        if let committedImage = self.pendingInteractiveIncomingImage {
                            self.recordCommittedSpreadImage(committedImage, for: committed)
                        } else {
                            self.cachedSpreadSnapshot = nil
                        }
                        self.pendingInteractiveIncomingImage = nil
                        transitionView?.removeFromSuperview()
                        if self.turnTransitionView === transitionView {
                            self.turnTransitionView = nil
                        }
                        self.transitionTargetSpread = nil
                        self.transitionDirection = 0
                        self.syncActiveStoryAndMarkRead(fromUserInteraction: true)
                        self.preloadNeighborsAroundCurrentSpread()
                        self.refreshFooters()
                        self.refreshScrubber(resetOrigin: true)
                    } else {
                        // Keep the transition view pinned at progress = 0 (exact outgoing spread) while WebKit
                        // restores currentSpread's column offset, then remove it atomically with zero flash.
                        self.pendingInteractiveIncomingImage = nil
                        self.transitionTargetSpread = nil
                        self.transitionDirection = 0
                        if let toast, crossesStory {
                            toast.transform = .identity
                            toast.alpha = 1
                        }
                        self.mountCurrentSpread { [weak self, weak transitionView] in
                            guard let self else { return }
                            CATransaction.begin()
                            CATransaction.setDisableActions(true)
                            self.activeSpreadMount.transform = .identity
                            self.activeSpreadMount.isHidden = false
                            transitionView?.removeFromSuperview()
                            if self.turnTransitionView === transitionView {
                                self.turnTransitionView = nil
                            }
                            CATransaction.commit()
                        }
                    }
                }
            )
            return
        }

        // Swipe mode (and boundary rubber-band snap-back for all animation styles).
        let sign: CGFloat = rightToLeft ? -1 : 1
        let startOffset: CGFloat = (transitionDirection == 1 ? axisLength : -axisLength) * sign
        isAnimatingTurn = true

        let targetOutgoingOffset: CGFloat = willCommit ? -startOffset : 0
        let targetTransformOutgoing = horizontal
            ? CGAffineTransform(translationX: targetOutgoingOffset, y: 0)
            : CGAffineTransform(translationX: 0, y: targetOutgoingOffset)
        let targetTransformIncoming: CGAffineTransform = willCommit
            ? .identity
            : (horizontal
                ? CGAffineTransform(translationX: startOffset, y: 0)
                : CGAffineTransform(translationX: 0, y: startOffset))

        let currentOutgoingOffset = (transitionTargetSpread == nil) ? (rawDelta * 0.28) : rawDelta
        let remainingDistance = targetOutgoingOffset - currentOutgoingOffset
        let normalizedInitialVelocity: CGFloat
        if abs(remainingDistance) > 4 {
            let rawNormalized = rawVelocity / remainingDistance
            // Cap return-side initial velocity at 0.8 on cancelled swipes so the critically damped
            // spring glides monotonically back to 0 without any 2px overshoot bounce.
            normalizedInitialVelocity = willCommit
                ? max(-2.0, min(4.0, rawNormalized))
                : max(-1.5, min(0.8, rawNormalized))
        } else {
            normalizedInitialVelocity = 0
        }

        let distanceRatio = min(1.0, abs(remainingDistance) / max(1.0, axisLength))
        let baseDuration: TimeInterval = willCommit
            ? (0.20 + 0.08 * Double(distanceRatio))
            : (0.16 + 0.08 * Double(distanceRatio))
        let duration: TimeInterval = ReaderMotion.reduceMotion ? 0.0 : baseDuration

        let toast = activeToastCard()
        let animations = {
            self.outgoingSnapshotView?.transform = targetTransformOutgoing
            if self.activeInteractiveTurnStyle == .swipe {
                self.activeSpreadMount.transform = targetTransformIncoming
            }
            if let toast, crossesStory {
                if willCommit {
                    toast.transform = targetTransformOutgoing
                    toast.alpha = 0
                } else {
                    toast.transform = .identity
                    toast.alpha = 1
                }
            }
        }

        let finish: () -> Void = {
            self.activeTurnAnimator = nil
            self.isAnimatingTurn = false
            self.outgoingSpreadImage = nil

            if willCommit, let committed = self.transitionTargetSpread {
                self.didSlideToastDuringTurn = crossesStory && (toast != nil)
                self.cachedSpreadSnapshot = nil
                self.activeSpreadMount.transform = .identity
                self.activeSpreadMount.isHidden = false
                self.currentSpread = committed
                self.focusedSide = .left
                self.outgoingSnapshotView?.removeFromSuperview()
                self.outgoingSnapshotView = nil
                self.transitionTargetSpread = nil
                self.transitionDirection = 0
                self.syncActiveStoryAndMarkRead(fromUserInteraction: true)
                self.preloadNeighborsAroundCurrentSpread()
                self.refreshFooters()
                self.refreshScrubber(resetOrigin: true)
            } else {
                // Keep activeSpreadMount offscreen while WebKit restores currentSpread's column offset
                // (2 rAFs), then swap it back to .identity and remove the snapshot atomically.
                let snapshotToRemove = self.outgoingSnapshotView
                self.transitionTargetSpread = nil
                self.transitionDirection = 0
                self.activeSpreadMount.isHidden = false
                self.mountCurrentSpread { [weak self, weak snapshotToRemove] in
                    guard let self else { return }
                    CATransaction.begin()
                    CATransaction.setDisableActions(true)
                    self.activeSpreadMount.transform = .identity
                    self.activeSpreadMount.isHidden = false
                    snapshotToRemove?.removeFromSuperview()
                    if self.outgoingSnapshotView === snapshotToRemove {
                        self.outgoingSnapshotView = nil
                    }
                    CATransaction.commit()
                }
            }
        }

        if duration <= 0 || abs(remainingDistance) < 0.5 {
            animations()
            finish()
            return
        }

        // Critically damped spring (dampingRatio: 1.0) glides smoothly to rest with zero 2px overshoot jank.
        let initialVector = horizontal
            ? CGVector(dx: normalizedInitialVelocity, dy: 0)
            : CGVector(dx: 0, dy: normalizedInitialVelocity)
        let timing = UISpringTimingParameters(dampingRatio: 1.0, initialVelocity: initialVector)
        let animator = UIViewPropertyAnimator(duration: duration, timingParameters: timing)
        animator.addAnimations(animations)
        animator.addCompletion { _ in
            finish()
        }
        activeTurnAnimator = animator
        animator.startAnimation()
    }

    private func performAnimatedTurn(to next: DuoBookSpread, forward: Bool, animated: Bool) {
        guard animated, !ReaderMotion.reduceMotion else {
            didSlideToastDuringTurn = false
            cachedSpreadSnapshot = nil
            currentSpread = next
            focusedSide = .left
            mountCurrentSpread()
            syncActiveStoryAndMarkRead(fromUserInteraction: true)
            preloadNeighborsAroundCurrentSpread()
            refreshFooters()
            refreshScrubber(resetOrigin: true)
            return
        }

        let horizontal = isHorizontal
        let rightToLeft = horizontal && NBLocalization.isRightToLeft
        let axisLength = horizontal ? spreadStageContainer.bounds.width : spreadStageContainer.bounds.height
        guard axisLength > 0 else { return }

        let crossesStory = transitionCrossesStoryForToast(next)
        let toast = activeToastCard()
        let style = DuoPagedReaderPreferences.turnAnimation()

        if style != .swipe, let outgoingImage = captureCurrentOutgoingSpreadImage() {
            lastCapturedOutgoingSpreadImageForTesting = outgoingImage
            let placeholder = makePlaceholderSpreadImage(for: next)
            let transitionView = makeTurnTransitionView(
                style: style,
                outgoingImage: outgoingImage,
                incomingImage: placeholder,
                forward: forward,
                horizontal: horizontal,
                rightToLeft: rightToLeft,
                grabCrossFraction: 0.66
            )
            spreadStageContainer.addSubview(transitionView)
            turnTransitionView = transitionView
            transitionTargetSpread = next
            transitionDirection = forward ? 1 : -1
            isAnimatingTurn = true

            var didStartAnimation = false
            var capturedIncomingImage: UIImage?
            let startAnimationIfNeeded: () -> Void = { [weak self, weak transitionView] in
                guard let self,
                      let transitionView,
                      !didStartAnimation,
                      self.turnTransitionView === transitionView,
                      self.transitionTargetSpread == next else { return }
                didStartAnimation = true
                transitionView.animate(
                    to: 1.0,
                    initialProgressVelocity: 0.35,
                    durationHint: style == .curl ? 0.40 : 0.34,
                    onProgress: { progress in
                        if let toast, crossesStory {
                            toast.alpha = max(0, 1 - progress * 2.2)
                        }
                    },
                    completion: { [weak self, weak transitionView] _ in
                        guard let self else { return }
                        self.isAnimatingTurn = false
                        self.didSlideToastDuringTurn = crossesStory && (toast != nil)
                        self.currentSpread = next
                        self.focusedSide = .left
                        self.activeSpreadMount.transform = .identity
                        self.activeSpreadMount.isHidden = false
                        if let committedImage = capturedIncomingImage {
                            self.recordCommittedSpreadImage(committedImage, for: next)
                        } else {
                            self.cachedSpreadSnapshot = nil
                        }
                        transitionView?.removeFromSuperview()
                        if self.turnTransitionView === transitionView {
                            self.turnTransitionView = nil
                        }
                        self.transitionTargetSpread = nil
                        self.transitionDirection = 0
                        self.syncActiveStoryAndMarkRead(fromUserInteraction: true)
                        self.preloadNeighborsAroundCurrentSpread()
                        self.refreshFooters()
                        self.refreshScrubber(resetOrigin: true)
                    }
                )
            }

            // Safety timeout: never stall the tap turn if WebKit snapshot takes longer than usual.
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.12) {
                startAnimationIfNeeded()
            }

            // Mount the incoming spread underneath the opaque curl/flip view, capture freshly-composited
            // WebKit pixels via WKWebView.takeSnapshot, and start the turn once the incoming spread is ready.
            mount(spread: next, into: activeSpreadMount, waitFrames: 2) { [weak self, weak transitionView] in
                guard let self,
                      let transitionView,
                      self.turnTransitionView === transitionView,
                      self.transitionTargetSpread == next else { return }
                self.captureSpreadImageAsync(for: next, in: self.activeSpreadMount) { [weak self, weak transitionView] incomingImage in
                    guard let self,
                          let transitionView,
                          self.turnTransitionView === transitionView,
                          self.transitionTargetSpread == next else { return }
                    if let incomingImage {
                        capturedIncomingImage = incomingImage
                        self.lastCapturedIncomingSpreadImageForTesting = incomingImage
                        transitionView.updateIncomingImage(incomingImage)
                    }
                    startAnimationIfNeeded()
                }
            }
            return
        }

        let snapshot = activeSpreadMount.snapshotView(afterScreenUpdates: false)
        if let snapshot {
            snapshot.frame = spreadStageContainer.bounds
            snapshot.backgroundColor = Self.currentPaperColor()
            snapshot.isUserInteractionEnabled = false
            spreadStageContainer.addSubview(snapshot)
            outgoingSnapshotView = snapshot
        }

        transitionTargetSpread = next
        transitionDirection = forward ? 1 : -1

        let sign: CGFloat = rightToLeft ? -1 : 1
        let startOffset: CGFloat = (forward ? axisLength : -axisLength) * sign
        activeSpreadMount.transform = horizontal
            ? CGAffineTransform(translationX: startOffset, y: 0)
            : CGAffineTransform(translationX: 0, y: startOffset)

        isAnimatingTurn = true
        // Wait at most 1 frame when shifting columns (0ms when preloaded at the destination offset).
        mount(spread: next, into: activeSpreadMount, waitFrames: 1) { [weak self] in
            guard let self else { return }
            let targetOutgoing = horizontal
                ? CGAffineTransform(translationX: -startOffset, y: 0)
                : CGAffineTransform(translationX: 0, y: -startOffset)
            let timing = UISpringTimingParameters(dampingRatio: 1.0, initialVelocity: .zero)
            let animator = UIViewPropertyAnimator(duration: 0.26, timingParameters: timing)
            animator.addAnimations {
                self.outgoingSnapshotView?.transform = targetOutgoing
                self.activeSpreadMount.transform = .identity
                if let toast, crossesStory {
                    toast.transform = targetOutgoing
                    toast.alpha = 0
                }
            }
            animator.addCompletion { _ in
                self.activeTurnAnimator = nil
                self.isAnimatingTurn = false
                self.didSlideToastDuringTurn = crossesStory && (toast != nil)
                self.cachedSpreadSnapshot = nil
                self.currentSpread = next
                self.focusedSide = .left
                self.outgoingSnapshotView?.removeFromSuperview()
                self.outgoingSnapshotView = nil
                self.transitionTargetSpread = nil
                self.transitionDirection = 0
                self.syncActiveStoryAndMarkRead(fromUserInteraction: true)
                self.preloadNeighborsAroundCurrentSpread()
                self.refreshFooters()
                self.refreshScrubber(resetOrigin: true)
            }
            self.activeTurnAnimator = animator
            animator.startAnimation()
        }
    }

    private func makeTurnTransitionView(style: DuoPagedTurnAnimation,
                                        outgoingImage: UIImage,
                                        incomingImage: UIImage,
                                        forward: Bool,
                                        horizontal: Bool,
                                        rightToLeft: Bool,
                                        grabCrossFraction: CGFloat) -> DuoPagedTurnTransitionView {
        DuoPagedTurnTransitionView(
            frame: spreadStageContainer.bounds,
            style: style,
            outgoingImage: outgoingImage,
            incomingImage: incomingImage,
            forward: forward,
            horizontal: horizontal,
            rightToLeft: rightToLeft,
            spinePosition: geometry.creaseCenterX,
            grabCrossFraction: grabCrossFraction,
            paperColor: Self.currentPaperColor(),
            isDarkTheme: Self.isDarkTheme,
            pagesPerSpread: geometry.pagesPerSpread
        )
    }

    private func currentSpreadAppearanceSignature(for spread: DuoBookSpread) -> String {
        let theme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
        let textureStyle = DuoPagedReaderPreferences.paperTextureStyle().rawValue
        let textureIntensity = Int((DuoPagedReaderPreferences.paperTextureIntensity() * 1000).rounded())
        let spine = DuoPagedReaderPreferences.showsSpineLine() ? "1" : "0"
        let folded = isBookFolded ? "1" : "0"
        let leftHash = entry(forLocation: spread.left.storyLocation)?.storyHash ?? ""
        let rightHash = spread.right.flatMap { entry(forLocation: $0.storyLocation)?.storyHash } ?? ""
        let bounds = activeSpreadMount.bounds.size
        return "\(theme)|\(textureStyle)|\(textureIntensity)|\(spine)|\(folded)|\(Int(bounds.width))x\(Int(bounds.height))|\(leftHash)|\(rightHash)"
    }

    private func recordCommittedSpreadImage(_ image: UIImage, for spread: DuoBookSpread) {
        cachedSpreadSnapshot = CachedSpreadSnapshot(
            spread: spread,
            geometry: geometry,
            appearanceSignature: currentSpreadAppearanceSignature(for: spread),
            image: image,
            timestamp: CACurrentMediaTime()
        )
    }

    private func captureCurrentOutgoingSpreadImage() -> UIImage? {
        // DuoPagedReaderViewController.swift reuses the just-committed WKWebView snapshot on rapid
        // back-to-back turns so outgoing capture never reads a stale pre-commit backing store.
        if let current = currentSpread,
           let cached = cachedSpreadSnapshot,
           cached.spread == current,
           cached.geometry == geometry,
           cached.appearanceSignature == currentSpreadAppearanceSignature(for: current),
           (CACurrentMediaTime() - cached.timestamp) < 0.75 {
            return cached.image
        }
        cachedSpreadSnapshot = nil
        return captureSpreadImage(of: activeSpreadMount)
    }

    private func captureSpreadImage(of mountView: DuoSpreadMountView,
                                    afterScreenUpdates: Bool = false) -> UIImage? {
        let size = mountView.bounds.size
        guard size.width > 1, size.height > 1 else { return nil }
        let format = UIGraphicsImageRendererFormat()
        format.scale = min(windowScale(), 2.0)
        format.opaque = true
        let renderer = UIGraphicsImageRenderer(size: size, format: format)
        return renderer.image { _ in
            mountView.drawHierarchy(in: mountView.bounds, afterScreenUpdates: afterScreenUpdates)
        }
    }

    /// Captures a freshly-composited spread image using `WKWebView.takeSnapshot(with:)` so occluded
    /// out-of-process WebKit views beneath `DuoPagedTurnTransitionView` render the incoming columns
    /// instead of a stale pre-offset IOSurface.
    private func captureSpreadImageAsync(for spread: DuoBookSpread,
                                         in mountView: DuoSpreadMountView,
                                         completion: @escaping (UIImage?) -> Void) {
        let size = mountView.bounds.size
        guard size.width > 1, size.height > 1 else {
            completion(nil)
            return
        }

        let snapshotGeometry = geometry
        let rawScale = windowScale()
        let snapshotScale = min(rawScale, 2.0)
        let folded = isBookFolded
        let showsSpine = DuoPagedReaderPreferences.showsSpineLine()
        let paperColor = Self.currentPaperColor()
        let isDark = Self.isDarkTheme
        let phaseOffset = DuoPaperTextureOverlayView.phaseOffset(forSpreadSeed: Self.spreadTextureSeed(for: spread))

        struct WebViewSlice {
            let webView: WKWebView
            let sourceRect: CGRect
            let destinationRect: CGRect
        }

        var slices: [WebViewSlice] = []
        let leftEntry = entry(forLocation: spread.left.storyLocation)

        if spread.isSameStory, spread.right != nil, !snapshotGeometry.isSinglePage {
            let destRect = snapshotGeometry.spreadFrame
            if let controller = leftEntry?.controller,
               controller.hasStory,
               let webView = controller.webView,
               !webView.isHidden,
               destRect.width > 1, destRect.height > 1 {
                let sourceRect = CGRect(origin: .zero, size: destRect.size).intersection(webView.bounds)
                if sourceRect.width > 1, sourceRect.height > 1 {
                    slices.append(WebViewSlice(
                        webView: webView,
                        sourceRect: sourceRect,
                        destinationRect: destRect
                    ))
                }
            }
        } else {
            let leftDest = snapshotGeometry.leftPageFrame
            if let controller = leftEntry?.controller,
               controller.hasStory,
               let webView = controller.webView,
               !webView.isHidden,
               leftDest.width > 1, leftDest.height > 1 {
                let sourceRect = CGRect(origin: .zero, size: leftDest.size).intersection(webView.bounds)
                if sourceRect.width > 1, sourceRect.height > 1 {
                    slices.append(WebViewSlice(
                        webView: webView,
                        sourceRect: sourceRect,
                        destinationRect: leftDest
                    ))
                }
            }

            if let rightSlot = spread.right,
               !snapshotGeometry.isSinglePage,
               snapshotGeometry.rightPageFrame.width > 1,
               snapshotGeometry.rightPageFrame.height > 1 {
                let rightEntry = entry(forLocation: rightSlot.storyLocation)
                let rightDest = snapshotGeometry.rightPageFrame
                if let controller = rightEntry?.controller,
                   controller.hasStory,
                   let webView = controller.webView,
                   !webView.isHidden {
                    let sourceRect = CGRect(origin: .zero, size: rightDest.size).intersection(webView.bounds)
                    if sourceRect.width > 1, sourceRect.height > 1 {
                        slices.append(WebViewSlice(
                            webView: webView,
                            sourceRect: sourceRect,
                            destinationRect: rightDest
                        ))
                    }
                }
            }
        }

        // Fall back cleanly to drawHierarchy only if no controller has a loaded WKWebView.
        guard !slices.isEmpty else {
            completion(captureSpreadImage(of: mountView, afterScreenUpdates: true))
            return
        }

        var capturedImages = [UIImage?](repeating: nil, count: slices.count)
        let group = DispatchGroup()

        for (index, slice) in slices.enumerated() {
            let config = WKSnapshotConfiguration()
            config.rect = slice.sourceRect
            config.snapshotWidth = NSNumber(value: Double(slice.sourceRect.width))
            config.afterScreenUpdates = true

            group.enter()
            slice.webView.takeSnapshot(with: config) { image, _ in
                capturedImages[index] = image
                group.leave()
            }
        }

        group.notify(queue: .main) { [weak self, weak mountView] in
            guard let self, let mountView else {
                completion(nil)
                return
            }
            guard capturedImages.contains(where: { $0 != nil }) else {
                completion(self.captureSpreadImage(of: mountView, afterScreenUpdates: true))
                return
            }

            let format = UIGraphicsImageRendererFormat()
            format.scale = snapshotScale
            format.opaque = true
            let renderer = UIGraphicsImageRenderer(size: size, format: format)
            let composite = renderer.image { ctx in
                let fullRect = CGRect(origin: .zero, size: size)
                paperColor.setFill()
                ctx.fill(fullRect)

                for (index, slice) in slices.enumerated() {
                    if let snapshot = capturedImages[index] {
                        snapshot.draw(in: slice.destinationRect)
                    }
                }

                if !snapshotGeometry.isSinglePage && !folded && showsSpine {
                    let gutterShadowWidth: CGFloat = 1.0 / max(1.0, rawScale)
                    let creaseRect = CGRect(
                        x: snapshotGeometry.creaseCenterX - gutterShadowWidth * 0.5,
                        y: snapshotGeometry.spreadFrame.minY,
                        width: gutterShadowWidth,
                        height: snapshotGeometry.spreadFrame.height
                    )
                    let creaseColor = isDark
                        ? UIColor.white.withAlphaComponent(0.08)
                        : UIColor.black.withAlphaComponent(0.07)
                    creaseColor.setFill()
                    ctx.fill(creaseRect)
                }

                DuoPaperTextureOverlayView.drawPaperTexture(
                    in: ctx.cgContext,
                    rect: fullRect,
                    phaseOffset: phaseOffset
                )
            }
            completion(composite)
        }
    }

    private func makePlaceholderSpreadImage(for spread: DuoBookSpread) -> UIImage {
        let size = spreadStageContainer.bounds.size
        let phaseOffset = DuoPaperTextureOverlayView.phaseOffset(forSpreadSeed: Self.spreadTextureSeed(for: spread))
        return DuoPaperTextureOverlayView.makePaperPlaceholderImage(
            size: size,
            scale: min(windowScale(), 2.0),
            phaseOffset: phaseOffset
        )
    }

    private func windowScale() -> CGFloat {
        view.window?.screen.scale ?? UIScreen.main.scale
    }

    private static func spreadTextureSeed(for spread: DuoBookSpread) -> Int {
        spread.left.storyLocation &* 997 &+ spread.left.pageIndexInStory
    }

    private static var isDarkTheme: Bool {
        let theme = ThemeManager.shared?.effectiveTheme
        return theme == ThemeStyleMedium || theme == ThemeStyleDark
    }

    private func bounceAtBoundary(forward: Bool) {
        guard !ReaderMotion.reduceMotion else { return }
        let horizontal = isHorizontal
        let rightToLeft = horizontal && NBLocalization.isRightToLeft
        let sign: CGFloat = rightToLeft ? -1 : 1
        let nudge: CGFloat = (forward ? -22 : 22) * sign
        let transform = horizontal
            ? CGAffineTransform(translationX: nudge, y: 0)
            : CGAffineTransform(translationX: 0, y: nudge)

        UIView.animate(withDuration: 0.11, delay: 0, options: [.curveEaseOut]) {
            self.activeSpreadMount.transform = transform
        } completion: { _ in
            let animator = UIViewPropertyAnimator(duration: 0.20, dampingRatio: 1.0) {
                self.activeSpreadMount.transform = .identity
            }
            animator.startAnimation()
        }
    }

    private func cancelActiveTurnIfNeeded() {
        cancelSelectionFade()
        mountCompletionGeneration &+= 1
        activeTurnAnimator?.stopAnimation(true)
        activeTurnAnimator = nil
        turnTransitionView?.stopSpringAnimation()
        turnTransitionView?.removeFromSuperview()
        turnTransitionView = nil
        outgoingSpreadImage = nil
        pendingInteractiveIncomingImage = nil
        didSlideToastDuringTurn = false
        outgoingSnapshotView?.removeFromSuperview()
        outgoingSnapshotView = nil
        transitionTargetSpread = nil
        transitionDirection = 0
        isAnimatingTurn = false
        clearEdgeHoldSkipState()
        deepPullStorySkipEngaged = false
        deepPullTargetStoryLocation = nil
        deepPullNormalTargetSpread = nil
        activeSpreadMount.transform = .identity
        activeSpreadMount.isHidden = false
        if let toast = activeToastCard() {
            toast.transform = .identity
            toast.alpha = 1
        }
    }

    // MARK: - Notifications & Helpers

    @objc private func preferencesDidChange(_ notification: Notification) {
        cachedSpreadSnapshot = nil
        let key = notification.object as? String
        switch key {
        case DuoPagedReaderPreferences.footerEnabledKey,
             DuoPagedReaderPreferences.pageWidthKey,
             DuoPagedReaderPreferences.centerGapKey:
            relayoutForGeometryChange(forceRepaginate: true)
        case DuoPagedReaderPreferences.showStatusBarKey:
            pagesController?.updateDuoStatusBarAppearance(animated: true)
            relayoutForGeometryChange(forceRepaginate: true)
        case DuoPagedReaderPreferences.showSpineLineKey:
            activeSpreadMount.applyGeometry(geometry, isBookFolded: isBookFolded, showsSpineLine: DuoPagedReaderPreferences.showsSpineLine())
        case DuoPagedReaderPreferences.paperTextureKey,
             DuoPagedReaderPreferences.paperTextureStyleKey:
            backdropPaperTextureView.applyThemeAndIntensity()
            activeSpreadMount.paperTextureOverlayView.applyThemeAndIntensity()
        case DuoPagedReaderPreferences.turnAnimationKey:
            cancelActiveTurnIfNeeded()
        default:
            refreshFooters()
        }
    }

    private static func currentPaperColor() -> UIColor {
        DuoPagedReaderPreferences.paperColor()
    }

    private static func rectApproxEqual(_ lhs: CGRect?, _ rhs: CGRect?) -> Bool {
        switch (lhs, rhs) {
        case (nil, nil):
            return true
        case let (a?, b?):
            return abs(a.origin.x - b.origin.x) < 0.5 &&
                abs(a.origin.y - b.origin.y) < 0.5 &&
                abs(a.size.width - b.size.width) < 0.5 &&
                abs(a.size.height - b.size.height) < 0.5
        default:
            return false
        }
    }
}

// MARK: - UIGestureRecognizerDelegate

extension DuoPagedReaderViewController: UIGestureRecognizerDelegate {
    func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
        // DuoPagedReaderViewController.swift yields touches starting on the bottom Home Indicator strip
        // for all four reader gestures so Home/app-switcher swipes work on the first try.
        let viewPt = touch.location(in: view)
        if isInBottomHomeIndicatorZone(viewPt, in: view) {
            return false
        }
        if gestureRecognizer === edgeSkipLongPressGesture {
            guard currentSpread != nil, !isAnimatingTurn, view.bounds.width > 0 else {
                return false
            }
            if !footerBarView.isHidden, footerBarView.hitTest(viewPt, with: nil) != nil {
                return false
            }
            if isHUDVisible, scrubberHUDView.hitTest(viewPt, with: nil) != nil {
                return false
            }
            // Only arm edge-hold story skipping inside the left/right 16% zones so center-page
            // WKWebView long-press text selection and highlighting remain untouched.
            return DuoPagedSkipDecision.isPointInEdgeZone(xRatio: viewPt.x / view.bounds.width)
        }
        if gestureRecognizer === marginTapGesture {
            if !footerBarView.isHidden, footerBarView.hitTest(viewPt, with: nil) != nil {
                return false
            }
            if isHUDVisible, scrubberHUDView.hitTest(viewPt, with: nil) != nil {
                return false
            }
            // Let StoryDetailObjCViewController's webView tap recognizer handle taps inside column text
            // (so links, images, highlights, and blank-area taps never double-fire).
            if geometry.leftPageFrame.contains(viewPt) || geometry.rightPageFrame.contains(viewPt) {
                return false
            }
            return true
        }
        return true
    }

    func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer,
                           shouldRecognizeSimultaneouslyWith otherGestureRecognizer: UIGestureRecognizer) -> Bool {
        if gestureRecognizer === touchExcursionRecognizer || otherGestureRecognizer === touchExcursionRecognizer {
            return true
        }
        if gestureRecognizer === edgeSkipLongPressGesture || otherGestureRecognizer === edgeSkipLongPressGesture {
            return false
        }
        if (gestureRecognizer === marginTapGesture && otherGestureRecognizer === pagePanGesture) ||
           (gestureRecognizer === pagePanGesture && otherGestureRecognizer === marginTapGesture) {
            return false
        }
        return false
    }

    func gestureRecognizerShouldBegin(_ gestureRecognizer: UIGestureRecognizer) -> Bool {
        guard gestureRecognizer === pagePanGesture else { return true }
        let location = gestureRecognizer.location(in: spreadStageContainer)

        // DuoPagedReaderViewController.swift never begins a page turn from the bottom Home Indicator zone.
        if isInBottomHomeIndicatorZone(location, in: spreadStageContainer) {
            return false
        }

        // Never steal slider drags from the scrubber HUD.
        if isHUDVisible, scrubberHUDView.hitTest(location, with: nil) != nil {
            return false
        }

        let velocity = pagePanGesture.velocity(in: spreadStageContainer)
        if isHorizontal {
            // Yield leading edge zone to compact iPhone's interactive Back pop gesture and
            // SplitViewController's native Story Titles / Feeds overlay gesture.
            let isInlineCard = pagesController?.isInlineGridStoryPager == true
            let shouldYieldLeadingEdge = !isInlineCard ||
                (appDelegate?.splitViewController?.isFeedsListHidden == true)
            if shouldYieldLeadingEdge {
                let rightToLeft = NBLocalization.isRightToLeft
                let leadingMargin: CGFloat = 28
                if (!rightToLeft && location.x < leadingMargin) ||
                   (rightToLeft && location.x > spreadStageContainer.bounds.width - leadingMargin) {
                    return false
                }
            }
            return abs(velocity.x) > abs(velocity.y)
        } else {
            return abs(velocity.y) > abs(velocity.x)
        }
    }
}
