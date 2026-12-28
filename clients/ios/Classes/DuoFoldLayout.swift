//
//  DuoFoldLayout.swift
//  NewsBlur
//
//  Fold-posture detection and separator sizing for foldable iPhone Duo layouts.
//

import UIKit

/// Whether a foldable Duo display is laid flat or bent into book/tabletop posture.
enum DuoFoldPosture: Equatable {
    case flat
    case folded
}

/// Orientation of the physical fold crease inside a container view.
enum DuoFoldAxis: Equatable {
    case none
    case vertical
    case horizontal
}

/// Snapshot of the resolved Duo hinge posture and crease geometry for a view.
struct DuoFoldState: Equatable {
    var posture: DuoFoldPosture = .flat
    var axis: DuoFoldAxis = .none
    var creaseFrame: CGRect? = nil
    var angleDegrees: CGFloat? = nil
    var hingeStatus: NBDuoHingeStatus = .unknown
    var divisionActive: Bool = false

    /// Book posture: partially folded across a vertical crease (left and right halves).
    var isBookPosture: Bool {
        posture == .folded && axis == .vertical
    }

    /// Tabletop posture: partially folded across a horizontal crease (top and bottom halves).
    var isTabletopPosture: Bool {
        posture == .folded && axis == .horizontal
    }
}

/// Pure posture-resolution and separator-sizing logic for foldable iPhone Duo.
enum DuoFoldLayout {
    /// Enter book/tabletop posture when the hinge bends to or below this angle (degrees).
    static let enterFoldedAngleDegrees: CGFloat = 170

    /// Return to flat posture when the hinge opens to or beyond this angle (degrees).
    /// The 5-degree deadband prevents jitter while holding the phone near flat.
    static let exitFoldedAngleDegrees: CGFloat = 175

    /// Default primary/titles share when the foldable display is fully flat (40/60 split).
    static let flatDefaultRatio: CGFloat = 0.40

    /// Default primary/titles share when folded across the physical crease (50/50 split).
    static let foldedDefaultRatio: CGFloat = 0.50

    /// Minimum pane widths/heights matching SplitViewController.swift and DetailViewController.swift.
    static let minimumVerticalPaneWidth: CGFloat = 150
    static let minimumHorizontalBottomHeight: CGFloat = 150
    static let minimumHorizontalTopHeight: CGFloat = 200

    /// Separate UserDefaults keys per posture so manual drags persist independently.
    static let flatFeedsWidthKey = "split_primary_width"
    static let foldedFeedsWidthKey = "duo_folded_split_primary_width"
    static let flatVerticalDividerKey = "duo_flat_vertical_divider"
    static let foldedVerticalDividerKey = "duo_folded_vertical_divider"
    static let flatHorizontalDividerKey = "duo_flat_horizontal_divider"
    static let foldedHorizontalDividerKey = "duo_folded_horizontal_divider"

    /// Resolves flat vs. folded posture from iOS 27's reserved division region and hinge state with hysteresis.
    static func resolvedPosture(currentlyFolded: Bool,
                                hingeStatus: NBDuoHingeStatus,
                                angleRadians: CGFloat?,
                                divisionActive: Bool) -> DuoFoldPosture {
        if hingeStatus == .closed {
            return currentlyFolded ? .folded : .flat
        }
        if divisionActive {
            return .folded
        }

        let angleDegrees: CGFloat?
        if let radians = angleRadians, radians.isFinite, radians > 0 {
            angleDegrees = radians * 180.0 / .pi
        } else {
            angleDegrees = nil
        }

        if let degrees = angleDegrees {
            if hingeStatus == .fullyOpen && degrees > enterFoldedAngleDegrees {
                return .flat
            }
            if currentlyFolded {
                return degrees >= exitFoldedAngleDegrees ? .flat : .folded
            }
            return degrees <= enterFoldedAngleDegrees ? .folded : .flat
        }

        return hingeStatus == .partiallyOpen ? .folded : .flat
    }

