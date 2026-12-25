//
//  DuoPagedReaderModel.swift
//  NewsBlur
//
//  Pure state, preferences, geometry, continuous multi-story spread math,
//  and Kindle-style customizable footer formatting for iPhone Duo 2-up paged reading.
//

import Foundation
import UIKit

/// Metrics that can be shown in the left or right bottom footer slot in Duo 2-up paged mode.
enum DuoPagedFooterMetric: String, CaseIterable, Equatable {
    case pageInStory = "page_in_story"
    case timeLeftInStory = "time_left_in_story"
    case storyProgressPercent = "story_progress_percent"
    case unreadCount = "unread_count"
    case storyNumber = "story_number"
    case storyTitle = "story_title"
    case feedName = "feed_name"
    case clock = "clock"
    case off = "off"

    var displayName: String {
        switch self {
        case .pageInStory:
            return NBLocalization.text("Page in story")
        case .timeLeftInStory:
            return NBLocalization.text("Time left in story")
        case .storyProgressPercent:
            return NBLocalization.text("Story progress %")
        case .unreadCount:
            return NBLocalization.text("Unread count")
        case .storyNumber:
            return NBLocalization.text("Story number")
        case .storyTitle:
            return NBLocalization.text("Story title")
        case .feedName:
            return NBLocalization.text("Feed name")
        case .clock:
            return NBLocalization.text("Clock")
        case .off:
            return NBLocalization.text("Off")
        }
    }

    var shortName: String {
        switch self {
        case .pageInStory:
            return NBLocalization.text("Page")
        case .timeLeftInStory:
            return NBLocalization.text("Time left")
        case .storyProgressPercent:
            return NBLocalization.text("Progress")
        case .unreadCount:
            return NBLocalization.text("Unread")
        case .storyNumber:
            return NBLocalization.text("Story #")
        case .storyTitle:
            return NBLocalization.text("Title")
        case .feedName:
            return NBLocalization.text("Feed")
        case .clock:
            return NBLocalization.text("Clock")
        case .off:
            return NBLocalization.text("Off")
        }
    }

    /// Cycles to the next metric in tap-to-cycle order (wrapping cleanly back to the first option).
    func next() -> DuoPagedFooterMetric {
        let all = Self.allCases
        guard let index = all.firstIndex(of: self) else { return .pageInStory }
        return all[(index + 1) % all.count]
    }
}

/// Four page-width (outer margin) presets for iPhone Duo 2-up paged reading.
/// `wide` and `widest` intentionally allow the vertical sidebar controls to overlap text when tapped in.
enum DuoPagedPageWidth: String, CaseIterable, Equatable {
    case narrow = "narrow"
    case standard = "default"
    case wide = "wide"
    case widest = "widest"

    var displayName: String {
        switch self {
        case .narrow: return NBLocalization.text("Narrow")
        case .standard: return NBLocalization.text("Default")
        case .wide: return NBLocalization.text("Wide")
        case .widest: return NBLocalization.text("Widest")
        }
    }
}

/// Three center crease/gutter width presets for iPhone Duo 2-up paged reading.
enum DuoPagedCenterGap: String, CaseIterable, Equatable {
    case tight = "tight"
    case standard = "default"
    case wide = "wide"

    var displayName: String {
        switch self {
        case .tight: return NBLocalization.text("Tight")
        case .standard: return NBLocalization.text("Default")
        case .wide: return NBLocalization.text("Wide")
        }
    }
}

/// Page turn animation style for iPhone Duo 2-up paged reading.
enum DuoPagedTurnAnimation: String, CaseIterable, Equatable {
    case swipe = "swipe"
    case curl = "curl"
    case bookFlip = "book_flip"

    var displayName: String {
        switch self {
        case .swipe: return NBLocalization.text("Swipe")
        case .curl: return NBLocalization.text("Curl")
        case .bookFlip: return NBLocalization.text("Book flip")
        }
    }
}

/// Paper surface style for the full-bleed page texture overlay across all four themes.
enum DuoPagedPaperTextureStyle: String, CaseIterable, Equatable {
    case cotton = "cotton"
    case linen = "linen"
    case watercolor = "watercolor"

    var displayName: String {
        switch self {
        case .cotton: return NBLocalization.text("Cotton")
        case .linen: return NBLocalization.text("Linen")
        case .watercolor: return NBLocalization.text("Watercolor")
        }
    }
}

/// Active layout mode for the NewsBlur paginated book reader across iPhone, iPhone Duo, and iPad.
@objc enum DuoPagedLayoutMode: Int, Equatable {
    case disabled = 0
    case singlePage = 1
    case twoUpSpread = 2

    var pagesPerSpread: Int {
        switch self {
        case .twoUpSpread: return 2
        case .singlePage: return 1
        case .disabled: return 0
        }
    }

    var isEnabled: Bool {
        self != .disabled
    }
}

/// User preferences for 1-up and 2-up paged reading across iPhone, iPhone Duo, and iPad.
@objcMembers
final class DuoPagedReaderPreferences: NSObject {
    static let didChangeNotification = Notification.Name("NBDuoPagedReaderPreferencesDidChange")

    /// Legacy Duo 2-up preference key (defaults to `true` on iPhone Duo).
    static let pagedEnabledKey = "duo_paged_reader_enabled"
    /// iPad 2-up preference key (defaults to `false` so iPad starts in Scroll mode).
    static let iPadTwoUpPagedEnabledKey = "ipad_two_up_paged_reader_enabled"
    /// Single-page (1-up) preference key across iPhone, iPhone Duo, and iPad (defaults to `false`).
    static let singlePagePagedEnabledKey = "single_page_paged_reader_enabled"
    static let footerEnabledKey = "duo_paged_footer_enabled"
    static let leftFooterKey = "duo_paged_footer_left"
    static let rightFooterKey = "duo_paged_footer_right"
    static let pageWidthKey = "duo_paged_page_width"
    static let centerGapKey = "duo_paged_center_gap"
    static let edgeTapEnabledKey = "duo_paged_edge_tap_enabled"
    static let showSpineLineKey = "duo_paged_show_spine_line"
    static let showStatusBarKey = "duo_paged_show_status_bar"
    static let paperTextureKey = "duo_paged_paper_texture"
    static let paperTextureStyleKey = "duo_paged_paper_texture_style"
    static let turnAnimationKey = "duo_paged_turn_animation"

    static func paperTextureStyle(defaults: UserDefaults = .standard) -> DuoPagedPaperTextureStyle {
        guard let raw = defaults.string(forKey: paperTextureStyleKey),
              let style = DuoPagedPaperTextureStyle(rawValue: raw) else {
            return .cotton
        }
        return style
    }

    static func setPaperTextureStyle(_ style: DuoPagedPaperTextureStyle, defaults: UserDefaults = .standard) {
        defaults.set(style.rawValue, forKey: paperTextureStyleKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: paperTextureStyleKey)
    }

    static func turnAnimation(defaults: UserDefaults = .standard) -> DuoPagedTurnAnimation {
        guard let raw = defaults.string(forKey: turnAnimationKey),
              let style = DuoPagedTurnAnimation(rawValue: raw) else {
            return .swipe
        }
        return style
    }

