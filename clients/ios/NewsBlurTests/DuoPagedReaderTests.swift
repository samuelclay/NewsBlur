//
//  DuoPagedReaderTests.swift
//  NewsBlurTests
//
//  Verifies iPhone Duo 2-up paginated reader eligibility, crease-aligned geometry,
//  reversible continuous multi-story spreads, shared-spread active/mark-read rules,
//  Kindle-style customizable footers, scrubber jump-back state, and live WKWebView pagination.
//

import XCTest
import WebKit
@testable import NewsBlur

final class Test_DuoPagedReader: XCTestCase {
    private var suiteName: String!
    private var defaults: UserDefaults!

    override func setUp() {
        super.setUp()
        suiteName = "com.newsblur.tests.duopaged.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suiteName)!
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suiteName)
        defaults = nil
        suiteName = nil
        super.tearDown()
    }

    // MARK: - Activation Eligibility

    func test_activationEnabledOnlyInLandscapeDuoFullscreenWithPagedPreference() {
        let landscape = CGSize(width: 960, height: 740)
        let portrait = CGSize(width: 740, height: 960)

        XCTAssertTrue(
            DuoPagedActivationDecision.shouldUsePagedMode(
                isDuoFullscreen: true,
                isPhoneOrCompact: false,
                isDiscoverVisible: false,
                hasStory: true,
                containerSize: landscape,
                isPagedPreferenceEnabled: true
            )
        )

        // Portrait / tabletop inner display falls back to continuous scrolling.
        XCTAssertFalse(
            DuoPagedActivationDecision.shouldUsePagedMode(
                isDuoFullscreen: true,
                isPhoneOrCompact: false,
                isDiscoverVisible: false,
                hasStory: true,
                containerSize: portrait,
                isPagedPreferenceEnabled: true
            )
        )

        // Closed / compact outer display falls back to continuous scrolling.
        XCTAssertFalse(
            DuoPagedActivationDecision.shouldUsePagedMode(
                isDuoFullscreen: true,
                isPhoneOrCompact: true,
                isDiscoverVisible: false,
                hasStory: true,
                containerSize: landscape,
                isPagedPreferenceEnabled: true
            )
        )

        // Split-pane (non-fullscreen) Duo stays in standard scrolling layout.
        XCTAssertFalse(
            DuoPagedActivationDecision.shouldUsePagedMode(
                isDuoFullscreen: false,
                isPhoneOrCompact: false,
                isDiscoverVisible: false,
                hasStory: true,
                containerSize: landscape,
                isPagedPreferenceEnabled: true
            )
        )

        // Turning off the Paged preference restores continuous scrolling.
        XCTAssertFalse(
            DuoPagedActivationDecision.shouldUsePagedMode(
                isDuoFullscreen: true,
                isPhoneOrCompact: false,
                isDiscoverVisible: false,
                hasStory: true,
                containerSize: landscape,
                isPagedPreferenceEnabled: false
            )
        )
    }

    // MARK: - Symmetric 2-up Geometry & Physical Crease

    func test_spreadGeometryMaintainsEqualColumnsAcrossFlatAndFoldedCrease() {
        let flat = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 740),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )
        XCTAssertTrue(flat.isValid)
        XCTAssertEqual(flat.leftPageFrame.size, flat.rightPageFrame.size)
        XCTAssertEqual(flat.spreadFrame.width, flat.columnWidth * 2 + flat.columnGap, accuracy: 0.5)
        XCTAssertEqual(flat.creaseCenterX, 480, accuracy: 0.5)
        XCTAssertLessThan(flat.leftPageFrame.maxX, flat.creaseCenterX)
        XCTAssertGreaterThan(flat.rightPageFrame.minX, flat.creaseCenterX)

        // Physical fold crease shifted slightly off center keeps columns identical and clear of the crease.
        let crease = CGRect(x: 468, y: 0, width: 28, height: 740)
        let folded = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 740),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: crease,
            showsFooter: true
        )
        XCTAssertEqual(folded.leftPageFrame.size, folded.rightPageFrame.size)
        XCTAssertLessThan(folded.leftPageFrame.maxX, crease.minX)
        XCTAssertGreaterThan(folded.rightPageFrame.minX, crease.maxX)

        // Turning the footer off recovers vertical reading room while keeping columns identical.
        let noFooter = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 740),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: false
        )
        XCTAssertGreaterThan(noFooter.columnHeight, flat.columnHeight)
        XCTAssertEqual(noFooter.columnWidth, flat.columnWidth)

        // Symmetric outer margins clear a 64pt vertical side rail on BOTH left and right edges.
        let railSafe = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 840, height: 760),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true,
            minimumOuterMargin: 76
        )
        XCTAssertGreaterThanOrEqual(railSafe.leftPageFrame.minX, 76)
        XCTAssertLessThanOrEqual(railSafe.rightPageFrame.maxX, 840 - 76)
        XCTAssertEqual(railSafe.leftPageFrame.size, railSafe.rightPageFrame.size)
    }

    // MARK: - Continuous Multi-Story Spread Stream

    func test_continuousStreamFlowsAcrossOddAndSinglePageStoriesAndReversesExactly() {
        // Story 0: 3 pages, Story 1: 2 pages, Story 2: 1 page, Story 3: 4 pages.
        let pageCounts = [3, 2, 1, 4]
        let provider: (Int) -> Int = { pageCounts[$0] }

        guard var spread = DuoBookStreamModel.spreadAnchored(
            atStoryLocation: 0,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        ) else {
            return XCTFail("Expected initial spread")
        }

        var forwardSpreads: [DuoBookSpread] = [spread]
        while let next = DuoBookStreamModel.nextSpread(from: spread, totalStories: pageCounts.count, pageCountForStory: provider) {
            forwardSpreads.append(next)
            spread = next
        }

        // Expected 5 continuous 2-up spreads across 10 total pages:
        // 0: [S0[0] | S0[1]]
        // 1: [S0[2] | S1[0]]  <- Story 1 starts on the right half!
        // 2: [S1[1] | S2[0]]  <- Story 2 (1 page) sits on the right half!
        // 3: [S3[0] | S3[1]]
        // 4: [S3[2] | S3[3]]
        XCTAssertEqual(forwardSpreads.count, 5)
        XCTAssertEqual(forwardSpreads[0].left.storyLocation, 0)
        XCTAssertEqual(forwardSpreads[0].left.pageIndexInStory, 0)
        XCTAssertEqual(forwardSpreads[0].right?.storyLocation, 0)
        XCTAssertEqual(forwardSpreads[0].right?.pageIndexInStory, 1)

        XCTAssertTrue(forwardSpreads[1].isCrossStoryBoundary)
        XCTAssertEqual(forwardSpreads[1].left.storyLocation, 0)
        XCTAssertEqual(forwardSpreads[1].left.pageIndexInStory, 2)
        XCTAssertEqual(forwardSpreads[1].right?.storyLocation, 1)
        XCTAssertEqual(forwardSpreads[1].right?.pageIndexInStory, 0)

        XCTAssertTrue(forwardSpreads[2].isCrossStoryBoundary)
        XCTAssertEqual(forwardSpreads[2].left.storyLocation, 1)
        XCTAssertEqual(forwardSpreads[2].left.pageIndexInStory, 1)
        XCTAssertEqual(forwardSpreads[2].right?.storyLocation, 2)
        XCTAssertEqual(forwardSpreads[2].right?.pageIndexInStory, 0)

        XCTAssertEqual(forwardSpreads[3].left.storyLocation, 3)
        XCTAssertEqual(forwardSpreads[3].left.pageIndexInStory, 0)
        XCTAssertEqual(forwardSpreads[4].right?.storyLocation, 3)
        XCTAssertEqual(forwardSpreads[4].right?.pageIndexInStory, 3)

        // Stepping backward must reproduce the exact sequence in reverse.
        var backwardSpreads: [DuoBookSpread] = [spread]
        while let prev = DuoBookStreamModel.previousSpread(from: spread, totalStories: pageCounts.count, pageCountForStory: provider) {
            backwardSpreads.append(prev)
            spread = prev
        }
        XCTAssertEqual(backwardSpreads.reversed(), forwardSpreads)
    }

    func test_reconcilePreservesReadingPlaceWhenPageCountGrows() {
        var counts = [4, 2]
        let initial = DuoBookStreamModel.spreadAnchored(
            atStoryLocation: 0,
            pageIndex: 2,
            totalStories: counts.count,
            pageCountForStory: { counts[$0] }
        )!

        // Font size doubled: Story 0 grows from 4 pages to 8 pages; reader at page 2 (50%) maps to page 4.
        counts[0] = 8
        let reconciled = DuoBookStreamModel.reconcile(
            current: initial,
            updatedStoryLocation: 0,
            previousPageCount: 4,
            newPageCount: 8,
            totalStories: counts.count,
            pageCountForStory: { counts[$0] }
        )
        XCTAssertEqual(reconciled.left.storyLocation, 0)
        XCTAssertEqual(reconciled.left.pageIndexInStory, 4)
        XCTAssertEqual(reconciled.left.totalPagesInStory, 8)
        XCTAssertEqual(reconciled.right?.storyLocation, 0)
        XCTAssertEqual(reconciled.right?.pageIndexInStory, 5)
    }

    func test_sharedSpreadMarksBothStoriesReadWhileKeepingLeftStoryActiveUntilRightTapped() {
        let counts = [3, 2]
        let spread0 = DuoBookStreamModel.spreadAnchored(atStoryLocation: 0, totalStories: 2, pageCountForStory: { counts[$0] })!
        let boundarySpread = DuoBookStreamModel.nextSpread(from: spread0, totalStories: 2, pageCountForStory: { counts[$0] })!

        XCTAssertEqual(DuoBookStreamModel.storyLocationsToMarkRead(for: boundarySpread), [0, 1])
        XCTAssertEqual(DuoBookStreamModel.activeStoryLocation(for: boundarySpread, focusedSide: .left), 0)
        XCTAssertEqual(DuoBookStreamModel.activeStoryLocation(for: boundarySpread, focusedSide: .right), 1)
    }

    // MARK: - Kindle-Style Footers & Scrubber Jump-Back

    func test_footerPreferencesCycleIndependentlyAndFormatAllMetrics() {
        XCTAssertTrue(DuoPagedReaderPreferences.isPagedEnabled(defaults: defaults))
        XCTAssertTrue(DuoPagedReaderPreferences.isFooterEnabled(defaults: defaults))
        XCTAssertEqual(DuoPagedReaderPreferences.leftFooterMetric(defaults: defaults), .pageInStory)
        XCTAssertEqual(DuoPagedReaderPreferences.rightFooterMetric(defaults: defaults), .timeLeftInStory)

        // Cycling left leaves right untouched and wraps across every metric including .off.
        var seen: [DuoPagedFooterMetric] = [DuoPagedReaderPreferences.leftFooterMetric(defaults: defaults)]
        for _ in 0..<DuoPagedFooterMetric.allCases.count {
            seen.append(DuoPagedReaderPreferences.cycleLeftFooter(defaults: defaults))
        }
        XCTAssertEqual(seen.first, seen.last)
        XCTAssertEqual(Set(seen).count, DuoPagedFooterMetric.allCases.count)
        XCTAssertEqual(DuoPagedReaderPreferences.rightFooterMetric(defaults: defaults), .timeLeftInStory)

        let ctx = DuoPagedFooterContext(
            pageIndexInStory: 2,
            totalPagesInStory: 10,
            totalReadingMinutes: 10,
            unreadCount: 12,
            storyPositionInFeed: 4,
            totalStoriesInFeed: 25,
            storyTitle: "Technology Isn't Destiny",
            feedName: "Li's Newsletter"
        )
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .pageInStory, context: ctx).contains("3"))
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .pageInStory, context: ctx).contains("10"))
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .timeLeftInStory, context: ctx).contains("8"))
        XCTAssertEqual(DuoPagedFooterFormatter.text(for: .storyProgressPercent, context: ctx), "30%")
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .unreadCount, context: ctx).contains("12"))
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .storyNumber, context: ctx).contains("4"))
        XCTAssertEqual(DuoPagedFooterFormatter.text(for: .storyTitle, context: ctx), "Technology Isn't Destiny")
        XCTAssertEqual(DuoPagedFooterFormatter.text(for: .feedName, context: ctx), "Li's Newsletter")
        XCTAssertFalse(DuoPagedFooterFormatter.text(for: .clock, context: ctx).isEmpty)
        XCTAssertEqual(DuoPagedFooterFormatter.text(for: .off, context: ctx), "")

        // Final page of a 1-minute story shows "< 1 min left" and 0 unread shows "All read".
        let lastPageCtx = DuoPagedFooterContext(
            pageIndexInStory: 0,
            totalPagesInStory: 1,
            totalReadingMinutes: 1,
            unreadCount: 0,
            storyPositionInFeed: 1,
            totalStoriesInFeed: 1,
            storyTitle: "Short",
            feedName: "Feed"
        )
        XCTAssertTrue(DuoPagedFooterFormatter.text(for: .timeLeftInStory, context: lastPageCtx).contains("< 1"))
        XCTAssertFalse(DuoPagedFooterFormatter.text(for: .unreadCount, context: lastPageCtx).isEmpty)

        // Master toggle hides footer summary cleanly.
        DuoPagedReaderPreferences.setFooterEnabled(false, defaults: defaults)
        XCTAssertEqual(DuoPagedReaderPreferences.footerSummary(defaults: defaults), NBLocalization.text("Off"))
    }

    // MARK: - Universal 1-Up & 2-Up Activation, Preferences, Geometry, Stream & Chrome

    func test_universalActivationMatrixAcrossPhoneDuoIPadAndMac() {
        let phonePortrait = CGSize(width: 393, height: 852)
        let phoneLandscape = CGSize(width: 852, height: 393)
        let duoLandscape = CGSize(width: 960, height: 740)
        let duoSplitRight = CGSize(width: 560, height: 740)
        let duoPortrait = CGSize(width: 740, height: 960)
        let iPadWideLandscape = CGSize(width: 1024, height: 740)
        let iPadThresholdLandscape = CGSize(width: 760, height: 700)
        let iPadNarrowLandscape = CGSize(width: 759, height: 700)
        let iPadPortrait = CGSize(width: 768, height: 1024)

        // Regular iPhone (portrait & landscape): candidate is always 1-up; disabled until Single-Page Paged is enabled.
        for size in [phonePortrait, phoneLandscape] {
            XCTAssertEqual(
                DuoPagedActivationDecision.candidateLayoutMode(
                    isMac: false, isDuoFullscreen: false, isPad: false, isPhoneOrCompact: true,
                    isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                    containerSize: size
                ),
                .singlePage
            )
            XCTAssertEqual(
                DuoPagedActivationDecision.resolvedLayoutMode(
                    isMac: false, isDuoFullscreen: false, isPad: false, isPhoneOrCompact: true,
                    isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                    hasStory: true, containerSize: size, singlePagePagedEnabled: false, twoUpPagedEnabled: true
                ),
                .disabled
            )
            XCTAssertEqual(
                DuoPagedActivationDecision.resolvedLayoutMode(
                    isMac: false, isDuoFullscreen: false, isPad: false, isPhoneOrCompact: true,
                    isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                    hasStory: true, containerSize: size, singlePagePagedEnabled: true, twoUpPagedEnabled: false
                ),
                .singlePage
            )
        }

        // iPhone Duo: fullscreen landscape -> 2-up; split with Story Titles on left -> 1-up; fullscreen portrait -> 1-up.
        XCTAssertEqual(
            DuoPagedActivationDecision.resolvedLayoutMode(
                isMac: false, isDuoFullscreen: true, isPad: false, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                hasStory: true, containerSize: duoLandscape, singlePagePagedEnabled: false, twoUpPagedEnabled: true
            ),
            .twoUpSpread
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.resolvedLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: false, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: true,
                hasStory: true, containerSize: duoSplitRight, singlePagePagedEnabled: false, twoUpPagedEnabled: true
            ),
            .disabled
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.resolvedLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: false, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: true,
                hasStory: true, containerSize: duoSplitRight, singlePagePagedEnabled: true, twoUpPagedEnabled: false
            ),
            .singlePage
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.candidateLayoutMode(
                isMac: false, isDuoFullscreen: true, isPad: false, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                containerSize: duoPortrait
            ),
            .singlePage
        )

        // iPad: wide landscape >= 760pt without Story Titles beside story -> 2-up; split/narrow/portrait/inline -> 1-up.
        for wideSize in [iPadWideLandscape, iPadThresholdLandscape] {
            XCTAssertEqual(
                DuoPagedActivationDecision.candidateLayoutMode(
                    isMac: false, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                    isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                    containerSize: wideSize
                ),
                .twoUpSpread
            )
        }
        // iPad with Story Titles visible beside story stays 1-up even when pane is wide.
        XCTAssertEqual(
            DuoPagedActivationDecision.candidateLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: true,
                containerSize: iPadWideLandscape
            ),
            .singlePage
        )
        // iPad < 760pt wide, portrait, or inline Grid/Magazine/List card -> 1-up.
        XCTAssertEqual(
            DuoPagedActivationDecision.candidateLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                containerSize: iPadNarrowLandscape
            ),
            .singlePage
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.candidateLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                containerSize: iPadPortrait
            ),
            .singlePage
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.candidateLayoutMode(
                isMac: false, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: true, areStoryTitlesVisibleBesideStory: false,
                containerSize: iPadWideLandscape
            ),
            .singlePage
        )

        // Mac Catalyst and Discover Sites never activate paged mode.
        XCTAssertEqual(
            DuoPagedActivationDecision.resolvedLayoutMode(
                isMac: true, isDuoFullscreen: false, isPad: true, isPhoneOrCompact: false,
                isDiscoverVisible: false, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                hasStory: true, containerSize: iPadWideLandscape, singlePagePagedEnabled: true, twoUpPagedEnabled: true
            ),
            .disabled
        )
        XCTAssertEqual(
            DuoPagedActivationDecision.resolvedLayoutMode(
                isMac: false, isDuoFullscreen: true, isPad: false, isPhoneOrCompact: false,
                isDiscoverVisible: true, isInlineGridCard: false, areStoryTitlesVisibleBesideStory: false,
                hasStory: true, containerSize: duoLandscape, singlePagePagedEnabled: true, twoUpPagedEnabled: true
            ),
            .disabled
        )
    }

    func test_separateSinglePageAndTwoUpPreferencesIsolateDuoAndIPadDefaults() {
        // Fresh defaults: Single-Page = Scroll everywhere; Two-Page = Paged on Duo, Scroll on iPad.
        XCTAssertFalse(DuoPagedReaderPreferences.isSinglePagePagedEnabled(defaults: defaults))
        XCTAssertTrue(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: true, defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: false, defaults: defaults))

        // Enabling Single-Page does not alter iPad or Duo Two-Page settings.
        DuoPagedReaderPreferences.setSinglePagePagedEnabled(true, defaults: defaults)
        XCTAssertTrue(DuoPagedReaderPreferences.isSinglePagePagedEnabled(defaults: defaults))
        XCTAssertTrue(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: true, defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: false, defaults: defaults))

        // Enabling iPad Two-Page does not overwrite Duo Two-Page, and vice versa.
        DuoPagedReaderPreferences.setTwoUpPagedEnabled(true, isDuoDevice: false, defaults: defaults)
        DuoPagedReaderPreferences.setTwoUpPagedEnabled(false, isDuoDevice: true, defaults: defaults)
        XCTAssertTrue(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: false, defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.isTwoUpPagedEnabled(isDuoDevice: true, defaults: defaults))
        XCTAssertTrue(DuoPagedReaderPreferences.isSinglePagePagedEnabled(defaults: defaults))
    }

    func test_singlePageGeometryClearsDynamicIslandCentersWideMeasureAndSplitsFooter() {
        // Portrait iPhone with Dynamic Island (top safe area 59pt, bottom Home Bar 34pt).
        let phonePortrait = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 393, height: 852),
            safeAreaInsets: UIEdgeInsets(top: 59, left: 0, bottom: 34, right: 0),
            creaseFrame: nil,
            showsFooter: true,
            pageWidth: .standard,
            showsStatusBar: false,
            pagesPerSpread: 1
        )
        XCTAssertTrue(phonePortrait.isValid)
        XCTAssertTrue(phonePortrait.isSinglePage)
        XCTAssertEqual(phonePortrait.rightPageFrame, .zero)
        XCTAssertEqual(phonePortrait.spreadFrame, phonePortrait.leftPageFrame)
        XCTAssertGreaterThanOrEqual(phonePortrait.leftPageFrame.minY, 59,
                                    "1-up iPhone text must stay clear of the physical Dynamic Island even with status bar hidden")
        XCTAssertLessThanOrEqual(phonePortrait.leftFooterFrame.maxY, 852 - 34,
                                 "1-up footer must stay above the Home Indicator safe area")
        XCTAssertEqual(phonePortrait.leftFooterFrame.minX, phonePortrait.leftPageFrame.minX, accuracy: 0.5)
        XCTAssertEqual(phonePortrait.rightFooterFrame.maxX, phonePortrait.leftPageFrame.maxX, accuracy: 0.5)
        XCTAssertLessThan(phonePortrait.leftFooterFrame.maxX, phonePortrait.rightFooterFrame.minX)

        // Landscape iPhone with Dynamic Island on leading/trailing safe area (59pt).
        let phoneLandscape = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 852, height: 393),
            safeAreaInsets: UIEdgeInsets(top: 0, left: 59, bottom: 21, right: 59),
            creaseFrame: nil,
            showsFooter: true,
            pageWidth: .standard,
            showsStatusBar: false,
            pagesPerSpread: 1
        )
        XCTAssertGreaterThanOrEqual(phoneLandscape.leftPageFrame.minX, 59)
        XCTAssertLessThanOrEqual(phoneLandscape.leftPageFrame.maxX, 852 - 59)

        // Wide iPad / inline card honors all four width presets monotonically and centers comfortably.
        let widths = DuoPagedPageWidth.allCases.map { preset in
            DuoPagedSpreadGeometry.compute(
                containerSize: CGSize(width: 1000, height: 680),
                safeAreaInsets: .zero,
                creaseFrame: nil,
                showsFooter: true,
                pageWidth: preset,
                showsStatusBar: false,
                pagesPerSpread: 1
            )
        }
        XCTAssertLessThan(widths[0].columnWidth, widths[1].columnWidth)
        XCTAssertLessThan(widths[1].columnWidth, widths[2].columnWidth)
        XCTAssertLessThan(widths[2].columnWidth, widths[3].columnWidth)
        // Centered horizontally inside 1000pt canvas.
        XCTAssertEqual(widths[1].leftPageFrame.midX, 500, accuracy: 1.0)
        // Split / inline top inset stays compact (no wasted Dynamic Island gap).
        XCTAssertLessThanOrEqual(widths[1].leftPageFrame.minY, 20)
    }

    func test_singlePageStreamAdvancesOnePageAtATimeAcrossStoriesAndReversesExactly() {
        let pageCounts = [3, 1, 2]
        let provider: (Int) -> Int = { pageCounts[$0] }

        guard var page = DuoBookStreamModel.spreadAnchored(
            atStoryLocation: 0,
            pageIndex: 0,
            pagesPerSpread: 1,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        ) else {
            return XCTFail("Expected initial 1-up page")
        }

        var forwardPages: [DuoBookSpread] = [page]
        while let next = DuoBookStreamModel.nextSpread(
            from: page,
            pagesPerSpread: 1,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        ) {
            forwardPages.append(next)
            page = next
        }

        // 3 + 1 + 2 = 6 single pages, each with right == nil.
        XCTAssertEqual(forwardPages.count, 6)
        XCTAssertTrue(forwardPages.allSatisfy { $0.right == nil })
        XCTAssertEqual(forwardPages.map { ($0.left.storyLocation, $0.left.pageIndexInStory) }.map { "\($0.0):\($0.1)" },
                       ["0:0", "0:1", "0:2", "1:0", "2:0", "2:1"])

        // Stepping backward reverses every single page identically.
        var backwardPages: [DuoBookSpread] = [page]
        while let prev = DuoBookStreamModel.previousSpread(
            from: page,
            pagesPerSpread: 1,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        ) {
            backwardPages.append(prev)
            page = prev
        }
        XCTAssertEqual(backwardPages.reversed(), forwardPages)

        // Scrubber maps 1:1 to individual pages in 1-up mode.
        XCTAssertEqual(DuoBookStreamModel.spreadCount(forPageCount: 5, pagesPerSpread: 1), 5)
        XCTAssertEqual(DuoBookStreamModel.spreadIndexInStory(for: forwardPages[2], storyLocation: 0, pagesPerSpread: 1), 2)
        let scrubbed = DuoBookStreamModel.spreadForScrubber(
            spreadIndex: 1,
            inStoryLocation: 0,
            pagesPerSpread: 1,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        )
        XCTAssertEqual(scrubbed?.left.pageIndexInStory, 1)
        XCTAssertNil(scrubbed?.right)

        // Scroll fraction maps to every individual page (including odd pages like page 1).
        let restored = DuoBookStreamModel.spreadForScrollFraction(
            0.35,
            storyLocation: 0,
            pagesPerSpread: 1,
            totalStories: pageCounts.count,
            pageCountForStory: provider
        )
        XCTAssertEqual(restored?.left.pageIndexInStory, 1)
        XCTAssertNil(restored?.right)
    }

    @MainActor
    func test_singlePageBookFlipTransitionUsesSingleSheetWithoutCenterSpine() {
        let size = CGSize(width: 393, height: 852)
        let renderer = UIGraphicsImageRenderer(size: size)
        let outgoing = renderer.image { ctx in
            UIColor.white.setFill()
            ctx.fill(CGRect(origin: .zero, size: size))
        }
        let incoming = renderer.image { ctx in
            UIColor.systemGray6.setFill()
            ctx.fill(CGRect(origin: .zero, size: size))
        }

        let transition = DuoPagedTurnTransitionView(
            frame: CGRect(origin: .zero, size: size),
            style: .bookFlip,
            outgoingImage: outgoing,
            incomingImage: incoming,
            forward: true,
            horizontal: true,
            rightToLeft: false,
            spinePosition: size.width * 0.5,
            grabCrossFraction: 0.5,
            paperColor: .white,
            isDarkTheme: false,
            pagesPerSpread: 1
        )
        transition.setProgress(0.4)
        XCTAssertTrue(transition.isBookFlipFrontLeafVisible)
        XCTAssertFalse(transition.isBookFlipBackLeafVisible)

        transition.setProgress(1.0)
        XCTAssertFalse(transition.isBookFlipFrontLeafVisible)
        XCTAssertFalse(transition.isBookFlipBackLeafVisible)
    }

    func test_inlinePagedCardViewportHeightFitsVisiblePaneBelowHeader() {
        // Grid/Magazine card with 50pt StoryHeaderView inside an 800pt pane with 44pt bottom bar.
        let gridHeight = InlineStoryLayout.pagedViewportHeight(
            availableHeight: 800,
            includesHeaderBar: true,
            bottomBarInset: 44
        )
        XCTAssertEqual(gridHeight, 800 - InlineStoryLayout.headerHeight - 44 - 8)

        // List card omits StoryHeaderView so page gets the full 50pt back.
        let listHeight = InlineStoryLayout.pagedViewportHeight(
            availableHeight: 800,
            includesHeaderBar: false,
            bottomBarInset: 44
        )
        XCTAssertEqual(listHeight, gridHeight + InlineStoryLayout.headerHeight)

        // Never collapses below readable minimum on short windows; falls back cleanly for invalid height.
        XCTAssertEqual(
            InlineStoryLayout.pagedViewportHeight(availableHeight: 300, includesHeaderBar: true, bottomBarInset: 20),
            340
        )
        XCTAssertEqual(
            InlineStoryLayout.pagedViewportHeight(availableHeight: 0, includesHeaderBar: true, bottomBarInset: 0),
            InlineStoryLayout.initialHeight
        )
    }

    @MainActor
    func test_splitOneUpPagedModeSwitchesLiveAndPreservesStoryTitlesAndStatusBar() {
        let defaults = UserDefaults.standard
        let savedSingle = defaults.object(forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey)
        let savedTwoUp = defaults.object(forKey: DuoPagedReaderPreferences.pagedEnabledKey)
        let savedShowStatus = defaults.object(forKey: DuoPagedReaderPreferences.showStatusBarKey)
        defer {
            if let savedSingle { defaults.set(savedSingle, forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey) }
            else { defaults.removeObject(forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey) }
            if let savedTwoUp { defaults.set(savedTwoUp, forKey: DuoPagedReaderPreferences.pagedEnabledKey) }
            else { defaults.removeObject(forKey: DuoPagedReaderPreferences.pagedEnabledKey) }
            if let savedShowStatus { defaults.set(savedShowStatus, forKey: DuoPagedReaderPreferences.showStatusBarKey) }
            else { defaults.removeObject(forKey: DuoPagedReaderPreferences.showStatusBarKey) }
            defaults.synchronize()
        }

        defaults.set(false, forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey)
        defaults.set(true, forKey: DuoPagedReaderPreferences.pagedEnabledKey)
        defaults.set(false, forKey: DuoPagedReaderPreferences.showStatusBarKey)
        defaults.synchronize()

        let app = NewsBlurAppDelegate.shared()!
        let savedDetail = app.detailViewController
        let savedCollection = app.storiesCollection
        let savedActiveStory = app.activeStory
        defer {
            app.detailViewController = savedDetail
            app.storiesCollection = savedCollection
            app.activeStory = savedActiveStory
        }

        let collection = StoriesCollection()
        collection.activeFeedStories = [
            ["story_hash": "split:1", "story_title": "First Split Story", "story_feed_id": "101", "story_content": "<p>Hello</p>"],
            ["story_hash": "split:2", "story_title": "Second Split Story", "story_feed_id": "101", "story_content": "<p>World</p>"],
        ]
        collection.activeFeedStoryLocations = [0, 1]
        app.storiesCollection = collection
        app.activeStory = collection.activeFeedStories[0] as? [AnyHashable: Any]

        let detail = SplitOneUpTestDetailController()
        let pages = SplitOneUpTestStoryPagesController()
        pages.appDelegate = app
        detail.appDelegate = app
        detail.storyPagesViewController = pages
        app.detailViewController = detail

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        window.rootViewController = detail
        window.isHidden = false
        defer {
            window.isHidden = true
            window.rootViewController = nil
        }

        detail.loadViewIfNeeded()
        pages.loadViewIfNeeded()
        pages.view.frame = CGRect(x: 0, y: 0, width: 560, height: 740)
        detail.addChild(pages)
        detail.view.addSubview(pages.view)
        pages.didMove(toParent: detail)

        // Split view (Story Titles on left, Story on right): candidate is 1-up, starts in Scroll mode.
        XCTAssertEqual(pages.candidatePagedLayoutModeRaw, DuoPagedLayoutMode.singlePage.rawValue)
        pages.updateDuoPagedReaderMode()
        XCTAssertFalse(pages.isDuoPagedReaderActive)

        // Switching Single-Page to Paged activates 1-up immediately without hiding Story Titles or status bar!
        DuoPagedReaderPreferences.setSinglePagePagedEnabled(true)
        pages.changedDuoPagedMode()
        XCTAssertTrue(pages.isDuoPagedReaderActive)
        XCTAssertEqual(pages.activePagedLayoutModeRaw, DuoPagedLayoutMode.singlePage.rawValue)
        XCTAssertFalse(pages.isPagedChromeImmersive,
                       "Split 1-up with Story Titles on the left must not hide Story Titles chrome")
        XCTAssertFalse(pages.prefersDuoStatusBarHidden,
                       "Split 1-up must keep the system status bar visible while Story Titles is visible")
        XCTAssertFalse(detail.leftContainerView.isHidden)
        XCTAssertEqual(detail.verticalDividerViewLeadingConstraint.constant, 380, accuracy: 0.5)

        // Switching Single-Page back to Scroll deactivates 1-up live.
        DuoPagedReaderPreferences.setSinglePagePagedEnabled(false)
        pages.changedDuoPagedMode()
        XCTAssertFalse(pages.isDuoPagedReaderActive)
        XCTAssertEqual(pages.activePagedLayoutModeRaw, DuoPagedLayoutMode.disabled.rawValue)
    }

    @MainActor
    func test_compactPhoneOneUpPagedModeTogglesCustomToolbarAndStatusBarWithHUD() {
        let defaults = UserDefaults.standard
        let savedSingle = defaults.object(forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey)
        let savedShowStatus = defaults.object(forKey: DuoPagedReaderPreferences.showStatusBarKey)
        defer {
            if let savedSingle { defaults.set(savedSingle, forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey) }
            else { defaults.removeObject(forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey) }
            if let savedShowStatus { defaults.set(savedShowStatus, forKey: DuoPagedReaderPreferences.showStatusBarKey) }
            else { defaults.removeObject(forKey: DuoPagedReaderPreferences.showStatusBarKey) }
            defaults.synchronize()
        }

        defaults.set(true, forKey: DuoPagedReaderPreferences.singlePagePagedEnabledKey)
        defaults.set(false, forKey: DuoPagedReaderPreferences.showStatusBarKey)
        defaults.synchronize()

        let app = NewsBlurAppDelegate.shared()!
        let savedDetail = app.detailViewController
        let savedCollection = app.storiesCollection
        let savedActiveStory = app.activeStory
        defer {
            app.detailViewController = savedDetail
            app.storiesCollection = savedCollection
            app.activeStory = savedActiveStory
        }

        let collection = StoriesCollection()
        collection.activeFeedStories = [
            ["story_hash": "phone:1", "story_title": "Phone Story", "story_feed_id": "101", "story_content": "<p>Hello Phone</p>"],
        ]
        collection.activeFeedStoryLocations = [0]
        app.storiesCollection = collection
        app.activeStory = collection.activeFeedStories[0] as? [AnyHashable: Any]

        let detail = SplitOneUpTestDetailController()
        detail.simulatedCompact = true
        let pages = CompactPhoneOneUpTestStoryPagesController()
        pages.appDelegate = app
        detail.appDelegate = app
        detail.storyPagesViewController = pages
        app.detailViewController = detail

        let nav = UINavigationController(rootViewController: pages)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 393, height: 852))
        window.rootViewController = nav
        window.isHidden = false
        window.layoutIfNeeded()
        defer {
            window.isHidden = true
            window.rootViewController = nil
        }

        pages.loadViewIfNeeded()
        pages.view.frame = window.bounds
        pages.view.layoutIfNeeded()
        pages.updateDuoPagedReaderMode()

        XCTAssertTrue(pages.isDuoPagedReaderActive)
        XCTAssertEqual(pages.activePagedLayoutModeRaw, DuoPagedLayoutMode.singlePage.rawValue)
        XCTAssertTrue(pages.isPagedChromeImmersive)
        // Reading state (HUD hidden): toolbar & status bar hidden.
        XCTAssertTrue(pages.prefersDuoStatusBarHidden)
        XCTAssertTrue(pages.storyToolbar.isHidden)
        XCTAssertEqual(pages.storyToolbar.alpha, 0, accuracy: 0.01)

        // Tap center -> HUD visible: custom StoryToolbar + status bar appear together.
        pages.duoPagedReaderViewController.setHUDVisible(true, animated: false)
        XCTAssertFalse(pages.prefersDuoStatusBarHidden)
        XCTAssertFalse(pages.storyToolbar.isHidden)
        XCTAssertEqual(pages.storyToolbar.alpha, 1, accuracy: 0.01)
        XCTAssertTrue(pages.storyToolbar.isUserInteractionEnabled)

        // Tap center again -> HUD hidden: both hide cleanly again.
        pages.duoPagedReaderViewController.setHUDVisible(false, animated: false)
        XCTAssertTrue(pages.prefersDuoStatusBarHidden)
        XCTAssertTrue(pages.storyToolbar.isHidden)
        XCTAssertEqual(pages.storyToolbar.alpha, 0, accuracy: 0.01)
    }

    @MainActor
    func test_curlAndBookFlipTurnCapturesActualIncomingSpreadInsteadOfStaleOutgoingSpread() throws {
        let savedAnim = UserDefaults.standard.object(forKey: DuoPagedReaderPreferences.turnAnimationKey)
        let savedTexture = UserDefaults.standard.object(forKey: DuoPagedReaderPreferences.paperTextureKey)
        defer {
            if let savedAnim { UserDefaults.standard.set(savedAnim, forKey: DuoPagedReaderPreferences.turnAnimationKey) }
            else { UserDefaults.standard.removeObject(forKey: DuoPagedReaderPreferences.turnAnimationKey) }
            if let savedTexture { UserDefaults.standard.set(savedTexture, forKey: DuoPagedReaderPreferences.paperTextureKey) }
            else { UserDefaults.standard.removeObject(forKey: DuoPagedReaderPreferences.paperTextureKey) }
            UserDefaults.standard.synchronize()
        }
        UserDefaults.standard.set(0.0, forKey: DuoPagedReaderPreferences.paperTextureKey)

        let app = NewsBlurAppDelegate.shared()!
        let savedCollection = app.storiesCollection
        let savedActiveStory = app.activeStory
        let savedFeeds = app.dictFeeds
        defer {
            app.storiesCollection = savedCollection
            app.activeStory = savedActiveStory
            app.dictFeeds = savedFeeds
        }

        // Build a 4-column story: pages 0-1 are bright RED, pages 2-3 are bright GREEN.
        let redBlock = "<div style=\"height:520px;background:rgb(220,20,20);color:#fff;font-size:28px;\">PAGE_ONE_RED</div>"
        let greenBlock = "<div style=\"height:520px;background:rgb(20,185,40);color:#fff;font-size:28px;\">PAGE_TWO_GREEN</div>"
        let htmlContent = redBlock + redBlock + greenBlock + greenBlock

        let storyHash = "curl:1"
        let story0: [AnyHashable: Any] = [
            "story_hash": storyHash,
            "story_title": "Curl Stale Spread Repro",
            "story_feed_id": 901,
            "story_content": htmlContent,
            "story_permalink": "https://example.com/curl-repro",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: [storyHash])
        collection.storyCount = 1
        collection.storyLocationsCount = 1
        app.dictFeeds = ["901": ["id": "901", "feed_title": "Curl Test Feed"]]
        app.storiesCollection = collection
        app.activeStory = story0

        let pagedVC = DuoPagedReaderViewController()
        let window: UIWindow
        if let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first {
            window = UIWindow(windowScene: scene)
            window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        } else {
            window = UIWindow(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        }
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        window.layoutIfNeeded()
        defer {
            window.isHidden = true
            window.rootViewController = nil
        }

        pagedVC.applyLayoutMode(.twoUpSpread)
        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)

        let measuredPageCount = try waitForPagination(in: pagedVC, story: 0, minimumPages: 3)
        XCTAssertGreaterThanOrEqual(measuredPageCount, 3, "Repro story must paginate across at least 3 pages")

        // Verify both .curl and .bookFlip capture GREEN incoming pixels for Spread 1 (NOT RED Spread 0!).
        for style in [DuoPagedTurnAnimation.curl, DuoPagedTurnAnimation.bookFlip] {
            DuoPagedReaderPreferences.setTurnAnimation(style)
            pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
            pagedVC.lastCapturedIncomingSpreadImageForTesting = nil

            pagedVC.turnToNextSpread(animated: true)

            let captureDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
            while pagedVC.lastCapturedIncomingSpreadImageForTesting == nil && Date() < captureDeadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.02))
            }

            let incoming = try XCTUnwrap(
                pagedVC.lastCapturedIncomingSpreadImageForTesting,
                "Expected \(style.rawValue) turn to capture an incoming spread image"
            )
            let stats = Self.sampleRGBCounts(in: incoming)
            XCTAssertGreaterThan(
                stats.greenPixels,
                stats.redPixels * 2,
                "\(style.rawValue) incoming spread must show Spread 1's GREEN content, not Spread 0's stale RED page (green=\(stats.greenPixels), red=\(stats.redPixels))"
            )
            RunLoop.current.run(until: Date().addingTimeInterval(0.45))
        }
    }

    @MainActor
    private func waitForPagination(in reader: DuoPagedReaderViewController, story: Int,
                                   minimumPages: Int) throws -> Int {
        // DuoPagedReaderTests.swift waits for WebKit in the visible story and in the preloaded neighbor.
        // A pooled controller can already exist while its document is still blank.
        let deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        var count = 0
        while Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
            let pages = reader.children.compactMap { $0 as? StoryDetailViewController }
            guard let page = pages.first(where: { $0.pageIndex == story }),
                  page.hasStory, let web = page.webView, !web.isLoading, web.alpha > 0.9 else { continue }
            let measured = expectation(description: "Measure pages in story \(story)")
            web.evaluateJavaScript("typeof newsblurMeasureDuoPages === 'function' ? newsblurMeasureDuoPages().pageCount : 0") { result, _ in
                count = (result as? NSNumber)?.intValue ?? 0
                measured.fulfill()
            }
            wait(for: [measured], timeout: max(0, deadline.timeIntervalSinceNow))
            if count >= minimumPages { break }
        }
        return try XCTUnwrap(count >= minimumPages ? count : nil,
                             "Story \(story) had \(count) pages, expected at least \(minimumPages)")
    }

    private static func sampleRGBCounts(in image: UIImage) -> (redPixels: Int, greenPixels: Int) {
        guard let cg = image.cgImage else { return (0, 0) }
        let width = cg.width
        let height = cg.height
        let bytesPerRow = width * 4
        var buffer = [UInt8](repeating: 0, count: height * bytesPerRow)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: &buffer,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: bytesPerRow,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return (0, 0) }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))

        var redCount = 0
        var greenCount = 0
        let step = 8
        for y in stride(from: 0, to: height, by: step) {
            let rowOffset = y * bytesPerRow
            for x in stride(from: 0, to: width, by: step) {
                let idx = rowOffset + x * 4
                let r = Int(buffer[idx])
                let g = Int(buffer[idx + 1])
                let b = Int(buffer[idx + 2])
                if r > 150 && g < 90 && b < 90 {
                    redCount += 1
                } else if g > 130 && r < 90 && b < 90 {
                    greenCount += 1
                }
            }
        }
        return (redCount, greenCount)
    }

    private static func sampleRGBCounts(in image: UIImage, xFractionRange: ClosedRange<CGFloat>) -> (redPixels: Int, greenPixels: Int, bluePixels: Int) {
        guard let cg = image.cgImage else { return (0, 0, 0) }
        let width = cg.width
        let height = cg.height
        let bytesPerRow = width * 4
        var buffer = [UInt8](repeating: 0, count: height * bytesPerRow)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: &buffer,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: bytesPerRow,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return (0, 0, 0) }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))

        let minX = max(0, Int(CGFloat(width) * xFractionRange.lowerBound))
        let maxX = min(width, Int(CGFloat(width) * xFractionRange.upperBound))
        var redCount = 0
        var greenCount = 0
        var blueCount = 0
        let step = 8
        for y in stride(from: 0, to: height, by: step) {
            let rowOffset = y * bytesPerRow
            for x in stride(from: minX, to: maxX, by: step) {
                let idx = rowOffset + x * 4
                let r = Int(buffer[idx])
                let g = Int(buffer[idx + 1])
                let b = Int(buffer[idx + 2])
                if r > 150 && g < 90 && b < 90 {
                    redCount += 1
                } else if g > 130 && r < 90 && b < 90 {
                    greenCount += 1
                } else if b > 150 && r < 90 && g < 110 {
                    blueCount += 1
                }
            }
        }
        return (redCount, greenCount, blueCount)
    }

    @MainActor
    func test_curlAndBookFlipCapturesCrossStoryBoundaryOneUpAndRapidConsecutiveTurns() throws {
        let savedAnim = UserDefaults.standard.object(forKey: DuoPagedReaderPreferences.turnAnimationKey)
        let savedTexture = UserDefaults.standard.object(forKey: DuoPagedReaderPreferences.paperTextureKey)
        defer {
            if let savedAnim { UserDefaults.standard.set(savedAnim, forKey: DuoPagedReaderPreferences.turnAnimationKey) }
            else { UserDefaults.standard.removeObject(forKey: DuoPagedReaderPreferences.turnAnimationKey) }
            if let savedTexture { UserDefaults.standard.set(savedTexture, forKey: DuoPagedReaderPreferences.paperTextureKey) }
            else { UserDefaults.standard.removeObject(forKey: DuoPagedReaderPreferences.paperTextureKey) }
            UserDefaults.standard.synchronize()
        }
        UserDefaults.standard.set(0.35, forKey: DuoPagedReaderPreferences.paperTextureKey)

        let app = NewsBlurAppDelegate.shared()!
        let savedCollection = app.storiesCollection
        let savedActiveStory = app.activeStory
        let savedFeeds = app.dictFeeds
        defer {
            app.storiesCollection = savedCollection
            app.activeStory = savedActiveStory
            app.dictFeeds = savedFeeds
        }

        // Story 0: exactly 3 columns (pages 0-1 RED, page 2 GREEN) so Spread 1 is a cross-story boundary
        // [Story 0 page 2 (GREEN) | Story 1 page 0 (BLUE)].
        let redBlock0 = "<div style=\"height:360px;background:rgb(220,20,20);color:#fff;font-size:28px;break-after:column;-webkit-column-break-after:always;\">STORY_A_RED_0</div>"
        let redBlock1 = "<div style=\"height:460px;background:rgb(220,20,20);color:#fff;font-size:28px;break-after:column;-webkit-column-break-after:always;\">STORY_A_RED_1</div>"
        let greenBlock = "<div style=\"height:460px;background:rgb(20,185,40);color:#fff;font-size:28px;\">STORY_A_GREEN</div>"
        let blueBlock = "<div style=\"height:420px;background:rgb(25,70,220);color:#fff;font-size:28px;\">STORY_B_BLUE</div>"

        let story0: [AnyHashable: Any] = [
            "story_hash": "curl-cross:0",
            "story_title": "Story A",
            "story_feed_id": 902,
            "story_content": redBlock0 + redBlock1 + greenBlock,
            "story_permalink": "https://example.com/curl-cross-0",
            "read_status": 0,
        ]
        let story1: [AnyHashable: Any] = [
            "story_hash": "curl-cross:1",
            "story_title": "Story B",
            "story_feed_id": 902,
            "story_content": blueBlock,
            "story_permalink": "https://example.com/curl-cross-1",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0, story1]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0, 1])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["curl-cross:0", "curl-cross:1"])
        collection.storyCount = 2
        collection.storyLocationsCount = 2
        app.dictFeeds = ["902": ["id": "902", "feed_title": "Cross Story Curl Feed"]]
        app.storiesCollection = collection
        app.activeStory = story0

        let pagedVC = DuoPagedReaderViewController()
        let window: UIWindow
        if let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first {
            window = UIWindow(windowScene: scene)
            window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        } else {
            window = UIWindow(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        }
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        window.layoutIfNeeded()
        defer {
            pagedVC.resetAllPages()
            window.isHidden = true
            window.rootViewController = nil
        }

        pagedVC.applyLayoutMode(.twoUpSpread)
        DuoPagedReaderPreferences.setTurnAnimation(.curl)
        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)

        let story0Pages = try waitForPagination(in: pagedVC, story: 0, minimumPages: 3)
        _ = try waitForPagination(in: pagedVC, story: 1, minimumPages: 1)
        XCTAssertEqual(story0Pages, 3, "Story A must paginate to exactly 3 columns so Spread 1 is a cross-story boundary")

        // 1. Cross-story 2-up curl turn: Spread 0 [RED | RED] -> Spread 1 [Story A GREEN | Story B BLUE].
        pagedVC.lastCapturedOutgoingSpreadImageForTesting = nil
        pagedVC.lastCapturedIncomingSpreadImageForTesting = nil
        pagedVC.turnToNextSpread(animated: true)

        let turn1Deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while pagedVC.lastCapturedIncomingSpreadImageForTesting == nil && Date() < turn1Deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }
        let crossIncoming = try XCTUnwrap(pagedVC.lastCapturedIncomingSpreadImageForTesting)
        let leftHalf = Self.sampleRGBCounts(in: crossIncoming, xFractionRange: 0.0...0.48)
        let rightHalf = Self.sampleRGBCounts(in: crossIncoming, xFractionRange: 0.52...1.0)
        XCTAssertGreaterThan(leftHalf.greenPixels, leftHalf.redPixels * 2,
                             "Cross-story boundary left half must show Story A's GREEN last page (left=\(leftHalf))")
        XCTAssertGreaterThan(rightHalf.bluePixels, rightHalf.redPixels * 2,
                             "Cross-story boundary right half must show Story B's BLUE first page (right=\(rightHalf))")

        // Wait just until Turn 1 finishes, then immediately turn backward (rapid consecutive turn!).
        let finishTurn1Deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while pagedVC.activePageIndexInStory == 0 && Date() < finishTurn1Deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }

        // 2. Rapid back-to-back curl turn: Spread 1 [GREEN | BLUE] -> Spread 0 [RED | RED].
        pagedVC.lastCapturedOutgoingSpreadImageForTesting = nil
        pagedVC.lastCapturedIncomingSpreadImageForTesting = nil
        pagedVC.turnToPreviousSpread(animated: true)

        let turn2Deadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while pagedVC.lastCapturedIncomingSpreadImageForTesting == nil && Date() < turn2Deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }
        let rapidOutgoing = try XCTUnwrap(pagedVC.lastCapturedOutgoingSpreadImageForTesting)
        let rapidIncoming = try XCTUnwrap(pagedVC.lastCapturedIncomingSpreadImageForTesting)
        let rapidOutLeft = Self.sampleRGBCounts(in: rapidOutgoing, xFractionRange: 0.0...0.48)
        let rapidOutRight = Self.sampleRGBCounts(in: rapidOutgoing, xFractionRange: 0.52...1.0)
        XCTAssertGreaterThan(rapidOutLeft.greenPixels, rapidOutLeft.redPixels * 2,
                             "Rapid return turn outgoing left half must preserve Spread 1's GREEN page (got \(rapidOutLeft))")
        XCTAssertGreaterThan(rapidOutRight.bluePixels, rapidOutRight.redPixels * 2,
                             "Rapid return turn outgoing right half must preserve Spread 1's BLUE page (got \(rapidOutRight))")
        let rapidInStats = Self.sampleRGBCounts(in: rapidIncoming, xFractionRange: 0.0...1.0)
        XCTAssertGreaterThan(rapidInStats.redPixels, (rapidInStats.greenPixels + rapidInStats.bluePixels) * 2,
                             "Rapid return turn incoming spread must capture Spread 0's RED pages (got \(rapidInStats))")
        RunLoop.current.run(until: Date().addingTimeInterval(0.45))

        // 3. 1-up single-page bookFlip turn: Story 0 page 1 (RED) -> Story 0 page 2 (GREEN).
        pagedVC.applyLayoutMode(.singlePage)
        DuoPagedReaderPreferences.setTurnAnimation(.bookFlip)
        pagedVC.openStory(atLocation: 0, restoreFraction: 0.35, hideHUD: true)
        RunLoop.current.run(until: Date().addingTimeInterval(0.35))
        // Ensure we start on page 1 (second RED page) so one 1-up turn lands directly on page 2 (GREEN).
        if pagedVC.activePageIndexInStory == 0 {
            pagedVC.turnToNextSpread(animated: false)
            RunLoop.current.run(until: Date().addingTimeInterval(0.15))
        }
        pagedVC.lastCapturedIncomingSpreadImageForTesting = nil
        pagedVC.turnToNextSpread(animated: true)

        let oneUpDeadline = Date().addingTimeInterval(SimulatorTestTiming.realWorkTimeout)
        while pagedVC.lastCapturedIncomingSpreadImageForTesting == nil && Date() < oneUpDeadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }
        let oneUpIncoming = try XCTUnwrap(pagedVC.lastCapturedIncomingSpreadImageForTesting)
        let oneUpStats = Self.sampleRGBCounts(in: oneUpIncoming, xFractionRange: 0.0...1.0)
        XCTAssertGreaterThan(oneUpStats.greenPixels, oneUpStats.redPixels * 2,
                             "1-up bookFlip turn must capture incoming GREEN page 2 instead of stale RED page 1 (got \(oneUpStats))")
        RunLoop.current.run(until: Date().addingTimeInterval(0.45))
    }

    func test_scrubberJumpBackTracksOriginSpread() {
        var state = DuoScrubberJumpBackState(originSpreadIndex: 3, currentSpreadIndex: 3)
        XCTAssertFalse(state.showsJumpBackPill)

        state.currentSpreadIndex = 10
        XCTAssertTrue(state.showsJumpBackPill)
        XCTAssertTrue(state.jumpBackTitle.contains("4"))

        state.currentSpreadIndex = 3
        XCTAssertFalse(state.showsJumpBackPill)
    }

    // MARK: - Live WKWebView CSS Multi-Column Pagination

    @MainActor
    func test_webViewMultiColumnPaginationMeasuresMultiplePagesAndGrowsWithFontSize() {
        let bundle = Bundle(for: StoryDetailViewController.self)
        guard let cssURL = bundle.url(forResource: "storyDetailView", withExtension: "css"),
              let jsURL = bundle.url(forResource: "storyDetailView", withExtension: "js"),
              let css = try? String(contentsOf: cssURL, encoding: .utf8),
              let js = try? String(contentsOf: jsURL, encoding: .utf8) else {
            return XCTFail("Missing bundled storyDetailView.css or storyDetailView.js")
        }

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))
        let navExpectation = expectation(description: "WKWebView finishes loading paginated story")
        let delegate = PaginationTestNavigationDelegate { navExpectation.fulfill() }
        webView.navigationDelegate = delegate

        let paragraphs = (1...28).map { i in
            "<p>Paragraph \(i): NewsBlur renders rich RSS articles into crisp, side-by-side book pages on iPhone Duo so longform reading feels effortless without continuous vertical scrolling or clipped text lines.</p>"
        }.joined(separator: "\n")

        let html = """
        <!DOCTYPE html>
        <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
        <head>
            <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
            <style>\(css)</style>
        </head>
        <body id="story_pane" class="NB-ipad-wide NB-sd-header-standard NB-duo-paged">
            <div id="NB-premium-check">
            <div class="NB-georgia" id="NB-font-style">
            <div class="NB-small" id="NB-font-size">
            <div class="NB-line-spacing-medium" id="NB-line-spacing">
                <div id="NB-duo-page-feed-bar-container">
                    <div class="NB-duo-page-feed-bar">Test Feed</div>
                </div>
                <div id="NB-header-container"><div class="NB-header"><div class="NB-header-inner"><h1 class="NB-story-title">Technology Isn't Destiny</h1></div></div></div>
                <div id="NB-story" class="NB-story">
                    \(paragraphs)
                    <pre><code>let veryLongUnbrokenIdentifier = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"</code></pre>
                </div>
                <span id="NB-duo-paged-end-sentinel"></span>
            </div></div></div></div>
            <script>\(js)</script>
        </body>
        </html>
        """

        webView.loadHTMLString(html, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [navExpectation], timeout: SimulatorTestTiming.realWorkTimeout)

        let measureSmall = expectation(description: "Measure small font pagination")
        var smallPages = 0
        var spread0LeftText = ""
        let measureScript = """
        (function() {
            var m = newsblurApplyDuoPagination(\(geometry.columnWidth), \(geometry.columnHeight), \(geometry.columnGap));
            newsblurSetDuoPageOffset(0);
            function sampleParagraphAt(x, startY) {
                for (var y = startY; y <= startY + 36; y += 6) {
                    var el = document.elementFromPoint(x, y);
                    var p = el && el.closest ? el.closest('p') : null;
                    if (p) return (p.textContent || '').trim();
                }
                return '';
            }
            return { pageCount: m.pageCount, wordCount: m.wordCount, sampleText: sampleParagraphAt(40, 220) };
        })()
        """
        webView.evaluateJavaScript(measureScript) { result, error in
            XCTAssertNil(error)
            if let dict = result as? [String: Any] {
                smallPages = (dict["pageCount"] as? NSNumber)?.intValue ?? 0
                spread0LeftText = (dict["sampleText"] as? String) ?? ""
            }
            measureSmall.fulfill()
        }
        wait(for: [measureSmall], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertGreaterThan(smallPages, 2, "28-paragraph story should paginate across more than 2 columns")
        XCTAssertFalse(spread0LeftText.isEmpty, "Spread 0 should render visible story text at (40, 220)")

        // Shifting to Spread 1 (column 2 = 2 * stride) must display DIFFERENT story paragraphs on screen,
        // and shifting back to 0 must restore the exact original Spread 0 paragraph.
        let verifyPan = expectation(description: "Verify CSS translate3d moves to next spread")
        var spread1LeftText = ""
        var returnedLeftText = ""
        let stride = geometry.pageStride
        let panScript = """
        (function() {
            function sampleParagraphAt(x, startY) {
                for (var y = startY; y <= startY + 36; y += 6) {
                    var el = document.elementFromPoint(x, y);
                    var p = el && el.closest ? el.closest('p') : null;
                    if (p) return (p.textContent || '').trim();
                }
                return '';
            }
            newsblurSetDuoPageOffset(\(stride * 2));
            var text1 = sampleParagraphAt(40, 220);
            newsblurSetDuoPageOffset(0);
            var text0 = sampleParagraphAt(40, 220);
            return { spread1: text1, returned: text0 };
        })()
        """
        webView.evaluateJavaScript(panScript) { result, error in
            XCTAssertNil(error)
            if let dict = result as? [String: Any] {
                spread1LeftText = (dict["spread1"] as? String) ?? ""
                returnedLeftText = (dict["returned"] as? String) ?? ""
            }
            verifyPan.fulfill()
        }
        wait(for: [verifyPan], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertFalse(spread1LeftText.isEmpty, "Spread 1 must render visible text after advancing 2 columns")
        XCTAssertNotEqual(spread1LeftText, spread0LeftText, "Advancing to Spread 1 must show later paragraphs, not repeat Page 1")
        XCTAssertEqual(returnedLeftText, spread0LeftText, "Returning to offset 0 must restore the exact initial Spread 0 paragraph")

        // Increasing font size from small -> xl must increase the measured page count.
        let measureXL = expectation(description: "Measure XL font pagination")
        var xlPages = 0
        let growScript = """
        (function() {
            document.getElementById('NB-font-size').className = 'NB-xl';
            var m = newsblurMeasureDuoPages();
            return m.pageCount;
        })()
        """
        webView.evaluateJavaScript(growScript) { result, error in
            XCTAssertNil(error)
            xlPages = (result as? NSNumber)?.intValue ?? 0
            measureXL.fulfill()
        }
        wait(for: [measureXL], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertGreaterThan(xlPages, smallPages, "Increasing font size to XL must produce more pages")
        _ = delegate
    }

    @MainActor
    func test_duoPaginationNeverCreatesBlankTrailingPageFromPaddingOrEmptyWrappers() throws {
        // DuoPagedReaderTests.swift reproduces the Reddit r/woodworking blank-3rd-page bug:
        // when visible content finishes near the bottom of Column 2, .NB-story bottom padding,
        // empty share/actions/comments wrappers, trailing empty <p>/<br>, or the end sentinel
        // must never spill into a completely blank Page 3.
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let zeptoURL = try XCTUnwrap(bundle.url(forResource: "zepto", withExtension: "js"))
        let jsURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "js"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)
        let zeptoJS = try String(contentsOf: zeptoURL, encoding: .utf8)
        let js = try String(contentsOf: jsURL, encoding: .utf8)

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let colH = Int(floor(geometry.columnHeight))
        // Construct two exact columns where the final visible line ends ~8px above Column 2's bottom,
        // so .NB-story bottom padding, empty share/sideoptions/comments wrappers, trailing empty <p>/<br>,
        // and the end sentinel spill over into Column 3 even though Column 3 has zero visible content.
        let spacerHeight = max(120, colH - 36)
        let html = """
        <!DOCTYPE html>
        <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
        <head>
            <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
            <style>\(css)</style>
        </head>
        <body id="story_pane" class="NB-ipad-wide NB-sd-header-standard NB-duo-paged">
            <div id="NB-premium-check">
            <div class="NB-georgia" id="NB-font-style">
            <div class="NB-small" id="NB-font-size">
            <div class="NB-line-spacing-medium" id="NB-line-spacing">
                <div id="NB-header-container"><div class="NB-header"><div class="NB-header-inner"><h1 class="NB-story-title">Woodworking shelves test</h1></div></div></div>
                <div id="NB-story" class="NB-story">
                    <p style="height: \(colH - 90)px; margin: 0;">Page one woodworking notes about milling white oak boards for shelves.</p>
                    <p style="height: \(spacerHeight)px; margin: 0;">Page two build details ending right near the bottom of column two.</p>
                    <p style="margin: 0 0 18px 0;">Posted by u/woodworker &middot; [comments]</p>
                    <p>&nbsp;</p>
                    <p><br></p>
                </div>
                <div class="NB-share-wrapper"></div>
                <div id="NB-sideoptions-container"></div>
                <div id="NB-comments-wrapper"></div>
                <span id="NB-duo-paged-end-sentinel"></span>
            </div></div></div></div>
            <script>\(zeptoJS)</script>
            <script>\(js)</script>
        </body>
        </html>
        """

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))
        let navExpectation = expectation(description: "Blank-page regression fixture loads")
        let delegate = PaginationTestNavigationDelegate { navExpectation.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(html, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [navExpectation], timeout: SimulatorTestTiming.realWorkTimeout)

        let measureExp = expectation(description: "Measure blank-page regression")
        var pageCount = 0
        webView.evaluateJavaScript("loadImages(); newsblurApplyDuoPagination(\(geometry.columnWidth), \(geometry.columnHeight), \(geometry.columnGap)).pageCount") { result, error in
            XCTAssertNil(error)
            pageCount = (result as? NSNumber)?.intValue ?? 0
            measureExp.fulfill()
        }
        wait(for: [measureExp], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertEqual(pageCount, 2, "Trailing padding, empty paragraphs, empty wrappers, and sentinel must never create a completely blank Page 3 (got \(pageCount))")
        _ = delegate
    }

    @MainActor
    func test_duoAdaptiveImagePackingShrinksImageToEliminateBottomGapAndExtraPage() throws {
        // DuoPagedReaderTests.swift reproduces Hoodline's trailing-image page break ("</p><br><br><img ...>")
        // where ~225px remains at the bottom of Page 2 and an ~280px image gets kicked onto Page 3:
        // modest adaptive shrinking (~20-35%, preserving aspect ratio) + collapsing redundant <br><br>
        // must pull the image onto Page 2, while refusing to crush an image when too little space remains.
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let zeptoURL = try XCTUnwrap(bundle.url(forResource: "zepto", withExtension: "js"))
        let jsURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "js"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)
        let zeptoJS = try String(contentsOf: zeptoURL, encoding: .utf8)
        let js = try String(contentsOf: jsURL, encoding: .utf8)

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let colW = Int(floor(geometry.columnWidth))
        let colH = Int(floor(geometry.columnHeight))
        // Generate a real 800x560 PNG data URL so WebKit decodes exact natural dimensions synchronously
        // (~280px rendered height when full-width on a ~400px column).
        let pngFormat = UIGraphicsImageRendererFormat()
        pngFormat.scale = 1.0
        let samplePNG = UIGraphicsImageRenderer(size: CGSize(width: 800, height: 560), format: pngFormat).pngData { ctx in
            UIColor(red: 0.33, green: 0.47, blue: 0.60, alpha: 1).setFill()
            ctx.fill(CGRect(x: 0, y: 0, width: 800, height: 560))
        }
        let imgDataURL = "data:image/png;base64,\(samplePNG.base64EncodedString())"

        // Case 1: ~225px remaining at the bottom of Page 2 -> ~280px image shrinks ~22% and fits on Page 2.
        let fitPage2TextHeight = max(120, colH - 225)
        let fitHTML = """
        <!DOCTYPE html>
        <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
        <head>
            <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
            <style>\(css)</style>
        </head>
        <body id="story_pane" class="NB-ipad-wide NB-sd-header-standard NB-duo-paged">
            <div id="NB-premium-check">
            <div class="NB-georgia" id="NB-font-style">
            <div class="NB-small" id="NB-font-size">
            <div class="NB-line-spacing-medium" id="NB-line-spacing">
                <div id="NB-header-container"><div class="NB-header"><div class="NB-header-inner"><h1 class="NB-story-title">Hoodline Story With Trailing Photo</h1></div></div></div>
                <div id="NB-story" class="NB-story">
                    <p style="height: \(colH - 90)px; margin: 0;">Page one reporting details.</p>
                    <p style="height: \(fitPage2TextHeight)px; margin: 0;">Page two concluding paragraphs leaving generous space below for the photo.</p><br><br><img id="trailing-photo" src="\(imgDataURL)" width="\(colW)" height="280" />
                </div>
                <span id="NB-duo-paged-end-sentinel"></span>
            </div></div></div></div>
            <script>\(zeptoJS)</script>
            <script>\(js)</script>
        </body>
        </html>
        """

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))
        let nav1 = expectation(description: "Fit photo fixture loads")
        let delegate1 = PaginationTestNavigationDelegate { nav1.fulfill() }
        webView.navigationDelegate = delegate1
        webView.loadHTMLString(fitHTML, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [nav1], timeout: SimulatorTestTiming.realWorkTimeout)

        let fitExp = expectation(description: "Measure fit photo packing")
        var fitPages = 0
        var fitImgW: CGFloat = 0
        var fitImgH: CGFloat = 0
        var fitImgCol = -1
        let inspectJS = """
        (function() {
            loadImages();
            var m = newsblurApplyDuoPagination(\(geometry.columnWidth), \(geometry.columnHeight), \(geometry.columnGap));
            var cols = document.getElementById('NB-line-spacing').getBoundingClientRect();
            var img = document.getElementById('trailing-photo');
            var r = img.getBoundingClientRect();
            var stride = \(geometry.pageStride);
            return {
                pageCount: m.pageCount,
                w: r.width,
                h: r.height,
                col: Math.floor((r.left - cols.left + 4) / stride)
            };
        })()
        """
        webView.evaluateJavaScript(inspectJS) { result, error in
            XCTAssertNil(error)
            if let dict = result as? [String: Any] {
                fitPages = (dict["pageCount"] as? NSNumber)?.intValue ?? 0
                fitImgW = CGFloat((dict["w"] as? NSNumber)?.doubleValue ?? 0)
                fitImgH = CGFloat((dict["h"] as? NSNumber)?.doubleValue ?? 0)
                fitImgCol = (dict["col"] as? NSNumber)?.intValue ?? -1
            }
            fitExp.fulfill()
        }
        wait(for: [fitExp], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertEqual(fitPages, 2, "Adaptive image packing should shrink the trailing photo by ~20-30% to fit on Page 2 instead of creating Page 3 (got \(fitPages) pages, img=\(fitImgW)x\(fitImgH) col=\(fitImgCol))")
        XCTAssertEqual(fitImgCol, 1, "Trailing photo should pull onto Column 1 (Page 2)")
        XCTAssertGreaterThanOrEqual(fitImgH, 110, "Packed image must remain comfortably legible")
        let aspect = fitImgH > 0 ? (fitImgW / fitImgH) : 0
        XCTAssertEqual(aspect, 800.0 / 560.0, accuracy: 0.08, "Shrinking an image to fit a page must preserve its exact aspect ratio")
        _ = delegate1

        // Case 2 (Safety guard): Only 55px remaining on Page 2 -> must NOT crush image into a tiny strip; keep full size on Page 3.
        let tightPage2TextHeight = max(120, colH - 55)
        let tightHTML = fitHTML.replacingOccurrences(of: "height: \(fitPage2TextHeight)px", with: "height: \(tightPage2TextHeight)px")
        let nav2 = expectation(description: "Tight photo fixture loads")
        let delegate2 = PaginationTestNavigationDelegate { nav2.fulfill() }
        webView.navigationDelegate = delegate2
        webView.loadHTMLString(tightHTML, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [nav2], timeout: SimulatorTestTiming.realWorkTimeout)

        let tightExp = expectation(description: "Measure tight photo safety guard")
        var tightPages = 0
        var tightImgH: CGFloat = 0
        webView.evaluateJavaScript(inspectJS) { result, error in
            XCTAssertNil(error)
            if let dict = result as? [String: Any] {
                tightPages = (dict["pageCount"] as? NSNumber)?.intValue ?? 0
                tightImgH = CGFloat((dict["h"] as? NSNumber)?.doubleValue ?? 0)
            }
            tightExp.fulfill()
        }
        wait(for: [tightExp], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertEqual(tightPages, 3, "When only 55px remains on Page 2, the photo must stay on Page 3 instead of being crushed")
        XCTAssertGreaterThan(tightImgH, 200, "Unpacked photo on Page 3 must retain its full rendered height")
        _ = delegate2
    }

    @MainActor
    func test_duoHeaderAlignsFlushWithStoryContentInPagedMode() throws {
        // DuoPagedReaderTests.swift verifies that Duo 2-up headers align flush with story body margins
        // instead of keeping desktop/iPad --sd-pad-x: 30px inset while .NB-story has 0px horizontal padding.
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let makeHTML: (String) -> String = { bodyClasses in
            """
            <!DOCTYPE html>
            <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
            <head>
                <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
                <style>\(css)</style>
            </head>
            <body id="story_pane" class="NB-ipad-wide NB-duo-paged \(bodyClasses)">
                <div id="NB-premium-check">
                <div class="NB-georgia" id="NB-font-style">
                <div class="NB-small" id="NB-font-size">
                <div class="NB-line-spacing-medium" id="NB-line-spacing">
                    <div id="NB-header-container">
                        <div class="NB-header">
                            <div class="NB-header-inner">
                                <div class="NB-feed-story-preface"><span class="NB-feed-story-site">Test Site</span></div>
                                <h1 class="NB-story-title"><a class="NB-story-permalink" href="https://example.com">Aligned Duo Headline Across Full Column Width</a></h1>
                            </div>
                        </div>
                    </div>
                    <div id="NB-story" class="NB-story">
                        <p id="first-p">Body copy paragraph spanning the full width of the Duo 2-up column so left and right edges can be compared directly against the header above it.</p>
                    </div>
                </div></div></div></div>
            </body>
            </html>
            """
        }

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))

        // 1. Open paper-ground styles (Reader, Gazette, Section) must align title flush with story body text.
        for bodyClasses in ["NB-sd-header-reader NB-sd-tint-none", "NB-sd-header-gazette NB-sd-tint-none", "NB-sd-header-byline NB-sd-tint-none"] {
            let navExp = expectation(description: "Load \(bodyClasses)")
            let delegate = PaginationTestNavigationDelegate { navExp.fulfill() }
            webView.navigationDelegate = delegate
            webView.loadHTMLString(makeHTML(bodyClasses), baseURL: URL(string: "https://newsblur.com/"))
            wait(for: [navExp], timeout: SimulatorTestTiming.realWorkTimeout)

            let checkExp = expectation(description: "Measure \(bodyClasses)")
            var titleLeft: CGFloat = 0
            var titleRight: CGFloat = 0
            var pLeft: CGFloat = 0
            var pRight: CGFloat = 0
            webView.evaluateJavaScript("""
            (function() {
                var t = document.querySelector('.NB-story-title').getBoundingClientRect();
                var p = document.getElementById('first-p').getBoundingClientRect();
                return { tLeft: t.left, tRight: t.right, pLeft: p.left, pRight: p.right };
            })()
            """) { result, error in
                XCTAssertNil(error)
                if let d = result as? [String: Any] {
                    titleLeft = CGFloat((d["tLeft"] as? NSNumber)?.doubleValue ?? 0)
                    titleRight = CGFloat((d["tRight"] as? NSNumber)?.doubleValue ?? 0)
                    pLeft = CGFloat((d["pLeft"] as? NSNumber)?.doubleValue ?? 0)
                    pRight = CGFloat((d["pRight"] as? NSNumber)?.doubleValue ?? 0)
                }
                checkExp.fulfill()
            }
            wait(for: [checkExp], timeout: SimulatorTestTiming.realWorkTimeout)

            XCTAssertEqual(titleLeft, pLeft, accuracy: 1.5, "\(bodyClasses): header title left (\(titleLeft)) must align flush with story text left (\(pLeft))")
            XCTAssertEqual(titleRight, pRight, accuracy: 1.5, "\(bodyClasses): header title right (\(titleRight)) must align flush with story text right (\(pRight))")
            _ = delegate
        }

        // 2. Tinted/filled header panel outer edges must align flush with story text while keeping compact inner padding (<= 16px, not 30px).
        let tintedClasses = "NB-sd-header-tinted NB-sd-tint-light"
        let navTinted = expectation(description: "Load tinted header")
        let delegateTinted = PaginationTestNavigationDelegate { navTinted.fulfill() }
        webView.navigationDelegate = delegateTinted
        webView.loadHTMLString(makeHTML(tintedClasses), baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [navTinted], timeout: SimulatorTestTiming.realWorkTimeout)

        let checkTinted = expectation(description: "Measure tinted header")
        var boxLeft: CGFloat = 0
        var boxRight: CGFloat = 0
        var tintedTitleLeft: CGFloat = 0
        var tintedPLeft: CGFloat = 0
        var tintedPRight: CGFloat = 0
        webView.evaluateJavaScript("""
        (function() {
            var b = document.querySelector('.NB-header-inner').getBoundingClientRect();
            var t = document.querySelector('.NB-story-title').getBoundingClientRect();
            var p = document.getElementById('first-p').getBoundingClientRect();
            return { bLeft: b.left, bRight: b.right, tLeft: t.left, pLeft: p.left, pRight: p.right };
        })()
        """) { result, error in
            XCTAssertNil(error)
            if let d = result as? [String: Any] {
                boxLeft = CGFloat((d["bLeft"] as? NSNumber)?.doubleValue ?? 0)
                boxRight = CGFloat((d["bRight"] as? NSNumber)?.doubleValue ?? 0)
                tintedTitleLeft = CGFloat((d["tLeft"] as? NSNumber)?.doubleValue ?? 0)
                tintedPLeft = CGFloat((d["pLeft"] as? NSNumber)?.doubleValue ?? 0)
                tintedPRight = CGFloat((d["pRight"] as? NSNumber)?.doubleValue ?? 0)
            }
            checkTinted.fulfill()
        }
        wait(for: [checkTinted], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertEqual(boxLeft, tintedPLeft, accuracy: 1.5, "Tinted header box left must align flush with story text")
        XCTAssertEqual(boxRight, tintedPRight, accuracy: 1.5, "Tinted header box right must align flush with story text")
        let innerPad = tintedTitleLeft - boxLeft
        XCTAssertGreaterThanOrEqual(innerPad, 10, "Tinted header box must keep readable inner padding")
        XCTAssertLessThanOrEqual(innerPad, 16, "Tinted header box inner padding (\(innerPad)px) must be compact, not 30px")
        _ = delegateTinted
    }

    @MainActor
    func test_duoScoreIconsStayIconSizedInsideStoryClassifierHighlights() throws {
        // DuoPagedReaderTests.swift reproduces the giant 150x150 green thumbs-up bug on trained
        // story highlights (e.g. "Claude Code" in LessWrong) where body.NB-duo-paged .NB-story img
        // overrode .NB-story img.NB-score-icon's 10x10px size with width/height: auto !important.
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let zeptoURL = try XCTUnwrap(bundle.url(forResource: "zepto", withExtension: "js"))
        let jsURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "js"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)
        let zeptoJS = try String(contentsOf: zeptoURL, encoding: .utf8)
        let js = try String(contentsOf: jsURL, encoding: .utf8)

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let html = """
        <!DOCTYPE html>
        <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
        <head>
            <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
            <style>\(css)</style>
        </head>
        <body id="story_pane" class="NB-ipad-wide NB-sd-header-reader NB-duo-paged">
            <div id="NB-premium-check">
            <div class="NB-georgia" id="NB-font-style">
            <div class="NB-small" id="NB-font-size">
            <div class="NB-line-spacing-medium" id="NB-line-spacing">
                <div id="NB-header-container">
                    <div class="NB-header">
                        <div class="NB-header-inner">
                            <h1 class="NB-story-title"><span class="NB-classifier-highlight-positive">Claude Code</span> in practice</h1>
                        </div>
                    </div>
                </div>
                <div id="NB-story" class="NB-story">
                    <p id="highlight-p">We tested <span id="body-match" class="NB-classifier-highlight-positive">Claude Code</span> across longform posts.</p>
                </div>
            </div></div></div></div>
            <script>\(zeptoJS)</script>
            <script>\(js)</script>
        </body>
        </html>
        """

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))
        let navExp = expectation(description: "Classifier highlight fixture loads")
        let delegate = PaginationTestNavigationDelegate { navExp.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(html, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [navExp], timeout: SimulatorTestTiming.realWorkTimeout)

        let checkExp = expectation(description: "Measure score icon size in Duo 2-up mode")
        var bodyThumbW: CGFloat = 0
        var bodyThumbH: CGFloat = 0
        var superThumbW: CGFloat = 0
        var superThumbH: CGFloat = 0
        var keptClassAfterReloadImages = false
        let asyncBody = """
        loadImages();
        var match = document.getElementById('body-match');
        match.insertAdjacentHTML('beforeend', scoreIconHtml(1));
        var p = document.getElementById('highlight-p');
        p.insertAdjacentHTML('beforeend', ' <span class="NB-classifier-highlight-super-negative">Spam' + scoreIconHtml(-2) + '</span>');
        var icons = Array.prototype.slice.call(document.querySelectorAll('#NB-story img.NB-score-icon'));
        await Promise.all(icons.map(function(img) {
            if (img.complete && img.naturalWidth > 0) return Promise.resolve();
            return new Promise(function(resolve) {
                img.addEventListener('load', resolve, { once: true });
                img.addEventListener('error', resolve, { once: true });
                setTimeout(resolve, 1000);
            });
        }));
        newsblurApplyDuoPagination(columnWidth, columnHeight, columnGap);
        var likeIcon = match.querySelector('img.NB-score-icon-like');
        var likeRect = likeIcon ? likeIcon.getBoundingClientRect() : { width: 0, height: 0 };
        var superIcon = p.querySelector('img.NB-score-icon-super-dislike');
        var superRect = superIcon ? superIcon.getBoundingClientRect() : { width: 0, height: 0 };
        // Also verify re-running loadImages() does not strip NB-score-icon classes.
        loadImages();
        var keptClass = !!(match.querySelector('img.NB-score-icon-like') && p.querySelector('img.NB-score-icon-super-dislike'));
        return {
            likeW: likeRect.width,
            likeH: likeRect.height,
            superW: superRect.width,
            superH: superRect.height,
            keptClass: keptClass
        };
        """
        webView.callAsyncJavaScript(
            asyncBody,
            arguments: [
                "columnWidth": geometry.columnWidth,
                "columnHeight": geometry.columnHeight,
                "columnGap": geometry.columnGap,
            ],
            in: nil,
            in: .page
        ) { result in
            switch result {
            case .failure(let error):
                XCTFail("JS error: \(error)")
            case .success(let value):
                if let d = value as? [String: Any] {
                    bodyThumbW = CGFloat((d["likeW"] as? NSNumber)?.doubleValue ?? 0)
                    bodyThumbH = CGFloat((d["likeH"] as? NSNumber)?.doubleValue ?? 0)
                    superThumbW = CGFloat((d["superW"] as? NSNumber)?.doubleValue ?? 0)
                    superThumbH = CGFloat((d["superH"] as? NSNumber)?.doubleValue ?? 0)
                    keptClassAfterReloadImages = (d["keptClass"] as? Bool) ?? false
                }
            }
            checkExp.fulfill()
        }
        wait(for: [checkExp], timeout: SimulatorTestTiming.realWorkTimeout)

        XCTAssertEqual(bodyThumbW, 10, accuracy: 2.0, "Green thumbs-up icon inside Duo story body must stay 10px wide (got \(bodyThumbW)px)")
        XCTAssertEqual(bodyThumbH, 10, accuracy: 2.0, "Green thumbs-up icon inside Duo story body must stay 10px tall (got \(bodyThumbH)px)")
        XCTAssertEqual(superThumbW, 10, accuracy: 2.0, "Super-dislike icon inside Duo story body must stay 10px wide (got \(superThumbW)px)")
        XCTAssertEqual(superThumbH, 10, accuracy: 2.0, "Super-dislike icon inside Duo story body must stay 10px tall (got \(superThumbH)px)")
        XCTAssertTrue(keptClassAfterReloadImages, "loadImages() must not overwrite NB-score-icon classes on classifier icons")
        _ = delegate
    }

    @MainActor
    func test_duoHomeIndicatorBottomZoneNeverCapturedByReaderGesturesOrFooter() throws {
        // DuoPagedReaderTests.swift verifies that touches in the bottom Home Indicator strip
        // are yielded to iOS (never captured by Duo footer hit-testing, page-turn pan/tap/long-press
        // gestures, or deferred bottom system-gesture edges).
        let containerSize = CGSize(width: 951, height: 669)
        let safeInsets = UIEdgeInsets(top: 0, left: 0, bottom: 21, right: 0)
        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: containerSize,
            safeAreaInsets: safeInsets,
            creaseFrame: nil,
            showsFooter: true,
            pageWidth: .widest
        )

        // 1. Footer bar must never capture touches inside the bottom Home Indicator safe area (21pt strip).
        let footer = DuoPagedFooterBarView(frame: CGRect(origin: .zero, size: containerSize))
        footer.applyGeometry(geometry)
        let homeBarPointUnderLeftFooter = CGPoint(x: geometry.leftFooterFrame.midX, y: containerSize.height - 16)
        XCTAssertNil(
            footer.hitTest(homeBarPointUnderLeftFooter, with: nil),
            "Footer hitTest must yield touches in the bottom Home Indicator strip (y=\(homeBarPointUnderLeftFooter.y), footerMaxY=\(geometry.leftFooterFrame.maxY))"
        )
        let directFooterPoint = CGPoint(x: geometry.leftFooterFrame.midX, y: geometry.leftFooterFrame.midY)
        XCTAssertNotNil(
            footer.hitTest(directFooterPoint, with: nil),
            "Tapping directly on the left footer label above the Home Indicator must still work"
        )

        // 2. SplitViewController and StoryImageViewerController must never defer the bottom Home Indicator edge.
        let split = SplitViewController(style: .doubleColumn)
        XCTAssertFalse(
            split.preferredScreenEdgesDeferringSystemGestures.contains(.bottom),
            "SplitViewController must never defer the bottom Home Bar edge"
        )
        XCTAssertFalse(
            split.prefersHomeIndicatorAutoHidden,
            "SplitViewController must not auto-hide the Home Indicator"
        )

        let imageSourcePayload: [String: Any] = [
            "loadID": "home-bar-test",
            "token": "1",
            "src": "https://newsblur.com/media/img/sample.png",
            "naturalWidth": 800,
            "naturalHeight": 600,
            "rect": ["x": 0, "y": 0, "width": 400, "height": 300, "viewportWidth": 400],
        ]
        let viewer = StoryImageViewerController(
            source: try XCTUnwrap(StoryImageSource(imageSourcePayload)),
            preview: UIImage(),
            origin: .zero
        )
        XCTAssertFalse(
            viewer.preferredScreenEdgesDeferringSystemGestures.contains(.bottom),
            "StoryImageViewerController must not defer the bottom Home Indicator edge"
        )

        // 3. Bottom Home Indicator exclusion zone protects Duo (21pt safe area -> 34pt strip)
        // and Face ID iPhones (34pt safe area -> 40pt strip), while staying 0 on non-Home-Bar devices.
        XCTAssertEqual(DuoPagedHomeIndicatorDecision.bottomExclusionHeight(forBottomSafeAreaInset: 21), 34, accuracy: 0.5)
        XCTAssertEqual(DuoPagedHomeIndicatorDecision.bottomExclusionHeight(forBottomSafeAreaInset: 34), 40, accuracy: 0.5)
        XCTAssertEqual(DuoPagedHomeIndicatorDecision.bottomExclusionHeight(forBottomSafeAreaInset: 0), 0, accuracy: 0.5)
        XCTAssertTrue(
            DuoPagedHomeIndicatorDecision.isInBottomHomeIndicatorZone(
                pointY: containerSize.height - 16,
                containerHeight: containerSize.height,
                bottomSafeAreaInset: 21
            ),
            "Swipe starting on the bottom Home Bar must be excluded from reader pan/tap gestures"
        )
        XCTAssertFalse(
            DuoPagedHomeIndicatorDecision.isInBottomHomeIndicatorZone(
                pointY: containerSize.height - 60,
                containerHeight: containerSize.height,
                bottomSafeAreaInset: 21
            ),
            "Touches above the Home Bar exclusion zone must still reach reader gestures"
        )
    }

    @MainActor
    func test_standardAndBandHeaderTitleSitsSnuglyBelowFeedBarInDuoAndScrollingModes() throws {
        // DuoPagedReaderTests.swift verifies that the story title sits snugly (~8-10px) below the
        // feed bar in Standard and Band headers across both Duo 2-up (in-flow feed bar) and regular
        // iPhone/iPad/Mac scrolling views (overlaid native feed bar), without colliding at compact density.
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)

        let geometry = DuoPagedSpreadGeometry.compute(
            containerSize: CGSize(width: 960, height: 700),
            safeAreaInsets: UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0),
            creaseFrame: nil,
            showsFooter: true
        )

        let html = """
        <!DOCTYPE html>
        <html class="NB-duo-paged-root" style="--nb-page-width: \(geometry.columnWidth)px; --nb-page-height: \(geometry.columnHeight)px; --nb-page-gap: \(geometry.columnGap)px;">
        <head>
            <meta name="viewport" content="width=\(Int(geometry.spreadFrame.width)), initial-scale=1.0, user-scalable=no"/>
            <style>\(css)</style>
        </head>
        <body id="story_pane" class="NB-ipad-wide NB-river NB-sd-header-standard NB-duo-paged">
            <div id="NB-premium-check">
            <div class="NB-georgia" id="NB-font-style">
            <div class="NB-medium" id="NB-font-size">
            <div class="NB-line-spacing-medium" id="NB-line-spacing">
                <div id="NB-duo-page-feed-bar-container">
                    <a class="NB-duo-page-feed-bar" href="http://ios.newsblur.com/open-site">
                        <span class="NB-duo-page-feed-bar-title">LessWrong</span>
                    </a>
                </div>
                <div id="NB-header-container">
                    <div class="NB-header">
                        <div class="NB-feed-story-header-feed"><a class="NB-feed-story-feed">LessWrong</a></div>
                        <div class="NB-header-inner">
                            <div class="NB-story-title"><a class="NB-story-permalink" href="https://example.com">Headline Below Feed Bar</a></div>
                            <div class="NB-feed-story-date-line"><div class="NB-story-date">Today</div></div>
                        </div>
                    </div>
                </div>
                <div id="NB-story" class="NB-story"><p>Story paragraph text.</p></div>
            </div></div></div></div>
        </body>
        </html>
        """

        let webView = WKWebView(frame: CGRect(origin: .zero, size: geometry.spreadFrame.size))
        let navExp = expectation(description: "Header spacing fixture loads")
        let delegate = PaginationTestNavigationDelegate { navExp.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(html, baseURL: URL(string: "https://newsblur.com/"))
        wait(for: [navExp], timeout: SimulatorTestTiming.realWorkTimeout)

        let measureExp = expectation(description: "Measure title clearance across Duo and scrolling modes")
        var metrics: [String: Double] = [:]
        let script = """
        (function() {
            var root = document.documentElement;
            var body = document.body;
            var bar = document.querySelector('.NB-duo-page-feed-bar');
            var title = document.querySelector('.NB-story-title');
            var out = {};

            function titleContentTop() {
                var t = title.getBoundingClientRect();
                var pt = parseFloat(getComputedStyle(title).paddingTop) || 0;
                return t.top + pt;
            }

            function duoGap(bodyClass) {
                root.className = 'NB-duo-paged-root';
                body.className = bodyClass;
                void body.offsetHeight;
                var b = bar.getBoundingClientRect();
                return titleContentTop() - b.bottom;
            }

            function scrollTitleTop(bodyClass) {
                root.className = '';
                body.className = bodyClass;
                void body.offsetHeight;
                return titleContentTop();
            }

            out.duoStandardRiver = duoGap('NB-ipad-wide NB-river NB-sd-header-standard NB-duo-paged');
            out.duoStandardSingle = duoGap('NB-ipad-wide NB-non-river NB-sd-header-standard NB-duo-paged');
            out.duoBandRiver = duoGap('NB-ipad-wide NB-river NB-sd-header-standard NB-sd-variant-band NB-duo-paged');

            out.wideStandardRiver = scrollTitleTop('NB-ipad-wide NB-river NB-sd-header-standard');
            out.wideStandardSingle = scrollTitleTop('NB-ipad-wide NB-non-river NB-sd-header-standard');
            out.phoneStandardRiver = scrollTitleTop('NB-iphone NB-river NB-sd-header-standard');
            out.phoneStandardSingle = scrollTitleTop('NB-iphone NB-non-river NB-sd-header-standard');
            out.wideBandRiver = scrollTitleTop('NB-ipad-wide NB-river NB-sd-header-standard NB-sd-variant-band');

            out.phoneStandardRiverCompact = scrollTitleTop('NB-iphone NB-river NB-sd-header-standard NB-sd-spacing-compact');
            out.wideBandRiverCompact = scrollTitleTop('NB-ipad-wide NB-river NB-sd-header-standard NB-sd-variant-band NB-sd-spacing-compact');
            return out;
        })()
        """
        webView.evaluateJavaScript(script) { result, error in
            XCTAssertNil(error)
            if let dict = result as? [String: NSNumber] {
                for (k, v) in dict { metrics[k] = v.doubleValue }
            }
            measureExp.fulfill()
        }
        wait(for: [measureExp], timeout: SimulatorTestTiming.realWorkTimeout)

        let duoStandardRiver = try XCTUnwrap(metrics["duoStandardRiver"])
        let duoStandardSingle = try XCTUnwrap(metrics["duoStandardSingle"])
        let duoBandRiver = try XCTUnwrap(metrics["duoBandRiver"])
        let wideStandardRiver = try XCTUnwrap(metrics["wideStandardRiver"])
        let wideStandardSingle = try XCTUnwrap(metrics["wideStandardSingle"])
        let phoneStandardRiver = try XCTUnwrap(metrics["phoneStandardRiver"])
        let phoneStandardSingle = try XCTUnwrap(metrics["phoneStandardSingle"])
        let wideBandRiver = try XCTUnwrap(metrics["wideBandRiver"])
        let phoneStandardRiverCompact = try XCTUnwrap(metrics["phoneStandardRiverCompact"])
        let wideBandRiverCompact = try XCTUnwrap(metrics["wideBandRiverCompact"])

        // Duo 2-up: in-flow feed bar -> crisp 15px gap (not 38px Standard / 64px Band ghost offset).
        XCTAssertEqual(duoStandardRiver, 15.0, accuracy: 2.0,
                       "Duo 2-up Standard (river) title gap must be ~15px, got \(duoStandardRiver)")
        XCTAssertEqual(duoStandardSingle, 15.0, accuracy: 2.0,
                       "Duo 2-up Standard (single feed) title gap must be ~15px, got \(duoStandardSingle)")
        XCTAssertEqual(duoBandRiver, 15.0, accuracy: 2.0,
                       "Duo 2-up Band (river) title gap must be ~15px, got \(duoBandRiver)")

        // Non-Duo scrolling views: native overlaid feed bar is 25px (Standard river), 10px (Standard single),
        // and 36px (Band river) -> title top sits ~14-15px below the native bar.
        XCTAssertEqual(wideStandardRiver - 25.0, 15.0, accuracy: 2.0,
                       "Wide Standard (river) gap below 25px feed bar must be ~15px, got \(wideStandardRiver - 25.0)")
        XCTAssertEqual(wideStandardSingle - 10.0, 15.0, accuracy: 2.0,
                       "Wide Standard (single feed) gap below 10px bar must be ~15px, got \(wideStandardSingle - 10.0)")
        XCTAssertEqual(phoneStandardRiver - 25.0, 14.0, accuracy: 2.0,
                       "iPhone Standard (river) gap below 25px feed bar must be ~14px, got \(phoneStandardRiver - 25.0)")
        XCTAssertEqual(phoneStandardSingle - 10.0, 14.0, accuracy: 2.0,
                       "iPhone Standard (single feed) gap below 10px bar must be ~14px, got \(phoneStandardSingle - 10.0)")
        XCTAssertEqual(wideBandRiver - 36.0, 15.0, accuracy: 2.0,
                       "Wide Band (river) gap below 36px bar must be ~15px, got \(wideBandRiver - 36.0)")

        // Compact density must still cleanly clear the overlaid native bar without collision.
        XCTAssertGreaterThanOrEqual(phoneStandardRiverCompact, 30.0,
                                    "iPhone Standard Compact must still clear the 25px native feed bar")
        XCTAssertGreaterThanOrEqual(wideBandRiverCompact, 42.0,
                                    "Band Compact must still clear the 36px native feed bar")
        _ = delegate
    }

    @MainActor
    func test_textModeToastDismissesOnFinishAndFollowsActiveStoryInPagedMode() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let pages = try XCTUnwrap(app.storyPagesViewController)
        let collection = try XCTUnwrap(app.storiesCollection)

        let originalStories = collection.activeFeedStories
        let originalLocations = collection.activeFeedStoryLocations
        let originalLocationIds = collection.activeFeedStoryLocationIds
        let originalLocationsCount = collection.storyLocationsCount
        let originalStoryCount = collection.storyCount
        let originalActiveStory = app.activeStory
        let originalPagedController = pages.duoPagedReaderViewController

        let storyA: [String: Any] = [
            "id": "duo-toast-a",
            "story_hash": "1:duo-toast-a",
            "story_feed_id": 1,
            "story_title": "Story A",
            "story_permalink": "https://alpha.example.com/a",
            "story_content": "<p>Short story A</p>",
        ]
        let storyB: [String: Any] = [
            "id": "duo-toast-b",
            "story_hash": "2:duo-toast-b",
            "story_feed_id": 2,
            "story_title": "Story B",
            "story_permalink": "https://beta.example.com/b",
            "story_content": "<p>Short story B</p>",
        ]

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        pages.addChild(pagedVC)
        pagedVC.view.frame = CGRect(x: 0, y: 0, width: 840, height: 740)
        pages.view.addSubview(pagedVC.view)
        pagedVC.didMove(toParent: pages)
        pagedVC.view.layoutIfNeeded()

        defer {
            ReaderToastCardView.hide(in: pages.view, animated: false)
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.duoPagedReaderViewController = originalPagedController
            collection.activeFeedStories = originalStories
            collection.activeFeedStoryLocations = originalLocations
            collection.activeFeedStoryLocationIds = originalLocationIds
            collection.storyLocationsCount = originalLocationsCount
            collection.storyCount = originalStoryCount
            app.activeStory = originalActiveStory
        }

        collection.activeFeedStories = [storyA, storyB]
        collection.activeFeedStoryLocations = [0, 1]
        collection.activeFeedStoryLocationIds = ["1:duo-toast-a", "2:duo-toast-b"]
        collection.storyLocationsCount = 2
        collection.storyCount = 2
        pages.duoPagedReaderViewController = pagedVC
        XCTAssertTrue(pages.isDuoPagedReaderActive)

        // Open Story A and show a Text View fetching toast bound to Story A.
        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        let pageA = try XCTUnwrap(pagedVC.activeStoryController)
        XCTAssertTrue(pageA.isActiveVisibleStoryPage)
        pageA.isFetchingText = true
        pages.showFetchingTextNotifier()

        let toastA = try XCTUnwrap(ReaderToastCardView.existingToast(in: pages.view))
        XCTAssertTrue(toastA.subtitleText?.contains("alpha.example.com") == true,
                      "Fetching toast must reflect the active paged story's domain, not stale currentPage")

        // Completing finishFetchText on the active pooled story must dismiss the loading toast instead of sticking forever.
        UIView.performWithoutAnimation {
            pageA.perform(NSSelectorFromString("finishFetchText:storyId:"), with: "<p>Extracted text A</p>", with: "duo-toast-a")
        }
        XCTAssertFalse(pageA.isFetchingText)
        XCTAssertNil(ReaderToastCardView.existingToast(in: pages.view),
                     "Finishing Text View fetch on the active Duo paged story must dismiss the floating toast")

        // Showing a toast on Story A and paging to Story B must dismiss Story A's toast and follow Story B if Story B is fetching.
        pageA.isFetchingText = true
        pages.showFetchingTextNotifier()
        XCTAssertNotNil(ReaderToastCardView.existingToast(in: pages.view))

        UIView.performWithoutAnimation {
            pagedVC.openStory(atLocation: 1, restoreFraction: 0, hideHUD: true)
        }
        let pageB = try XCTUnwrap(pagedVC.activeStoryController)
        XCTAssertTrue(pageB.isActiveVisibleStoryPage)
        XCTAssertFalse(pageA.isActiveVisibleStoryPage)
        XCTAssertNil(ReaderToastCardView.existingToast(in: pages.view),
                     "Paging to Story B must clear Story A's lingering toast when Story B is not fetching")

        // If Story A is fetching when navigating back to Story A, the toast must follow back to Story A.
        UIView.performWithoutAnimation {
            pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        }
        let followedToast = try XCTUnwrap(ReaderToastCardView.existingToast(in: pages.view),
                                          "Returning to a story whose Text View fetch is still active must re-surface its toast")
        XCTAssertTrue(followedToast.subtitleText?.contains("alpha.example.com") == true)
    }

    func test_fourPageWidthsAndThreeCenterGapsScaleColumnsSymmetrically() {
        let size = CGSize(width: 840, height: 740)
        let safe = UIEdgeInsets(top: 20, left: 0, bottom: 20, right: 0)
        let railMargin: CGFloat = 76

        let narrow = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .narrow)
        let standard = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .standard)
        let wide = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .wide)
        let widest = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest)

        XCTAssertLessThan(narrow.columnWidth, standard.columnWidth)
        XCTAssertLessThan(standard.columnWidth, wide.columnWidth)
        XCTAssertLessThan(wide.columnWidth, widest.columnWidth)

        // Default clears the vertical side rail; Wide and Widest deliberately extend under the rail when HUD is shown.
        XCTAssertGreaterThanOrEqual(standard.leftPageFrame.minX, railMargin)
        XCTAssertLessThan(wide.leftPageFrame.minX, railMargin)
        XCTAssertLessThan(widest.leftPageFrame.minX, wide.leftPageFrame.minX)
        XCTAssertLessThanOrEqual(widest.leftPageFrame.minX, 16)

        // Every width stays perfectly symmetric around the center crease.
        for g in [narrow, standard, wide, widest] {
            XCTAssertEqual(g.leftPageFrame.size, g.rightPageFrame.size)
            XCTAssertEqual(g.leftPageFrame.maxX + g.columnGap, g.rightPageFrame.minX, accuracy: 0.5)
        }

        // Center gap scales monotonically from Tight -> Default -> Wide.
        let tightGap = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest, centerGap: .tight)
        let defaultGap = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest, centerGap: .standard)
        let wideGap = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest, centerGap: .wide)
        XCTAssertLessThan(tightGap.columnGap, defaultGap.columnGap)
        XCTAssertLessThan(defaultGap.columnGap, wideGap.columnGap)
        XCTAssertGreaterThan(tightGap.columnWidth, defaultGap.columnWidth)
        XCTAssertGreaterThan(defaultGap.columnWidth, wideGap.columnWidth)

        // Preference defaults and persistence round-trips.
        XCTAssertEqual(DuoPagedReaderPreferences.pageWidth(defaults: defaults), .standard)
        XCTAssertEqual(DuoPagedReaderPreferences.centerGap(defaults: defaults), .standard)
        XCTAssertTrue(DuoPagedReaderPreferences.isEdgeTapEnabled(defaults: defaults))
        XCTAssertTrue(DuoPagedReaderPreferences.showsSpineLine(defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.showsStatusBar(defaults: defaults),
                       "Status bar must default to hidden in Duo 2-up paged mode so it never overlaps wide text")

        DuoPagedReaderPreferences.setPageWidth(.widest, defaults: defaults)
        DuoPagedReaderPreferences.setCenterGap(.tight, defaults: defaults)
        DuoPagedReaderPreferences.setEdgeTapEnabled(false, defaults: defaults)
        DuoPagedReaderPreferences.setShowsSpineLine(false, defaults: defaults)
        DuoPagedReaderPreferences.setShowsStatusBar(true, defaults: defaults)

        XCTAssertEqual(DuoPagedReaderPreferences.pageWidth(defaults: defaults), .widest)
        XCTAssertEqual(DuoPagedReaderPreferences.centerGap(defaults: defaults), .tight)
        XCTAssertFalse(DuoPagedReaderPreferences.isEdgeTapEnabled(defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.showsSpineLine(defaults: defaults))
        XCTAssertFalse(DuoPagedReaderPreferences.showsStatusBar(defaults: defaults),
                       "Status bar must stay permanently hidden in paged mode even if a legacy preference stored true")

        // Enabling the status bar reserves additional top clearance so text never collides with it.
        let hiddenStatus = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest, centerGap: .standard, showsStatusBar: false)
        let shownStatus = DuoPagedSpreadGeometry.compute(containerSize: size, safeAreaInsets: safe, creaseFrame: nil, showsFooter: true, minimumOuterMargin: railMargin, pageWidth: .widest, centerGap: .standard, showsStatusBar: true)
        XCTAssertGreaterThan(shownStatus.leftPageFrame.minY, hiddenStatus.leftPageFrame.minY)
    }

    @MainActor
    func test_storyActionButtonsWrapUpToFourPerRowWithoutEllipsis() throws {
        let bundle = Bundle(for: StoryDetailViewController.self)
        let cssURL = try XCTUnwrap(bundle.url(forResource: "storyDetailView", withExtension: "css"))
        let css = try String(contentsOf: cssURL, encoding: .utf8)

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 760, height: 600))
        window.isHidden = false
        let webView = WKWebView(frame: CGRect(x: 0, y: 0, width: 760, height: 400))
        window.addSubview(webView)
        defer {
            webView.removeFromSuperview()
            window.isHidden = true
        }

        let html = """
        <!DOCTYPE html>
        <html>
        <head>
          <meta name="viewport" content="width=device-width, initial-scale=1.0">
          <style>\(css)</style>
        </head>
        <body class="NB-iphone-wide">
          <div id="narrow-host" style="width: 340px;">
            <div class="NB-share-wrapper"><div class="NB-share-inner-wrapper">
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Copy URL</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">X (Twitter)</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Email story</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-train-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Train</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-save-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Save</span><span class="NB-icon"></span></div></a></div>
            </div></div>
          </div>
          <div id="wide-host" style="width: 720px;">
            <div class="NB-share-wrapper"><div class="NB-share-inner-wrapper">
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Copy URL</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">X (Twitter)</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Email story</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-train-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Train</span><span class="NB-icon"></span></div></a></div>
              <div class="NB-share-button NB-save-button NB-button"><a href="#"><div><span class="NB-sideoption-text">Save</span><span class="NB-icon"></span></div></a></div>
            </div></div>
          </div>
        </body>
        </html>
        """

        let loaded = expectation(description: "Load story actions HTML")
        let delegate = PaginationTestNavigationDelegate { loaded.fulfill() }
        webView.navigationDelegate = delegate
        webView.loadHTMLString(html, baseURL: nil)
        wait(for: [loaded], timeout: SimulatorTestTiming.realWorkTimeout)

        let check = expectation(description: "Inspect wrapped action button geometry")
        var resultDict: [String: Any] = [:]
        let probeJS = """
        (function() {
            function measure(id) {
                var host = document.getElementById(id);
                var buttons = Array.prototype.slice.call(host.querySelectorAll('.NB-share-button'));
                var rows = {};
                var truncated = [];
                buttons.forEach(function(btn) {
                    var rect = btn.getBoundingClientRect();
                    var rowKey = Math.round(rect.top / 4);
                    rows[rowKey] = (rows[rowKey] || 0) + 1;
                    var text = btn.querySelector('.NB-sideoption-text');
                    if (text && text.scrollWidth > text.clientWidth + 1) {
                        truncated.push(text.textContent);
                    }
                });
                var counts = Object.keys(rows).map(function(k) { return rows[k]; });
                return {
                    rowCount: counts.length,
                    maxPerRow: Math.max.apply(null, counts),
                    truncated: truncated
                };
            }
            return { narrow: measure('narrow-host'), wide: measure('wide-host') };
        })()
        """
        webView.evaluateJavaScript(probeJS) { result, error in
            XCTAssertNil(error)
            resultDict = (result as? [String: Any]) ?? [:]
            check.fulfill()
        }
        wait(for: [check], timeout: SimulatorTestTiming.realWorkTimeout)

        let narrow = try XCTUnwrap(resultDict["narrow"] as? [String: Any])
        let wide = try XCTUnwrap(resultDict["wide"] as? [String: Any])

        XCTAssertEqual(narrow["truncated"] as? [String], [], "Action buttons must never truncate with ellipses on a 340px Duo column")
        XCTAssertEqual(wide["truncated"] as? [String], [], "Action buttons must never truncate with ellipses on a 720px wide pane")
        XCTAssertGreaterThanOrEqual((narrow["rowCount"] as? Int) ?? 0, 2, "5 buttons must wrap onto multiple lines")
        XCTAssertGreaterThanOrEqual((wide["rowCount"] as? Int) ?? 0, 2, "5 buttons must wrap onto a second line even on wide panes (max 4 per row)")
        XCTAssertLessThanOrEqual((narrow["maxPerRow"] as? Int) ?? 99, 4, "No row may exceed 4 action buttons")
        XCTAssertLessThanOrEqual((wide["maxPerRow"] as? Int) ?? 99, 4, "No row may exceed 4 action buttons even when wide")
        _ = delegate
    }

    @MainActor
    func test_paperTextureOverlayHiddenAtZeroAndVisibleAcrossAllFourThemes() {
        XCTAssertEqual(DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults), 0.0, accuracy: 0.001)

        let overlay = DuoPaperTextureOverlayView(frame: CGRect(x: 0, y: 0, width: 400, height: 400))
        overlay.applyThemeAndIntensity(defaults: defaults)
        XCTAssertTrue(overlay.isHidden, "Paper texture overlay must stay hidden with zero cost at 0% intensity")

        DuoPagedReaderPreferences.setPaperTextureIntensity(0.65, defaults: defaults)
        XCTAssertEqual(DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults), 0.65, accuracy: 0.001)
        overlay.applyThemeAndIntensity(defaults: defaults)
        XCTAssertFalse(overlay.isHidden)
        XCTAssertGreaterThan(overlay.alpha, 0.05)
        XCTAssertNotEqual(overlay.subviews.first?.backgroundColor, .clear)

        // Clamping protects against out-of-range persisted values.
        DuoPagedReaderPreferences.setPaperTextureIntensity(1.5, defaults: defaults)
        XCTAssertEqual(DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults), 1.0, accuracy: 0.001)
        DuoPagedReaderPreferences.setPaperTextureIntensity(-0.2, defaults: defaults)
        XCTAssertEqual(DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults), 0.0, accuracy: 0.001)
        overlay.applyThemeAndIntensity(defaults: defaults)
        XCTAssertTrue(overlay.isHidden)
    }

    @MainActor
    func test_duoFullscreenFeedAndFolderSelectionAlwaysPushesAnimatedFromFeeds() {
        let defaults = UserDefaults.standard
        let previousBehavior = defaults.object(forKey: "split_behavior")
        let previousLayout = defaults.object(forKey: "duo-push-feed:story_titles_position")
        defaults.set("auto", forKey: "split_behavior")
        defaults.set("titles_on_left", forKey: "duo-push-feed:story_titles_position")
        defer {
            defaults.set(previousBehavior, forKey: "split_behavior")
            defaults.set(previousLayout, forKey: "duo-push-feed:story_titles_position")
        }

        let app = NewsBlurAppDelegate()
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFeed = ["id": "duo-push-feed", "feed_title": "Push Feed"]
        app.storiesCollection = collection
        app.activeStory = ["story_hash": "duo-push-feed:story"]

        let split = DuoPushTestSplitController(style: .doubleColumn)
        let detail = DuoPushTestDetailController()
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoPushTestStoryPagesController()
        let navigation = RecordingDuoFeedsNavigationController(rootViewController: feeds)

        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation

        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for child in [titleHost, divider, hDivider, readerHost] {
            child.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(child)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 320)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading,
            hBottom,
            topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        let activeScene = UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .first
        let window: UIWindow
        if let activeScene {
            window = UIWindow(windowScene: activeScene)
            window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        } else {
            window = UIWindow(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        }
        window.rootViewController = navigation
        window.isHidden = false
        window.layoutIfNeeded()
        defer {
            window.rootViewController = nil
            window.isHidden = true
            navigation.setViewControllers([], animated: false)
            app.detailViewController = nil
            app.feedsViewController = nil
            app.feedsNavigationController = nil
            app.splitViewController = nil
        }

        // DuoPagedReaderTests.swift waits for UIKit to finish the previous push or pop.
        // topViewController changes before the outgoing controller finishes disappearing.
        func waitForNavigation(to destination: UIViewController) {
            let settled = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                navigation.topViewController === destination &&
                    destination.viewIfLoaded?.window === window &&
                    navigation.transitionCoordinator == nil && destination.transitionCoordinator == nil
            }, object: nil)
            wait(for: [settled], timeout: SimulatorTestTiming.realWorkTimeout)
        }

        waitForNavigation(to: feeds)
        // Enter Duo fullscreen and open Story Titles overlay.
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        split.simulatedDisplayMode = .oneOverSecondary
        detail.toggleStoryTitles(nil)
        XCTAssertTrue(navigation.topViewController === titles)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .storyTitles)
        waitForNavigation(to: titles)

        // Sub-case A: User interactively pops back to Feeds (without tapping "‹ Feeds"),
        // then taps a Feed so loadingFeed() -> updateLayout() runs BEFORE dismissFullscreenSidebarOverlayAfterFeedSelection().
        navigation.popToRootViewController(animated: false)
        waitForNavigation(to: feeds)
        navigation.setNavigationBarHidden(true, animated: false)
        titles.navigationItem.titleView = nil
        navigation.resetRecords()

        detail.updateLayout(reload: false, fetchFeeds: false)
        XCTAssertTrue(navigation.topViewController === feeds,
                      "updateLayout during loadingFeed must never snap Story Titles over a visibly shown Feeds list")
        XCTAssertTrue(navigation.setViewControllersRecords.isEmpty,
                      "updateLayout must not call setViewControllers(animated: false) while Feeds is visible")

        detail.dismissFullscreenSidebarOverlayAfterFeedSelection()
        XCTAssertEqual(navigation.pushRecords.count, 1,
                       "Selecting a feed from visible Feeds in Duo fullscreen must push Story Titles")
        XCTAssertEqual(navigation.pushRecords.first?.animated, true,
                       "Feed -> Story Titles transition must animate the push")
        XCTAssertTrue(navigation.pushRecords.first?.hadTitleViewBeforePush == true,
                      "Incoming feed titleView must be configured before pushViewController so the nav bar animates smoothly")
        XCTAssertTrue(navigation.setViewControllersRecords.isEmpty,
                      "Animated push must not fall back to non-animated setViewControllers")
        XCTAssertFalse(navigation.navBarHiddenRecords.contains { !$0.hidden && !$0.animated },
                       "Revealing a hidden Feeds navigation bar during an animated push must animate, not snap with animated: false")

        waitForNavigation(to: titles)
        XCTAssertTrue(navigation.topViewController === titles)

        // Sub-case B: Primary sidebar visible in .oneBesideSecondary (e.g. folded / tiled posture),
        // selecting a folder / All Site Stories must STILL push animated.
        navigation.popToRootViewController(animated: false)
        waitForNavigation(to: feeds)
        navigation.setNavigationBarHidden(true, animated: false)
        titles.navigationItem.titleView = nil
        split.simulatedDisplayMode = .oneBesideSecondary
        collection.activeFeed = nil
        collection.activeFolder = "everything"
        navigation.resetRecords()

        detail.dismissFullscreenSidebarOverlayAfterFeedSelection()
        XCTAssertEqual(navigation.pushRecords.count, 1,
                       "Selecting All Site Stories / a folder while sidebar is visible in .oneBesideSecondary must push Story Titles")
        XCTAssertEqual(navigation.pushRecords.first?.animated, true,
                       "Folder / All Site Stories -> Story Titles push must be animated even in .oneBesideSecondary")
        XCTAssertTrue(navigation.setViewControllersRecords.isEmpty)
        XCTAssertFalse(navigation.navBarHiddenRecords.contains { !$0.hidden && !$0.animated })

        waitForNavigation(to: titles)
        XCTAssertTrue(navigation.topViewController === titles)
    }

    @MainActor
    func test_duoPagedModeRetainsActiveArticleDuringSourceBrowsing() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let pages = try XCTUnwrap(app.storyPagesViewController)
        let collection = try XCTUnwrap(app.storiesCollection)

        let originalStories = collection.activeFeedStories
        let originalLocations = collection.activeFeedStoryLocations
        let originalLocationIds = collection.activeFeedStoryLocationIds
        let originalLocationsCount = collection.storyLocationsCount
        let originalStoryCount = collection.storyCount
        let originalActiveStory = app.activeStory
        let originalPagedController = pages.duoPagedReaderViewController
        let originalCurrentHasStory = pages.currentPage?.hasStory ?? false
        let originalCurrentActiveStory = pages.currentPage?.activeStory
        let originalDetail = app.detailViewController

        let browsingDetail = DuoPagedBrowsingTestDetailController()
        browsingDetail.appDelegate = app
        browsingDetail.storyPagesViewController = pages
        browsingDetail.loadViewIfNeeded()

        let storyA: [String: Any] = [
            "id": "duo-retain-a",
            "story_hash": "1:duo-retain-a",
            "story_feed_id": 1,
            "story_title": "Retained Paged Story",
            "story_permalink": "https://retain.example.com/a",
            "story_content": "<p>Retained 2-up article content</p>",
        ]

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        let originalParent = pages.parent
        let originalSuperview = pages.view.superview
        let originalFrame = pages.view.frame

        browsingDetail.addChild(pages)
        browsingDetail.view.addSubview(pages.view)
        pages.didMove(toParent: browsingDetail)

        pages.addChild(pagedVC)
        pagedVC.view.frame = CGRect(x: 0, y: 0, width: 840, height: 740)
        pages.view.addSubview(pagedVC.view)
        pagedVC.didMove(toParent: pages)
        pagedVC.view.layoutIfNeeded()

        defer {
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.duoPagedReaderViewController = originalPagedController
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            if let originalParent {
                originalParent.addChild(pages)
                originalSuperview?.addSubview(pages.view)
                pages.view.frame = originalFrame
                pages.didMove(toParent: originalParent)
            }
            app.detailViewController = originalDetail
            pages.currentPage?.hasStory = originalCurrentHasStory
            pages.currentPage?.activeStory = originalCurrentActiveStory
            collection.activeFeedStories = originalStories
            collection.activeFeedStoryLocations = originalLocations
            collection.activeFeedStoryLocationIds = originalLocationIds
            collection.storyLocationsCount = originalLocationsCount
            collection.storyCount = originalStoryCount
            app.activeStory = originalActiveStory
        }

        app.detailViewController = browsingDetail
        collection.activeFeedStories = [storyA]
        collection.activeFeedStoryLocations = [0]
        collection.activeFeedStoryLocationIds = ["1:duo-retain-a"]
        collection.storyLocationsCount = 1
        collection.storyCount = 1
        pages.duoPagedReaderViewController = pagedVC

        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        let activePagedPage = try XCTUnwrap(pagedVC.activeStoryController)
        activePagedPage.hasStory = true
        activePagedPage.activeStory = NSMutableDictionary(dictionary: storyA)

        // Simulate 2-up paged mode where legacy currentPage has no story (only duoPagedReaderViewController does).
        pages.currentPage?.hasStory = false
        pages.currentPage?.activeStory = nil

        // Tapping another feed runs resetFeedDetail() -> appDelegate.activeStory = nil; [pages resetPages].
        app.activeStory = nil
        pages.resetPages()

        XCTAssertTrue(pages.retainsDuoSourceArticle,
                      "resetPages during Duo fullscreen source browsing must retain the visible 2-up paged article")
        XCTAssertEqual(app.activeStory?["story_hash"] as? String, "1:duo-retain-a",
                       "Retaining the visible 2-up article must restore appDelegate.activeStory")
        XCTAssertTrue(browsingDetail.hasVisibleStoryForSidebarLayout,
                      "DetailViewController must recognize the active 2-up paged story as visible reader content")
        XCTAssertFalse(browsingDetail.requiresDuoFullscreenSidebar,
                       "Browsing feeds over a visible 2-up article must not flip requiresDuoFullscreenSidebar to true")

        // Selecting a story in the newly browsed feed must release retention cleanly.
        pages.preparePage(forPresentation: 0, animated: false, openReaderImmediately: false, completion: nil)
        XCTAssertFalse(pages.retainsDuoSourceArticle,
                       "Opening a newly selected story in Duo paged mode must clear retainsDuoSourceArticle")
    }

    @MainActor
    func test_turnAnimationPreferenceAndPageBoundTextureAttachment() {
        // Turn animation defaults to Swipe and round-trips Curl and Book flip cleanly.
        XCTAssertEqual(DuoPagedReaderPreferences.turnAnimation(defaults: defaults), .swipe)
        for style in DuoPagedTurnAnimation.allCases {
            DuoPagedReaderPreferences.setTurnAnimation(style, defaults: defaults)
            XCTAssertEqual(DuoPagedReaderPreferences.turnAnimation(defaults: defaults), style)
        }

        // Paper texture style defaults to Cotton and round-trips Linen and Watercolor cleanly.
        XCTAssertEqual(DuoPagedReaderPreferences.paperTextureStyle(defaults: defaults), .cotton)
        DuoPagedReaderPreferences.setPaperTextureIntensity(1.0, defaults: defaults)
        for paperStyle in DuoPagedPaperTextureStyle.allCases {
            DuoPagedReaderPreferences.setPaperTextureStyle(paperStyle, defaults: defaults)
            XCTAssertEqual(DuoPagedReaderPreferences.paperTextureStyle(defaults: defaults), paperStyle)
            let sampleOverlay = DuoPaperTextureOverlayView(frame: CGRect(x: 0, y: 0, width: 200, height: 200))
            sampleOverlay.applyThemeAndIntensity(defaults: defaults)
            XCTAssertFalse(sampleOverlay.isHidden)
            // Capped 100% strength stays subtle (<= 0.20 alpha) so text stays crisp.
            XCTAssertLessThanOrEqual(sampleOverlay.alpha, 0.20)
        }

        // Watercolor texture lives inside activeSpreadMount so it travels 1:1 with the turning page.
        let pagedVC = DuoPagedReaderViewController()
        pagedVC.loadViewIfNeeded()
        XCTAssertTrue(pagedVC.activeSpreadMount.paperTextureOverlayView.isDescendant(of: pagedVC.activeSpreadMount),
                      "Watercolor texture overlay must be hosted inside activeSpreadMount so it moves with the page")

        let overlay = pagedVC.activeSpreadMount.paperTextureOverlayView
        overlay.setPhaseOffset(forSpreadSeed: 1)
        let phase1 = overlay.phaseOffset
        overlay.setPhaseOffset(forSpreadSeed: 2)
        let phase2 = overlay.phaseOffset
        XCTAssertNotEqual(phase1, phase2, "Consecutive spreads should sample distinct phases of the seamless watercolor paper sheet")
        XCTAssertGreaterThanOrEqual(phase2.x, 0)
        XCTAssertLessThan(phase2.x, DuoPaperTextureOverlayView.tilePointSize)

        let placeholder = DuoPaperTextureOverlayView.makePaperPlaceholderImage(
            size: CGSize(width: 240, height: 180),
            scale: 2.0,
            phaseOffset: phase2,
            defaults: defaults
        )
        XCTAssertEqual(placeholder.size, CGSize(width: 240, height: 180))
    }

    @MainActor
    func test_pageCurlFilterDirectionMatchesHorizontalAndVerticalTurns() throws {
        let size = CGSize(width: 128, height: 128)
        let extent = CGRect(origin: .zero, size: size)
        let redOutgoing = CIImage(color: CIColor(red: 0.95, green: 0.1, blue: 0.1, alpha: 1.0)).cropped(to: extent)
        let blueIncoming = CIImage(color: CIColor(red: 0.1, green: 0.2, blue: 0.95, alpha: 1.0)).cropped(to: extent)
        let ctx = CIContext(options: nil)

        func samplePixel(of ci: CIImage, x: Int, yFromBottom: Int) -> (r: UInt8, b: UInt8) {
            var rgba = [UInt8](repeating: 0, count: 4)
            ctx.render(
                ci,
                toBitmap: &rgba,
                rowBytes: 4,
                bounds: CGRect(x: x, y: yFromBottom, width: 1, height: 1),
                format: .RGBA8,
                colorSpace: CGColorSpaceCreateDeviceRGB()
            )
            return (rgba[0], rgba[2])
        }

        // Horizontal LTR forward (swipe right-to-left): right edge reveals BLUE incoming, left edge stays RED outgoing.
        let horizForward = DuoPageCurlRenderer.renderCurlImage(
            outgoing: redOutgoing,
            incoming: blueIncoming,
            outgoingBackside: nil,
            incomingBackside: nil,
            progress: 0.35,
            forward: true,
            horizontal: true,
            rightToLeft: false,
            grabCrossFraction: 0.5,
            isDarkTheme: false
        )
        let hfRight = samplePixel(of: horizForward, x: 122, yFromBottom: 64)
        let hfLeft = samplePixel(of: horizForward, x: 6, yFromBottom: 64)
        XCTAssertGreaterThan(hfRight.b, hfRight.r, "Horizontal forward curl must reveal incoming page on the RIGHT edge first (got r=\(hfRight.r) b=\(hfRight.b))")
        XCTAssertGreaterThan(hfLeft.r, hfLeft.b, "Horizontal forward curl must keep outgoing page on the LEFT edge at progress=0.35 (got r=\(hfLeft.r) b=\(hfLeft.b))")

        // Horizontal LTR backward (swipe left-to-right): left edge shows BLUE incoming laying down, right edge stays RED outgoing.
        let horizBackward = DuoPageCurlRenderer.renderCurlImage(
            outgoing: redOutgoing,
            incoming: blueIncoming,
            outgoingBackside: nil,
            incomingBackside: nil,
            progress: 0.35,
            forward: false,
            horizontal: true,
            rightToLeft: false,
            grabCrossFraction: 0.5,
            isDarkTheme: false
        )
        let hbLeft = samplePixel(of: horizBackward, x: 6, yFromBottom: 64)
        let hbRight = samplePixel(of: horizBackward, x: 122, yFromBottom: 64)
        XCTAssertGreaterThan(hbLeft.b, hbLeft.r, "Horizontal backward curl must bring incoming page onto the LEFT edge first (got r=\(hbLeft.r) b=\(hbLeft.b))")
        XCTAssertGreaterThan(hbRight.r, hbRight.b, "Horizontal backward curl must keep outgoing page on the RIGHT edge at progress=0.35 (got r=\(hbRight.r) b=\(hbRight.b))")

        // Vertical forward (swipe bottom-to-top): bottom edge (yFromBottom=6) reveals BLUE incoming, top edge (yFromBottom=122) stays RED outgoing.
        let vertForward = DuoPageCurlRenderer.renderCurlImage(
            outgoing: redOutgoing,
            incoming: blueIncoming,
            outgoingBackside: nil,
            incomingBackside: nil,
            progress: 0.35,
            forward: true,
            horizontal: false,
            rightToLeft: false,
            grabCrossFraction: 0.5,
            isDarkTheme: false
        )
        let vfBottom = samplePixel(of: vertForward, x: 64, yFromBottom: 6)
        let vfTop = samplePixel(of: vertForward, x: 64, yFromBottom: 122)
        XCTAssertGreaterThan(vfBottom.b, vfBottom.r, "Vertical forward curl must reveal incoming page on the BOTTOM edge first (got r=\(vfBottom.r) b=\(vfBottom.b))")
        XCTAssertGreaterThan(vfTop.r, vfTop.b, "Vertical forward curl must keep outgoing page on the TOP edge at progress=0.35 (got r=\(vfTop.r) b=\(vfTop.b))")

        // Book flip switches from front leaf (0...0.5) to back leaf (0.5...1.0) cleanly at the center spine.
        let renderer = UIGraphicsImageRenderer(size: CGSize(width: 200, height: 140))
        let imgA = renderer.image { c in UIColor.white.setFill(); c.fill(CGRect(x: 0, y: 0, width: 200, height: 140)) }
        let imgB = renderer.image { c in UIColor.lightGray.setFill(); c.fill(CGRect(x: 0, y: 0, width: 200, height: 140)) }
        let flipView = DuoPagedTurnTransitionView(
            frame: CGRect(x: 0, y: 0, width: 200, height: 140),
            style: .bookFlip,
            outgoingImage: imgA,
            incomingImage: imgB,
            forward: true,
            horizontal: true,
            rightToLeft: false,
            spinePosition: 100,
            grabCrossFraction: 0.5,
            paperColor: .white,
            isDarkTheme: false
        )
        flipView.setProgress(0.25)
        XCTAssertTrue(flipView.isBookFlipFrontLeafVisible)
        XCTAssertFalse(flipView.isBookFlipBackLeafVisible)
        flipView.setProgress(0.75)
        XCTAssertFalse(flipView.isBookFlipFrontLeafVisible)
        XCTAssertTrue(flipView.isBookFlipBackLeafVisible)
    }

    func test_lightOrCancelledSwipesNeverAccidentallyTurnPage() {
        let width: CGFloat = 960

        // Light brush / micro-drag even with capacitive lift-off velocity spike must cancel back to same page.
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 20, signedVelocity: 700, axisLength: width),
                       "A tiny 20pt drag with a lift-off velocity spike must never turn the page")
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 38, signedVelocity: 420, axisLength: width),
                       "A light 38pt drag below minTravel must cancel")

        // Gentle short drag (~15% of screen) released softly or with modest velocity must cancel.
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 140, signedVelocity: 0, axisLength: width))
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 140, signedVelocity: 350, axisLength: width))

        // Dragging past 28% then pulling back to cancel (retreating velocity < -180) must cancel.
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 300, signedVelocity: -240, axisLength: width),
                       "Actively pulling back to cancel a drag must stay on the current page")

        // Pulling back all the way past origin (negative delta) must cancel.
        XCTAssertFalse(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: -10, signedVelocity: 600, axisLength: width))

        // Crisp intentional flick (> 580 pt/s after > 4.5% travel) commits cleanly.
        XCTAssertTrue(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 65, signedVelocity: 650, axisLength: width))

        // Deliberate slow drag past 28% released cleanly commits.
        XCTAssertTrue(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 290, signedVelocity: 0, axisLength: width))

        // Medium drag with forward momentum projecting past 29% commits.
        XCTAssertTrue(DuoPagedTurnDecision.shouldCommitTurn(signedDelta: 220, signedVelocity: 400, axisLength: width))
    }

    @MainActor
    func test_appSwitchCollapseExpandRestoresExactDuoPagedSpreadAndFullscreen() throws {
        let defaults = UserDefaults.standard
        let previousBehavior = defaults.object(forKey: "split_behavior")
        let previousLayout = defaults.object(forKey: "1:story_titles_position")
        defaults.set("auto", forKey: "split_behavior")
        defaults.set("titles_on_left", forKey: "1:story_titles_position")
        defer {
            defaults.set(previousBehavior, forKey: "split_behavior")
            defaults.set(previousLayout, forKey: "1:story_titles_position")
        }

        let app = try XCTUnwrap(NewsBlurAppDelegate.shared)
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        let story0: [String: Any] = [
            "id": "duo-resume-0",
            "story_hash": "1:duo-resume-0",
            "story_feed_id": 1,
            "story_title": "First Story",
            "story_content": "<p>First story body</p>",
        ]
        let story1: [String: Any] = [
            "id": "duo-resume-1",
            "story_hash": "1:duo-resume-1",
            "story_feed_id": 1,
            "story_title": "Second Story",
            "story_content": "<p>Second story body</p>",
        ]
        collection.activeFeed = ["id": "1", "feed_title": "Resume Feed"]
        collection.activeFeedStories = [story0, story1]
        collection.activeFeedStoryLocations = [0, 1]
        collection.activeFeedStoryLocationIds = ["1:duo-resume-0", "1:duo-resume-1"]
        collection.storyLocationsCount = 2
        collection.storyCount = 2

        let split = DuoPushTestSplitController(style: .doubleColumn)
        let detail = DuoPushTestDetailController()
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.listStoryPagesViewController = pages
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        for child in [titleHost, divider, hDivider, readerHost] {
            child.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(child)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        pages.currentPage = scrollingPage
        pages.view.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        detail.addChild(pages)
        readerHost.addSubview(pages.view)
        pages.didMove(toParent: detail)

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        pages.duoPagedReaderViewController = pagedVC
        pages.addChild(pagedVC)
        pagedVC.view.frame = pages.view.bounds
        pages.view.addSubview(pagedVC.view)
        pagedVC.didMove(toParent: pages)
        pages.scrollView?.isHidden = true

        defer {
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            navigation.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Start in Duo full-screen 2-up paged mode on Story #1, Page 2 (legacy currentPage has no story).
        app.activeStory = story1
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        pagedVC.openStory(atLocation: 1, restoreFraction: 0, hideHUD: true)
        let activeEntryPage = try XCTUnwrap(pagedVC.activeStoryController)
        activeEntryPage.activeStoryId = "1:duo-resume-1"
        activeEntryPage.hasStory = true
        pagedVC.receivePaginationMessage(from: activeEntryPage, pageCount: 6, wordCount: 1200)
        pagedVC.restoreStory(atLocation: 1, pageIndex: 2, fallbackFraction: 0.4, hideHUD: true)
        XCTAssertEqual(pagedVC.activeStoryLocation, 1)
        XCTAssertEqual(pagedVC.activePageIndexInStory, 2)

        // Legacy currentPage is empty (just like live 2-up paged mode).
        pages.currentPage?.activeStoryId = nil
        pages.currentPage?.hasStory = false
        XCTAssertTrue(detail.isStoryShown, "BaseViewController.isStoryShown must recognize an active 2-up paged story")

        // Simulate switching to another app triggering a rapid compact collapse -> expand cycle
        // BEFORE compact async stack restoration runs (so feedsNavigationController still has Feeds on top).
        _ = detail.beginCompactNavigationRestoration(showFeed: true, showStory: true)
        detail.collapseToSingleColumn()
        // Exit 2-up paged mode during compact (like iOS taking a compact snapshot).
        pages.updateDuoPagedReaderMode()
        XCTAssertFalse(pages.isDuoPagedReaderActive)
        XCTAssertFalse(pages.scrollView.isHidden)

        // Simulate returning to NewsBlur in landscape inner display.
        navigation.setViewControllers([feeds], animated: false)
        pages.view.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        detail.expandToTwoColumns()
        detail.restoreDuoPagedReaderAfterActivation()

        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen,
                       "Returning to NewsBlur must stay in full-screen 2-up mode instead of reopening the Feed list")
        XCTAssertTrue(pages.isDuoPagedReaderActive,
                      "Returning to NewsBlur in landscape must restore 2-up paged mode instead of leaving horizontal scrollView visible")
        XCTAssertTrue(pages.scrollView.isHidden,
                      "Legacy horizontal story scrollView must stay hidden when 2-up paged mode resumes")
        XCTAssertEqual(pagedVC.activeStoryLocation, 1, "Must stay on Story #1")
        XCTAssertEqual(pagedVC.activePageIndexInStory, 2, "Must preserve exact page index 2 instead of resetting to Page 1")
    }

    @MainActor
    func test_duoFullscreenPushRevealsHeldStoryTitlesWithoutScrolling() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneOverSecondary
        let detail = DuoPushTestDetailController()
        let feeds = DuoPushTestFeedsController()
        let titles = DuoHeldRowsTestFeedDetailController()
        let pages = DuoPushTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 390, height: 740)
        window.rootViewController = navigation
        window.makeKeyAndVisible()

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let readerHost = UIView()
        for child in [titleHost, divider, readerHost] {
            child.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(child)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        detail.verticalDividerViewLeadingConstraint = leading
        NSLayoutConstraint.activate([
            leading,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        defer {
            window.isHidden = true
            window.rootViewController = nil
            navigation.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        app.activeStory = ["story_hash": "1:story-0"]
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        detail.showDuoFullscreenFeeds(nil)

        // Simulate resetFeedDetail() preparing ReaderMotion before titles is mounted, then a cached
        // cell rendering with the opacity-0 readerWaitingForAppearance hold while waiting to appear.
        titles.loadViewIfNeeded()
        let session = ReaderMotion.session(titles)
        session.reset()
        session.prepareForAppearance()
        titles.storyCache.motionSession.reset()
        titles.storyCache.motionSession.prepareForAppearance()
        titles.finishedAnimatingIn = false

        let heldCell = FeedDetailTableCell(style: .default, reuseIdentifier: "held")
        heldCell.storyHash = "1:held-story"
        ReaderMotion.row(heldCell.contentView, key: "1:held-story", owner: titles, scrolling: false, position: 0)
        XCTAssertNotNil(heldCell.contentView.layer.animation(forKey: "readerWaitingForAppearance"),
                        "Precondition: cached row is held invisible prior to appearance")

        // Mount Story Titles in Duo fullscreen even when UIKit omits viewDidAppear (override is no-op).
        UIView.performWithoutAnimation {
            detail.dismissFullscreenSidebarOverlayAfterFeedSelection()
        }

        XCTAssertTrue(session.presentationReady,
                      "Story Titles ReaderMotion session must become ready after mounting without requiring scroll")
        XCTAssertTrue(titles.storyCache.motionSession.presentationReady,
                      "SwiftUI story cache motion session must also become ready after mounting")
        XCTAssertTrue(titles.finishedAnimatingIn)
        XCTAssertNil(heldCell.contentView.layer.animation(forKey: "readerWaitingForAppearance"),
                     "Held empty-cell opacity animation must be cleared automatically without requiring scroll")
    }

    @MainActor
    func test_cancelledSwipeEndingInRightEdgeTapZoneDoesNotAdvanceSpread() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        let story0: [String: Any] = [
            "id": "tap-guard-0",
            "story_hash": "1:tap-guard-0",
            "story_feed_id": 1,
            "story_title": "Tap Guard Story",
            "story_content": "<p>Long body content across multiple pages</p>",
        ]
        collection.activeFeed = ["id": "1", "feed_title": "Tap Guard Feed"]
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = [0]
        collection.activeFeedStoryLocationIds = ["1:tap-guard-0"]
        collection.storyLocationsCount = 1
        collection.storyCount = 1
        app.storiesCollection = collection
        app.activeStory = story0

        let pagedVC = DuoPagedReaderViewController()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        pagedVC.view.layoutIfNeeded()

        defer {
            pagedVC.resetAllPages()
            window.isHidden = true
            window.rootViewController = nil
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        let activePage = try XCTUnwrap(pagedVC.activeStoryController)
        activePage.loadViewIfNeeded()
        pagedVC.receivePaginationMessage(from: activePage, pageCount: 6, wordCount: 1200)
        XCTAssertEqual(pagedVC.activePageIndexInStory, 0)

        // 1. StoryDetail's webView tap gesture must NOT recognize simultaneously with Duo's pagePanGesture.
        let storyTap = try XCTUnwrap(activePage.storyTapGesture)
        let duoPan = try XCTUnwrap(pagedVC.pagePanGestureRecognizer)
        XCTAssertFalse(
            activePage.gestureRecognizer(storyTap, shouldRecognizeSimultaneouslyWith: duoPan),
            "WebView single-tap must never recognize simultaneously with Duo's page-turn pan gesture"
        )

        let rightEdgeInWebView = activePage.webView.convert(
            CGPoint(x: pagedVC.view.bounds.width * 0.94, y: pagedVC.view.bounds.height * 0.5),
            from: pagedVC.view
        )

        // 2. Lifting after a cancelled page pan inside the right-hand edge tap zone must NOT advance.
        pagedVC.noteSimulatedCancelledPanEndForTesting()
        XCTAssertTrue(pagedVC.shouldSuppressStoryTap)
        pagedVC.handleBlankTap(at: rightEdgeInWebView, from: activePage)
        XCTAssertEqual(pagedVC.activePageIndexInStory, 0,
                       "Cancelled swipe lifting over the right-hand edge tap zone must stay on page 0")

        // 3. Even a micro-drag > 10pt that pulls back to start without activating pan must NOT advance.
        pagedVC.noteSimulatedTouchDragExcursionForTesting()
        XCTAssertTrue(pagedVC.shouldSuppressStoryTap)
        pagedVC.handleBlankTap(at: rightEdgeInWebView, from: activePage)
        XCTAssertEqual(pagedVC.activePageIndexInStory, 0,
                       "Drag-and-return inside the right-hand edge tap zone must never trigger an edge tap turn")
    }

    @MainActor
    func test_edgeTapZonesYieldDoubleTapWhileCenterReadingAreaKeepsDoubleTap() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        let story0: [String: Any] = [
            "id": "edge-speed-0",
            "story_hash": "1:edge-speed-0",
            "story_feed_id": 1,
            "story_title": "Fast Edge Tap Story",
            "story_content": "<p>Body paragraph for edge-tap speed verification.</p>",
        ]
        collection.activeFeed = ["id": "1", "feed_title": "Speed Feed"]
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = [0]
        collection.activeFeedStoryLocationIds = ["1:edge-speed-0"]
        collection.storyLocationsCount = 1
        collection.storyCount = 1
        app.storiesCollection = collection
        app.activeStory = story0

        let pagedVC = DuoPagedReaderViewController()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        pagedVC.view.layoutIfNeeded()

        defer {
            DuoPagedReaderPreferences.setEdgeTapEnabled(true)
            pagedVC.resetAllPages()
            window.isHidden = true
            window.rootViewController = nil
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        DuoPagedReaderPreferences.setEdgeTapEnabled(true)
        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        let activePage = try XCTUnwrap(pagedVC.activeStoryController)
        activePage.loadViewIfNeeded()
        XCTAssertNotNil(activePage.storyDoubleTapGesture)

        let leftEdgeInWeb = activePage.webView.convert(CGPoint(x: 960 * 0.08, y: 370), from: pagedVC.view)
        let centerInWeb = activePage.webView.convert(CGPoint(x: 960 * 0.50, y: 370), from: pagedVC.view)
        let rightEdgeInWeb = activePage.webView.convert(CGPoint(x: 960 * 0.92, y: 370), from: pagedVC.view)

        XCTAssertTrue(pagedVC.isInEdgeTapZone(at: leftEdgeInWeb, from: activePage),
                      "Left 16% edge must bypass double-tap timeout for instant page turn")
        XCTAssertTrue(pagedVC.isInEdgeTapZone(at: rightEdgeInWeb, from: activePage),
                      "Right 16% edge must bypass double-tap timeout for instant page turn")
        XCTAssertFalse(pagedVC.isInEdgeTapZone(at: centerInWeb, from: activePage),
                       "Center 68% reading area must retain double-tap (e.g. Text View)")

        DuoPagedReaderPreferences.setEdgeTapEnabled(false)
        XCTAssertFalse(pagedVC.isInEdgeTapZone(at: rightEdgeInWeb, from: activePage),
                       "Disabling edge taps must restore double-tap across the full width")
    }

    func test_edgeLongPressAndDeepPullSkipDecisionRules() {
        // Edge zone direction in LTR vs RTL.
        XCTAssertEqual(DuoPagedSkipDecision.edgeDirection(xRatio: 0.92, rightToLeft: false), 1)
        XCTAssertEqual(DuoPagedSkipDecision.edgeDirection(xRatio: 0.08, rightToLeft: false), -1)
        XCTAssertNil(DuoPagedSkipDecision.edgeDirection(xRatio: 0.50, rightToLeft: false))
        XCTAssertEqual(DuoPagedSkipDecision.edgeDirection(xRatio: 0.08, rightToLeft: true), 1)
        XCTAssertEqual(DuoPagedSkipDecision.edgeDirection(xRatio: 0.92, rightToLeft: true), -1)

        // Holding stays confirmed within 24% of the held edge and cancels when sliding toward center.
        XCTAssertTrue(DuoPagedSkipDecision.isPointInEdgeHoldConfirmationZone(xRatio: 0.80, direction: 1, rightToLeft: false))
        XCTAssertFalse(DuoPagedSkipDecision.isPointInEdgeHoldConfirmationZone(xRatio: 0.65, direction: 1, rightToLeft: false))
        XCTAssertTrue(DuoPagedSkipDecision.isPointInEdgeHoldConfirmationZone(xRatio: 0.20, direction: -1, rightToLeft: false))
        XCTAssertFalse(DuoPagedSkipDecision.isPointInEdgeHoldConfirmationZone(xRatio: 0.35, direction: -1, rightToLeft: false))

        // Target story resolution on single-story spread vs boundary spread [Story 0 end | Story 1 p1].
        let multiPageSpread = DuoBookSpread(
            left: DuoBookPageSlot(storyLocation: 0, pageIndexInStory: 0, totalPagesInStory: 6),
            right: DuoBookPageSlot(storyLocation: 0, pageIndexInStory: 1, totalPagesInStory: 6)
        )
        XCTAssertEqual(DuoPagedSkipDecision.targetStoryLocation(from: multiPageSpread, direction: 1, totalStories: 4), 1)
        XCTAssertNil(DuoPagedSkipDecision.targetStoryLocation(from: multiPageSpread, direction: -1, totalStories: 4))

        let boundarySpread = DuoBookSpread(
            left: DuoBookPageSlot(storyLocation: 0, pageIndexInStory: 4, totalPagesInStory: 5),
            right: DuoBookPageSlot(storyLocation: 1, pageIndexInStory: 0, totalPagesInStory: 4)
        )
        XCTAssertEqual(DuoPagedSkipDecision.targetStoryLocation(from: boundarySpread, direction: 1, totalStories: 4), 2,
                       "Forward skip on [Story 0 end | Story 1 p1] must skip past Story 1 to Story 2")
        XCTAssertNil(DuoPagedSkipDecision.targetStoryLocation(from: boundarySpread, direction: 1, totalStories: 2),
                     "Forward skip on last story returns nil at feed end")

        // Deep-pull detent skips redundant engagement when normal 1-page turn ALREADY lands on next story page 0.
        let normalNextPage = DuoBookSpread(
            left: DuoBookPageSlot(storyLocation: 0, pageIndexInStory: 2, totalPagesInStory: 6),
            right: DuoBookPageSlot(storyLocation: 0, pageIndexInStory: 3, totalPagesInStory: 6)
        )
        XCTAssertEqual(
            DuoPagedSkipDecision.deepPullTargetStoryLocation(from: multiPageSpread, normalTarget: normalNextPage, direction: 1, totalStories: 4),
            1
        )
        let normalAlreadyNextStory = DuoBookSpread(
            left: DuoBookPageSlot(storyLocation: 1, pageIndexInStory: 0, totalPagesInStory: 4),
            right: DuoBookPageSlot(storyLocation: 1, pageIndexInStory: 1, totalPagesInStory: 4)
        )
        XCTAssertNil(
            DuoPagedSkipDecision.deepPullTargetStoryLocation(from: multiPageSpread, normalTarget: normalAlreadyNextStory, direction: 1, totalStories: 4),
            "No redundant deep-pull detent when 1-page turn already opens Story 1 at page 0"
        )

        // Deliberate pull past 55% engages; fast flick past 55% does NOT accidentally skip a whole story.
        let width: CGFloat = 960
        XCTAssertFalse(DuoPagedSkipDecision.nextDeepPullEngagedState(wasEngaged: false, signedDelta: width * 0.50, signedVelocity: 120, axisLength: width))
        XCTAssertTrue(DuoPagedSkipDecision.nextDeepPullEngagedState(wasEngaged: false, signedDelta: width * 0.57, signedVelocity: 180, axisLength: width))
        XCTAssertFalse(DuoPagedSkipDecision.nextDeepPullEngagedState(wasEngaged: false, signedDelta: width * 0.62, signedVelocity: 920, axisLength: width),
                       "Fast flicks must turn 1 page instead of accidentally skipping the story")

        // Hysteresis keeps detent engaged down to 46% and releases below 46%.
        XCTAssertTrue(DuoPagedSkipDecision.nextDeepPullEngagedState(wasEngaged: true, signedDelta: width * 0.48, signedVelocity: -60, axisLength: width))
        XCTAssertFalse(DuoPagedSkipDecision.nextDeepPullEngagedState(wasEngaged: true, signedDelta: width * 0.42, signedVelocity: -60, axisLength: width))

        // Commit vs retreating release.
        XCTAssertTrue(DuoPagedSkipDecision.shouldCommitDeepPullSkip(wasEngaged: true, signedDelta: width * 0.58, signedVelocity: 40, axisLength: width))
        XCTAssertFalse(DuoPagedSkipDecision.shouldCommitDeepPullSkip(wasEngaged: true, signedDelta: width * 0.58, signedVelocity: -420, axisLength: width))
    }

    @MainActor
    func test_duoBufferedPoolPreloadsThreeStoriesAheadAndAssumesTwoColumnSpreadBeforeMeasurement() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        var stories: [[String: Any]] = []
        var locations: [Int] = []
        var locationIds: [String] = []
        for i in 0..<8 {
            let hash = "1:buf-story-\(i)"
            stories.append([
                "id": "buf-story-\(i)",
                "story_hash": hash,
                "story_feed_id": 1,
                "story_title": "Buffered Story \(i)",
                "story_content": "<p>Buffered body \(i)</p>",
            ])
            locations.append(i)
            locationIds.append(hash)
        }
        collection.activeFeed = ["id": "1", "feed_title": "Buffer Feed"]
        collection.activeFeedStories = stories
        collection.activeFeedStoryLocations = NSMutableArray(array: locations)
        collection.activeFeedStoryLocationIds = NSMutableArray(array: locationIds)
        collection.storyLocationsCount = Int32(stories.count)
        collection.storyCount = Int32(stories.count)
        app.storiesCollection = collection
        app.activeStory = stories[2]

        let pagedVC = DuoPagedReaderViewController()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        pagedVC.view.layoutIfNeeded()

        defer {
            pagedVC.resetAllPages()
            window.isHidden = true
            window.rootViewController = nil
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        XCTAssertGreaterThanOrEqual(DuoPagedReaderViewController.storyBufferPoolSize, 7,
                                    "iPhone Duo must buffer enough stories to keep at least 4 pre-rendered pages ahead")
        pagedVC.openStory(atLocation: 2, restoreFraction: 0, hideHUD: true)

        // Before JS reports pageCount, Story 2 must mount in fullSpreadClipView (2 columns) rather than
        // briefly stuffing Story 3 onto the right-hand page.
        XCTAssertFalse(pagedVC.activeSpreadMount.fullSpreadClipView.isHidden,
                       "Unmeasured story must use full-spread 2-column mounting to avoid right-page flashes")
        XCTAssertTrue(pagedVC.activeSpreadMount.rightClipView.isHidden)

        // Buffer must already hold Story 2 plus 3 stories ahead (3, 4, 5) and 2 behind (0, 1).
        XCTAssertEqual(pagedVC.preloadedStoryLocationsForTesting, [0, 1, 2, 3, 4, 5],
                       "Buffer must pre-render 3 stories ahead (4+ pages) and 2 behind")

        // When JS confirms Story 2 is genuinely a 1-page story, it cleanly reconciles to [Story 2 | Story 3].
        let story2VC = try XCTUnwrap(pagedVC.activeStoryController)
        pagedVC.receivePaginationMessage(from: story2VC, pageCount: 1, wordCount: 120)
        XCTAssertTrue(pagedVC.activeSpreadMount.fullSpreadClipView.isHidden)
        XCTAssertFalse(pagedVC.activeSpreadMount.leftClipView.isHidden)
        XCTAssertFalse(pagedVC.activeSpreadMount.rightClipView.isHidden)
    }

    @MainActor
    func test_openStoryFromSelectionPositionsImmediatelyAndCrossfadesInPlace() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let collection = StoriesCollection()
        collection.appDelegate = app
        let story0: [String: Any] = [
            "id": "sel-0", "story_hash": "1:sel-0", "story_feed_id": 1,
            "story_title": "Selection Story 0", "story_content": "<p>Body 0</p>",
        ]
        let story1: [String: Any] = [
            "id": "sel-1", "story_hash": "1:sel-1", "story_feed_id": 1,
            "story_title": "Selection Story 1", "story_content": "<p>Body 1</p>",
        ]
        collection.activeFeed = ["id": "1", "feed_title": "Selection Feed"]
        collection.activeFeedStories = [story0, story1]
        collection.activeFeedStoryLocations = [0, 1]
        collection.activeFeedStoryLocationIds = ["1:sel-0", "1:sel-1"]
        collection.storyLocationsCount = 2
        collection.storyCount = 2
        app.storiesCollection = collection
        app.activeStory = story0

        let pagedVC = DuoPagedReaderViewController()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        window.rootViewController = pagedVC
        window.makeKeyAndVisible()
        pagedVC.view.layoutIfNeeded()

        defer {
            pagedVC.resetAllPages()
            window.isHidden = true
            window.rootViewController = nil
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        pagedVC.openStoryFromSelection(atLocation: 0, animated: true)
        XCTAssertTrue(pagedVC.isAlreadyShowingStory(atLocation: 0))
        XCTAssertEqual(pagedVC.activeSpreadMount.transform, .identity,
                       "Opening a tapped story must never apply a corner or top-center transform")
        XCTAssertEqual(pagedVC.activeSpreadMount.frame, pagedVC.view.bounds,
                       "Opening a tapped story must already be positioned at full-screen bounds")

        // Delivering pagination immediately reveals the already-positioned spread in place.
        let story0VC = try XCTUnwrap(pagedVC.activeStoryController)
        pagedVC.receivePaginationMessage(from: story0VC, pageCount: 4, wordCount: 900)
        XCTAssertEqual(pagedVC.activeSpreadMount.alpha, 1.0, accuracy: 0.001)
    }

    @MainActor
    func test_splitDelegateAppSwitchCollapseExpandKeepsFullscreenInsteadOfShowingFeeds() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:switch-0",
            "story_feed_id": 1,
            "story_title": "First Story",
            "story_content": "<p>First story body.</p>",
            "story_permalink": "https://example.com/0",
            "read_status": 0,
        ]
        let story1: [AnyHashable: Any] = [
            "story_hash": "1:switch-1",
            "story_feed_id": 1,
            "story_title": "Second Story",
            "story_content": "<p>Second story body.</p>",
            "story_permalink": "https://example.com/1",
            "read_status": 0,
        ]

        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0, story1]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0, 1])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:switch-0", "1:switch-1"])
        collection.storyCount = 2
        collection.storyLocationsCount = 2

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .secondaryOnly
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        titleHost.translatesAutoresizingMaskIntoConstraints = false
        divider.translatesAutoresizingMaskIntoConstraints = false
        hDivider.translatesAutoresizingMaskIntoConstraints = false
        readerHost.translatesAutoresizingMaskIntoConstraints = false
        detail.view.addSubview(titleHost)
        detail.view.addSubview(divider)
        detail.view.addSubview(hDivider)
        detail.view.addSubview(readerHost)
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        pages.currentPage = scrollingPage
        pages.view.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        detail.addChild(pages)
        readerHost.addSubview(pages.view)
        pages.didMove(toParent: detail)

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        pages.duoPagedReaderViewController = pagedVC
        pages.addChild(pagedVC)
        pagedVC.view.frame = pages.view.bounds
        pages.view.addSubview(pagedVC.view)
        pagedVC.didMove(toParent: pages)
        pages.scrollView?.isHidden = true

        defer {
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            navigation.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Start in Duo full-screen 2-up paged mode on Story #1, Page 2.
        app.activeStory = story1
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        pagedVC.openStory(atLocation: 1, restoreFraction: 0, hideHUD: true)
        let activeEntryPage = try XCTUnwrap(pagedVC.activeStoryController)
        activeEntryPage.activeStoryId = "1:switch-1"
        activeEntryPage.hasStory = true
        pagedVC.receivePaginationMessage(from: activeEntryPage, pageCount: 6, wordCount: 1200)
        pagedVC.restoreStory(atLocation: 1, pageIndex: 2, fallbackFraction: 0.4, hideHUD: true)

        // Route through the REAL SplitViewDelegate collapse -> immediate expand path
        // (exactly what UIKit invokes when switching to Crabigator and immediately switching back).
        let splitDelegate = SplitViewDelegate()
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .primary)
        splitDelegate.splitViewControllerDidCollapse(split)

        // Immediate return before async compact stack restoration finishes (feeds is still top).
        navigation.setViewControllers([feeds], animated: false)
        pages.view.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        let expandedDisplayMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        detail.restoreDuoPagedReaderAfterActivation()

        XCTAssertEqual(
            expandedDisplayMode,
            .secondaryOnly,
            "Switching back to NewsBlur via SplitViewDelegate must expand directly into full-screen 2-up (.secondaryOnly), not .oneOverSecondary with Feeds on the left."
        )
        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .fullscreen,
            "DetailViewController must keep .fullscreen sidebar presentation instead of flipping to .feeds."
        )
        XCTAssertTrue(pages.isDuoPagedReaderActive)
        XCTAssertEqual(pagedVC.activeStoryLocation, 1)
        XCTAssertEqual(pagedVC.activePageIndexInStory, 2)
    }

    @MainActor
    func test_expandingClosedDuoFromStoryTitlesKeepsSelectedStoryTitlesInsteadOfFeedList() throws {
        // DuoPagedReaderTests.swift reproduces starting Duo closed, navigating from Feed List to
        // Story Titles, and opening the Duo: the primary overlay must stay on the selected Story Titles
        // list rather than popping back to the Feed List.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-closed-expand-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref {
                UserDefaults.standard.set(previousPref, forKey: prefKey)
            } else {
                UserDefaults.standard.removeObject(forKey: prefKey)
            }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:closed-0",
            "story_feed_id": 1,
            "story_title": "Story Title From Closed Duo",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/closed-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:closed-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneOverSecondary
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = nil
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        defer {
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            navigation.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // 1. Cold-start Duo closed with saved Duo fullscreen reader preference, then tap a feed/folder
        //    to navigate from Feed List -> Story Titles while closed.
        detail.isCompact = true
        _ = detail.restoreDuoFullscreenReader(forAccount: account)
        navigation.setViewControllers([feeds, titles], animated: false)
        XCTAssertTrue(navigation.topViewController === titles)

        // 2. Open Duo: SplitViewDelegate expands to regular width and fires willChangeTo.
        let splitDelegate = SplitViewDelegate()
        let expandedMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        split.simulatedDisplayMode = expandedMode
        splitDelegate.splitViewController(split, willChangeTo: expandedMode)
        detail.beginAppearanceTransition(true, animated: false)
        detail.endAppearanceTransition()

        XCTAssertTrue(detail.isDuoFullscreenReader, "Duo fullscreen preference restored while closed must activate on expand")
        XCTAssertEqual(expandedMode, .oneOverSecondary)
        XCTAssertTrue(
            navigation.topViewController === titles,
            "Opening Duo from Story Titles must keep Story Titles on top of the primary overlay, not pop back to Feed List (top was \(String(describing: navigation.topViewController)))"
        )
        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .storyTitles,
            "Opening Duo from Story Titles must preserve .storyTitles sidebar presentation"
        )

        // 3. Sanity check: closing Duo, backing out to Feed List, and opening Duo keeps Feed List on top.
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .primary)
        navigation.setViewControllers([feeds], animated: false)
        let feedsExpandedMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        split.simulatedDisplayMode = feedsExpandedMode
        splitDelegate.splitViewController(split, willChangeTo: feedsExpandedMode)

        XCTAssertEqual(feedsExpandedMode, .oneOverSecondary)
        XCTAssertTrue(navigation.topViewController === feeds, "Opening Duo from Feed List must keep Feed List on top")
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .feeds)
    }

    @MainActor
    func test_closingAndReopeningDuoFromTwoUpModeStaysInTwoUpInsteadOfShowingFeedList() throws {
        // DuoPagedReaderTests.swift reproduces closing the Duo while reading in 2-up mode and
        // reopening it: collapse must preserve currentPage, recover activeStory if compact titles
        // cleared it, survive post-collapse UIKit pops to Feeds, and resist transient willChangeTo
        // overlays during expansion instead of landing on the Feed List.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:reopen-0",
            "story_feed_id": 1,
            "story_title": "First Story",
            "story_content": "<p>First body.</p>",
            "story_permalink": "https://example.com/reopen-0",
            "read_status": 0,
        ]
        let story1: [AnyHashable: Any] = [
            "story_hash": "1:reopen-1",
            "story_feed_id": 1,
            "story_title": "Active 2-Up Story",
            "story_content": "<p>Active 2-up story body.</p>",
            "story_permalink": "https://example.com/reopen-1",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0, story1]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0, 1])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:reopen-0", "1:reopen-1"])
        collection.storyCount = 2
        collection.storyLocationsCount = 2

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .secondaryOnly
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        pages.currentPage = scrollingPage
        pages.view.frame = CGRect(x: 0, y: 0, width: 960, height: 740)
        detail.addChild(pages)
        readerHost.addSubview(pages.view)
        pages.didMove(toParent: detail)

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        pages.duoPagedReaderViewController = pagedVC
        pages.addChild(pagedVC)
        pagedVC.view.frame = pages.view.bounds
        pages.view.addSubview(pagedVC.view)
        pagedVC.didMove(toParent: pages)
        pages.scrollView?.isHidden = true

        defer {
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            navigation.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Start in Duo 2-up mode reading Story #1, Page 2.
        app.activeStory = story1
        detail.toggleTemporaryFullScreen(nil)
        XCTAssertTrue(detail.isDuoFullscreenReader)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        pagedVC.openStory(atLocation: 1, restoreFraction: 0, hideHUD: true)
        let activeEntryPage = try XCTUnwrap(pagedVC.activeStoryController)
        activeEntryPage.activeStoryId = "1:reopen-1"
        activeEntryPage.hasStory = true
        pagedVC.receivePaginationMessage(from: activeEntryPage, pageCount: 6, wordCount: 1200)
        pagedVC.restoreStory(atLocation: 1, pageIndex: 2, fallbackFraction: 0.4, hideHUD: true)

        let splitDelegate = SplitViewDelegate()

        // Path 1: Close Duo -> pagedVC deactivates into currentPage, UIKit pops to Feeds,
        // compact titles fadeSelectedCell clears app.activeStory, and currentPage must be preserved
        // across split collapse so reopening returns directly to 2-up (.secondaryOnly / .fullscreen).
        detail.captureDuoStateBeforeDeactivation()
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .secondary)
        pages.currentPage.activeStory = NSMutableDictionary(dictionary: story1)
        pages.currentPage.activeStoryId = "1:reopen-1"
        pages.currentPage.hasStory = true
        pagedVC.view.isHidden = true
        XCTAssertTrue(
            detail.preservesArticleDuringSplitCollapse(pages.currentPage),
            "Closing Duo from 2-up mode must preserve pages.currentPage during split collapse so viewDidDisappear does not clear it"
        )
        // Simulate compact titles clearing app.activeStory and UIKit popping to Feeds before reopening.
        app.activeStory = nil
        pages.currentPage.activeStory = nil
        navigation.setViewControllers([feeds], animated: false)

        let path1Mode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(
            path1Mode,
            .secondaryOnly,
            "Reopening Duo after closing from 2-up must return .secondaryOnly even if compact collapse transiently cleared activeStory and popped to Feeds"
        )
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)
        XCTAssertEqual(app.activeStory?["story_hash"] as? String, "1:reopen-1")

        // Path 2: Transient willChangeTo(.oneOverSecondary) fired by UIKit during the fold-open
        // transition must NOT overwrite .fullscreen back to .feeds.
        split.simulatedDisplayMode = .oneOverSecondary
        splitDelegate.splitViewController(split, willChangeTo: .oneOverSecondary)
        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .fullscreen,
            "Transient willChangeTo(.oneOverSecondary) during Duo expansion must not revert .fullscreen back to .feeds"
        )

        // Path 3: Close Duo -> compact restoration pushes [feeds, titles, pages] -> UIKit later
        // pops back to [feeds] while activeStory is still set -> reopen must still return to .fullscreen.
        split.simulatedDisplayMode = .secondaryOnly
        pagedVC.view.isHidden = false
        app.activeStory = story1
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .secondary)
        detail.restoreCompactNavigationAfterSplitCollapse(showFeed: true, showStory: true)
        detail.cancelCompactNavigationRestoration()
        // Simulate cover-screen activation while still closed + UIKit popping stack to [feeds].
        detail.restoreDuoPagedReaderAfterActivation()
        navigation.setViewControllers([feeds], animated: false)

        let path3Mode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(
            path3Mode,
            .secondaryOnly,
            "Reopening Duo after compact collapse when UIKit popped to Feeds while activeStory is still active must return .secondaryOnly"
        )
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)
    }

    @MainActor
    func test_duoOuterStoryExpandTransitionGuardsAgainstLateOverlayCallbacksAndDidExpand() async throws {
        // Protects against UIKit emitting a transient .secondaryOnly followed by a late
        // .oneOverSecondary/.oneBesideSecondary during the real ~0.35s Duo fold-open animation
        // (after the first run-loop tick) and SplitViewController.viewWillTransition calling
        // updateSplitBehavior(false), which previously reverted .fullscreen back to .feeds
        // and locked the Feed List overlay open over Page 1 while Page 2 rendered on the right.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-late-overlay-expand-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref { UserDefaults.standard.set(previousPref, forKey: prefKey) }
            else { UserDefaults.standard.removeObject(forKey: prefKey) }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:late-expand-0",
            "story_feed_id": 1,
            "story_title": "Outer Story Late Overlay",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/late-expand-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:late-expand-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneOverSecondary
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        let splitDelegate = SplitViewDelegate()
        split.delegate = splitDelegate
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = nil
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        scrollingPage.activeStory = NSMutableDictionary(dictionary: story0)
        scrollingPage.activeStoryId = "1:late-expand-0"
        scrollingPage.pageIndex = 0
        scrollingPage.hasStory = true
        pages.currentPage = scrollingPage

        defer {
            navigation.setViewControllers([], animated: false)
            detailNav.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Start compact on outer display, open a story, then unfold.
        detail.isCompact = true
        _ = detail.restoreDuoFullscreenReader(forAccount: account)
        app.activeStory = story0
        detail.show(column: .secondary, animated: false)
        XCTAssertTrue(navigation.topViewController === pages)

        let expandedMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(expandedMode, .secondaryOnly)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        // Advance past the first run-loop tick (simulating ~80ms into the ~350ms physical fold animation)
        // AND simulate UIKit emitting .secondaryOnly followed by a stale .oneOverSecondary before didExpand.
        splitDelegate.splitViewController(split, willChangeTo: .secondaryOnly)
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            DispatchQueue.main.async {
                DispatchQueue.main.async {
                    continuation.resume()
                }
            }
        }

        split.simulatedDisplayMode = .oneOverSecondary
        splitDelegate.splitViewController(split, willChangeTo: .oneOverSecondary)
        app.updateSplitBehavior(false)
        (splitDelegate as UISplitViewControllerDelegate).splitViewControllerDidExpand?(split)

        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .fullscreen,
            "Late willChangeTo(.oneOverSecondary) during fold-open transition must not flip .fullscreen back to .feeds"
        )
        XCTAssertEqual(
            split.preferredDisplayMode,
            .secondaryOnly,
            "SplitViewController viewWillTransition/updateSplitBehavior during fold-open must keep preferredDisplayMode = .secondaryOnly"
        )
        XCTAssertEqual(
            split.displayMode,
            .secondaryOnly,
            "splitViewControllerDidExpand must hide a lingering primary Feed List overlay when expanding into a full-screen Duo story"
        )

        // Explicit user request to show Feeds must still work immediately (must not be blocked by the guard).
        detail.showDuoFullscreenFeeds(nil)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .feeds)
        XCTAssertEqual(split.displayMode, .oneOverSecondary)
    }

    @MainActor
    func test_duoOuterLandscapeToInnerExpandIgnoresStaleCompactChildVerticalSizeClass() throws {
        // Protects against DetailViewController.isPhoneOrCompact returning true during
        // displayModeForExpandingToProposedDisplayMode: when the detached secondary child still
        // holds stale outer-display landscape traits (verticalSizeClass == .compact, no vertical bar)
        // even though its host SplitViewController has already transitioned to regular height.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-stale-landscape-child-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref { UserDefaults.standard.set(previousPref, forKey: prefKey) }
            else { UserDefaults.standard.removeObject(forKey: prefKey) }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:stale-landscape-0",
            "story_feed_id": 1,
            "story_title": "Outer Landscape Story",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/stale-landscape-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:stale-landscape-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoRegularHostSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneOverSecondary
        let detail = StaleLandscapeChildDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        let splitDelegate = SplitViewDelegate()
        split.delegate = splitDelegate
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = nil
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        scrollingPage.activeStory = NSMutableDictionary(dictionary: story0)
        scrollingPage.activeStoryId = "1:stale-landscape-0"
        scrollingPage.pageIndex = 0
        scrollingPage.hasStory = true
        pages.currentPage = scrollingPage

        defer {
            navigation.setViewControllers([], animated: false)
            detailNav.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Start compact on outer landscape, open story, then expand onto regular-height Duo split host.
        split.updateTraitsIfNeeded()
        detail.updateTraitsIfNeeded()
        XCTAssertEqual(split.traitCollection.verticalSizeClass, .regular)
        XCTAssertEqual(detail.traitCollection.verticalSizeClass, .compact)
        detail.isCompact = true
        _ = detail.restoreDuoFullscreenReader(forAccount: account)
        app.activeStory = story0
        detail.show(column: .secondary, animated: false)

        let mode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertFalse(
            detail.isPhoneOrCompact,
            "Expanding onto a regular-height Duo split host must not stay compact due to stale child landscape traits"
        )
        XCTAssertTrue(
            detail.isDuoFullscreenReader,
            "Duo fullscreen reader must already be active inside displayModeForExpandingToProposedDisplayMode"
        )
        XCTAssertEqual(
            mode,
            .secondaryOnly,
            "Expanding from an outer-display story must return .secondaryOnly even before child traits catch up"
        )
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)
    }

    @MainActor
    func test_restoreDuoFullscreenReaderDoesNotShowFeedListOverAnAlreadyOpenStory() throws {
        // Protects against FeedsObjCViewController.finishLoadingFeedList: calling
        // restoreDuoFullscreenReader(forAccount:) + updateSplitBehavior(false) after the user
        // already opened a story on the outer display or expanded Duo, which previously overwrote
        // fullscreenSidebarPresentationState back to .feeds and pulled the Feed List over Page 1.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-restore-open-story-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref { UserDefaults.standard.set(previousPref, forKey: prefKey) }
            else { UserDefaults.standard.removeObject(forKey: prefKey) }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:restore-open-0",
            "story_feed_id": 1,
            "story_title": "Already Open Story",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/restore-open-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:restore-open-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .secondaryOnly
        let detail = DuoPushTestDetailController()
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = story0
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        detail.isCompact = false
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        pages.appDelegate = app
        detail.loadViewIfNeeded()

        defer {
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Story is already open in fullscreen reading when authenticated feed list finishes loading.
        XCTAssertTrue(detail.restoreDuoFullscreenReader(forAccount: account))
        app.updateSplitBehavior(false)

        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .fullscreen,
            "restoreDuoFullscreenReader must not reset an already-open story back to .feeds"
        )
        XCTAssertEqual(
            split.preferredDisplayMode,
            .secondaryOnly,
            "updateSplitBehavior after restoreDuoFullscreenReader with an open story must keep .secondaryOnly"
        )
    }

    @MainActor
    func test_expandingFromOuterDisplayStoryPreservesFullscreenEvenIfPrimaryStackAlreadyPoppedToFeeds() throws {
        // Protects against unfolding from an outer-display story (either cold-started on the outer
        // display with savedDuoPresentation == nil or after previously closing from Feeds) when
        // UIKit has already popped feedsNavigationController back to [feeds] before calling
        // displayModeForExpandingToProposedDisplayMode:.
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-outer-popped-stack-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref { UserDefaults.standard.set(previousPref, forKey: prefKey) }
            else { UserDefaults.standard.removeObject(forKey: prefKey) }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:outer-popped-0",
            "story_feed_id": 1,
            "story_title": "Outer Popped Stack Story",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/outer-popped-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:outer-popped-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneOverSecondary
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)
        let splitDelegate = SplitViewDelegate()
        split.delegate = splitDelegate
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = nil
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        scrollingPage.activeStory = NSMutableDictionary(dictionary: story0)
        scrollingPage.activeStoryId = "1:outer-popped-0"
        scrollingPage.pageIndex = 0
        scrollingPage.hasStory = true
        pages.currentPage = scrollingPage

        defer {
            navigation.setViewControllers([], animated: false)
            detailNav.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Case 1: Cold-started closed on outer display (savedDuoPresentation == nil), opened story,
        // UIKit already popped primary stack to [feeds] before calling displayModeForExpanding.
        detail.isCompact = true
        _ = detail.restoreDuoFullscreenReader(forAccount: account)
        app.activeStory = story0
        detail.show(column: .secondary, animated: false)
        navigation.setViewControllers([feeds], animated: false)

        let coldMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(
            coldMode,
            .secondaryOnly,
            "Expanding from an outer-display story with activeStory set must return .secondaryOnly even if UIKit popped primary to [feeds]"
        )
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        // Case 2: Previously closed while browsing Feeds (savedDuoPresentation == .feeds),
        // then user opened a story on the outer display, then unfolded Duo.
        detail.showDuoFullscreenFeeds(nil)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .feeds)
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .primary)
        app.activeStory = story0
        detail.show(column: .secondary, animated: false)
        navigation.setViewControllers([feeds], animated: false)

        let afterFeedsCollapseMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(
            afterFeedsCollapseMode,
            .secondaryOnly,
            "Opening a story on the outer display after closing from Feeds must unfold to .secondaryOnly, not .feeds"
        )
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .fullscreen)

        // Case 3 (Negative control): User actually navigated Back out of the story to Feeds
        // (activeStory cleared to nil, top == feeds) -> unfolding MUST still show Feeds (.oneOverSecondary).
        _ = splitDelegate.splitViewController(split, topColumnForCollapsingToProposedTopColumn: .primary)
        app.activeStory = nil
        scrollingPage.activeStory = nil
        scrollingPage.hasStory = false
        detail.show(column: .primary, animated: false)

        let backToFeedsMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .oneOverSecondary
        )
        XCTAssertEqual(backToFeedsMode, .oneOverSecondary)
        XCTAssertEqual(detail.fullscreenSidebarPresentation, .feeds)
    }

    @MainActor
    func test_expandingOuterStoryDoesNotLetFeedsViewDidAppearSyncFlipPresentationBackToFeeds() async throws {
        // Reproduces the exact live ClayPhone Duo trace:
        // During displayModeForExpandingToProposedDisplayMode:, split.isCollapsed is still true and
        // split.displayMode is still .oneBesideSecondary (so isFeedsListHidden == false).
        // expandToTwoColumns() sets isCompact = false, sets fullscreenSidebarPresentationState = .fullscreen,
        // and calls feedsNavigationController.popToRootViewController(animated: false).
        // On a windowed navigation controller, popToRootViewController synchronously triggers
        // FeedsViewController.viewDidAppear -> syncDuoFullscreenSidebarTopController(), which previously
        // saw !split.isFeedsListHidden && top == feedsViewController and overwrote presentation back to .feeds!
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let account = "duo-pop-viewdidappear-sync-test"
        let prefKey = "duo_fullscreen_reader.\(account)"
        let previousPref = UserDefaults.standard.object(forKey: prefKey)
        UserDefaults.standard.set(true, forKey: prefKey)
        defer {
            if let previousPref { UserDefaults.standard.set(previousPref, forKey: prefKey) }
            else { UserDefaults.standard.removeObject(forKey: prefKey) }
        }

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:pop-sync-0",
            "story_feed_id": 1,
            "story_title": "Outer Story Pop Sync",
            "story_content": "<p>Story body.</p>",
            "story_permalink": "https://example.com/pop-sync-0",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:pop-sync-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .oneBesideSecondary
        split.simulatedIsCollapsed = true
        let detail = DuoPushTestDetailController()
        let detailNav = UINavigationController(rootViewController: detail)
        let feeds = DuoSyncOnAppearTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoResumeTestStoryPagesController()
        let navigation = SynchronouslyAppearingNavController(rootViewController: feeds)
        let splitDelegate = SplitViewDelegate()
        split.delegate = splitDelegate
        split.setViewController(navigation, for: .primary)
        split.setViewController(detailNav, for: .secondary)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        app.activeStory = nil
        detail.appDelegate = app
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        detail.loadViewIfNeeded()
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost
        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.topAnchor)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: detail.view.leadingAnchor),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        let scrollingPage = StoryDetailViewController()
        scrollingPage.appDelegate = app
        scrollingPage.activeStory = NSMutableDictionary(dictionary: story0)
        scrollingPage.activeStoryId = "1:pop-sync-0"
        scrollingPage.pageIndex = 0
        scrollingPage.hasStory = true
        pages.currentPage = scrollingPage

        defer {
            navigation.setViewControllers([], animated: false)
            detailNav.setViewControllers([], animated: false)
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        // Closed outer display: cold start -> open feed -> open story -> unfold.
        detail.isCompact = true
        _ = detail.restoreDuoFullscreenReader(forAccount: account)
        app.activeStory = story0
        detail.show(column: .secondary, animated: false)
        XCTAssertTrue(navigation.topViewController === pages)
        feeds.viewDidAppearSyncCount = 0

        let expandedMode = splitDelegate.splitViewController(
            split,
            displayModeForExpandingToProposedDisplayMode: .secondaryOnly
        )

        XCTAssertGreaterThan(
            feeds.viewDidAppearSyncCount,
            0,
            "Fixture must exercise the live FeedsViewController.viewDidAppear -> syncDuoFullscreenSidebarTopController callback during popToRootViewController"
        )
        XCTAssertEqual(
            detail.fullscreenSidebarPresentation,
            .fullscreen,
            "FeedsViewController.viewDidAppear during expandToTwoColumns's popToRootViewController must not flip .fullscreen back to .feeds"
        )
        XCTAssertEqual(
            expandedMode,
            .secondaryOnly,
            "displayModeForExpanding must return .secondaryOnly instead of .oneOverSecondary"
        )
        XCTAssertEqual(
            split.preferredDisplayMode,
            .secondaryOnly,
            "expandToTwoColumns must keep split.preferredDisplayMode = .secondaryOnly"
        )

        // Once UIKit finishes expanding to .secondaryOnly (even without a second willChangeTo(.secondaryOnly)),
        // finishDuoFullscreenExpansionIfNeeded must prepare Story Titles on the hidden primary stack
        // for the next left-edge swipe.
        split.simulatedIsCollapsed = false
        split.simulatedDisplayMode = .secondaryOnly
        splitDelegate.splitViewControllerDidExpand(split)
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            DispatchQueue.main.async {
                DispatchQueue.main.async {
                    continuation.resume()
                }
            }
        }
        XCTAssertTrue(
            navigation.topViewController === titles,
            "After expanding to full-screen 2-up (.secondaryOnly), hidden primary stack should prepare Story Titles for the next edge reveal"
        )
    }

    @MainActor
    func test_interactiveLeftEdgeSwipePreservesFullWidthAndRightPageMarginInDuoPagedMode() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalSplit = app.splitViewController
        let originalDetail = app.detailViewController
        let originalFeeds = app.feedsViewController
        let originalNav = app.feedsNavigationController
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory

        let story0: [AnyHashable: Any] = [
            "story_hash": "1:edge-0",
            "story_feed_id": 1,
            "story_title": "Edge Swipe Story",
            "story_content": "<p>Paragraph text for edge swipe verification.</p>",
            "story_permalink": "https://example.com/edge",
            "read_status": 0,
        ]
        let collection = StoriesCollection()
        collection.appDelegate = app
        collection.activeFolder = "everything"
        collection.isRiverView = true
        collection.activeFeedStories = [story0]
        collection.activeFeedStoryLocations = NSMutableArray(array: [0])
        collection.activeFeedStoryLocationIds = NSMutableArray(array: ["1:edge-0"])
        collection.storyCount = 1
        collection.storyLocationsCount = 1

        let split = DuoPushTestSplitController(style: .doubleColumn)
        split.simulatedDisplayMode = .secondaryOnly
        let detail = DuoLayoutTestDetailController()
        let feeds = DuoPushTestFeedsController()
        let titles = DuoPushTestFeedDetailController()
        let pages = DuoVerticalRailResumeTestStoryPagesController()
        let navigation = UINavigationController(rootViewController: feeds)

        let originalPageWidth = UserDefaults.standard.object(forKey: DuoPagedReaderPreferences.pageWidthKey)
        DuoPagedReaderPreferences.setPageWidth(.standard)

        app.storiesCollection = collection
        app.splitViewController = split
        app.detailViewController = detail
        app.feedsViewController = feeds
        app.feedsNavigationController = navigation
        detail.appDelegate = app
        detail.isCompact = false
        detail.simulatedSplitViewController = split
        detail.feedDetailViewController = titles
        detail.storyPagesViewController = pages
        feeds.appDelegate = app
        titles.appDelegate = app
        titles.storiesCollection = collection
        titles.pageFinished = true
        pages.appDelegate = app

        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 951, height: 669))
        window.rootViewController = detail
        window.makeKeyAndVisible()

        // Match MainInterface.storyboard's real safeAreaLayoutGuide constraints for verticalDividerView & topContainerView.
        let titleHost = UIView()
        let divider = UIView()
        let hDivider = UIView()
        let readerHost = UIView()
        for v in [titleHost, divider, hDivider, readerHost] {
            v.translatesAutoresizingMaskIntoConstraints = false
            detail.view.addSubview(v)
        }
        detail.leftContainerView = titleHost
        detail.verticalDividerView = divider
        detail.horizontalDividerView = hDivider
        detail.topContainerView = readerHost

        let leading = divider.leadingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.leadingAnchor, constant: 0)
        let hBottom = hDivider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor, constant: -6)
        let topConstraint = readerHost.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor, constant: 0)
        detail.verticalDividerViewLeadingConstraint = leading
        detail.horizontalDividerViewBottomConstraint = hBottom
        detail.topContainerTopConstraint = topConstraint
        NSLayoutConstraint.activate([
            leading, hBottom, topConstraint,
            titleHost.leadingAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.leadingAnchor),
            titleHost.trailingAnchor.constraint(equalTo: divider.leadingAnchor),
            divider.widthAnchor.constraint(equalToConstant: 5),
            hDivider.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            hDivider.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            hDivider.heightAnchor.constraint(equalToConstant: 5),
            readerHost.leadingAnchor.constraint(equalTo: divider.trailingAnchor, constant: -4),
            readerHost.trailingAnchor.constraint(equalTo: detail.view.trailingAnchor),
            titleHost.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor),
            titleHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            divider.topAnchor.constraint(equalTo: detail.view.safeAreaLayoutGuide.topAnchor),
            divider.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
            readerHost.bottomAnchor.constraint(equalTo: detail.view.bottomAnchor),
        ])

        pages.loadViewIfNeeded()
        pages.view.translatesAutoresizingMaskIntoConstraints = false
        detail.addChild(pages)
        readerHost.addSubview(pages.view)
        NSLayoutConstraint.activate([
            pages.view.leadingAnchor.constraint(equalTo: readerHost.leadingAnchor),
            pages.view.trailingAnchor.constraint(equalTo: readerHost.trailingAnchor),
            pages.view.topAnchor.constraint(equalTo: readerHost.topAnchor),
            pages.view.bottomAnchor.constraint(equalTo: readerHost.bottomAnchor),
        ])
        pages.didMove(toParent: detail)

        let pagedVC = DuoPagedReaderViewController()
        pagedVC.pagesController = pages
        pages.duoPagedReaderViewController = pagedVC
        pages.addChild(pagedVC)
        pagedVC.view.translatesAutoresizingMaskIntoConstraints = false
        pages.view.addSubview(pagedVC.view)
        NSLayoutConstraint.activate([
            pagedVC.view.leadingAnchor.constraint(equalTo: pages.view.leadingAnchor),
            pagedVC.view.trailingAnchor.constraint(equalTo: pages.view.trailingAnchor),
            pagedVC.view.topAnchor.constraint(equalTo: pages.view.topAnchor),
            pagedVC.view.bottomAnchor.constraint(equalTo: pages.view.bottomAnchor),
        ])
        pagedVC.didMove(toParent: pages)
        pages.scrollView?.isHidden = true

        defer {
            pagedVC.resetAllPages()
            pagedVC.willMove(toParent: nil)
            pagedVC.view.removeFromSuperview()
            pagedVC.removeFromParent()
            pages.willMove(toParent: nil)
            pages.view.removeFromSuperview()
            pages.removeFromParent()
            if let originalPageWidth {
                UserDefaults.standard.set(originalPageWidth, forKey: DuoPagedReaderPreferences.pageWidthKey)
            } else {
                UserDefaults.standard.removeObject(forKey: DuoPagedReaderPreferences.pageWidthKey)
            }
            window.isHidden = true
            window.rootViewController = nil
            app.splitViewController = originalSplit
            app.detailViewController = originalDetail
            app.feedsViewController = originalFeeds
            app.feedsNavigationController = originalNav
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
        }

        app.activeStory = story0
        detail.toggleTemporaryFullScreen(nil)
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()

        let creaseInDetail = CGRect(x: 474.5, y: 0, width: 2, height: 669)
        let baselineLocalCrease = pagedVC.view.convert(creaseInDetail, from: detail.view)
        pagedVC.updateFoldState(creaseFrame: baselineLocalCrease, isBookFolded: false)
        pagedVC.openStory(atLocation: 0, restoreFraction: 0, hideHUD: true)
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()
        pagedVC.view.setNeedsLayout()
        pagedVC.view.layoutIfNeeded()

        let baselineHostWidth = readerHost.frame.width
        let baselineRightFrameInDetail = detail.view.convert(pagedVC.activeSpreadMount.rightClipView.frame, from: pagedVC.activeSpreadMount)
        let baselineRightMargin = detail.view.bounds.width - baselineRightFrameInDetail.maxX
        let baselineRightWidth = baselineRightFrameInDetail.width
        XCTAssertGreaterThan(baselineRightWidth, 250)

        var minimumObservedPagedWidth = pagedVC.view.bounds.width
        let widthObserver = pagedVC.view.observe(\.bounds, options: [.new]) { _, change in
            if let width = change.newValue?.width, width > 0 {
                minimumObservedPagedWidth = min(minimumObservedPagedWidth, width)
            }
        }
        defer { widthObserver.invalidate() }

        // Simulate interactive left-edge swipe sliding Story Titles in by 80pt, 180pt, and 320pt
        // (updating DetailViewController.safeAreaInsets.left on every drag frame).
        for dragOffset: CGFloat in [80, 180, 320] {
            split.simulatedDisplayMode = .oneOverSecondary
            detail.additionalSafeAreaInsets = UIEdgeInsets(top: 0, left: dragOffset, bottom: 0, right: 0)
            detail.view.setNeedsLayout()
            detail.view.layoutIfNeeded()
            let updatedLocalCrease = pagedVC.view.convert(creaseInDetail, from: detail.view)
            pagedVC.updateFoldState(creaseFrame: updatedLocalCrease, isBookFolded: false)
            pagedVC.view.setNeedsLayout()
            pagedVC.view.layoutIfNeeded()

            let rightFrameInDetail = detail.view.convert(pagedVC.activeSpreadMount.rightClipView.frame, from: pagedVC.activeSpreadMount)
            let rightMargin = detail.view.bounds.width - rightFrameInDetail.maxX

            XCTAssertEqual(
                leading.constant,
                -dragOffset - 1,
                accuracy: 1.0,
                "setStoryTitlesCollapsed must not overwrite full-bleed verticalDividerViewLeadingConstraint back to 0 during a \(dragOffset)pt left-edge swipe."
            )
            XCTAssertEqual(
                minimumObservedPagedWidth,
                baselineHostWidth,
                accuracy: 1.0,
                "DuoPagedReaderViewController.view.bounds must never transiently shrink during a \(dragOffset)pt left-edge swipe."
            )
            XCTAssertEqual(
                readerHost.frame.width,
                baselineHostWidth,
                accuracy: 1.0,
                "Interactive left-edge swipe (\(dragOffset)pt) must not shrink the full-bleed 2-up reader container."
            )
            XCTAssertEqual(
                rightMargin,
                baselineRightMargin,
                accuracy: 1.0,
                "Interactive left-edge swipe (\(dragOffset)pt) must not mirror onto the right-hand page margin."
            )
            XCTAssertEqual(
                rightFrameInDetail.width,
                baselineRightWidth,
                accuracy: 1.0,
                "Interactive left-edge swipe (\(dragOffset)pt) must not narrow the right-hand page column width."
            )
        }

        // Cancelling the swipe back to 0pt must keep the exact baseline column width (no remembered rail pollution).
        split.simulatedDisplayMode = .secondaryOnly
        detail.additionalSafeAreaInsets = .zero
        detail.view.setNeedsLayout()
        detail.view.layoutIfNeeded()
        pagedVC.updateFoldState(creaseFrame: pagedVC.view.convert(creaseInDetail, from: detail.view), isBookFolded: false)
        pagedVC.view.setNeedsLayout()
        pagedVC.view.layoutIfNeeded()

        let finalRightFrame = detail.view.convert(pagedVC.activeSpreadMount.rightClipView.frame, from: pagedVC.activeSpreadMount)
        XCTAssertEqual(finalRightFrame.width, baselineRightWidth, accuracy: 1.0,
                       "Cancelling an interactive left-edge swipe must not leave the 2-up pages permanently narrowed.")
    }

    @MainActor
    func test_darkModeStorySelectionIntoDuoPagedModeNeverFlashesWhite() throws {
        let app = NewsBlurAppDelegate.shared()!
        let originalCollection = app.storiesCollection
        let originalActiveStory = app.activeStory
        let originalThemeStyle = UserDefaults.standard.object(forKey: "theme_style")
        let originalThemeDark = UserDefaults.standard.object(forKey: "theme_dark")

        defer {
            app.storiesCollection = originalCollection
            app.activeStory = originalActiveStory
            if let originalThemeStyle {
                UserDefaults.standard.set(originalThemeStyle, forKey: "theme_style")
            } else {
                UserDefaults.standard.removeObject(forKey: "theme_style")
            }
            if let originalThemeDark {
                UserDefaults.standard.set(originalThemeDark, forKey: "theme_dark")
            } else {
                UserDefaults.standard.removeObject(forKey: "theme_dark")
            }
            ThemeManager.shared?.updateTheme()
        }

        // DuoPagedReaderTests.swift checks both Dark (#000000, even under a forced .light system style)
        // and Medium (#444444) so neither theme can ever flash a white WebKit canvas on story selection.
        let scenarios: [(label: String, darkVariant: String, expectedPaper: UIColor, overrideStyle: UIUserInterfaceStyle)] = [
            ("Dark", ThemeStyleDark, UIColor(red: 0, green: 0, blue: 0, alpha: 1), .light),
            ("Medium", ThemeStyleMedium, UIColor(red: 0x44 / 255.0, green: 0x44 / 255.0, blue: 0x44 / 255.0, alpha: 1), .unspecified),
        ]

        for scenario in scenarios {
            UserDefaults.standard.set("dark", forKey: "theme_style")
            UserDefaults.standard.set(scenario.darkVariant, forKey: "theme_dark")
            ThemeManager.shared?.updateTheme()

            let expectedPaper = DuoPagedReaderPreferences.paperColor()
            assertColorMatches(
                expectedPaper,
                scenario.expectedPaper,
                "\(scenario.label) theme paperColor() must match expected paper RGB."
            )

            let storyHash = "1:dark-flash-\(scenario.label.lowercased())"
            let story0: [AnyHashable: Any] = [
                "story_hash": storyHash,
                "story_feed_id": 1,
                "story_title": "\(scenario.label) Mode Story Selection",
                "story_content": "<p>\(scenario.label) mode body text that should fade in over dark paper with zero white flash.</p>",
                "story_permalink": "https://example.com/dark-flash-\(scenario.label.lowercased())",
                "read_status": 0,
            ]
            let collection = StoriesCollection()
            collection.appDelegate = app
            collection.activeFolder = "everything"
            collection.isRiverView = true
            collection.activeFeedStories = [story0]
            collection.activeFeedStoryLocations = NSMutableArray(array: [0])
            collection.activeFeedStoryLocationIds = NSMutableArray(array: [storyHash])
            collection.storyCount = 1
            collection.storyLocationsCount = 1

            app.storiesCollection = collection
            app.activeStory = story0

            let pages = DuoResumeTestStoryPagesController()
            pages.appDelegate = app
            pages.loadViewIfNeeded()
            pages.view.frame = CGRect(x: 0, y: 0, width: 951, height: 669)

            let window: UIWindow
            if let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first {
                window = UIWindow(windowScene: scene)
                window.frame = CGRect(x: 0, y: 0, width: 951, height: 669)
            } else {
                window = UIWindow(frame: CGRect(x: 0, y: 0, width: 951, height: 669))
            }
            window.overrideUserInterfaceStyle = scenario.overrideStyle
            window.backgroundColor = expectedPaper
            window.rootViewController = pages
            window.makeKeyAndVisible()

            let pagedVC = DuoPagedReaderViewController()
            pagedVC.pagesController = pages
            pages.duoPagedReaderViewController = pagedVC
            pages.addChild(pagedVC)
            pagedVC.view.frame = pages.view.bounds
            pages.view.addSubview(pagedVC.view)
            pagedVC.didMove(toParent: pages)
            pages.scrollView?.isHidden = true
            pages.view.layoutIfNeeded()
            pagedVC.view.layoutIfNeeded()

            defer {
                pagedVC.resetAllPages()
                pagedVC.willMove(toParent: nil)
                pagedVC.view.removeFromSuperview()
                pagedVC.removeFromParent()
                window.isHidden = true
                window.rootViewController = nil
            }

            // Tap story 0 from Story Titles into Duo 2-up mode.
            pagedVC.openStoryFromSelection(atLocation: 0, animated: true)
            let storyVC = try XCTUnwrap(pagedVC.activeStoryController)
            let webView = try XCTUnwrap(storyVC.webView)
            let traits = window.traitCollection

            // Verify every host view and WKWebView backing surface matches the dark paper color by RGBA.
            XCTAssertFalse(
                webView.isOpaque,
                "\(scenario.label): WKWebView must be non-opaque so WebKit does not flash a white backing surface before dark CSS paints."
            )
            assertColorMatches(
                pagedVC.view.backgroundColor,
                expectedPaper,
                traits: traits,
                "\(scenario.label): DuoPagedReaderViewController root view must use the theme paper color."
            )
            assertColorMatches(
                storyVC.view.backgroundColor,
                expectedPaper,
                traits: traits,
                "\(scenario.label): StoryDetailViewController root view must use the dark paper color immediately on load."
            )
            assertColorMatches(
                webView.backgroundColor,
                expectedPaper,
                traits: traits,
                "\(scenario.label): WKWebView.backgroundColor must match the dark paper color."
            )
            assertColorMatches(
                webView.scrollView.backgroundColor,
                expectedPaper,
                traits: traits,
                "\(scenario.label): WKWebView.scrollView must match the dark paper color so overscroll/initial paint never flashes white."
            )
            if #available(iOS 15.0, *) {
                assertColorMatches(
                    webView.underPageBackgroundColor,
                    expectedPaper,
                    traits: traits,
                    "\(scenario.label): WKWebView.underPageBackgroundColor must match the dark paper color so pre-paint frames never flash white."
                )
            }
            if let spinner = storyVC.activityIndicator {
                XCTAssertTrue(
                    spinner.isHidden || !spinner.isAnimating,
                    "\(scenario.label): StoryDetailViewController activityIndicator must stay hidden/stopped in Duo 2-up mode."
                )
            }

            // Capture rendered frames as the real WKWebView loads and transitions into view; no frame may flash bright white.
            var maxBrightPixelFraction: Double = 0
            for _ in 0..<22 {
                RunLoop.current.run(until: Date().addingTimeInterval(0.04))
                let renderer = UIGraphicsImageRenderer(size: window.bounds.size)
                let frameImage = renderer.image { _ in
                    window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
                }
                let brightFraction = Self.brightWhitePixelFraction(in: frameImage)
                if brightFraction > maxBrightPixelFraction {
                    maxBrightPixelFraction = brightFraction
                }
            }

            XCTAssertLessThan(
                maxBrightPixelFraction,
                0.15,
                "\(scenario.label)-mode story selection into 2-up must never flash white (observed \(Int(maxBrightPixelFraction * 100))% bright-white pixels)."
            )
        }
    }

    private static func resolvedRGBA(
        _ color: UIColor?,
        traits: UITraitCollection = .current
    ) -> (r: CGFloat, g: CGFloat, b: CGFloat, a: CGFloat)? {
        guard let resolved = color?.resolvedColor(with: traits) else { return nil }
        var r: CGFloat = 0
        var g: CGFloat = 0
        var b: CGFloat = 0
        var a: CGFloat = 0
        if resolved.getRed(&r, green: &g, blue: &b, alpha: &a) {
            return (r, g, b, a)
        }
        var white: CGFloat = 0
        if resolved.getWhite(&white, alpha: &a) {
            return (white, white, white, a)
        }
        return nil
    }

    private func assertColorMatches(
        _ actual: UIColor?,
        _ expected: UIColor,
        traits: UITraitCollection = .current,
        _ message: String,
        file: StaticString = #filePath,
        line: UInt = #line
    ) {
        guard let lhs = Self.resolvedRGBA(actual, traits: traits),
              let rhs = Self.resolvedRGBA(expected, traits: traits) else {
            XCTFail("\(message) (unable to resolve RGBA: actual=\(String(describing: actual)), expected=\(expected))", file: file, line: line)
            return
        }
        XCTAssertEqual(lhs.r, rhs.r, accuracy: 0.01, "\(message) (red channel)", file: file, line: line)
        XCTAssertEqual(lhs.g, rhs.g, accuracy: 0.01, "\(message) (green channel)", file: file, line: line)
        XCTAssertEqual(lhs.b, rhs.b, accuracy: 0.01, "\(message) (blue channel)", file: file, line: line)
        XCTAssertEqual(lhs.a, rhs.a, accuracy: 0.01, "\(message) (alpha channel)", file: file, line: line)
    }

    private static func brightWhitePixelFraction(in image: UIImage) -> Double {
        guard let cgImage = image.cgImage else { return 0 }
        let sampleWidth = 120
        let sampleHeight = 84
        var pixels = [UInt8](repeating: 0, count: sampleWidth * sampleHeight * 4)
        guard let ctx = CGContext(
            data: &pixels,
            width: sampleWidth,
            height: sampleHeight,
            bitsPerComponent: 8,
            bytesPerRow: sampleWidth * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return 0 }
        ctx.draw(cgImage, in: CGRect(x: 0, y: 0, width: sampleWidth, height: sampleHeight))
        var brightCount = 0
        let total = sampleWidth * sampleHeight
        for i in 0..<total {
            let offset = i * 4
            if pixels[offset] > 215 && pixels[offset + 1] > 215 && pixels[offset + 2] > 215 {
                brightCount += 1
            }
        }
        return Double(brightCount) / Double(total)
    }
}