    /// Infers the fold crease axis from the reserved division region rect, with a container-aspect fallback.
    static func axis(for divisionFrame: CGRect?,
                     containerSize: CGSize,
                     hasHinge: Bool) -> DuoFoldAxis {
        if let frame = divisionFrame,
           !frame.isNull, !frame.isInfinite,
           (frame.width > 0 || frame.height > 0) {
            return frame.height >= frame.width ? .vertical : .horizontal
        }
        guard hasHinge, containerSize.width > 0, containerSize.height > 0 else {
            return .none
        }
        return containerSize.width >= containerSize.height ? .vertical : .horizontal
    }

    /// Returns whether a vertical fold crease actually bisects a detail view's usable safe area.
    static func verticalCreaseOffset(containerWidth: CGFloat,
                                     safeAreaMinX: CGFloat,
                                     safeAreaWidth: CGFloat,
                                     creaseFrame: CGRect?) -> CGFloat? {
        let minPos = minimumVerticalPaneWidth
        let maxPos = safeAreaWidth - minimumVerticalPaneWidth
        guard maxPos >= minPos else { return nil }

        let creaseX: CGFloat
        if let crease = creaseFrame, !crease.isNull, !crease.isInfinite {
            creaseX = crease.midX
        } else {
            creaseX = containerWidth * foldedDefaultRatio
        }

        let offset = round(creaseX - safeAreaMinX)
        guard offset >= minPos && offset <= maxPos else { return nil }
        return offset
    }

    /// Returns whether a horizontal fold crease actually bisects a detail view vertically.
    static func horizontalCreaseBottomOffset(containerHeight: CGFloat,
                                             creaseFrame: CGRect?) -> CGFloat? {
        let minPos = minimumHorizontalBottomHeight
        let maxPos = containerHeight - minimumHorizontalTopHeight
        guard maxPos >= minPos else { return nil }

        let creaseY: CGFloat
        if let crease = creaseFrame, !crease.isNull, !crease.isInfinite {
            creaseY = crease.midY
        } else {
            creaseY = containerHeight * foldedDefaultRatio
        }

        let offset = round(containerHeight - creaseY)
        guard offset >= minPos && offset <= maxPos else { return nil }
        return offset
    }

    /// Active UserDefaults key for the Feeds sidebar column on expanded Duo.
    static func feedsWidthKey(isBookFolded: Bool) -> String {
        isBookFolded ? foldedFeedsWidthKey : flatFeedsWidthKey
    }

    /// Active UserDefaults key for the vertical Story Titles | Story Detail divider on expanded Duo.
    static func verticalDividerKey(containerWidth: CGFloat,
                                   safeAreaMinX: CGFloat,
                                   safeAreaWidth: CGFloat,
                                   isBookFolded: Bool,
                                   creaseFrame: CGRect?) -> String {
        let effective = isBookFolded &&
            verticalCreaseOffset(containerWidth: containerWidth,
                                 safeAreaMinX: safeAreaMinX,
                                 safeAreaWidth: safeAreaWidth,
                                 creaseFrame: creaseFrame) != nil
        return effective ? foldedVerticalDividerKey : flatVerticalDividerKey
    }

    /// Active UserDefaults key for the horizontal Top/Bottom divider on expanded Duo.
    static func horizontalDividerKey(containerHeight: CGFloat,
                                     isTabletopFolded: Bool,
                                     creaseFrame: CGRect?) -> String {
        let effective = isTabletopFolded &&
            horizontalCreaseBottomOffset(containerHeight: containerHeight,
                                         creaseFrame: creaseFrame) != nil
        return effective ? foldedHorizontalDividerKey : flatHorizontalDividerKey
    }