    static func setTurnAnimation(_ animation: DuoPagedTurnAnimation, defaults: UserDefaults = .standard) {
        defaults.set(animation.rawValue, forKey: turnAnimationKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: turnAnimationKey)
    }

    static func pageWidth(defaults: UserDefaults = .standard) -> DuoPagedPageWidth {
        guard let raw = defaults.string(forKey: pageWidthKey),
              let width = DuoPagedPageWidth(rawValue: raw) else {
            return .standard
        }
        return width
    }

    static func setPageWidth(_ width: DuoPagedPageWidth, defaults: UserDefaults = .standard) {
        defaults.set(width.rawValue, forKey: pageWidthKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: pageWidthKey)
    }

    static func centerGap(defaults: UserDefaults = .standard) -> DuoPagedCenterGap {
        guard let raw = defaults.string(forKey: centerGapKey),
              let gap = DuoPagedCenterGap(rawValue: raw) else {
            return .standard
        }
        return gap
    }

    static func setCenterGap(_ gap: DuoPagedCenterGap, defaults: UserDefaults = .standard) {
        defaults.set(gap.rawValue, forKey: centerGapKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: centerGapKey)
    }

    static func isEdgeTapEnabled(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: edgeTapEnabledKey) == nil {
            return true
        }
        return defaults.bool(forKey: edgeTapEnabledKey)
    }

    static func setEdgeTapEnabled(_ enabled: Bool, defaults: UserDefaults = .standard) {
        defaults.set(enabled, forKey: edgeTapEnabledKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: edgeTapEnabledKey)
    }

    static func showsSpineLine(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: showSpineLineKey) == nil {
            return true
        }
        return defaults.bool(forKey: showSpineLineKey)
    }

    static func setShowsSpineLine(_ shows: Bool, defaults: UserDefaults = .standard) {
        defaults.set(shows, forKey: showSpineLineKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: showSpineLineKey)
    }

    /// Status bar (clock / cell / Wi-Fi) is always hidden in immersive paged reading — never shown
    /// as a user option, even if an earlier build stored `duo_paged_show_status_bar = true`.
    static func showsStatusBar(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: showStatusBarKey) != nil {
            defaults.removeObject(forKey: showStatusBarKey)
        }
        return false
    }

    static func setShowsStatusBar(_ shows: Bool, defaults: UserDefaults = .standard) {
        defaults.removeObject(forKey: showStatusBarKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: showStatusBarKey)
    }

    /// Paper grain / texture intensity in 0.0 (Off) ... 1.0 (Full) across all four themes.
    static func paperTextureIntensity(defaults: UserDefaults = .standard) -> Double {
        guard defaults.object(forKey: paperTextureKey) != nil else { return 0.0 }
        return min(1.0, max(0.0, defaults.double(forKey: paperTextureKey)))
    }

    static func setPaperTextureIntensity(_ intensity: Double, defaults: UserDefaults = .standard) {
        let clamped = min(1.0, max(0.0, intensity))
        defaults.set(clamped, forKey: paperTextureKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: paperTextureKey)
    }

    /// Exact story paper background color matching `storyDetailView*.css` across all four NewsBlur themes
    /// so full-bleed non-page margins and outer screen edges match the story page pixel-for-pixel.
    static func paperColor() -> UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia {
            return UIColor(red: 0xFA / 255.0, green: 0xF3 / 255.0, blue: 0xE8 / 255.0, alpha: 1) // #FAF3E8
        }
        if theme == ThemeStyleMedium {
            return UIColor(red: 0x44 / 255.0, green: 0x44 / 255.0, blue: 0x44 / 255.0, alpha: 1) // #444444
        }
        if theme == ThemeStyleDark {
            return .black // #000000
        }
        return .white // #FFFFFF
    }

    static func isPagedEnabled(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: pagedEnabledKey) == nil {
            return true
        }
        return defaults.bool(forKey: pagedEnabledKey)
    }

    static func setPagedEnabled(_ enabled: Bool, defaults: UserDefaults = .standard) {
        defaults.set(enabled, forKey: pagedEnabledKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: pagedEnabledKey)
    }

    /// Single-page (1-up) Paged Reading toggle (defaults to `false` = Scroll on all devices).
    static func isSinglePagePagedEnabled(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: singlePagePagedEnabledKey) == nil {
            return false
        }
        return defaults.bool(forKey: singlePagePagedEnabledKey)
    }

    static func setSinglePagePagedEnabled(_ enabled: Bool, defaults: UserDefaults = .standard) {
        defaults.set(enabled, forKey: singlePagePagedEnabledKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: singlePagePagedEnabledKey)
    }

    /// Two-page (2-up) Paged Reading toggle: defaults to `true` on iPhone Duo (`duo_paged_reader_enabled`)
    /// and `false` on iPad (`ipad_two_up_paged_reader_enabled`).
    static func isTwoUpPagedEnabled(isDuoDevice: Bool, defaults: UserDefaults = .standard) -> Bool {
        if isDuoDevice {
            return isPagedEnabled(defaults: defaults)
        }
        if defaults.object(forKey: iPadTwoUpPagedEnabledKey) == nil {
            return false
        }
        return defaults.bool(forKey: iPadTwoUpPagedEnabledKey)
    }

    static func setTwoUpPagedEnabled(_ enabled: Bool, isDuoDevice: Bool, defaults: UserDefaults = .standard) {
        if isDuoDevice {
            setPagedEnabled(enabled, defaults: defaults)
            return
        }
        defaults.set(enabled, forKey: iPadTwoUpPagedEnabledKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: iPadTwoUpPagedEnabledKey)
    }

    /// Reads the Paged toggle corresponding to `layoutMode` (`.singlePage` vs `.twoUpSpread`).
    static func isPagedEnabled(forLayoutMode layoutMode: DuoPagedLayoutMode,
                               isDuoDevice: Bool,
                               defaults: UserDefaults = .standard) -> Bool {
        switch layoutMode {
        case .twoUpSpread:
            return isTwoUpPagedEnabled(isDuoDevice: isDuoDevice, defaults: defaults)
        case .singlePage:
            return isSinglePagePagedEnabled(defaults: defaults)
        case .disabled:
            return false
        }
    }

    /// Writes the Paged toggle corresponding to `layoutMode` (`.singlePage` vs `.twoUpSpread`).
    static func setPagedEnabled(_ enabled: Bool,
                                forLayoutMode layoutMode: DuoPagedLayoutMode,
                                isDuoDevice: Bool,
                                defaults: UserDefaults = .standard) {
        switch layoutMode {
        case .twoUpSpread:
            setTwoUpPagedEnabled(enabled, isDuoDevice: isDuoDevice, defaults: defaults)
        case .singlePage:
            setSinglePagePagedEnabled(enabled, defaults: defaults)
        case .disabled:
            break
        }
    }

    /// True if either Single-Page or Two-Page paged reading is currently enabled for this device.
    static func isAnyPagedModeEnabled(supportsTwoUp: Bool,
                                      isDuoDevice: Bool,
                                      defaults: UserDefaults = .standard) -> Bool {
        if isSinglePagePagedEnabled(defaults: defaults) {
            return true
        }
        return supportsTwoUp && isTwoUpPagedEnabled(isDuoDevice: isDuoDevice, defaults: defaults)
    }

    static func isFooterEnabled(defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: footerEnabledKey) == nil {
            return true
        }
        return defaults.bool(forKey: footerEnabledKey)
    }

    static func setFooterEnabled(_ enabled: Bool, defaults: UserDefaults = .standard) {
        defaults.set(enabled, forKey: footerEnabledKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: footerEnabledKey)
    }

    static func leftFooterMetric(defaults: UserDefaults = .standard) -> DuoPagedFooterMetric {
        guard let raw = defaults.string(forKey: leftFooterKey),
              let metric = DuoPagedFooterMetric(rawValue: raw) else {
            return .pageInStory
        }
        return metric
    }

    static func setLeftFooterMetric(_ metric: DuoPagedFooterMetric, defaults: UserDefaults = .standard) {
        defaults.set(metric.rawValue, forKey: leftFooterKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: leftFooterKey)
    }

    static func rightFooterMetric(defaults: UserDefaults = .standard) -> DuoPagedFooterMetric {
        guard let raw = defaults.string(forKey: rightFooterKey),
              let metric = DuoPagedFooterMetric(rawValue: raw) else {
            return .timeLeftInStory
        }
        return metric
    }

    static func setRightFooterMetric(_ metric: DuoPagedFooterMetric, defaults: UserDefaults = .standard) {
        defaults.set(metric.rawValue, forKey: rightFooterKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: didChangeNotification, object: rightFooterKey)
    }

    @discardableResult
    static func cycleLeftFooter(defaults: UserDefaults = .standard) -> DuoPagedFooterMetric {
        let next = leftFooterMetric(defaults: defaults).next()
        setLeftFooterMetric(next, defaults: defaults)
        return next
    }

    @discardableResult
    static func cycleRightFooter(defaults: UserDefaults = .standard) -> DuoPagedFooterMetric {
        let next = rightFooterMetric(defaults: defaults).next()
        setRightFooterMetric(next, defaults: defaults)
        return next
    }

    /// Short summary string shown on the "Reading Footer" row in FontSettingsViewController.m.
    static func footerSummary(defaults: UserDefaults = .standard) -> String {
        guard isFooterEnabled(defaults: defaults) else {
            return NBLocalization.text("Off")
        }
        let left = leftFooterMetric(defaults: defaults)
        let right = rightFooterMetric(defaults: defaults)
        if left == .off && right == .off {
            return NBLocalization.text("Off")
        }
        if left == .off {
            return right.shortName
        }
        if right == .off {
            return left.shortName
        }
        return "\(left.shortName) · \(right.shortName)"
    }

    static func shouldUsePagedMode(isDuoFullscreen: Bool,
                                   isPhoneOrCompact: Bool,
                                   isDiscoverVisible: Bool,
                                   hasStory: Bool,
                                   containerSize: CGSize) -> Bool {
        DuoPagedActivationDecision.shouldUsePagedMode(
            isDuoFullscreen: isDuoFullscreen,
            isPhoneOrCompact: isPhoneOrCompact,
            isDiscoverVisible: isDiscoverVisible,
            hasStory: hasStory,
            containerSize: containerSize,
            isPagedPreferenceEnabled: isPagedEnabled()
        )
    }

    /// Resolves whether the current container geometry is a 1-up or 2-up reading surface
    /// (ignoring Paged/Scroll toggles so Style & Story Options know which layout is active).
    static func candidateLayoutMode(isMac: Bool,
                                    isDuoFullscreen: Bool,
                                    isPad: Bool,
                                    isPhoneOrCompact: Bool,
                                    isDiscoverVisible: Bool,
                                    isInlineGridCard: Bool,
                                    areStoryTitlesVisibleBesideStory: Bool,
                                    containerSize: CGSize) -> DuoPagedLayoutMode {
        DuoPagedActivationDecision.candidateLayoutMode(
            isMac: isMac,
            isDuoFullscreen: isDuoFullscreen,
            isPad: isPad,
            isPhoneOrCompact: isPhoneOrCompact,
            isDiscoverVisible: isDiscoverVisible,
            isInlineGridCard: isInlineGridCard,
            areStoryTitlesVisibleBesideStory: areStoryTitlesVisibleBesideStory,
            containerSize: containerSize
        )
    }

    /// Resolves the active paged layout mode honoring separate Single-Page and Two-Page preferences.
    static func resolvedLayoutMode(isMac: Bool,
                                   isDuoDevice: Bool,
                                   isDuoFullscreen: Bool,
                                   isPad: Bool,
                                   isPhoneOrCompact: Bool,
                                   isDiscoverVisible: Bool,
                                   isInlineGridCard: Bool,
                                   areStoryTitlesVisibleBesideStory: Bool,
                                   hasStory: Bool,
                                   containerSize: CGSize,
                                   defaults: UserDefaults = .standard) -> DuoPagedLayoutMode {
        DuoPagedActivationDecision.resolvedLayoutMode(
            isMac: isMac,
            isDuoFullscreen: isDuoFullscreen,
            isPad: isPad,
            isPhoneOrCompact: isPhoneOrCompact,
            isDiscoverVisible: isDiscoverVisible,
            isInlineGridCard: isInlineGridCard,
            areStoryTitlesVisibleBesideStory: areStoryTitlesVisibleBesideStory,
            hasStory: hasStory,
            containerSize: containerSize,
            singlePagePagedEnabled: isSinglePagePagedEnabled(defaults: defaults),
            twoUpPagedEnabled: isTwoUpPagedEnabled(isDuoDevice: isDuoDevice, defaults: defaults)
        )
    }
}