@MainActor private final class DuoLayoutTestDetailController: DetailViewController {
    weak var simulatedSplitViewController: UISplitViewController?
    override var splitViewController: UISplitViewController? { simulatedSplitViewController }
    override var isPhone: Bool { true }
    override var isPhoneOrCompact: Bool { isCompact }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 951, height: 669)) }
    override func viewDidLoad() {}
    override func updateTheme() {}
}

@MainActor private final class DuoVerticalRailResumeTestStoryPagesController: DuoResumeTestStoryPagesController {
    override var usesVerticalReaderToolbar: Bool { true }
}

@MainActor private final class RecordingDuoFeedsNavigationController: UINavigationController {
    struct PushRecord {
        let controller: UIViewController
        let animated: Bool
        let hadTitleViewBeforePush: Bool
    }
    struct SetVCRecord {
        let count: Int
        let animated: Bool
    }
    struct NavBarHiddenRecord {
        let hidden: Bool
        let animated: Bool
    }

    var pushRecords: [PushRecord] = []
    var setViewControllersRecords: [SetVCRecord] = []
    var navBarHiddenRecords: [NavBarHiddenRecord] = []

    func resetRecords() {
        pushRecords.removeAll()
        setViewControllersRecords.removeAll()
        navBarHiddenRecords.removeAll()
    }

