//
//  DividerView.swift
//  NewsBlur
//
//  Created by David Sinclair on 2026-01-27.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit
#if targetEnvironment(macCatalyst)
import AppKit
#endif

/// A split-pane divider with a Crabigator-style capsule drag handle that stays hidden over the clean
/// 1pt line at rest, fades in on tap/hover/drag inside a knocked-out background margin, highlights warm
/// orange while dragging, supports double-tap reset, and fades back out after 2 seconds of idle.
class DividerView: UIView, UIPointerInteractionDelegate {

#if targetEnvironment(macCatalyst)
    private var cursorPushed = false
#endif

    /// Backdrop tint preset matching the two adjacent panes across all four NewsBlur themes.
    enum BackdropStyle: Equatable {
        /// Story titles (leading/top) beside story detail (trailing/bottom).
        case storySplit
        /// Story detail (top) above story titles (bottom).
        case storySplitReversed
        /// Feeds sidebar (leading) beside story titles/detail (trailing).
        case feedsSidebar
        /// Story titles/detail (leading) beside feeds sidebar (trailing, e.g. RTL).
        case feedsSidebarReversed
    }

    /// Generous touch target centered on the handle plus a slim full-line tap strip (matches CrabigatorApp.swift).
    private let hitThickness: CGFloat = 44
    private let hitLength: CGFloat = 88
    private let lineHitThickness: CGFloat = 16
    private let lineHitEndInset: CGFloat = 44

    /// Handle dimensions: 5x44 resting, smoothly thickening to 6x44 when pressed/dragged.
    private let restingThickness: CGFloat = 5
    private let activeThickness: CGFloat = 6
    private let handleLength: CGFloat = 44
    /// Lateral clearance and divider-line gap knocked out around the capsule pill when visible.
    private let backdropLateralPadding: CGFloat = 3
    private let backdropLineGap: CGFloat = 4

    /// Split-tinted capsule behind the pill that breaks the divider line with a clean margin
    /// and matches each adjacent pane's exact theme ground without a visible halo seam.
    private let handleBackdrop = UIView()
    private let leadingBackdropHalf = UIView()
    private let trailingBackdropHalf = UIView()

    /// The grab handle pill view centered on the divider.
    private let grabHandle = UIView()

    private let feedbackGenerator = UIImpactFeedbackGenerator(style: .light)
    private var singleTapGesture: UITapGestureRecognizer?
    private var doubleTapGesture: UITapGestureRecognizer?
    private var hideHandleWorkItem: DispatchWorkItem?

    /// Whether the capsule handle & knocked-out margin are currently visible (hidden at rest, revealed on demand).
    private(set) var isHandleVisible = false

    /// Auto-hide delay after a tap or completed drag (matches CrabigatorApp.swift's 2-second timeout).
    var handleAutoHideDelay: TimeInterval = 2.0

    /// Controls the two-tone backdrop tint so the gap blends invisibly into both adjacent panes.
    var backdropStyle: BackdropStyle = .storySplit {
        didSet {
            guard backdropStyle != oldValue else { return }
            updateTheme()
        }
    }

    /// Invoked when the user double-taps the drag handle to reset the split to its default width.
    var onDoubleTapReset: (() -> Void)? {
        didSet {
            doubleTapGesture?.isEnabled = (onDoubleTapReset != nil)
        }
    }

    /// Whether to draw the separator line. Defaults to `true`.
    /// Set to `false` when the system already provides a column separator (e.g., UISplitViewController).
    var showsLine = true {
        didSet {
            guard showsLine != oldValue else { return }
            setNeedsLayout()
            setNeedsDisplay()
        }
    }

    /// Offset for the grab handle position. Positive shifts right (vertical) or down (horizontal).
    var handleOffset: CGFloat = 0 {
        didSet {
            guard handleOffset != oldValue else { return }
            setNeedsLayout()
        }
    }

    /// Whether the grab handle is pressed or actively being dragged.
    var isHighlighted = false {
        didSet {
            guard isHighlighted != oldValue else { return }
            if isHighlighted {
                hideHandleWorkItem?.cancel()
                hideHandleWorkItem = nil
                setHandleVisible(true, animated: true)
                feedbackGenerator.prepare()
                feedbackGenerator.impactOccurred(intensity: 0.6)
            } else {
                scheduleHandleAutoHide()
            }
            let duration: TimeInterval = ReaderMotion.reduceMotion ? 0 : 0.18
            UIView.animate(
                withDuration: duration,
                delay: 0,
                usingSpringWithDamping: 0.78,
                initialSpringVelocity: 0.2,
                options: [.beginFromCurrentState, .allowUserInteraction]
            ) {
                self.updateHandleGeometry()
                self.grabHandle.backgroundColor = self.isHighlighted ? self.grabHandleActiveColor : self.grabHandleColor
            }
        }
    }