/// Pure commit-vs-cancel gesture decision for interactive page turns on iPhone Duo.
enum DuoPagedTurnDecision {
    /// Minimum opposite-side overshoot (in points) required before a cancelled drag switches
    /// into turning the opposite page.
    static let directionSwitchDeadzone: CGFloat = 24

    /// Decides whether releasing an interactive drag should commit to the target spread or snap back.
    /// - Parameters:
    ///   - signedDelta: Drag travel in the active turn direction (positive = toward target page).
    ///   - signedVelocity: Release velocity in the active turn direction (pt/s; negative = retreating/cancelling).
    ///   - axisLength: Width (horizontal) or height (vertical) of the spread stage.
    static func shouldCommitTurn(signedDelta: CGFloat,
                                 signedVelocity: CGFloat,
                                 axisLength: CGFloat) -> Bool {
        guard axisLength > 0 else { return false }

        // Require minimum physical travel so a light brush or capacitive lift-off twitch never turns the page.
        let minTravel = max(32.0, axisLength * 0.045)
        guard signedDelta >= minTravel else {
            return false
        }

        // If the user is actively pulling back to cancel, only commit if already well past halfway.
        if signedVelocity < -180 {
            return signedDelta > axisLength * 0.65
        }

        // Crisp intentional flick commits immediately once past minTravel.
        if signedVelocity > 580 {
            return true
        }

        // Deliberate drag past 28% of the page commits when not retreating.
        if signedDelta > axisLength * 0.28 {
            return true
        }

        // Medium drag with clear forward momentum commits if projected deceleration crosses 29%.
        let projected = signedDelta + max(0, signedVelocity) * 0.16
        return signedVelocity > 140 && projected > axisLength * 0.29
    }
}