    override func pushViewController(_ viewController: UIViewController, animated: Bool) {
        pushRecords.append(PushRecord(
            controller: viewController,
            animated: animated,
            hadTitleViewBeforePush: viewController.navigationItem.titleView != nil
        ))
        super.pushViewController(viewController, animated: animated)
    }

    override func setViewControllers(_ viewControllers: [UIViewController], animated: Bool) {
        setViewControllersRecords.append(SetVCRecord(count: viewControllers.count, animated: animated))
        super.setViewControllers(viewControllers, animated: animated)
    }

    override func setNavigationBarHidden(_ hidden: Bool, animated: Bool) {
        navBarHiddenRecords.append(NavBarHiddenRecord(hidden: hidden, animated: animated))
        super.setNavigationBarHidden(hidden, animated: animated)
    }
}

@MainActor private class DuoPushTestSplitController: SplitViewController {
    var simulatedDisplayMode: UISplitViewController.DisplayMode = .secondaryOnly
    var simulatedIsCollapsed: Bool?
    override var displayMode: UISplitViewController.DisplayMode { simulatedDisplayMode }
    override var isCollapsed: Bool { simulatedIsCollapsed ?? super.isCollapsed }
    override func show(_ column: UISplitViewController.Column) {
        if column == .primary { simulatedDisplayMode = .oneOverSecondary }
    }
    override func hide(_ column: UISplitViewController.Column) {
        if column == .primary { simulatedDisplayMode = .secondaryOnly }
    }
}

