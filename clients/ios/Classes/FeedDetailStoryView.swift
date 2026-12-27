//
//  FeedDetailStoryView.swift
//  NewsBlur
//
//  Created by David Sinclair on 2023-02-01.
//  Copyright © 2023-2024 NewsBlur. All rights reserved.
//

import SwiftUI
import WebKit

/// Presentation phase for the inline iPad/Mac story accordion in `FeedDetailStoryView.swift`.
enum InlineStoryPresentationPhase: Equatable {
    case collapsed
    case expanding
    case expanded
    case collapsing
}

/// Shared sizing constants, DOM measurement scripts, and dynamic height observer for inline iPad stories.
enum InlineStoryLayout {
    static let heightDidChangeNotification = Notification.Name("StoryDetailInlineHeightDidChange")
    static let willAdvanceNotification = Notification.Name("StoryDetailInlineWillAdvance")
    static let heightMessageHandlerName = "newsblurStoryHeight"
    static let headerHeight: CGFloat = 50
    static let initialHeight: CGFloat = 420
    static let minimumHeight: CGFloat = 180
    static let maximumHeight: CGFloat = 60_000
    static let bottomClearance: CGFloat = 24
    static let jitterThreshold: CGFloat = 2
    static let collapseDuration: TimeInterval = 0.12
    static let expandDuration: TimeInterval = 0.16
    static let collapseAnimation = Animation.timingCurve(0.4, 0, 1, 1, duration: collapseDuration)
    static let expandAnimation = Animation.timingCurve(0.2, 0, 0, 1, duration: expandDuration)

    /// Always returns a concrete CGFloat (never nil) so SwiftUI smoothly interpolates the accordion mask.
    static func presentedContainerHeight(
        phase: InlineStoryPresentationPhase,
        contentHeight: CGFloat,
        includesHeaderBar: Bool = true
    ) -> CGFloat {
        switch phase {
        case .collapsed, .collapsing:
            return 0
        case .expanding, .expanded:
            let resolvedContentHeight = contentHeight.isFinite ? max(0, contentHeight) : initialHeight
            return (includesHeaderBar ? headerHeight : 0) + resolvedContentHeight
        }
    }

    /// Viewport-filling page height for 1-up Paged mode inside an inline Grid / Magazine / List card
    /// so `StoryHeaderView` + one full book page sit cleanly on screen above the bottom toolbar.
    static func pagedViewportHeight(
        availableHeight: CGFloat,
        includesHeaderBar: Bool,
        bottomBarInset: CGFloat
    ) -> CGFloat {
        guard availableHeight.isFinite, availableHeight > 0 else {
            return initialHeight
        }
        let header = includesHeaderBar ? headerHeight : 0
        let bottom = max(bottomBarInset, 12)
        return max(340, floor(availableHeight - header - bottom - 8))
    }

    static func presentedContentOpacity(phase: InlineStoryPresentationPhase) -> Double {
        switch phase {
        case .collapsed:
            return 0
        case .collapsing:
            return 0.12
        case .expanding, .expanded:
            return 1.0
        }
    }

    private static let measureFunctionJS = """
      const measure = () => {
        if (!document.body) { return 0; }
        const scrollY = window.scrollY || window.pageYOffset || 0;
        let maxBottom = 0;
        const consider = (el) => {
          if (!el || el.nodeType !== 1) { return; }
          const tag = el.tagName;
          if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'LINK' || tag === 'META') { return; }
          const style = window.getComputedStyle(el);
          if (!style || style.display === 'none' || style.position === 'fixed') { return; }
          const rect = el.getBoundingClientRect();
          const marginBottom = parseFloat(style.marginBottom) || 0;
          const bottom = rect.bottom + scrollY + marginBottom;
          if (Number.isFinite(bottom) && bottom > maxBottom) {
            maxBottom = bottom;
          }
        };
        consider(document.getElementById('NB-premium-check'));
        const children = document.body.children || [];
        for (let i = 0; i < children.length; i++) {
          consider(children[i]);
        }
        const bodyStyle = window.getComputedStyle(document.body);
        const paddingBottom = parseFloat(bodyStyle && bodyStyle.paddingBottom) || 0;
        if (maxBottom > 0) {
          return Math.ceil(maxBottom + paddingBottom);
        }
        const hasVisibleContent = (document.body.children && document.body.children.length > 0) ||
          ((document.body.textContent || '').trim().length > 0);
        return hasVisibleContent ? Math.ceil(document.body.scrollHeight || 0) : 0;
      };
    """

    /// Measures intrinsic DOM height without latching onto a stale larger WKWebView viewport height.
    static let heightMeasurementScript: String = """
    (() => {
    \(measureFunctionJS)
      return measure();
    })()
    """