    /// Computes the target Feeds sidebar column width for SplitViewController.swift on expanded Duo.
    static func feedsSidebarWidth(containerWidth: CGFloat,
                                  primaryOnLeft: Bool,
                                  isBookFolded: Bool,
                                  creaseFrame: CGRect?,
                                  minimumWidth: CGFloat,
                                  maximumWidth: CGFloat,
                                  defaults: UserDefaults = .standard) -> CGFloat {
        guard containerWidth > 0, maximumWidth >= minimumWidth else {
            return max(minimumWidth, 320)
        }

        let key = feedsWidthKey(isBookFolded: isBookFolded)
        let saved = CGFloat(defaults.float(forKey: key))
        let requested: CGFloat
        if saved > 0 {
            requested = saved
        } else if isBookFolded {
            if let crease = creaseFrame, !crease.isNull, !crease.isInfinite,
               crease.midX > 0, crease.midX < containerWidth {
                requested = round(primaryOnLeft ? crease.midX : (containerWidth - crease.midX))
            } else {
                requested = round(containerWidth * foldedDefaultRatio)
            }
        } else {
            requested = round(containerWidth * flatDefaultRatio)
        }

        return min(max(requested, minimumWidth), maximumWidth)
    }

    /// Computes the vertical divider leading offset (relative to safeAreaLayoutGuide.leading) on expanded Duo.
    static func verticalDividerPosition(containerWidth: CGFloat,
                                        safeAreaMinX: CGFloat,
                                        safeAreaWidth: CGFloat,
                                        isBookFolded: Bool,
                                        creaseFrame: CGRect?,
                                        defaults: UserDefaults = .standard) -> CGFloat {
        let usableWidth = safeAreaWidth > 0 ? safeAreaWidth : containerWidth
        guard usableWidth > 0 else { return 400 }

        let minPos = minimumVerticalPaneWidth
        let maxPos = max(minPos, usableWidth - minimumVerticalPaneWidth)
        let creaseOffset = verticalCreaseOffset(containerWidth: containerWidth,
                                                safeAreaMinX: safeAreaMinX,
                                                safeAreaWidth: usableWidth,
                                                creaseFrame: creaseFrame)
        let effectiveBook = isBookFolded && creaseOffset != nil
        let key = effectiveBook ? foldedVerticalDividerKey : flatVerticalDividerKey
        let saved = CGFloat(defaults.float(forKey: key))

        let requested: CGFloat
        if saved > 0 {
            requested = saved
        } else if effectiveBook, let creaseOffset {
            requested = creaseOffset
        } else {
            requested = round(usableWidth * flatDefaultRatio)
        }

        return min(max(requested, minPos), maxPos)
    }

    /// Computes the horizontal divider bottom constraint constant for Top/Bottom layouts on expanded Duo.
    static func horizontalDividerPosition(containerHeight: CGFloat,
                                          isTitlesOnTop: Bool,
                                          isTabletopFolded: Bool,
                                          creaseFrame: CGRect?,
                                          defaults: UserDefaults = .standard) -> CGFloat {
        guard containerHeight > 0 else { return 200 }

        let minPos = minimumHorizontalBottomHeight
        let maxPos = max(minPos, containerHeight - minimumHorizontalTopHeight)
        let creaseOffset = horizontalCreaseBottomOffset(containerHeight: containerHeight,
                                                        creaseFrame: creaseFrame)
        let effectiveTabletop = isTabletopFolded && creaseOffset != nil
        let key = effectiveTabletop ? foldedHorizontalDividerKey : flatHorizontalDividerKey
        let saved = CGFloat(defaults.float(forKey: key))

        let requested: CGFloat
        if saved > 0 {
            requested = saved
        } else if effectiveTabletop, let creaseOffset {
            requested = creaseOffset
        } else {
            // DuoFoldLayout.swift gives story titles 40% and story detail 60% when flat.
            let bottomRatio = isTitlesOnTop ? (1.0 - flatDefaultRatio) : flatDefaultRatio
            requested = round(containerHeight * bottomRatio)
        }

        return min(max(requested, minPos), maxPos)
    }
}