    private var dividerLineColor: UIColor {
        return ThemeManager.color(fromRGB: [0xE5E4DF, 0xD4C8B8, 0x3E3E3E, 0x262626])
    }

    private var storyListBackdropColor: UIColor {
        return ThemeManager.shared.storyListBackgroundColor
    }

    private var storyDetailBackdropColor: UIColor {
        return ThemeManager.color(fromRGB: [0xFFFFFF, 0xF3E2CB, 0x222222, 0x000000])
    }

    private var feedsSidebarBackdropColor: UIColor {
        #if targetEnvironment(macCatalyst)
        return .clear
        #else
        return FeedListLayout.siteBackgroundColor
        #endif
    }

    private var backdropColors: (leading: UIColor, trailing: UIColor) {
        switch backdropStyle {
        case .storySplit:
            return (storyListBackdropColor, storyDetailBackdropColor)
        case .storySplitReversed:
            return (storyDetailBackdropColor, storyListBackdropColor)
        case .feedsSidebar:
            return (feedsSidebarBackdropColor, storyListBackdropColor)
        case .feedsSidebarReversed:
            return (storyListBackdropColor, feedsSidebarBackdropColor)
        }
    }

    private var grabHandleColor: UIColor {
        return ThemeManager.color(fromRGB: [0xB8B7B2, 0xB3A592, 0x808080, 0x6A6A6A])
    }

    private var grabHandleActiveColor: UIColor {
        return ThemeManager.color(fromRGB: [0xE8822A, 0xD47420, 0xF0923E, 0xF0923E])
    }

    override func awakeFromNib() {
        super.awakeFromNib()
        commonInit()
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        commonInit()
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        commonInit()
    }