    /// Idempotently installs ResizeObserver + media load listeners that post height deltas to `newsblurStoryHeight`
    /// and returns the immediate measured height.
    static let installHeightObserverScript: String = """
    (() => {
    \(measureFunctionJS)
      const initialHeight = measure();
      if (window.__nbInlineHeightObserverInstalled) {
        return initialHeight;
      }
      window.__nbInlineHeightObserverInstalled = true;
      let lastPosted = initialHeight;
      let rafId = 0;
      const postHeight = () => {
        rafId = 0;
        const height = measure();
        if (!Number.isFinite(height) || height <= 0) { return; }
        if (lastPosted > 0 && Math.abs(height - lastPosted) < 2) { return; }
        lastPosted = height;
        if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.\(heightMessageHandlerName)) {
          const loadMeta = document.querySelector('meta[name="newsblur-story-load"]');
          const loadId = loadMeta ? (loadMeta.getAttribute('content') || '') : '';
          window.webkit.messageHandlers.\(heightMessageHandlerName).postMessage({ height: height, loadId: loadId });
        }
      };
      const schedule = () => {
        if (rafId) { return; }
        rafId = window.requestAnimationFrame(postHeight);
      };
      const target = document.getElementById('NB-premium-check') || document.body;
      if (typeof ResizeObserver === 'function' && target) {
        const observer = new ResizeObserver(schedule);
        observer.observe(target);
        window.__nbInlineHeightObserver = observer;
      }
      document.addEventListener('load', (event) => {
        const el = event && event.target;
        if (el && (el.tagName === 'IMG' || el.tagName === 'IFRAME')) {
          schedule();
        }
      }, true);
      if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === 'function') {
        document.fonts.ready.then(schedule);
      }
      return initialHeight;
    })()
    """
}

/// Coordinates measured inline story heights per story hash, rejecting stale callbacks and sub-2pt jitter.
@MainActor final class InlineStoryHeightModel: ObservableObject {
    @Published private(set) var height: CGFloat
    private(set) var activeStoryHash: String?
    private(set) var hasMeasuredCurrentStory = false

    init(initialStoryHash: String? = nil) {
        self.activeStoryHash = initialStoryHash
        self.height = InlineStoryLayout.initialHeight
    }

    func prepare(for storyHash: String, resetHeightForFreshExpand: Bool = false) {
        let hashChanged = storyHash != activeStoryHash
        guard hashChanged || resetHeightForFreshExpand else {
            return
        }
        let hadPreviousStory = activeStoryHash != nil
        activeStoryHash = storyHash
        hasMeasuredCurrentStory = false
        let nextHeight: CGFloat
        if resetHeightForFreshExpand {
            // FeedDetailStoryView.swift resets to initialHeight when expanding from a collapsed tap switch
            // so a newly tapped story never inherits an old tall article's height while unfolding.
            nextHeight = InlineStoryLayout.initialHeight
        } else if hadPreviousStory {
            // FeedDetailStoryView.swift holds the settled inline height across swipe/Next/Prev story switches
            // until the incoming story reports its real DOM height, eliminating the mid-switch dip.
            nextHeight = min(
                max(height, InlineStoryLayout.minimumHeight),
                InlineStoryLayout.maximumHeight
            )
        } else {
            nextHeight = InlineStoryLayout.initialHeight
        }
        if height != nextHeight {
            height = nextHeight
        }
    }

    @discardableResult
    func applyMeasuredHeight(_ rawHeight: CGFloat, for storyHash: String) -> Bool {
        guard storyHash == activeStoryHash, rawHeight.isFinite, rawHeight > 0 else {
            return false
        }
        let clamped = min(
            max(ceil(rawHeight + InlineStoryLayout.bottomClearance), InlineStoryLayout.minimumHeight),
            InlineStoryLayout.maximumHeight
        )
        if hasMeasuredCurrentStory, abs(clamped - height) < InlineStoryLayout.jitterThreshold {
            return false
        }
        hasMeasuredCurrentStory = true
        if height != clamped {
            height = clamped
        }
        return true
    }
}

/// Scroll destination produced when selection changes in `FeedDetailGridView.swift`.
enum InlineStoryScrollTarget: Equatable {
    case none
    case inlineStory(animated: Bool, deferLayout: Bool)
    case storyCard(id: String, animated: Bool)
}