@MainActor private final class SynchronouslyAppearingNavController: UINavigationController {
    override func popToRootViewController(animated: Bool) -> [UIViewController]? {
        let popped = super.popToRootViewController(animated: animated)
        // Mirrors UIKit delivering root.viewDidAppear synchronously during non-animated popToRoot
        // on a live windowed navigation stack (observed live on ClayPhone Duo hardware).
        if let popped, !popped.isEmpty {
            topViewController?.viewDidAppear(animated)
        }
        return popped
    }
}

@MainActor private final class DuoSyncOnAppearTestFeedsController: FeedsViewController {
    var viewDidAppearSyncCount = 0
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 360, height: 740)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {
        viewDidAppearSyncCount += 1
        // Mirrors FeedsViewController.swift:viewDidAppear syncing Duo fullscreen sidebar top controller.
        appDelegate.detailViewController?.syncDuoFullscreenSidebarTopController()
    }
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class DuoRegularHostSplitController: DuoPushTestSplitController {
    override init(style: UISplitViewController.Style) {
        super.init(style: style)
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .regular
        traitOverrides.verticalSizeClass = .regular
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .regular
        traitOverrides.verticalSizeClass = .regular
    }
}

@MainActor private final class StaleLandscapeChildDetailController: DetailViewController {
    weak var simulatedSplitViewController: UISplitViewController?
    override var splitViewController: UISplitViewController? { simulatedSplitViewController }
    override var isPhone: Bool { true }
    override init(nibName nibNameOrNil: String?, bundle nibBundleOrNil: Bundle?) {
        super.init(nibName: nibNameOrNil, bundle: nibBundleOrNil)
        // Simulates a detached secondary child whose traits still reflect closed outer-display
        // landscape (verticalSizeClass == .compact, no vertical bar) during displayModeForExpanding.
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .compact
        traitOverrides.verticalSizeClass = .compact
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .compact
        traitOverrides.verticalSizeClass = .compact
    }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740)) }
    override func viewDidLoad() {}
    override func viewDidLayoutSubviews() {}
    override func updateTheme() {}
}