/// Pure gesture & target-resolution rules for Duo 2-up edge-tap zones, edge long-press story skipping,
/// and deliberate deep single-finger pull story skipping.
enum DuoPagedSkipDecision {
    /// Edge tap / long-press zone width fraction on each side of the 2-up reader (16%).
    static let edgeZoneRatio: CGFloat = 0.16

    /// Generous confirmation margin while holding on an edge (24% from the held edge);
    /// sliding the thumb closer to the center cancels the skip before lift-off.
    static let edgeHoldCancelZoneRatio: CGFloat = 0.24

    /// Deliberate single-finger pull ratio past which story-skip detent engages (55% of axis).
    static let deepPullEngageRatio: CGFloat = 0.55

    /// Hysteresis release ratio below which an engaged deep-pull skip disengages back to 1-page turn (46%).
    static let deepPullReleaseRatio: CGFloat = 0.46

    /// Fast flick velocity ceiling (pt/s): rapid page flicks never accidentally latch story-skip.
    static let maxDeepPullEngageVelocity: CGFloat = 650

    /// Retreating velocity (pt/s) beyond which a released deep-pull cancels story-skip.
    static let maxDeepPullCommitRetreatVelocity: CGFloat = -260

    static func isPointInEdgeZone(xRatio: CGFloat) -> Bool {
        xRatio < edgeZoneRatio || xRatio > (1.0 - edgeZoneRatio)
    }

    /// Returns `+1` for the forward edge, `-1` for the backward edge, or `nil` for the center reading zone.
    static func edgeDirection(xRatio: CGFloat, rightToLeft: Bool) -> Int? {
        if xRatio < edgeZoneRatio {
            return rightToLeft ? 1 : -1
        }
        if xRatio > (1.0 - edgeZoneRatio) {
            return rightToLeft ? -1 : 1
        }
        return nil
    }

    /// Returns true while the held thumb remains within the confirmation zone for `direction`.
    static func isPointInEdgeHoldConfirmationZone(xRatio: CGFloat,
                                                  direction: Int,
                                                  rightToLeft: Bool) -> Bool {
        let expectsLeadingEdge = (direction == -1 && !rightToLeft) || (direction == 1 && rightToLeft)
        if expectsLeadingEdge {
            return xRatio <= edgeHoldCancelZoneRatio
        }
        return xRatio >= (1.0 - edgeHoldCancelZoneRatio)
    }

    /// Resolves the destination story index for skipping forward (`+1`) or backward (`-1`) from `spread`.
    /// - Forward skips past the rightmost visible story so a boundary spread `[Story A end | Story B p1]`
    ///   skips forward to Story C (or nil if Story B is already the last story).
    /// - Backward jumps to the story immediately before `spread.left.storyLocation`.
    static func targetStoryLocation(from spread: DuoBookSpread,
                                    direction: Int,
                                    totalStories: Int) -> Int? {
        guard totalStories > 0 else { return nil }
        if direction > 0 {
            let anchor = spread.right?.storyLocation ?? spread.left.storyLocation
            let next = anchor + 1
            return next < totalStories ? next : nil
        } else if direction < 0 {
            let prev = spread.left.storyLocation - 1
            return prev >= 0 ? prev : nil
        }
        return nil
    }

    /// Returns the target story location eligible for a deep-pull skip detent, or `nil` if the normal
    /// single-page turn (`normalTarget`) would already land at page 0 of that destination story.
    static func deepPullTargetStoryLocation(from spread: DuoBookSpread,
                                            normalTarget: DuoBookSpread?,
                                            direction: Int,
                                            totalStories: Int) -> Int? {
        guard let targetLoc = targetStoryLocation(from: spread, direction: direction, totalStories: totalStories) else {
            return nil
        }
        if let normalTarget,
           normalTarget.left.storyLocation == targetLoc,
           normalTarget.left.pageIndexInStory == 0 {
            // Normal single-page turn already lands at the start of the next/previous story.
            return nil
        }
        return targetLoc
    }

    /// Hysteresis state update during `.changed` of a single-finger pan.
    /// Fast flicks (`abs(signedVelocity) >= maxDeepPullEngageVelocity`) cannot newly engage the detent.
    static func nextDeepPullEngagedState(wasEngaged: Bool,
                                         signedDelta: CGFloat,
                                         signedVelocity: CGFloat,
                                         axisLength: CGFloat) -> Bool {
        guard axisLength > 0 else { return false }
        let ratio = signedDelta / axisLength
        if wasEngaged {
            return ratio >= deepPullReleaseRatio
        }
        return ratio >= deepPullEngageRatio && abs(signedVelocity) < maxDeepPullEngageVelocity
    }

    /// Whether releasing an interactive pan should commit the deep-pull story skip.
    static func shouldCommitDeepPullSkip(wasEngaged: Bool,
                                         signedDelta: CGFloat,
                                         signedVelocity: CGFloat,
                                         axisLength: CGFloat) -> Bool {
        guard wasEngaged, axisLength > 0 else { return false }
        let ratio = signedDelta / axisLength
        return ratio >= deepPullReleaseRatio && signedVelocity > maxDeepPullCommitRetreatVelocity
    }
}

/// Pure bottom Home Indicator safe-area exclusion decision shared across Swift and Objective-C
/// gesture delegates so touches starting along the system Home Bar are never captured by app gestures.
@objc final class DuoPagedHomeIndicatorDecision: NSObject {
    /// Height above the bottom edge (in points) reserved for system Home Indicator swipes.
    /// Returns `0` on devices without a bottom Home Indicator safe area.
    @objc static func bottomExclusionHeight(forBottomSafeAreaInset bottomSafeAreaInset: CGFloat) -> CGFloat {
        guard bottomSafeAreaInset > 0 else { return 0 }
        return max(34, bottomSafeAreaInset + 6)
    }

    /// Returns `true` when `pointY` falls inside the bottom Home Indicator exclusion zone of a
    /// container with height `containerHeight` and bottom safe-area inset `bottomSafeAreaInset`.
    @objc static func isInBottomHomeIndicatorZone(pointY: CGFloat,
                                                  containerHeight: CGFloat,
                                                  bottomSafeAreaInset: CGFloat) -> Bool {
        let exclusion = bottomExclusionHeight(forBottomSafeAreaInset: bottomSafeAreaInset)
        return exclusion > 0 && containerHeight > 0 && pointY >= containerHeight - exclusion
    }
}

/// Pure eligibility rules for activating 1-up and 2-up paged reading across iPhone, iPhone Duo, and iPad.
enum DuoPagedActivationDecision {
    /// Minimum story container width (points) for 2-up spreads on iPad in landscape.
    static let iPadTwoUpMinimumWidth: CGFloat = 760

