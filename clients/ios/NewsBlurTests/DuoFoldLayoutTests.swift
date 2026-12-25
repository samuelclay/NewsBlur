//
//  DuoFoldLayoutTests.swift
//  NewsBlurTests
//
//  Verifies iPhone Duo flat vs. book/tabletop fold detection, hysteresis,
//  50/50 vs. 40/60 separator placement, and independent per-posture saved widths.
//

import XCTest
@testable import NewsBlur

final class Test_DuoFoldLayout: XCTestCase {
    private var suiteName: String!
    private var defaults: UserDefaults!

    override func setUp() {
        super.setUp()
        suiteName = "com.newsblur.tests.duofold.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suiteName)!
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suiteName)
        defaults = nil
        suiteName = nil
        super.tearDown()
    }

    private func rad(_ degrees: CGFloat) -> CGFloat {
        degrees * .pi / 180.0
    }

    func test_postureDetectionAndHysteresisAroundBookAngle() {
        // Fully open at 180 degrees stays flat.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: false, hingeStatus: .fullyOpen, angleRadians: rad(180), divisionActive: false),
            .flat
        )

        // Bending slightly into 172 degrees from flat stays flat until <= 170 degrees.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: false, hingeStatus: .partiallyOpen, angleRadians: rad(172), divisionActive: false),
            .flat
        )

        // Bending into book posture (160 degrees) enters folded posture.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: false, hingeStatus: .partiallyOpen, angleRadians: rad(160), divisionActive: false),
            .folded
        )

        // Opening slightly from book posture to 172 degrees stays folded inside the 170..175 hysteresis deadband.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: true, hingeStatus: .partiallyOpen, angleRadians: rad(172), divisionActive: false),
            .folded
        )

        // Flattening past 175 degrees returns to flat.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: true, hingeStatus: .partiallyOpen, angleRadians: rad(176), divisionActive: false),
            .flat
        )

        // Hardware reporting fullyOpen at a 174-degree physical stop still returns to flat cleanly.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: true, hingeStatus: .fullyOpen, angleRadians: rad(174), divisionActive: false),
            .flat
        )

        // System active division reserved region always enters folded posture even without angle.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: false, hingeStatus: .unknown, angleRadians: nil, divisionActive: true),
            .folded
        )

        // Closing the hinge preserves the prior open posture instead of thrashing mid-fold.
        XCTAssertEqual(
            DuoFoldLayout.resolvedPosture(currentlyFolded: true, hingeStatus: .closed, angleRadians: rad(15), divisionActive: false),
            .folded
        )
    }

    func test_axisDetectionHandlesZeroWidthAndZeroHeightCreaseRects() {
        let verticalCrease = CGRect(x: 410, y: 0, width: 0, height: 820)
        XCTAssertEqual(
            DuoFoldLayout.axis(for: verticalCrease, containerSize: CGSize(width: 820, height: 760), hasHinge: true),
            .vertical
        )

        let horizontalCrease = CGRect(x: 0, y: 380, width: 820, height: 0)
        XCTAssertEqual(
            DuoFoldLayout.axis(for: horizontalCrease, containerSize: CGSize(width: 760, height: 820), hasHinge: true),
            .horizontal
        )

        XCTAssertEqual(
            DuoFoldLayout.axis(for: nil, containerSize: CGSize(width: 820, height: 760), hasHinge: false),
            .none
        )
    }

    func test_feedsSidebarDefaultsTo40PercentFlatAnd50PercentCreaseInBookPosture() {
        let crease = CGRect(x: 418, y: 0, width: 4, height: 760) // midX = 420 on 840pt screen

        let flatWidth = DuoFoldLayout.feedsSidebarWidth(
            containerWidth: 840, primaryOnLeft: true, isBookFolded: false,
            creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
        )
        XCTAssertEqual(flatWidth, 336, accuracy: 0.5, "Flat Duo feeds sidebar should default to 40%")

        let bookWidth = DuoFoldLayout.feedsSidebarWidth(
            containerWidth: 840, primaryOnLeft: true, isBookFolded: true,
            creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
        )
        XCTAssertEqual(bookWidth, 420, accuracy: 0.5, "Book posture feeds sidebar should snap to exact 50% crease")

        // Dragging in flat posture saves independently and never overrides book posture's 50% default.
        defaults.set(Float(290), forKey: DuoFoldLayout.feedsWidthKey(isBookFolded: false))
        XCTAssertEqual(
            DuoFoldLayout.feedsSidebarWidth(
                containerWidth: 840, primaryOnLeft: true, isBookFolded: false,
                creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
            ),
            290, accuracy: 0.5
        )
        XCTAssertEqual(
            DuoFoldLayout.feedsSidebarWidth(
                containerWidth: 840, primaryOnLeft: true, isBookFolded: true,
                creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
            ),
            420, accuracy: 0.5
        )

        // Dragging in book posture persists separately from flat.
        defaults.set(Float(450), forKey: DuoFoldLayout.feedsWidthKey(isBookFolded: true))
        XCTAssertEqual(
            DuoFoldLayout.feedsSidebarWidth(
                containerWidth: 840, primaryOnLeft: true, isBookFolded: true,
                creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
            ),
            450, accuracy: 0.5
        )
        XCTAssertEqual(
            DuoFoldLayout.feedsSidebarWidth(
                containerWidth: 840, primaryOnLeft: true, isBookFolded: false,
                creaseFrame: crease, minimumWidth: 250, maximumWidth: 640, defaults: defaults
            ),
            290, accuracy: 0.5
        )
    }

    func test_verticalStoryDividerAccountsForSafeAreaAndIgnoresNonBisectingCrease() {
        // 840pt screen with 60pt leading vertical system bar (safe area x=60..840, width=780), physical crease at x=420.
        let crease = CGRect(x: 420, y: 0, width: 0, height: 760)

        let flatPos = DuoFoldLayout.verticalDividerPosition(
            containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
            isBookFolded: false, creaseFrame: crease, defaults: defaults
        )
        XCTAssertEqual(flatPos, 312, accuracy: 0.5, "Flat vertical divider should default to 40% of usable width")

        // Book posture must subtract safeAreaMinX so the 1pt divider lands directly on x=420 (60 + 360 = 420).
        let bookPos = DuoFoldLayout.verticalDividerPosition(
            containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
            isBookFolded: true, creaseFrame: crease, defaults: defaults
        )
        XCTAssertEqual(bookPos, 360, accuracy: 0.5, "Book posture divider must land exactly on the physical crease")

        // Separate saved drag per posture.
        let flatKey = DuoFoldLayout.verticalDividerKey(
            containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
            isBookFolded: false, creaseFrame: crease
        )
        let bookKey = DuoFoldLayout.verticalDividerKey(
            containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
            isBookFolded: true, creaseFrame: crease
        )
        XCTAssertNotEqual(flatKey, bookKey)
        defaults.set(Float(280), forKey: flatKey)
        defaults.set(Float(385), forKey: bookKey)

        XCTAssertEqual(
            DuoFoldLayout.verticalDividerPosition(
                containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
                isBookFolded: false, creaseFrame: crease, defaults: defaults
            ),
            280, accuracy: 0.5
        )
        XCTAssertEqual(
            DuoFoldLayout.verticalDividerPosition(
                containerWidth: 840, safeAreaMinX: 60, safeAreaWidth: 780,
                isBookFolded: true, creaseFrame: crease, defaults: defaults
            ),
            385, accuracy: 0.5
        )

        // When tiled Feeds already owns the left half, crease sits at x=0 inside DetailViewController and must NOT collapse the divider.
        let edgeCrease = CGRect(x: 0, y: 0, width: 0, height: 760)
        defaults.removeObject(forKey: flatKey)
        let tiledPos = DuoFoldLayout.verticalDividerPosition(
            containerWidth: 420, safeAreaMinX: 0, safeAreaWidth: 420,
            isBookFolded: true, creaseFrame: edgeCrease, defaults: defaults
        )
        XCTAssertEqual(tiledPos, 168, accuracy: 0.5, "Non-bisecting edge crease must fall back to flat 40% layout")
    }

    func test_horizontalDividerTabletopPostureSnapsTo50PercentAndFlatGivesDetail60Percent() {
        let horizontalCrease = CGRect(x: 0, y: 400, width: 760, height: 0)

        // Flat Top layout (titles on top = 40%, detail on bottom = 60% -> bottom constraint = 480 on 800pt height).
        let flatTop = DuoFoldLayout.horizontalDividerPosition(
            containerHeight: 800, isTitlesOnTop: true, isTabletopFolded: false,
            creaseFrame: horizontalCrease, defaults: defaults
        )
        XCTAssertEqual(flatTop, 480, accuracy: 0.5)

        // Flat Bottom layout (detail on top = 60%, titles on bottom = 40% -> bottom constraint = 320 on 800pt height).
        let flatBottom = DuoFoldLayout.horizontalDividerPosition(
            containerHeight: 800, isTitlesOnTop: false, isTabletopFolded: false,
            creaseFrame: horizontalCrease, defaults: defaults
        )
        XCTAssertEqual(flatBottom, 320, accuracy: 0.5)

        // Tabletop posture snaps both top and bottom layouts cleanly to the horizontal crease (800 - 400 = 400).
        let tabletop = DuoFoldLayout.horizontalDividerPosition(
            containerHeight: 800, isTitlesOnTop: true, isTabletopFolded: true,
            creaseFrame: horizontalCrease, defaults: defaults
        )
        XCTAssertEqual(tabletop, 400, accuracy: 0.5)

        // Separate drag persistence per posture.
        let flatKey = DuoFoldLayout.horizontalDividerKey(containerHeight: 800, isTabletopFolded: false, creaseFrame: horizontalCrease)
        let foldedKey = DuoFoldLayout.horizontalDividerKey(containerHeight: 800, isTabletopFolded: true, creaseFrame: horizontalCrease)
        XCTAssertNotEqual(flatKey, foldedKey)
        defaults.set(Float(440), forKey: flatKey)
        defaults.set(Float(375), forKey: foldedKey)

        XCTAssertEqual(
            DuoFoldLayout.horizontalDividerPosition(
                containerHeight: 800, isTitlesOnTop: true, isTabletopFolded: false,
                creaseFrame: horizontalCrease, defaults: defaults
            ),
            440, accuracy: 0.5
        )
        XCTAssertEqual(
            DuoFoldLayout.horizontalDividerPosition(
                containerHeight: 800, isTitlesOnTop: true, isTabletopFolded: true,
                creaseFrame: horizontalCrease, defaults: defaults
            ),
            375, accuracy: 0.5
        )
    }

    func test_verticalIntelligenceToolbarUsesTranslucentGlassSelectionAndLegibleOriginalIcons() {
        let themes = [ThemeStyleLight, ThemeStyleSepia, ThemeStyleMedium, ThemeStyleDark]
        for theme in themes {
            let tint = IntelligenceFilterCalloutView.verticalToolbarSelectionTint(theme: theme)
            var h: CGFloat = 0, s: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
            XCTAssertTrue(tint.getHue(&h, saturation: &s, brightness: &b, alpha: &a))
            XCTAssertGreaterThan(a, 0.08, "Selection pill must stay clearly visible inside glass rail (theme=\(theme))")
            XCTAssertLessThan(a, 0.35, "Selection pill must remain subtle translucent glass, not opaque fill (theme=\(theme))")
            if theme != ThemeStyleSepia {
                XCTAssertLessThan(s, 0.05, "Light/Medium/Dark glass selection tint must stay achromatic (theme=\(theme))")
            }

            // All (segment 0) uses explicit high-contrast original artwork so translucent glass tint never washes it out.
            let allSelected = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: 0, selected: true, size: 16, theme: theme)
            let allSelectedRepeat = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: 0, selected: true, size: 16, theme: theme)
            let allUnselected = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: 0, selected: false, size: 16, theme: theme)
            XCTAssertEqual(allSelected?.renderingMode, .alwaysOriginal)
            XCTAssertEqual(allUnselected?.renderingMode, .alwaysOriginal)
            XCTAssertTrue(allSelected === allSelectedRepeat,
                          "Repeated layout lookups must reuse the cached UIImage instance (theme=\(theme))")
            XCTAssertNotEqual(allSelected?.pngData(), allUnselected?.pngData())

            // Unread, Focus, and Saved keep vibrant semantic original colors (never dark gray) and cache across layouts.
            for segment in 1..<4 {
                let selected = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: segment, selected: true, size: 16, theme: theme)
                let selectedRepeat = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: segment, selected: true, size: 16, theme: theme)
                let unselected = IntelligenceFilterCalloutView.verticalToolbarIcon(forSegment: segment, selected: false, size: 16, theme: theme)
                XCTAssertEqual(selected?.renderingMode, .alwaysOriginal)
                XCTAssertEqual(unselected?.renderingMode, .alwaysOriginal)
                XCTAssertTrue(selected === selectedRepeat,
                              "Repeated layout lookups must reuse the cached semantic UIImage (segment=\(segment), theme=\(theme))")
                XCTAssertNotNil(unselected)
            }
        }
    }
}