@MainActor private final class DuoPushTestDetailController: DetailViewController {
    weak var simulatedSplitViewController: UISplitViewController?
    override var splitViewController: UISplitViewController? { simulatedSplitViewController }
    override var isPhone: Bool { true }
    override var isPhoneOrCompact: Bool { isCompact }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740)) }
    override func viewDidLoad() {}
    override func viewDidLayoutSubviews() {}
    override func updateTheme() {}
}

@MainActor private final class DuoPushTestFeedsController: FeedsViewController {
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 360, height: 740)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class DuoPushTestFeedDetailController: FeedDetailViewController {
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 360, height: 740)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func changedLayout() {}
    override func changeActiveFeedDetailRow() {}
    override func markStoryReadIfNeeded(_ story: [AnyHashable: Any]!, isScrolling: Bool) -> Bool { false }
    override func redrawUnreadStory() {}
    override func fetchNextPage(_ callback: (() -> Void)!) {}
    override func updateSidebarButton(for displayMode: UISplitViewController.DisplayMode) {}
    override func updateDuoFullscreenSidebarGestures() {}
}

@MainActor private final class DuoHeldRowsTestFeedDetailController: FeedDetailViewController {
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 360, height: 740))
        let table = UITableView(frame: root.bounds, style: .plain)
        root.addSubview(table)
        storyTitlesTable = table
        view = root
    }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func changedLayout() {}
    override func updateSidebarButton(for displayMode: UISplitViewController.DisplayMode) {}
    override func updateDuoFullscreenSidebarGestures() {}
}