/// Pure decision helper for single-shot selection scrolling in `FeedDetailGridView.swift`.
enum InlineStoryScrollPlan {
    static func target(
        oldStoryHash: String?,
        newStoryHash: String?,
        oldStoryCardID: String?,
        newStoryCardID: String?,
        isPhoneOrCompact: Bool,
        isGridView: Bool,
        inlineStoryPhase: InlineStoryPresentationPhase = .expanded
    ) -> InlineStoryScrollTarget {
        guard oldStoryHash != newStoryHash else {
            return .none
        }

        if newStoryHash == nil {
            guard !isPhoneOrCompact, let oldStoryCardID, !oldStoryCardID.isEmpty else {
                return .none
            }
            return .storyCard(id: oldStoryCardID, animated: false)
        }

        if isPhoneOrCompact {
            guard let newStoryCardID, !newStoryCardID.isEmpty else {
                return .none
            }
            return .storyCard(id: newStoryCardID, animated: false)
        }

        if isGridView {
            if inlineStoryPhase == .collapsed || inlineStoryPhase == .expanding {
                // FeedDetailStoryView.swift glides StoryView smoothly to the top on the next layout pass
                // in sync with the 160ms accordion expand on tap-to-open and tap-to-switch.
                return .inlineStory(animated: true, deferLayout: true)
            }
            // FeedDetailStoryView.swift scrolls synchronously when StoryView already exists in the
            // ScrollView (switching between already-open stories) to avoid a 1-frame downward drop,
            // and yields one layout pass only when opening from closed.
            return .inlineStory(animated: false, deferLayout: oldStoryHash == nil)
        }

        guard let newStoryCardID, !newStoryCardID.isEmpty else {
            return .none
        }
        return .storyCard(id: newStoryCardID, animated: true)
    }
}

/// Scroll metrics of the open inline `StoryPagesView` inside `FeedDetailGridView`'s ScrollView,
/// driving 1:1 physical curtain-reveal and Top-bar story title transitions in `InlineStoryFeedBarView`.
struct InlineStoryFeedBarScrollMetrics: Equatable {
    let minY: CGFloat
    let maxY: CGFloat
    let storyHash: String

    static let zero = InlineStoryFeedBarScrollMetrics(minY: 0, maxY: 0, storyHash: "")
}

struct InlineStoryFeedBarScrollKey: PreferenceKey {
    nonisolated(unsafe) static var defaultValue: InlineStoryFeedBarScrollMetrics = .zero

    static func reduce(value: inout InlineStoryFeedBarScrollMetrics, nextValue: () -> InlineStoryFeedBarScrollMetrics) {
        let next = nextValue()
        if !next.storyHash.isEmpty {
            value = next
        }
    }
}

/// SwiftUI Feed bar pinned as a `Section(header:)` over inline iPad & Mac Catalyst stories in Grid,
/// Magazine, and List layouts (`FeedDetailGridView.swift`, `FeedDetailMagazineView.swift`).
/// Shares `StoryFeedBarSpec` (`StoryHeaderLayout.swift`) with the UIKit scroll bar so every preset,
/// color intensity, height, accent rule, and contrast check matches across platforms.
struct InlineStoryFeedBarView: View {
    @ObservedObject var cache: StoryCache
    let story: Story
    let scrollMetrics: InlineStoryFeedBarScrollMetrics
    let isPinnedHeader: Bool

    @State private var appearanceRevision = 0

    private var isInlinePagedEnabled: Bool {
        #if targetEnvironment(macCatalyst)
        return false
        #else
        return DuoPagedReaderPreferences.isSinglePagePagedEnabled()
        #endif
    }

    private var isRiver: Bool {
        let stories = cache.appDelegate.storiesCollection
        return stories?.isRiverView == true
            || stories?.isSocialView == true
            || stories?.isSavedView == true
            || stories?.isWidgetView == true
            || stories?.isReadView == true
            || stories?.isTrending == true
    }

    private var feedMetadata: [AnyHashable: Any]? {
        cache.appDelegate.feedMetadata(forStory: story.dictionary, preferActiveFeeds: false)
    }

    private var faviconImage: UIImage? {
        let rawFeedId = feedMetadata?["id"] ?? story.dictionary["story_feed_id"]
        guard let rawFeedId else { return nil }
        return cache.appDelegate.getFavicon("\(rawFeedId)")
    }

    private var measuredHeaderHeight: CGFloat {
        let h = cache.appDelegate.storyPagesViewController?.currentPage?.measuredHeaderHeight ?? 0
        return h > 0 ? h : 140
    }

    private func openStoryFeed() {
        let rawFeedId = feedMetadata?["id"] ?? story.dictionary["story_feed_id"]
        guard let rawFeedId else { return }
        let stories = cache.appDelegate.storiesCollection
        stories?.isRiverView = false
        stories?.isSocialView = false
        stories?.isSavedView = false
        stories?.isReadView = false
        stories?.isWidgetView = false
        cache.appDelegate.loadFolder(nil, feedID: "\(rawFeedId)")
    }