    /// Resolves the geometric reading layout (`.singlePage`, `.twoUpSpread`, or `.disabled`)
    /// independent of the user's Paged/Scroll toggles.
    static func candidateLayoutMode(isMac: Bool,
                                    isDuoFullscreen: Bool,
                                    isPad: Bool,
                                    isPhoneOrCompact: Bool,
                                    isDiscoverVisible: Bool,
                                    isInlineGridCard: Bool,
                                    areStoryTitlesVisibleBesideStory: Bool,
                                    containerSize: CGSize) -> DuoPagedLayoutMode {
        guard !isMac, !isDiscoverVisible else {
            return .disabled
        }
        guard containerSize.width > 0, containerSize.height > 0 else {
            return .disabled
        }
        // Inline Grid / Magazine / List story cards always paginate 1-up inside their card viewport.
        if isInlineGridCard {
            return .singlePage
        }
        // iPhone Duo in full-screen landscape inner display -> 2-up side-by-side spread.
        if isDuoFullscreen, !isPhoneOrCompact, containerSize.width > containerSize.height {
            return .twoUpSpread
        }
        // iPad in wide landscape with full story pane (Story Titles collapsed/hidden/temporary fullscreen)
        // and container width >= 760pt -> 2-up side-by-side spread.
        if isPad,
           !isPhoneOrCompact,
           !areStoryTitlesVisibleBesideStory,
           containerSize.width >= iPadTwoUpMinimumWidth,
           containerSize.width > containerSize.height {
            return .twoUpSpread
        }
        // Regular iPhones, Duo split/portrait/closed, and iPad split/portrait/narrow -> 1-up single page.
        return .singlePage
    }

    /// Resolves the active paged layout mode honoring separate Single-Page and Two-Page preferences.
    static func resolvedLayoutMode(isMac: Bool,
                                   isDuoFullscreen: Bool,
                                   isPad: Bool,
                                   isPhoneOrCompact: Bool,
                                   isDiscoverVisible: Bool,
                                   isInlineGridCard: Bool,
                                   areStoryTitlesVisibleBesideStory: Bool,
                                   hasStory: Bool,
                                   containerSize: CGSize,
                                   singlePagePagedEnabled: Bool,
                                   twoUpPagedEnabled: Bool) -> DuoPagedLayoutMode {
        guard hasStory else {
            return .disabled
        }
        let candidate = candidateLayoutMode(
            isMac: isMac,
            isDuoFullscreen: isDuoFullscreen,
            isPad: isPad,
            isPhoneOrCompact: isPhoneOrCompact,
            isDiscoverVisible: isDiscoverVisible,
            isInlineGridCard: isInlineGridCard,
            areStoryTitlesVisibleBesideStory: areStoryTitlesVisibleBesideStory,
            containerSize: containerSize
        )
        switch candidate {
        case .disabled:
            return .disabled
        case .singlePage:
            return singlePagePagedEnabled ? .singlePage : .disabled
        case .twoUpSpread:
            return twoUpPagedEnabled ? .twoUpSpread : .disabled
        }
    }

    /// Legacy Duo 2-up activation check (preserved for backward compatibility with existing Duo 2-up tests).
    static func shouldUsePagedMode(isDuoFullscreen: Bool,
                                   isPhoneOrCompact: Bool,
                                   isDiscoverVisible: Bool,
                                   hasStory: Bool,
                                   containerSize: CGSize,
                                   isPagedPreferenceEnabled: Bool) -> Bool {
        guard isDuoFullscreen,
              !isPhoneOrCompact,
              !isDiscoverVisible,
              hasStory,
              isPagedPreferenceEnabled else {
            return false
        }
        guard containerSize.width > 0, containerSize.height > 0 else {
            return false
        }
        // DuoPagedReaderModel.swift restricts 2-up pagination to landscape inner-display geometry;
        // portrait / tabletop (height >= width) falls back to continuous vertical scrolling.
        return containerSize.width > containerSize.height
    }
}

/// Exact page, gutter, spread, and footer rectangles for either a 1-up single page or a 2-up spread.
struct DuoPagedSpreadGeometry: Equatable {
    let containerSize: CGSize
    let pagesPerSpread: Int
    let leftPageFrame: CGRect
    let rightPageFrame: CGRect
    let spreadFrame: CGRect
    let columnWidth: CGFloat
    let columnHeight: CGFloat
    let columnGap: CGFloat
    let creaseCenterX: CGFloat
    let leftFooterFrame: CGRect
    let rightFooterFrame: CGRect

    var pageStride: CGFloat { columnWidth + columnGap }
    var isSinglePage: Bool { pagesPerSpread <= 1 }
    var isValid: Bool { columnWidth >= 160 && columnHeight >= 160 }