@MainActor private class DuoResumeTestStoryPagesController: StoryPagesViewController {
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        let sv = UIScrollView(frame: root.bounds)
        root.addSubview(sv)
        scrollView = sv
        view = root
    }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func setNextPreviousButtons() {}
    override func setTextButton(_ storyDetailViewController: StoryDetailViewController!) {}
    override func updateStoryTitleNavigationButtons() {}
}

@MainActor private final class DuoPushTestStoryPagesController: StoryPagesViewController {
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func updateStoryTitleNavigationButtons() {}
    override func updateDuoPagedReaderMode() {}
}

@MainActor private final class DuoPagedBrowsingTestDetailController: DetailViewController {
    override var isPhone: Bool { true }
    override var isPhoneOrCompact: Bool { false }
    override var isDuoFullscreenReader: Bool { true }
    override var isBrowsingDuoFullscreenSources: Bool { true }
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740)) }
    override func viewDidLoad() {}
    override func viewDidLayoutSubviews() {}
}

@MainActor private final class SplitOneUpTestDetailController: DetailViewController {
    var simulatedCompact = false
    override var isPhone: Bool { true }
    override var isPhoneOrCompact: Bool { simulatedCompact }
    override var isDuoFullscreenReader: Bool { false }
    override var canToggleDuoFullscreenReader: Bool { !simulatedCompact }
    override var areStoryTitlesVisibleBesideStory: Bool { !simulatedCompact }
    override var showsStoryTitlesBesideTiledFeeds: Bool { false }
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 960, height: 740))
        let left = UIView(frame: CGRect(x: 0, y: 0, width: 380, height: 740))
        let divider = UIView(frame: CGRect(x: 380, y: 0, width: 1, height: 740))
        root.addSubview(left)
        root.addSubview(divider)
        leftContainerView = left
        verticalDividerView = divider
        verticalDividerViewLeadingConstraint = divider.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 380)
        verticalDividerViewLeadingConstraint.isActive = true
        view = root
    }
    override func viewDidLoad() {}
    override func viewDidLayoutSubviews() {}
    override func updateTheme() {}
}