    var body: some View {
        let _ = appearanceRevision
        let barMode = ReaderAppearance.storyHeaderFeedBarMode
        let isStandard = !ReaderAppearance.storyHeaderDrawsSite
        let phaseVisible = cache.inlineStoryPhase == .expanded || cache.inlineStoryPhase == .expanding
        let shouldRender: Bool = {
            if isInlinePagedEnabled || !phaseVisible { return false }
            if isPinnedHeader {
                return barMode == "top" || barMode == "scroll"
            } else {
                return barMode == "off" && isStandard
            }
        }()

        Group {
            if shouldRender {
                let headerStyle = ReaderAppearance.value("sd_header")
                let headerVariant = ReaderAppearance.value("sd_variant")
                let colorIntensity = ReaderAppearance.storyHeaderFeedBarColor
                let barSize = ReaderAppearance.storyHeaderFeedBarSize
                let showsIcon = ReaderAppearance.storyHeaderFeedBarShowsIcon
                let showsSite = ReaderAppearance.storyHeaderFeedBarShowsSite
                let showsTitleOption = ReaderAppearance.storyHeaderFeedBarShowsTitle
                let showsDateOption = ReaderAppearance.storyHeaderFeedBarShowsDate
                let spec = StoryFeedBarSpec.resolve(
                    feed: feedMetadata,
                    headerStyle: headerStyle,
                    headerVariant: headerVariant,
                    colorIntensity: colorIntensity,
                    barSize: barSize
                )
                let siteTitle = (feedMetadata?["feed_title"] as? String) ?? story.feed?.name ?? ""
                let storyTitle = StoryFeedBarSpec.plainStoryTitle(from: story.title)
                let dateText = StoryFeedBarSpec.formattedDate(forTimestamp: TimeInterval(story.timestamp), headerStyle: headerStyle)

                let activeMetrics = scrollMetrics.storyHash == story.hash ? scrollMetrics : .zero
                let scrolledAmount = max(0, -activeMetrics.minY)
                let effectiveHeader = max(measuredHeaderHeight, spec.barHeight + 24)
                let headerScrolled = scrolledAmount >= max(effectiveHeader - 2, 1)

                let showsDetails: Bool = {
                    if barMode == "scroll" {
                        return showsSite || showsIcon || showsTitleOption || showsDateOption
                    }
                    if isRiver {
                        return !siteTitle.isEmpty || showsTitleOption || showsDateOption
                    }
                    return headerScrolled && barMode == "top" && (showsTitleOption || showsDateOption)
                }()

                let barHeight = showsDetails ? spec.barHeight : spec.slimStripHeight

                if barMode == "scroll" && isPinnedHeader {
                    let coverY = min(max(effectiveHeader + activeMetrics.minY, 0), barHeight)
                    let bottomOffset = activeMetrics.storyHash == story.hash ? min(0, activeMetrics.maxY - barHeight) : 0
                    let isRevealed = coverY < barHeight - 0.5 && (activeMetrics.storyHash != story.hash || activeMetrics.maxY > 0.5)
                    let isFullyRevealed = coverY <= 0.5 && bottomOffset >= -0.5

                    Color.clear
                        .frame(height: 0)
                        .overlay(alignment: .top) {
                            if isRevealed {
                                barContent(
                                    spec: spec,
                                    barHeight: barHeight,
                                    barMode: barMode,
                                    showsDetails: showsDetails,
                                    showsIcon: showsIcon,
                                    showsSite: showsSite,
                                    showsTitle: showsTitleOption && !storyTitle.isEmpty,
                                    showsDate: showsDateOption && !dateText.isEmpty,
                                    siteTitle: siteTitle,
                                    storyTitle: storyTitle,
                                    dateText: dateText
                                )
                                .mask(alignment: .top) {
                                    VStack(spacing: 0) {
                                        Color.clear.frame(height: coverY)
                                        Color.black
                                    }
                                }
                                .offset(y: bottomOffset)
                                .allowsHitTesting(isFullyRevealed)
                            }
                        }
                        .zIndex(20)
                } else {
                    barContent(
                        spec: spec,
                        barHeight: barHeight,
                        barMode: barMode,
                        showsDetails: showsDetails,
                        showsIcon: showsIcon,
                        showsSite: showsSite,
                        showsTitle: showsTitleOption && barMode == "top" && headerScrolled && !storyTitle.isEmpty,
                        showsDate: showsDateOption && !dateText.isEmpty,
                        siteTitle: siteTitle,
                        storyTitle: storyTitle,
                        dateText: dateText
                    )
                    .zIndex(20)
                }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: ReaderAppearance.didChangeNotification)) { _ in
            appearanceRevision &+= 1
        }
        .onReceive(NotificationCenter.default.publisher(for: NSNotification.Name(rawValue: "ThemeManagerDidChangeTheme"))) { _ in
            appearanceRevision &+= 1
        }
    }