    /// Computes either a single centered 1-up page (`pagesPerSpread == 1`) or symmetric left/right
    /// 2-up columns (`pagesPerSpread == 2`) centered around the physical crease (or screen midpoint).
    static func compute(containerSize: CGSize,
                        safeAreaInsets: UIEdgeInsets,
                        creaseFrame: CGRect?,
                        showsFooter: Bool,
                        minimumOuterMargin: CGFloat = 28,
                        pageWidth: DuoPagedPageWidth = .standard,
                        centerGap: DuoPagedCenterGap = .standard,
                        showsStatusBar: Bool = false,
                        pagesPerSpread: Int = 2) -> DuoPagedSpreadGeometry {
        let clampedPagesPerSpread = pagesPerSpread <= 1 ? 1 : 2
        let width = floor(containerSize.width)
        let height = floor(containerSize.height)
        guard width > 0, height > 0 else {
            return DuoPagedSpreadGeometry(
                containerSize: containerSize,
                pagesPerSpread: clampedPagesPerSpread,
                leftPageFrame: .zero,
                rightPageFrame: .zero,
                spreadFrame: .zero,
                columnWidth: 0,
                columnHeight: 0,
                columnGap: 0,
                creaseCenterX: 0,
                leftFooterFrame: .zero,
                rightFooterFrame: .zero
            )
        }

        // Clear physical Dynamic Island / notch cutouts (safeAreaInsets.top >= 40) even when
        // the status bar is hidden; flat-top screens (Duo inner display, iPad, split panes) reclaim
        // the top strip cleanly when the status bar is hidden.
        let hardwareTopCutout: CGFloat = (safeAreaInsets.top >= 40) ? safeAreaInsets.top : 0
        let topInset: CGFloat
        if showsStatusBar {
            topInset = floor(max(28, safeAreaInsets.top + 8))
        } else if hardwareTopCutout > 0 {
            topInset = floor(hardwareTopCutout + (pageWidth == .widest ? 4 : 8))
        } else {
            topInset = (pageWidth == .widest) ? 14 : 20
        }
        let footerHeight: CGFloat = 24
        // DuoPagedReaderModel.swift keeps the footer cleanly above safeAreaInsets.bottom so
        // footer hit targets never overlap the bottom Home Indicator strip.
        let footerBottomInset: CGFloat = (pageWidth == .widest)
            ? floor(max(10, safeAreaInsets.bottom + 4))
            : floor(max(12, safeAreaInsets.bottom + 6))
        let bottomReserved = showsFooter
            ? (footerHeight + footerBottomInset + (pageWidth == .widest ? 2 : 6))
            : floor(max(pageWidth == .widest ? 12 : 22, safeAreaInsets.bottom + (pageWidth == .widest ? 4 : 14)))
        let columnHeight = max(0, floor(height - topInset - bottomReserved))
        let footerY = height - footerBottomInset - footerHeight

        if clampedPagesPerSpread == 1 {
            let safeHorizontal = max(safeAreaInsets.left, safeAreaInsets.right)
            let horizontalInset: CGFloat
            let maxMeasure: CGFloat
            switch pageWidth {
            case .narrow:
                horizontalInset = max(safeHorizontal + 16, min(64, max(32, floor(width * 0.09))))
                maxMeasure = 600
            case .standard:
                horizontalInset = max(safeHorizontal + 10, min(44, max(20, floor(width * 0.05))))
                maxMeasure = 680
            case .wide:
                horizontalInset = max(safeHorizontal + 6, min(28, max(12, floor(width * 0.03))))
                maxMeasure = 820
            case .widest:
                horizontalInset = max(safeHorizontal + 4, 8)
                maxMeasure = .greatestFiniteMagnitude
            }
            let availableWidth = max(0, floor(width - horizontalInset * 2))
            let columnWidth = max(0, floor(min(availableWidth, maxMeasure)))
            let leftX = floor((width - columnWidth) * 0.5)
            // Keep an internal 24pt off-screen CSS column gap between consecutive single pages so
            // neighboring column shadows/italic overhangs never bleed into the clipped page viewport.
            let columnGap: CGFloat = 24
            let pageFrame = CGRect(x: leftX, y: topInset, width: columnWidth, height: columnHeight)
            let halfFooterWidth = max(0, floor((columnWidth - 8) * 0.5))
            let leftFooterFrame = CGRect(x: leftX, y: footerY, width: halfFooterWidth, height: footerHeight)
            let rightFooterFrame = CGRect(x: leftX + columnWidth - halfFooterWidth, y: footerY, width: halfFooterWidth, height: footerHeight)

            return DuoPagedSpreadGeometry(
                containerSize: containerSize,
                pagesPerSpread: 1,
                leftPageFrame: pageFrame,
                rightPageFrame: .zero,
                spreadFrame: pageFrame,
                columnWidth: columnWidth,
                columnHeight: columnHeight,
                columnGap: columnGap,
                creaseCenterX: round(width * 0.5),
                leftFooterFrame: leftFooterFrame,
                rightFooterFrame: rightFooterFrame
            )
        }

        // Center around the physical fold crease if it lies near the horizontal middle; otherwise exact midpoint.
        let centerX: CGFloat
        if let crease = creaseFrame, !crease.isNull, !crease.isInfinite,
           crease.midX > width * 0.35, crease.midX < width * 0.65 {
            centerX = round(crease.midX)
        } else {
            centerX = round(width * 0.5)
        }

        let creaseWidth = (creaseFrame != nil && !creaseFrame!.isNull && !creaseFrame!.isInfinite)
            ? creaseFrame!.width
            : 0
        // Leave breathing room on both sides of the physical hinge crease according to the center-gap preset.
        let halfGutter: CGFloat
        switch centerGap {
        case .tight:
            halfGutter = max(14, ceil(creaseWidth * 0.5) + 8)
        case .standard:
            halfGutter = max(22, ceil(creaseWidth * 0.5) + 16)
        case .wide:
            halfGutter = max(32, ceil(creaseWidth * 0.5) + 26)
        }
        let columnGap = halfGutter * 2

        let safeHorizontal = max(safeAreaInsets.left, safeAreaInsets.right)
        let outerEdgeInset: CGFloat
        switch pageWidth {
        case .narrow:
            outerEdgeInset = max(minimumOuterMargin + 34, safeHorizontal + 108)
        case .standard:
            outerEdgeInset = max(minimumOuterMargin, safeHorizontal + 12)
        case .wide:
            outerEdgeInset = max(30, safeHorizontal + 10)
        case .widest:
            outerEdgeInset = max(12, safeHorizontal + 4)
        }
        let leftAvailable = centerX - halfGutter - outerEdgeInset
        let rightAvailable = (width - centerX) - halfGutter - outerEdgeInset
        let columnWidth = max(0, floor(min(leftAvailable, rightAvailable)))

        let leftX = centerX - halfGutter - columnWidth
        let rightX = centerX + halfGutter

        let leftPageFrame = CGRect(x: leftX, y: topInset, width: columnWidth, height: columnHeight)
        let rightPageFrame = CGRect(x: rightX, y: topInset, width: columnWidth, height: columnHeight)
        let spreadFrame = CGRect(x: leftX, y: topInset, width: columnWidth * 2 + columnGap, height: columnHeight)

        let leftFooterFrame = CGRect(x: leftX, y: footerY, width: columnWidth, height: footerHeight)
        let rightFooterFrame = CGRect(x: rightX, y: footerY, width: columnWidth, height: footerHeight)

        return DuoPagedSpreadGeometry(
            containerSize: containerSize,
            pagesPerSpread: 2,
            leftPageFrame: leftPageFrame,
            rightPageFrame: rightPageFrame,
            spreadFrame: spreadFrame,
            columnWidth: columnWidth,
            columnHeight: columnHeight,
            columnGap: columnGap,
            creaseCenterX: centerX,
            leftFooterFrame: leftFooterFrame,
            rightFooterFrame: rightFooterFrame
        )
    }
}

/// Identifies a single rendered column/page belonging to a story in the feed.
struct DuoBookPageSlot: Equatable {
    let storyLocation: Int
    let pageIndexInStory: Int
    let totalPagesInStory: Int

    var isFirstPageOfStory: Bool { pageIndexInStory == 0 }
    var isLastPageOfStory: Bool { pageIndexInStory >= max(0, totalPagesInStory - 1) }

    /// 0.0 on the first page up to approaching 1.0 on the last page (used for continuous-scroll handoff).
    var readingFraction: CGFloat {
        guard totalPagesInStory > 1 else { return 0 }
        return min(1, max(0, CGFloat(pageIndexInStory) / CGFloat(totalPagesInStory)))
    }
}

/// Which half of a 2-up spread is referenced or focused.
enum DuoBookSide: Equatable {
    case left
    case right
}

/// A visible 2-up spread made of a left page and an optional right page (continuous across story boundaries).
struct DuoBookSpread: Equatable {
    let left: DuoBookPageSlot
    let right: DuoBookPageSlot?

    /// True when both halves come from the exact same story on consecutive columns.
    var isSameStory: Bool {
        guard let right else { return true }
        return left.storyLocation == right.storyLocation && right.pageIndexInStory == left.pageIndexInStory + 1
    }

    /// True when Story A finishes on the left page and Story B begins on the right page.
    var isCrossStoryBoundary: Bool {
        guard let right else { return false }
        return left.storyLocation != right.storyLocation
    }

    /// Distinct story locations visible on this spread (in reading order: left, then right if different).
    var visibleStoryLocations: [Int] {
        if let right, right.storyLocation != left.storyLocation {
            return [left.storyLocation, right.storyLocation]
        }
        return [left.storyLocation]
    }

    func slot(for side: DuoBookSide) -> DuoBookPageSlot {
        switch side {
        case .left:
            return left
        case .right:
            return right ?? left
        }
    }
}