@MainActor private class SplitOneUpTestStoryPagesController: StoryPagesViewController {
    override init(nibName nibNameOrNil: String?, bundle nibBundleOrNil: Bundle?) {
        super.init(nibName: nibNameOrNil, bundle: nibBundleOrNil)
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .regular
        traitOverrides.verticalSizeClass = .regular
    }
    required init?(coder: NSCoder) {
        super.init(coder: coder)
    }
    override var useCustomToolbar: Bool { false }
    override var usesVerticalReaderToolbar: Bool { false }
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 560, height: 740))
        let sv = UIScrollView(frame: root.bounds)
        let tv = UIView(frame: CGRect(x: 0, y: 690, width: 560, height: 50))
        root.addSubview(sv)
        root.addSubview(tv)
        scrollView = sv
        traverseView = tv
        view = root
    }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override func setNextPreviousButtons() {}
    override func setTextButton(_ storyDetailViewController: StoryDetailViewController!) {}
    override func updateStoryTitleNavigationButtons() {}
}

@MainActor private final class CompactPhoneOneUpTestStoryPagesController: SplitOneUpTestStoryPagesController {
    override init(nibName nibNameOrNil: String?, bundle nibBundleOrNil: Bundle?) {
        super.init(nibName: nibNameOrNil, bundle: nibBundleOrNil)
        traitOverrides.userInterfaceIdiom = .phone
        traitOverrides.horizontalSizeClass = .compact
        traitOverrides.verticalSizeClass = .regular
    }
    required init?(coder: NSCoder) {
        super.init(coder: coder)
    }
    override var useCustomToolbar: Bool { true }
    override var usesVerticalReaderToolbar: Bool { false }
    override func loadView() {
        let root = UIView(frame: CGRect(x: 0, y: 0, width: 393, height: 852))
        let sv = UIScrollView(frame: root.bounds)
        let tv = UIView(frame: CGRect(x: 0, y: 800, width: 393, height: 52))
        let sb = UIView(frame: CGRect(x: 0, y: 0, width: 393, height: 59))
        root.addSubview(sv)
        root.addSubview(tv)
        root.addSubview(sb)
        let toolbar = StoryToolbar()
        toolbar.setup(in: root)
        scrollView = sv
        traverseView = tv
        statusBarBackgroundView = sb
        storyToolbar = toolbar
        view = root
    }
}

private final class PaginationTestNavigationDelegate: NSObject, WKNavigationDelegate {
    private let onFinish: () -> Void
    private var fulfilled = false

    init(onFinish: @escaping () -> Void) {
        self.onFinish = onFinish
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !fulfilled else { return }
        fulfilled = true
        onFinish()
    }
}