    private func commonInit() {
        isUserInteractionEnabled = true
        clipsToBounds = false
        setupGrabHandle()
        updateTheme()

        let singleTap = UITapGestureRecognizer(target: self, action: #selector(handleSingleTap(_:)))
        singleTap.numberOfTapsRequired = 1
        singleTap.cancelsTouchesInView = false
        addGestureRecognizer(singleTap)
        singleTapGesture = singleTap

        let doubleTap = UITapGestureRecognizer(target: self, action: #selector(handleDoubleTap(_:)))
        doubleTap.numberOfTapsRequired = 2
        doubleTap.isEnabled = (onDoubleTapReset != nil)
        addGestureRecognizer(doubleTap)
        doubleTapGesture = doubleTap

#if targetEnvironment(macCatalyst)
        // Use AppKit cursors on Mac for the exact system feel.
        let hover = UIHoverGestureRecognizer(target: self, action: #selector(handleHover(_:)))
        addGestureRecognizer(hover)
#else
        addInteraction(UIPointerInteraction(delegate: self))
#endif
    }

    override func willMove(toWindow newWindow: UIWindow?) {
        super.willMove(toWindow: newWindow)
        if newWindow == nil {
            hideHandleImmediately()
        }
    }

    override var isHidden: Bool {
        didSet {
            if isHidden {
                hideHandleImmediately()
            }
        }
    }

    private func setupGrabHandle() {
        handleBackdrop.alpha = 0.0
        handleBackdrop.isUserInteractionEnabled = false
        handleBackdrop.clipsToBounds = true
        handleBackdrop.accessibilityIdentifier = "divider-handle-backdrop"
        leadingBackdropHalf.isUserInteractionEnabled = false
        trailingBackdropHalf.isUserInteractionEnabled = false
        handleBackdrop.addSubview(leadingBackdropHalf)
        handleBackdrop.addSubview(trailingBackdropHalf)
        addSubview(handleBackdrop)

        grabHandle.alpha = 0.0
        grabHandle.isUserInteractionEnabled = false
        grabHandle.accessibilityIdentifier = "divider-grab-handle"
        addSubview(grabHandle)
    }

    /// Reveals the drag handle and resets the 2-second auto-hide timer (used on divider tap/request).
    func revealHandleTemporarily() {
        setHandleVisible(true, animated: true)
        scheduleHandleAutoHide()
    }

    private func hideHandleImmediately() {
        hideHandleWorkItem?.cancel()
        hideHandleWorkItem = nil
        setHandleVisible(false, animated: false)
    }

    private func setHandleVisible(_ visible: Bool, animated: Bool) {
        isHandleVisible = visible
        let targetAlpha: CGFloat = visible ? 1.0 : 0.0
        let duration: TimeInterval = (animated && !ReaderMotion.reduceMotion && UIView.areAnimationsEnabled) ? 0.15 : 0
        let apply = {
            self.handleBackdrop.alpha = targetAlpha
            self.grabHandle.alpha = targetAlpha
        }
        if duration > 0 {
            UIView.animate(withDuration: duration, delay: 0, options: [.beginFromCurrentState, .curveEaseOut, .allowUserInteraction], animations: apply)
        } else {
            apply()
        }
    }

    private func scheduleHandleAutoHide() {
        hideHandleWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self, !self.isHighlighted else { return }
            self.setHandleVisible(false, animated: true)
        }
        hideHandleWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + handleAutoHideDelay, execute: item)
    }

    @objc private func handleSingleTap(_ gesture: UITapGestureRecognizer) {
        guard gesture.state == .ended else { return }
        revealHandleTemporarily()
    }

    @objc private func handleDoubleTap(_ gesture: UITapGestureRecognizer) {
        guard gesture.state == .ended else { return }
        feedbackGenerator.impactOccurred(intensity: 0.75)
        isHighlighted = false
        revealHandleTemporarily()
        onDoubleTapReset?()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        updateHandleGeometry()
        bringSubviewToFront(handleBackdrop)
        bringSubviewToFront(grabHandle)
        setNeedsDisplay()
    }

    private func updateHandleGeometry() {
        let isVerticalDivider = bounds.height >= bounds.width
        let thickness = isHighlighted ? activeThickness : restingThickness
        let backdropThickness = thickness + backdropLateralPadding * 2
        let backdropLength = handleLength + backdropLineGap * 2

        // DividerView.swift centers both the knocked-out halo and pill directly over the 1pt border line
        // (x/y = 0.5 when showsLine is true, or bounds center when sitting over UISplitViewController's hairline).
        let center: CGPoint
        if isVerticalDivider {
            let centerX = (showsLine ? 0.5 : bounds.width / 2) + handleOffset
            center = CGPoint(x: centerX, y: bounds.height / 2)
            handleBackdrop.bounds = CGRect(x: 0, y: 0, width: backdropThickness, height: backdropLength)
            let halfWidth = backdropThickness / 2
            leadingBackdropHalf.frame = CGRect(x: 0, y: 0, width: halfWidth, height: backdropLength)
            trailingBackdropHalf.frame = CGRect(x: halfWidth, y: 0, width: backdropThickness - halfWidth, height: backdropLength)
            grabHandle.bounds = CGRect(x: 0, y: 0, width: thickness, height: handleLength)
        } else {
            let centerY = (showsLine ? 0.5 : bounds.height / 2) + handleOffset
            center = CGPoint(x: bounds.width / 2, y: centerY)
            handleBackdrop.bounds = CGRect(x: 0, y: 0, width: backdropLength, height: backdropThickness)
            let halfHeight = backdropThickness / 2
            leadingBackdropHalf.frame = CGRect(x: 0, y: 0, width: backdropLength, height: halfHeight)
            trailingBackdropHalf.frame = CGRect(x: 0, y: halfHeight, width: backdropLength, height: backdropThickness - halfHeight)
            grabHandle.bounds = CGRect(x: 0, y: 0, width: handleLength, height: thickness)
        }

        handleBackdrop.center = center
        handleBackdrop.layer.cornerRadius = backdropThickness / 2

        grabHandle.center = center
        grabHandle.layer.cornerRadius = thickness / 2
    }

    override func draw(_ rect: CGRect) {
        super.draw(rect)

        guard showsLine else { return }

        let isVerticalDivider = bounds.height >= bounds.width
        let path = UIBezierPath()
        path.lineWidth = 1.0

        // DividerView.swift draws the continuous 1pt hairline; handleBackdrop cleanly knocks out the
        // margin around the pill while the handle is revealed and closes the line seamlessly when hidden.
        if isVerticalDivider {
            let x = 0.5
            path.move(to: CGPoint(x: x, y: bounds.minY))
            path.addLine(to: CGPoint(x: x, y: bounds.maxY))
        } else {
            let y = 0.5
            path.move(to: CGPoint(x: bounds.minX, y: y))
            path.addLine(to: CGPoint(x: bounds.maxX, y: y))
        }

        dividerLineColor.setStroke()
        path.stroke()
    }

    @objc func updateTheme() {
        let lineColor = dividerLineColor
        for view in subviews where view !== grabHandle && view !== handleBackdrop {
            view.backgroundColor = lineColor
        }
        let colors = backdropColors
        handleBackdrop.backgroundColor = .clear
        leadingBackdropHalf.backgroundColor = colors.leading
        trailingBackdropHalf.backgroundColor = colors.trailing
        grabHandle.backgroundColor = isHighlighted ? grabHandleActiveColor : grabHandleColor
        setNeedsDisplay()
    }

    override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        updateTheme()
    }