/// Pure, reversible continuous 2-up spread stream across a feed's ordered stories.
///
/// Design:
/// - Opening a story directly anchors it on the left page at the requested page index (aligned to even spread start
///   when jumping within a story via scrubber or restoring scroll fraction).
/// - Turning forward advances by 2 pages seamlessly across story boundaries: if Story A ends on the left half,
///   Story B (page 0) sits on the right half of that same spread.
/// - Turning backward mirrors forward stepping exactly, so Next followed by Previous always returns to the exact
///   same spread without having to pre-paginate earlier stories in the feed.
enum DuoBookStreamModel {
    typealias PageCountProvider = (Int) -> Int

    private static func safePageCount(for location: Int, provider: PageCountProvider) -> Int {
        max(1, provider(location))
    }

    /// Returns the single page slot immediately following `slot`, or `nil` at the end of the feed.
    static func slotAfter(_ slot: DuoBookPageSlot,
                          totalStories: Int,
                          pageCountForStory: PageCountProvider) -> DuoBookPageSlot? {
        let count = safePageCount(for: slot.storyLocation, provider: pageCountForStory)
        if slot.pageIndexInStory + 1 < count {
            return DuoBookPageSlot(
                storyLocation: slot.storyLocation,
                pageIndexInStory: slot.pageIndexInStory + 1,
                totalPagesInStory: count
            )
        }
        let nextLocation = slot.storyLocation + 1
        guard nextLocation < totalStories else { return nil }
        let nextCount = safePageCount(for: nextLocation, provider: pageCountForStory)
        return DuoBookPageSlot(
            storyLocation: nextLocation,
            pageIndexInStory: 0,
            totalPagesInStory: nextCount
        )
    }

    /// Returns the single page slot immediately preceding `slot`, or `nil` at story 0 page 0.
    static func slotBefore(_ slot: DuoBookPageSlot,
                           pageCountForStory: PageCountProvider) -> DuoBookPageSlot? {
        if slot.pageIndexInStory > 0 {
            let count = safePageCount(for: slot.storyLocation, provider: pageCountForStory)
            return DuoBookPageSlot(
                storyLocation: slot.storyLocation,
                pageIndexInStory: slot.pageIndexInStory - 1,
                totalPagesInStory: count
            )
        }
        guard slot.storyLocation > 0 else { return nil }
        let prevLocation = slot.storyLocation - 1
        let prevCount = safePageCount(for: prevLocation, provider: pageCountForStory)
        return DuoBookPageSlot(
            storyLocation: prevLocation,
            pageIndexInStory: prevCount - 1,
            totalPagesInStory: prevCount
        )
    }

    /// Anchors a fresh spread with `storyLocation` at `pageIndex` on the left half
    /// (or as the sole page when `pagesPerSpread == 1`).
    static func spreadAnchored(atStoryLocation location: Int,
                               pageIndex: Int = 0,
                               pagesPerSpread: Int = 2,
                               totalStories: Int,
                               pageCountForStory: PageCountProvider) -> DuoBookSpread? {
        guard totalStories > 0, location >= 0, location < totalStories else { return nil }
        let count = safePageCount(for: location, provider: pageCountForStory)
        let clampedPage = min(max(0, pageIndex), count - 1)
        let left = DuoBookPageSlot(
            storyLocation: location,
            pageIndexInStory: clampedPage,
            totalPagesInStory: count
        )
        let right = pagesPerSpread <= 1
            ? nil
            : slotAfter(left, totalStories: totalStories, pageCountForStory: pageCountForStory)
        return DuoBookSpread(left: left, right: right)
    }

    /// Anchors a story starting at the spread corresponding to a saved 0...1 continuous-scroll fraction.
    static func spreadForScrollFraction(_ fraction: CGFloat,
                                        storyLocation: Int,
                                        pagesPerSpread: Int = 2,
                                        totalStories: Int,
                                        pageCountForStory: PageCountProvider) -> DuoBookSpread? {
        guard totalStories > 0, storyLocation >= 0, storyLocation < totalStories else { return nil }
        let count = safePageCount(for: storyLocation, provider: pageCountForStory)
        let clamped = min(max(0, fraction), 0.9999)
        let rawPage = Int(floor(clamped * CGFloat(count)))
        let alignedPage: Int
        if pagesPerSpread <= 1 {
            alignedPage = max(0, min(count - 1, rawPage))
        } else {
            // Align to an even page index inside the story so page 0/1, 2/3, 4/5 stay cleanly paired.
            alignedPage = max(0, min(count - 1, (rawPage / 2) * 2))
        }
        return spreadAnchored(
            atStoryLocation: storyLocation,
            pageIndex: alignedPage,
            pagesPerSpread: pagesPerSpread,
            totalStories: totalStories,
            pageCountForStory: pageCountForStory
        )
    }

    /// Advances one full page (1-up) or 2-up spread forward, flowing seamlessly into the next story if needed.
    static func nextSpread(from current: DuoBookSpread,
                           pagesPerSpread: Int = 2,
                           totalStories: Int,
                           pageCountForStory: PageCountProvider) -> DuoBookSpread? {
        if pagesPerSpread <= 1 {
            guard let nextLeft = slotAfter(current.left, totalStories: totalStories, pageCountForStory: pageCountForStory) else {
                return nil
            }
            return DuoBookSpread(left: nextLeft, right: nil)
        }
        guard let currentRight = current.right else { return nil }
        guard let nextLeft = slotAfter(currentRight, totalStories: totalStories, pageCountForStory: pageCountForStory) else {
            return nil
        }
        let nextRight = slotAfter(nextLeft, totalStories: totalStories, pageCountForStory: pageCountForStory)
        return DuoBookSpread(left: nextLeft, right: nextRight)
    }

    /// Steps one full page (1-up) or 2-up spread backward, flowing seamlessly into the previous story if needed.
    static func previousSpread(from current: DuoBookSpread,
                               pagesPerSpread: Int = 2,
                               totalStories: Int,
                               pageCountForStory: PageCountProvider) -> DuoBookSpread? {
        if pagesPerSpread <= 1 {
            guard let prevLeft = slotBefore(current.left, pageCountForStory: pageCountForStory) else {
                return nil
            }
            return DuoBookSpread(left: prevLeft, right: nil)
        }
        guard let prevRight = slotBefore(current.left, pageCountForStory: pageCountForStory) else {
            return nil
        }
        if let prevLeft = slotBefore(prevRight, pageCountForStory: pageCountForStory) {
            return DuoBookSpread(left: prevLeft, right: prevRight)
        }
        // Reached story 0, page 0 on the right candidate; align story 0 page 0 to the left half cleanly.
        let right = slotAfter(prevRight, totalStories: totalStories, pageCountForStory: pageCountForStory)
        return DuoBookSpread(left: prevRight, right: right)
    }