    @ViewBuilder
    private func barContent(
        spec: StoryFeedBarSpec,
        barHeight: CGFloat,
        barMode: String,
        showsDetails: Bool,
        showsIcon: Bool,
        showsSite: Bool,
        showsTitle: Bool,
        showsDate: Bool,
        siteTitle: String,
        storyTitle: String,
        dateText: String
    ) -> some View {
        let showSiteText = showsDetails && showsSite && !siteTitle.isEmpty && (isRiver || barMode == "scroll")
        let showIconNow = showsDetails && showsIcon && faviconImage != nil
        let showStoryNow = showsDetails && showsTitle
        let showDateNow = showsDetails && showsDate
        let leadingExtra: CGFloat = {
            switch spec.leadingAccent {
            case .bar(let w): return w
            case .insetPill(let w): return 12 + w + 4
            case .none: return 0
            }
        }()

        ZStack(alignment: .leading) {
            if showsDetails, let colors = spec.gradientColors, colors.count >= 2 {
                LinearGradient(
                    colors: colors.map { Color(uiColor: $0) },
                    startPoint: .top,
                    endPoint: .bottom
                )
            } else {
                Color(uiColor: showsDetails ? spec.backgroundColor : spec.slimStripColor)
            }

            if showsDetails {
                HStack(spacing: 7) {
                    if spec.centered { Spacer(minLength: 0) }

                    HStack(spacing: 6) {
                        if showIconNow, let faviconImage {
                            Image(uiImage: faviconImage)
                                .resizable()
                                .scaledToFit()
                                .frame(width: spec.iconSize, height: spec.iconSize)
                                .clipShape(RoundedRectangle(cornerRadius: spec.iconCornerRadius))
                        }
                        if showSiteText {
                            Text(spec.uppercaseSite ? siteTitle.uppercased() : siteTitle)
                                .font(Font(spec.siteFont))
                                .foregroundColor(Color(uiColor: spec.siteInk))
                                .shadow(
                                    color: spec.textShadowColor.map { Color(uiColor: $0) } ?? .clear,
                                    radius: 0,
                                    x: 0,
                                    y: spec.textShadowColor != nil ? 1 : 0
                                )
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                    }
                    .padding(.horizontal, spec.pillSiteBackground != nil && showSiteText ? 8 : 0)
                    .padding(.vertical, spec.pillSiteBackground != nil && showSiteText ? 2 : 0)
                    .background(
                        Group {
                            if let pillBg = spec.pillSiteBackground, showSiteText {
                                Capsule().fill(Color(uiColor: pillBg))
                            }
                        }
                    )
                    .layoutPriority(1)

                    if showStoryNow {
                        Text((showSiteText ? "\(spec.titleSeparator)  " : "") + storyTitle)
                            .font(Font(spec.titleFont))
                            .foregroundColor(Color(uiColor: spec.titleInk))
                            .lineLimit(1)
                            .truncationMode(.tail)
                            .frame(maxWidth: spec.centered ? nil : .infinity, alignment: .leading)
                    } else if !spec.centered {
                        Spacer(minLength: 6)
                    }

                    if spec.centered { Spacer(minLength: 0) }

                    if showDateNow {
                        let renderedDate = spec.dateStyle == .uppercase ? dateText.uppercased() : dateText
                        Text(renderedDate)
                            .font(Font(spec.dateFont))
                            .foregroundColor(spec.dateStyle == .filledPill ? .white : Color(uiColor: spec.titleInk))
                            .lineLimit(1)
                            .padding(.horizontal, (spec.dateStyle == .filledPill || spec.dateStyle == .outlinedPill) ? 7 : 0)
                            .padding(.vertical, (spec.dateStyle == .filledPill || spec.dateStyle == .outlinedPill) ? 2 : 0)
                            .background(
                                Group {
                                    if spec.dateStyle == .filledPill {
                                        RoundedRectangle(cornerRadius: 4).fill(Color(uiColor: spec.siteAccentColor))
                                    } else if spec.dateStyle == .outlinedPill {
                                        RoundedRectangle(cornerRadius: 4).stroke(Color(uiColor: spec.ruleColor), lineWidth: 1)
                                    }
                                }
                            )
                    }
                }
                .padding(.leading, max(24, leadingExtra + 8))
                .padding(.trailing, 24)
                .padding(.top, spec.topAccentHeight * 0.5)
            }
        }
        .frame(maxWidth: .infinity)
        .frame(height: barHeight)
        .overlay(alignment: .top) {
            if showsDetails && spec.topAccentHeight > 0 {
                Color(uiColor: spec.siteAccentColor).frame(height: spec.topAccentHeight)
            }
        }
        .overlay(alignment: .leading) {
            if showsDetails {
                switch spec.leadingAccent {
                case .bar(let w):
                    Color(uiColor: spec.siteAccentColor).frame(width: w)
                case .insetPill(let w):
                    Capsule()
                        .fill(Color(uiColor: spec.siteAccentColor))
                        .frame(width: w)
                        .padding(.vertical, 6)
                        .padding(.leading, 12)
                case .none:
                    EmptyView()
                }
            }
        }
        .overlay(alignment: .bottom) {
            if showsDetails {
                switch spec.bottomRule {
                case .hairline:
                    Color(uiColor: spec.ruleColor).frame(height: 1)
                case .thick:
                    Color(uiColor: spec.ruleColor).frame(height: 1.5)
                case .doubleRule:
                    VStack(spacing: 1.5) {
                        Color(uiColor: spec.siteInk.withAlphaComponent(0.55)).frame(height: 1)
                        Color(uiColor: spec.siteInk.withAlphaComponent(0.55)).frame(height: 1)
                    }
                case .dashed:
                    Rectangle()
                        .stroke(style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                        .foregroundColor(Color(uiColor: spec.ruleColor))
                        .frame(height: 1)
                case .none:
                    EmptyView()
                }
            }
        }
        .contentShape(Rectangle())
        .onTapGesture {
            if isRiver || barMode == "scroll" {
                openStoryFeed()
            }
        }
        .accessibilityIdentifier("inline-story-feed-bar")
    }
}

/// Story view within the feed detail, only used in grid, list, and magazine layouts.
struct StoryView: View {
    @ObservedObject var cache: StoryCache

    let story: Story

    let interaction: FeedDetailInteraction

    let showsHeaderBar: Bool

    let availableViewportHeight: CGFloat

    @StateObject private var heightModel: InlineStoryHeightModel
    @State private var measurementToken = 0
    @State private var pagedPreferenceRevision = 0

    init(
        cache: StoryCache,
        story: Story,
        interaction: FeedDetailInteraction,
        showsHeaderBar: Bool = true,
        availableViewportHeight: CGFloat = 0
    ) {
        _cache = ObservedObject(wrappedValue: cache)
        self.story = story
        self.interaction = interaction
        self.showsHeaderBar = showsHeaderBar
        self.availableViewportHeight = availableViewportHeight
        _heightModel = StateObject(wrappedValue: InlineStoryHeightModel(initialStoryHash: story.hash))
    }

    private var isInlinePagedEnabled: Bool {
        let _ = pagedPreferenceRevision
        #if targetEnvironment(macCatalyst)
        return false
        #else
        return DuoPagedReaderPreferences.isSinglePagePagedEnabled()
        #endif
    }

    private var effectiveContentHeight: CGFloat {
        if isInlinePagedEnabled {
            return InlineStoryLayout.pagedViewportHeight(
                availableHeight: availableViewportHeight,
                includesHeaderBar: showsHeaderBar,
                bottomBarInset: cache.bottomBarInset
            )
        }
        return heightModel.height
    }

    private var presentedContainerHeight: CGFloat {
        InlineStoryLayout.presentedContainerHeight(
            phase: cache.inlineStoryPhase,
            contentHeight: effectiveContentHeight,
            includesHeaderBar: showsHeaderBar
        )
    }

    private var presentedContentOpacity: Double {
        InlineStoryLayout.presentedContentOpacity(phase: cache.inlineStoryPhase)
    }

    private var outerHeightUpdateAnimation: Animation? {
        switch cache.inlineStoryPhase {
        case .expanded:
            return .easeInOut(duration: 0.22)
        case .expanding:
            return InlineStoryLayout.expandAnimation
        case .collapsed, .collapsing:
            return nil
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            if showsHeaderBar {
                StoryHeaderView(cache: cache, story: story, interaction: interaction)
                    .allowsHitTesting(cache.inlineStoryPhase != .collapsing && cache.inlineStoryPhase != .collapsed)
            }
            InlineStoryFeedBarView(
                cache: cache,
                story: story,
                scrollMetrics: .zero,
                isPinnedHeader: false
            )
            StoryPagesView(
                appDelegate: cache.appDelegate,
                story: story,
                interaction: interaction,
                heightModel: heightModel,
                measurementToken: measurementToken,
                isInlinePagedEnabled: isInlinePagedEnabled,
                effectiveContentHeight: effectiveContentHeight
            )
            .frame(height: effectiveContentHeight)
            .background(
                GeometryReader { geo in
                    let frame = geo.frame(in: .named("feedDetailScroll"))
                    Color.clear.preference(
                        key: InlineStoryFeedBarScrollKey.self,
                        value: InlineStoryFeedBarScrollMetrics(
                            minY: frame.minY,
                            maxY: frame.maxY,
                            storyHash: story.hash
                        )
                    )
                }
            )
            .animation(cache.inlineStoryPhase == .expanded ? .easeInOut(duration: 0.22) : nil, value: effectiveContentHeight)
        }
        .frame(height: presentedContainerHeight, alignment: .top)
        .clipped()
        .opacity(presentedContentOpacity)
        .animation(outerHeightUpdateAnimation, value: effectiveContentHeight)
        .onAppear {
            heightModel.prepare(for: story.hash)
            measurementToken &+= 1
        }
        .onChange(of: story.hash) { _, newHash in
            heightModel.prepare(for: newHash)
            measurementToken &+= 1
        }
        .onChange(of: cache.inlineStoryResetHeightToken) { _, _ in
            heightModel.prepare(for: story.hash, resetHeightForFreshExpand: true)
            measurementToken &+= 1
        }
        .onReceive(NotificationCenter.default.publisher(for: InlineStoryLayout.heightDidChangeNotification)) { notification in
            guard !isInlinePagedEnabled else { return }
            if let page = notification.object as? StoryDetailObjCViewController,
               let currentPage = cache.appDelegate.storyPagesViewController?.currentPage,
               page !== currentPage {
                return
            }
            heightModel.prepare(for: story.hash)
            if let userInfo = notification.userInfo,
               let rawNumber = userInfo["height"] as? NSNumber {
                let postedHash = (userInfo["story_hash"] as? String) ?? story.hash
                if postedHash == story.hash {
                    heightModel.applyMeasuredHeight(CGFloat(rawNumber.doubleValue), for: story.hash)
                    return
                }
            }
            measurementToken &+= 1
        }
        .onReceive(NotificationCenter.default.publisher(for: ReaderAppearance.didChangeNotification)) { _ in
            measurementToken &+= 1
        }
        .onReceive(NotificationCenter.default.publisher(for: DuoPagedReaderPreferences.didChangeNotification)) { _ in
            pagedPreferenceRevision &+= 1
            measurementToken &+= 1
        }
    }
}

struct StoryHeaderView: View {
    let cache: StoryCache

    let story: Story

    let interaction: FeedDetailInteraction

    var body: some View {
        ZStack {
            Color.themed([0xFFFDEF, 0xEEE0CE, 0x303A40, 0x000000])

            HStack(spacing: 12) {
                if cache.settings.preview.isLeft, let image = previewImage {
                    gridPreview(image: image)
                        .padding(.leading, 40)
                }

                Text(story.title)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .padding(.leading, cache.settings.preview.isLeft && previewImage != nil ? 0 : 16)
                    .animation(.easeInOut(duration: 0.18), value: story.hash)

                Spacer(minLength: 8)

                if !cache.settings.preview.isLeft, let image = previewImage {
                    gridPreview(image: image)
                }

                Text(story.dateString)
                    .lineLimit(1)
                    .animation(.easeInOut(duration: 0.18), value: story.hash)

                Image(systemName: "chevron.up")
                    .font(.system(size: 12, weight: .semibold))
                    .opacity(0.65)
                    .padding(.trailing, 16)
            }
        }
        .font(.custom("WhitneySSm-Medium", size: 14, relativeTo: .body))
        .foregroundColor(Color.themed([0x686868, 0xA0A0A0]))
        .frame(height: InlineStoryLayout.headerHeight)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .contentShape(Rectangle())
        .onTapGesture {
            interaction.hid(story: story)
        }
    }

    var previewImage: UIImage? {
        guard cache.settings.preview != .none, let image = cache.appDelegate.cachedImage(forStoryHash: story.hash), image.isKind(of: UIImage.self) else {
            return nil
        }

        return image
    }

    @ViewBuilder
    func gridPreview(image: UIImage) -> some View {
        Image(uiImage: image)
            .resizable()
            .scaledToFill()
            .frame(width: 76, height: 36)
            .clipShape(RoundedRectangle(cornerRadius: 6))
    }
}

struct StoryPagesView: UIViewControllerRepresentable {
    typealias UIViewControllerType = StoryPagesViewController

    final class Coordinator {
        var lastLoadedStoryHash: String?
        var lastMeasuredWidth: CGFloat = 0
        var lastAppliedHeight: CGFloat = 0
        var lastMeasurementToken: Int = -1
        var lastInlinePagedEnabled: Bool = false
        var measurementGeneration: UInt64 = 0
    }

    let appDelegate: NewsBlurAppDelegate

    let story: Story

    let interaction: FeedDetailInteraction

    @ObservedObject var heightModel: InlineStoryHeightModel

    let measurementToken: Int

    let isInlinePagedEnabled: Bool

    let effectiveContentHeight: CGFloat

    func makeCoordinator() -> Coordinator {
        Coordinator()
    }

    func makeUIViewController(context: Context) -> StoryPagesViewController {
        appDelegate.detailViewController.prepareStoriesForGridView()
        let storyPagesViewController = appDelegate.storyPagesViewController!
        configureInlineScrolling(for: storyPagesViewController)
        return storyPagesViewController
    }

    func sizeThatFits(_ proposal: ProposedViewSize,
                      uiViewController: StoryPagesViewController,
                      context: Context) -> CGSize {
        let width = proposal.width ?? max(uiViewController.view.bounds.width, 320)
        return CGSize(width: width, height: effectiveContentHeight)
    }

    func updateUIViewController(_ storyPagesViewController: StoryPagesViewController, context: Context) {
        let coordinator = context.coordinator
        let storyHash = story.hash
        let storyChanged = coordinator.lastLoadedStoryHash != storyHash
        let pagedModeChanged = coordinator.lastInlinePagedEnabled != isInlinePagedEnabled
        coordinator.lastInlinePagedEnabled = isInlinePagedEnabled

        configureInlineScrolling(for: storyPagesViewController)

        if storyChanged {
            coordinator.lastLoadedStoryHash = storyHash
            interaction.reading(story: story)

            let location = appDelegate.storiesCollection.locationOfActiveStory()
            if storyPagesViewController.isDuoPagedReaderActive {
                if location >= 0,
                   storyPagesViewController.duoPagedReaderViewController?.isAlreadyShowingStory(atLocation: location) != true {
                    storyPagesViewController.duoPagedReaderViewController?.openStory(atLocation: location, restoreFraction: 0, hideHUD: true)
                }
            } else {
                let currentPage = storyPagesViewController.currentPage
                if location >= 0,
                   currentPage?.activeStoryId != storyHash || currentPage?.pageIndex != location {
                    storyPagesViewController.updatePage(withActiveStory: location, updateFeedDetail: false)
                }

                if let scrollView = storyPagesViewController.currentPage?.webView?.scrollView {
                    if scrollView.contentOffset != .zero {
                        scrollView.contentOffset = .zero
                    }
                    scrollView.isScrollEnabled = false
                }
            }
        }

        let targetWidth = max(storyPagesViewController.view.bounds.width, 320)
        let desiredSize = CGSize(width: targetWidth, height: effectiveContentHeight)
        if storyPagesViewController.preferredContentSize != desiredSize {
            storyPagesViewController.preferredContentSize = desiredSize
        }
        if abs(effectiveContentHeight - coordinator.lastAppliedHeight) > 0.5 || pagedModeChanged {
            coordinator.lastAppliedHeight = effectiveContentHeight
            markLayoutDirty(from: storyPagesViewController.view)
        }

        storyPagesViewController.updateDuoPagedReaderMode()
        if storyPagesViewController.isDuoPagedReaderActive {
            if pagedModeChanged {
                storyPagesViewController.duoPagedReaderViewController?.reassertActiveSpreadLayout()
            }
            return
        }

        let widthChanged = abs(targetWidth - coordinator.lastMeasuredWidth) >= 2
        let tokenChanged = coordinator.lastMeasurementToken != measurementToken
        if storyChanged || widthChanged || tokenChanged || pagedModeChanged {
            coordinator.lastMeasuredWidth = targetWidth
            coordinator.lastMeasurementToken = measurementToken
            scheduleHeightMeasurement(
                in: storyPagesViewController,
                storyHash: storyHash,
                targetWidth: targetWidth,
                coordinator: coordinator
            )
        }
    }

    private func configureInlineScrolling(for storyPagesViewController: StoryPagesViewController) {
        // FeedDetailStoryView.swift disables inner article scrolling and vertical pager scrolling so
        // the enclosing FeedDetailGridView ScrollView owns all vertical gestures.
        let pages: [StoryDetailViewController?] = [
            storyPagesViewController.currentPage,
            storyPagesViewController.nextPage,
            storyPagesViewController.previousPage,
        ]
        for page in pages {
            page?.webView?.scrollView.isScrollEnabled = false
        }
        if !storyPagesViewController.isHorizontal {
            storyPagesViewController.scrollView?.isScrollEnabled = false
        }
    }

    private func scheduleHeightMeasurement(
        in storyPagesViewController: StoryPagesViewController,
        storyHash: String,
        targetWidth: CGFloat,
        coordinator: Coordinator
    ) {
        guard let currentPage = storyPagesViewController.currentPage,
              let webView = currentPage.webView else {
            return
        }

        coordinator.measurementGeneration &+= 1
        let generation = coordinator.measurementGeneration

        webView.evaluateJavaScript(InlineStoryLayout.installHeightObserverScript) { [weak storyPagesViewController] result, _ in
            guard let number = result as? NSNumber else {
                return
            }
            let measuredHeight = CGFloat(number.doubleValue)
            Task { @MainActor in
                guard coordinator.measurementGeneration == generation,
                      heightModel.activeStoryHash == storyHash else {
                    return
                }
                guard let pagesVC = storyPagesViewController,
                      pagesVC.currentPage?.activeStoryId == nil || pagesVC.currentPage?.activeStoryId == storyHash else {
                    return
                }
                if heightModel.applyMeasuredHeight(measuredHeight, for: storyHash) {
                    let width = max(pagesVC.view.bounds.width, targetWidth)
                    pagesVC.preferredContentSize = CGSize(width: width, height: heightModel.height)
                    markLayoutDirty(from: pagesVC.view)
                }
            }
        }
    }

    private func markLayoutDirty(from view: UIView) {
        view.invalidateIntrinsicContentSize()
        var current: UIView? = view
        while let node = current, !(node is UIWindow) {
            node.setNeedsLayout()
            current = node.superview
        }
    }
}

struct StoryFeedBarView: View {
    let cache: StoryCache
    
    let story: Story
    
    var body: some View {
        GeometryReader { geometry in
            if let feed = story.feed, let color = feed.colorBarLeft {
                Path { path in
                    path.move(to: CGPoint(x: 0, y: 0))
                    path.addLine(to: CGPoint(x: geometry.size.width, y: 0))
                }
                .stroke(Color(color), lineWidth: 4)
            }
            
            if let feed = story.feed, let color = feed.colorBarRight {
                Path { path in
                    path.move(to: CGPoint(x: 0, y: 4))
                    path.addLine(to: CGPoint(x: geometry.size.width, y: 4))
                }
                .stroke(Color(color), lineWidth: 4)
            }
        }
    }
}