    // MARK: - Expanded touch area

    override func point(inside point: CGPoint, with event: UIEvent?) -> Bool {
        // Don't expand hit area when divider is hidden off-screen.
        if let superview, !superview.bounds.intersects(frame) {
            return super.point(inside: point, with: event)
        }

        // Generous 44x88 target at the handle center plus a slim 16pt full-line tap/drag strip
        // (inset from ends so edge chrome controls stay untouched, matching CrabigatorApp.swift).
        let isVerticalDivider = bounds.height >= bounds.width
        let center = grabHandle.center
        let handleHitRect: CGRect
        let lineHitRect: CGRect
        if isVerticalDivider {
            handleHitRect = CGRect(
                x: center.x - hitThickness / 2,
                y: center.y - hitLength / 2,
                width: hitThickness,
                height: hitLength
            )
            let insetTop = min(lineHitEndInset, bounds.height / 4)
            lineHitRect = CGRect(
                x: center.x - lineHitThickness / 2,
                y: bounds.minY + insetTop,
                width: lineHitThickness,
                height: max(0, bounds.height - insetTop * 2)
            )
        } else {
            handleHitRect = CGRect(
                x: center.x - hitLength / 2,
                y: center.y - hitThickness / 2,
                width: hitLength,
                height: hitThickness
            )
            let insetSide = min(lineHitEndInset, bounds.width / 4)
            lineHitRect = CGRect(
                x: bounds.minX + insetSide,
                y: center.y - lineHitThickness / 2,
                width: max(0, bounds.width - insetSide * 2),
                height: lineHitThickness
            )
        }
        return handleHitRect.contains(point) || lineHitRect.contains(point)
    }

    // MARK: - iPadOS pointer

#if !targetEnvironment(macCatalyst)

    func pointerInteraction(_ interaction: UIPointerInteraction,
                            regionFor request: UIPointerRegionRequest,
                            defaultRegion: UIPointerRegion) -> UIPointerRegion? {
        guard point(inside: request.location, with: nil) else { return nil }
        revealHandleTemporarily()

        let r: CGFloat = 0.5
        let rect = CGRect(x: request.location.x - r,
                          y: request.location.y - r,
                          width: r * 2,
                          height: r * 2)

        return UIPointerRegion(rect: rect, identifier: "divider" as NSString)
    }

    func pointerInteraction(_ interaction: UIPointerInteraction,
                            styleFor region: UIPointerRegion) -> UIPointerStyle? {
        let isVerticalDivider = bounds.height >= bounds.width

        let barThickness: CGFloat = 5
        let barLength: CGFloat = 32
        let cornerRadius: CGFloat = barThickness / 2

        let barRect: CGRect
        if isVerticalDivider {
            barRect = CGRect(x: 0,
                             y: 0,
                             width: barThickness,
                             height: barLength)
        } else {
            barRect = CGRect(x: 0,
                             y: 0,
                             width: barLength,
                             height: barThickness)
        }

        let shape = UIPointerShape.roundedRect(barRect, radius: cornerRadius)
        let axes: UIAxis = isVerticalDivider ? .vertical : .horizontal

        let style = UIPointerStyle(shape: shape, constrainedAxes: axes)

        if #available(iOS 15.0, *) {
            style.accessories = isVerticalDivider
            ? [.arrow(.left), .arrow(.right)]
            : [.arrow(.top), .arrow(.bottom)]
        }

        return style
    }

#endif

    // MARK: - Mac Catalyst cursor

#if targetEnvironment(macCatalyst)

    @objc private func handleHover(_ gr: UIHoverGestureRecognizer) {
        let isVerticalDivider = bounds.height >= bounds.width

        switch gr.state {
            case .began, .changed:
                hideHandleWorkItem?.cancel()
                hideHandleWorkItem = nil
                setHandleVisible(true, animated: true)
                if !cursorPushed {
                    cursorPushed = true
                    // Push so we can reliably restore on exit.
                    if #available(macCatalyst 18.0, *) {
                        (isVerticalDivider ? NSCursor.columnResize : NSCursor.rowResize).push()
                    } else {
                        NSCursor.crosshair.push()
                    }
                }
            default:
                if !isHighlighted {
                    scheduleHandleAutoHide()
                }
                if cursorPushed {
                    cursorPushed = false
                    NSCursor.pop()
                }
        }
    }

    deinit {
        if cursorPushed { NSCursor.pop() }
    }

#endif
}