/// Observes UIHingeInteraction and UIView.ReservedRegion(.division) on a host view and notifies on posture changes.
@MainActor
final class DuoFoldPostureObserver {
    private(set) var state = DuoFoldState()
    private weak var observedView: UIView?
    private var hingeInteraction: UIInteraction?
    private var hasHingeAvailable = false
    private var latestHingeStatus: NBDuoHingeStatus = .unknown
    private var latestAngleRadians: CGFloat? = nil
    private var hasResolvedInitialState = false
    private var onChange: ((DuoFoldState, Bool) -> Void)?

    func attach(to view: UIView, onChange: @escaping (DuoFoldState, Bool) -> Void) {
        self.onChange = onChange
        if observedView !== view {
            if let oldView = observedView, let oldInteraction = hingeInteraction {
                oldView.removeInteraction(oldInteraction)
            }
            observedView = view
            hingeInteraction = Utilities.installHingeInteraction(on: view) { [weak self] status, angleRadians, available in
                if Thread.isMainThread {
                    MainActor.assumeIsolated {
                        self?.handleHingeUpdate(status: status, angleRadians: angleRadians, available: available)
                    }
                } else {
                    DispatchQueue.main.async {
                        self?.handleHingeUpdate(status: status, angleRadians: angleRadians, available: available)
                    }
                }
            }
        }
        refresh(in: view, allowAnimation: false)
    }

    /// Queries the division reserved region during layout so UIKit automatically re-invokes layoutSubviews on fold changes.
    func refresh(in view: UIView, allowAnimation: Bool = true) {
        var regionFrame = CGRect.null
        var regionActive: ObjCBool = false
        let hasRegion = Utilities.divisionReservedRegion(in: view, frame: &regionFrame, isActive: &regionActive)
        let creaseFrame: CGRect? = hasRegion ? regionFrame : nil

        applyUpdate(creaseFrame: creaseFrame,
                    divisionActive: hasRegion && regionActive.boolValue,
                    containerSize: view.bounds.size,
                    allowAnimation: allowAnimation)
    }

    private func handleHingeUpdate(status: NBDuoHingeStatus, angleRadians: CGFloat, available: Bool) {
        hasHingeAvailable = available
        latestHingeStatus = available ? status : .unknown
        latestAngleRadians = available && angleRadians.isFinite && angleRadians > 0 ? angleRadians : nil
        guard let view = observedView else { return }
        refresh(in: view, allowAnimation: true)
    }

    private func applyUpdate(creaseFrame: CGRect?,
                             divisionActive: Bool,
                             containerSize: CGSize,
                             allowAnimation: Bool) {
        let nextPosture = DuoFoldLayout.resolvedPosture(
            currentlyFolded: state.posture == .folded,
            hingeStatus: latestHingeStatus,
            angleRadians: latestAngleRadians,
            divisionActive: divisionActive
        )
        let nextAxis = DuoFoldLayout.axis(
            for: creaseFrame,
            containerSize: containerSize,
            hasHinge: hasHingeAvailable || creaseFrame != nil
        )
        let degrees: CGFloat? = latestAngleRadians.map { $0 * 180.0 / .pi }
        let next = DuoFoldState(
            posture: nextPosture,
            axis: nextAxis,
            creaseFrame: creaseFrame,
            angleDegrees: degrees,
            hingeStatus: latestHingeStatus,
            divisionActive: divisionActive
        )

        let postureOrGeometryChanged = next.posture != state.posture ||
            next.axis != state.axis ||
            !Self.approxEqual(next.creaseFrame, state.creaseFrame)
        let shouldAnimate = allowAnimation && hasResolvedInitialState &&
            (next.posture != state.posture || next.axis != state.axis)

        state = next
        if containerSize.width > 0 && containerSize.height > 0 {
            hasResolvedInitialState = true
        }
        if postureOrGeometryChanged {
            onChange?(next, shouldAnimate)
        }
    }

    private static func approxEqual(_ lhs: CGRect?, _ rhs: CGRect?) -> Bool {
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