    /// Reconciles the current spread when one story's measured page count changes (e.g. images finished loading,
    /// font size changed, or Text View toggled) without losing the reader's place.
    static func reconcile(current: DuoBookSpread,
                          updatedStoryLocation: Int,
                          previousPageCount: Int,
                          newPageCount: Int,
                          pagesPerSpread: Int = 2,
                          totalStories: Int,
                          pageCountForStory: PageCountProvider) -> DuoBookSpread {
        let clampedNewCount = max(1, newPageCount)
        let leftStory = current.left.storyLocation
        let newLeftPageIndex: Int
        if leftStory == updatedStoryLocation {
            if previousPageCount > 1 && current.left.pageIndexInStory > 0 {
                let fraction = CGFloat(current.left.pageIndexInStory) / CGFloat(previousPageCount)
                let mapped = Int(round(fraction * CGFloat(clampedNewCount)))
                newLeftPageIndex = min(max(0, mapped), clampedNewCount - 1)
            } else {
                newLeftPageIndex = min(current.left.pageIndexInStory, clampedNewCount - 1)
            }
        } else {
            let leftCount = safePageCount(for: leftStory, provider: pageCountForStory)
            newLeftPageIndex = min(current.left.pageIndexInStory, leftCount - 1)
        }

        let leftCount = safePageCount(for: leftStory, provider: pageCountForStory)
        let newLeft = DuoBookPageSlot(
            storyLocation: leftStory,
            pageIndexInStory: min(max(0, newLeftPageIndex), leftCount - 1),
            totalPagesInStory: leftCount
        )
        let newRight = pagesPerSpread <= 1
            ? nil
            : slotAfter(newLeft, totalStories: totalStories, pageCountForStory: pageCountForStory)
        return DuoBookSpread(left: newLeft, right: newRight)
    }

    /// Number of 1-up pages or 2-up spreads needed to span a story of `pageCount` columns (used by the bottom scrubber).
    static func spreadCount(forPageCount pageCount: Int, pagesPerSpread: Int = 2) -> Int {
        let safe = max(1, pageCount)
        if pagesPerSpread <= 1 {
            return safe
        }
        return max(1, (safe + 1) / 2)
    }

    /// 0-based page or spread index within `storyLocation` for the currently shown spread.
    static func spreadIndexInStory(for spread: DuoBookSpread,
                                   storyLocation: Int,
                                   pagesPerSpread: Int = 2) -> Int {
        let divisor = pagesPerSpread <= 1 ? 1 : 2
        if spread.left.storyLocation == storyLocation {
            return spread.left.pageIndexInStory / divisor
        }
        if let right = spread.right, right.storyLocation == storyLocation {
            return right.pageIndexInStory / divisor
        }
        return 0
    }

    /// Builds the page or spread for a 0-based scrubber index inside `storyLocation`.
    static func spreadForScrubber(spreadIndex: Int,
                                  inStoryLocation storyLocation: Int,
                                  pagesPerSpread: Int = 2,
                                  totalStories: Int,
                                  pageCountForStory: PageCountProvider) -> DuoBookSpread? {
        let count = safePageCount(for: storyLocation, provider: pageCountForStory)
        let totalSpreads = spreadCount(forPageCount: count, pagesPerSpread: pagesPerSpread)
        let clampedSpread = min(max(0, spreadIndex), totalSpreads - 1)
        let stride = pagesPerSpread <= 1 ? 1 : 2
        let leftPage = min(count - 1, clampedSpread * stride)
        return spreadAnchored(
            atStoryLocation: storyLocation,
            pageIndex: leftPage,
            pagesPerSpread: pagesPerSpread,
            totalStories: totalStories,
            pageCountForStory: pageCountForStory
        )
    }

    /// Determines which story is active for toolbar actions and which stories should be marked read.
    ///
    /// Rules:
    /// - Active story follows the left page by default; tapping the right half focuses the right story.
    /// - Every story that appears on the spread (including Story B when it starts on the right half)
    ///   is marked read immediately upon becoming visible.
    static func activeStoryLocation(for spread: DuoBookSpread, focusedSide: DuoBookSide) -> Int {
        switch focusedSide {
        case .left:
            return spread.left.storyLocation
        case .right:
            return spread.right?.storyLocation ?? spread.left.storyLocation
        }
    }

    static func storyLocationsToMarkRead(for spread: DuoBookSpread) -> [Int] {
        spread.visibleStoryLocations
    }
}

/// State machine for the Matter-style bottom scrubber jump-back pill (`< Page 4`).
struct DuoScrubberJumpBackState: Equatable {
    let originSpreadIndex: Int
    var currentSpreadIndex: Int

    var showsJumpBackPill: Bool {
        currentSpreadIndex != originSpreadIndex
    }

    var jumpBackTitle: String {
        String(format: NBLocalization.text("Page %ld"), originSpreadIndex + 1)
    }
}

/// Data needed to format either the left or right reading footer slot.
struct DuoPagedFooterContext {
    let pageIndexInStory: Int
    let totalPagesInStory: Int
    let totalReadingMinutes: Int
    let unreadCount: Int
    let storyPositionInFeed: Int   // 1-based position (storyLocation + 1)
    let totalStoriesInFeed: Int
    let storyTitle: String
    let feedName: String
}

/// Formats any `DuoPagedFooterMetric` cleanly for the left or right Kindle-style footer label.
enum DuoPagedFooterFormatter {
    private static let clockFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.dateStyle = .none
        formatter.timeStyle = .short
        return formatter
    }()

    static func text(for metric: DuoPagedFooterMetric,
                     context: DuoPagedFooterContext,
                     now: Date = Date()) -> String {
        let totalPages = max(1, context.totalPagesInStory)
        let currentPage = min(max(1, context.pageIndexInStory + 1), totalPages)

        switch metric {
        case .pageInStory:
            return String(format: NBLocalization.text("Page %ld of %ld"), currentPage, totalPages)

        case .timeLeftInStory:
            let totalMinutes = max(1, context.totalReadingMinutes)
            let remainingFraction = Double(totalPages - currentPage + 1) / Double(totalPages)
            let remainingMinutes = Int(ceil(Double(totalMinutes) * remainingFraction))
            if currentPage >= totalPages && totalMinutes <= 1 {
                return NBLocalization.text("< 1 min left")
            }
            if remainingMinutes <= 1 && currentPage >= totalPages {
                return NBLocalization.text("< 1 min left")
            }
            return String(format: NBLocalization.text("%ld min left"), max(1, remainingMinutes))

        case .storyProgressPercent:
            let pct = Int(round((Double(currentPage) / Double(totalPages)) * 100.0))
            return "\(min(100, max(1, pct)))%"

        case .unreadCount:
            if context.unreadCount <= 0 {
                return NBLocalization.text("All read")
            }
            return String(format: NBLocalization.text("%ld unread"), context.unreadCount)

        case .storyNumber:
            let total = max(1, context.totalStoriesInFeed)
            let pos = min(max(1, context.storyPositionInFeed), total)
            return String(format: NBLocalization.text("Story %ld of %ld"), pos, total)

        case .storyTitle:
            return context.storyTitle.trimmingCharacters(in: .whitespacesAndNewlines)

        case .feedName:
            return context.feedName.trimmingCharacters(in: .whitespacesAndNewlines)

        case .clock:
            clockFormatter.locale = NBLocalization.formattingLocale
            return clockFormatter.string(from: now)

        case .off:
            return ""
        }
    }
}
