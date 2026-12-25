import UIKit

/// IntelligenceFilterCalloutView.swift presents a non-blocking Liquid Ink Stamp (with a live count chip,
/// animated per-filter emblem, expanding dot ink ripple, and micro-sparkle motes) when switching
/// intelligence filters on iPhone, iPad, and Mac Catalyst, and renders semantically tinted compact bar icons.
@objcMembers final class IntelligenceFilterCalloutView: UIView {
    struct Palette {
        let accent: UIColor
        let ink: UIColor
        let badgeFill: UIColor
        let countFill: UIColor
        let rippleFill: UIColor
        let highlightBorder: UIColor
        let unreadInactiveRing: UIColor
        let isDark: Bool
    }

    private static var hostKey: UInt8 = 0
    private static let holdDuration: TimeInterval = 1.15
    private static let pillHeight: CGFloat = 36
    private static let edgeMargin: CGFloat = 10
    private static let verticalGapAboveAnchor: CGFloat = 13
    private static let stemDotSize: CGFloat = 5.5
    private static let stemDotGap: CGFloat = 4.5

    private let rippleHost = UIView()
    private let stampAnchor = UIView()
    private let pillView = UIView()
    private let badgeView = UIView()
    private let emblemHost = UIView()
    private let titleClipView = UIView()
    private let titleLabel = UILabel()
    private let countChip = UIView()
    private let countLabel = UILabel()
    private let stemDot = UIView()
    private let highlightLayer = CALayer()
    #if !targetEnvironment(macCatalyst)
    private let hapticGenerator = UISelectionFeedbackGenerator()
    #endif

    private(set) var currentSegment: Int = -1
    private(set) var displayedTitle: String = ""
    private(set) var displayedCount: String?
    private var dismissGeneration: Int = 0
    private var dismissWorkItem: DispatchWorkItem?
    private var isShowing = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        isAccessibilityElement = false
        accessibilityElementsHidden = true
        accessibilityIdentifier = "intelligence-filter-callout"
        clipsToBounds = false
        backgroundColor = .clear
        isHidden = true

        rippleHost.isUserInteractionEnabled = false
        rippleHost.clipsToBounds = false
        addSubview(rippleHost)

        stampAnchor.isUserInteractionEnabled = false
        stampAnchor.clipsToBounds = false
        addSubview(stampAnchor)

        pillView.isUserInteractionEnabled = false
        pillView.layer.cornerRadius = 12
        pillView.layer.cornerCurve = .continuous
        pillView.layer.shadowColor = UIColor.black.cgColor
        pillView.layer.shadowOffset = CGSize(width: 0, height: 6)
        pillView.layer.shadowRadius = 12
        pillView.layer.shadowOpacity = 0.24
        stampAnchor.addSubview(pillView)

        highlightLayer.cornerRadius = 12
        highlightLayer.cornerCurve = .continuous
        highlightLayer.borderWidth = 0.75
        highlightLayer.backgroundColor = UIColor.clear.cgColor
        pillView.layer.addSublayer(highlightLayer)

        badgeView.isUserInteractionEnabled = false
        badgeView.layer.cornerRadius = 7
        badgeView.layer.cornerCurve = .continuous
        badgeView.clipsToBounds = false
        pillView.addSubview(badgeView)

        emblemHost.isUserInteractionEnabled = false
        emblemHost.clipsToBounds = false
        badgeView.addSubview(emblemHost)

        titleClipView.isUserInteractionEnabled = false
        titleClipView.clipsToBounds = true
        pillView.addSubview(titleClipView)

        titleLabel.font = UIFont.systemFont(ofSize: 13, weight: .semibold)
        titleLabel.lineBreakMode = .byTruncatingTail
        titleLabel.adjustsFontSizeToFitWidth = true
        titleLabel.minimumScaleFactor = 0.84
        titleClipView.addSubview(titleLabel)

        countChip.isUserInteractionEnabled = false
        countChip.layer.cornerCurve = .continuous
        pillView.addSubview(countChip)

        countLabel.font = UIFont.monospacedDigitSystemFont(ofSize: 10.5, weight: .bold)
        countLabel.textAlignment = .center
        countChip.addSubview(countLabel)

        stemDot.isUserInteractionEnabled = false
        stemDot.layer.cornerRadius = Self.stemDotSize / 2
        stampAnchor.addSubview(stemDot)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    // MARK: - Theme Palette (light / sepia / medium dark / black OLED)

    static func palette(forSegment segment: Int, theme: String? = nil) -> Palette {
        let resolved = theme ?? ThemeManager.shared.effectiveTheme ?? ThemeStyleLight
        switch resolved {
        case ThemeStyleDark:
            let accent = color(forSegment: segment, all: 0xBABCC3, unread: 0xF2C057, focus: 0x7BD98D, saved: 0x74B2F2)
            return Palette(
                accent: accent,
                ink: hex(0x0B0C0B),
                badgeFill: UIColor.black.withAlphaComponent(0.15),
                countFill: UIColor.black.withAlphaComponent(0.16),
                rippleFill: accent.withAlphaComponent(0.24),
                highlightBorder: UIColor.white.withAlphaComponent(0.32),
                unreadInactiveRing: hex(0xC5C2B6),
                isDark: true
            )
        case ThemeStyleMedium:
            let accent = color(forSegment: segment, all: 0xB0B2B9, unread: 0xEAB64A, focus: 0x74CF85, saved: 0x6CA9EA)
            return Palette(
                accent: accent,
                ink: hex(0x0E100F),
                badgeFill: UIColor.black.withAlphaComponent(0.14),
                countFill: UIColor.black.withAlphaComponent(0.15),
                rippleFill: accent.withAlphaComponent(0.22),
                highlightBorder: UIColor.white.withAlphaComponent(0.28),
                unreadInactiveRing: hex(0xB8B5A8),
                isDark: true
            )
        case ThemeStyleSepia:
            let accent = color(forSegment: segment, all: 0x766B5E, unread: 0xB87E1A, focus: 0x459553, saved: 0x326CAE)
            return Palette(
                accent: accent,
                ink: .white,
                badgeFill: UIColor.white.withAlphaComponent(0.21),
                countFill: UIColor.white.withAlphaComponent(0.22),
                rippleFill: accent.withAlphaComponent(0.18),
                highlightBorder: UIColor.white.withAlphaComponent(0.30),
                unreadInactiveRing: hex(0x8A7C6A),
                isDark: false
            )
        default:
            let accent = color(forSegment: segment, all: 0x686C63, unread: 0xBA8016, focus: 0x429450, saved: 0x2B66A8)
            return Palette(
                accent: accent,
                ink: .white,
                badgeFill: UIColor.white.withAlphaComponent(0.20),
                countFill: UIColor.white.withAlphaComponent(0.22),
                rippleFill: accent.withAlphaComponent(0.16),
                highlightBorder: UIColor.white.withAlphaComponent(0.32),
                unreadInactiveRing: hex(0x807D72),
                isDark: false
            )
        }
    }

    private static func color(forSegment segment: Int, all: Int, unread: Int, focus: Int, saved: Int) -> UIColor {
        switch segment {
        case 0: return hex(all)
        case 1: return hex(unread)
        case 2: return hex(focus)
        default: return hex(saved)
        }
    }

    private static func hex(_ value: Int) -> UIColor {
        UIColor(
            red: CGFloat((value >> 16) & 0xFF) / 255.0,
            green: CGFloat((value >> 8) & 0xFF) / 255.0,
            blue: CGFloat(value & 0xFF) / 255.0,
            alpha: 1.0
        )
    }

    // MARK: - Semantically Tinted Compact Toolbar Icons

    /// Pure Liquid Glass selection tint for Duo's vertical feed toolbar (All, Unread, Focus, Saved).
    /// Avoids solid colored or muddy dark-gray fills while keeping a clear translucent glass pill in all 4 themes.
    @objc(verticalToolbarSelectionTint)
    static func verticalToolbarSelectionTint() -> UIColor {
        verticalToolbarSelectionTint(theme: nil)
    }

    static func verticalToolbarSelectionTint(theme: String?) -> UIColor {
        let resolved = theme ?? ThemeManager.shared.effectiveTheme ?? ThemeStyleLight
        switch resolved {
        case ThemeStyleDark:
            return UIColor.white.withAlphaComponent(0.22)
        case ThemeStyleMedium:
            return UIColor.white.withAlphaComponent(0.22)
        case ThemeStyleSepia:
            return hex(0x3C3226).withAlphaComponent(0.12)
        default:
            return UIColor.black.withAlphaComponent(0.10)
        }
    }

    private static var verticalToolbarIconCache: [String: UIImage] = [:]

    /// Draws Duo's vertical intelligence toolbar icons with `.alwaysOriginal` so the translucent
    /// Liquid Glass selection tint never washes out All, Unread, Focus, or Saved.
    /// Cached by segment, selection, theme, and size so layout passes reuse the same UIImage instance.
    @objc(verticalToolbarIconForSegment:selected:size:)
    static func verticalToolbarIcon(forSegment index: Int, selected: Bool, size: CGFloat) -> UIImage? {
        verticalToolbarIcon(forSegment: index, selected: selected, size: size, theme: nil)
    }

    static func verticalToolbarIcon(forSegment index: Int, selected: Bool, size: CGFloat, theme: String?) -> UIImage? {
        let resolved = theme ?? ThemeManager.shared.effectiveTheme ?? ThemeStyleLight
        let cacheKey = "\(index)-\(selected ? 1 : 0)-\(resolved)-\(Int(round(size * 10)))"
        if let cached = verticalToolbarIconCache[cacheKey] {
            return cached
        }
        let image: UIImage?
        if index == 0 {
            let iconColor: UIColor
            switch resolved {
            case ThemeStyleDark, ThemeStyleMedium:
                iconColor = selected ? .white : hex(0xAEAFAF)
            case ThemeStyleSepia:
                iconColor = selected ? hex(0x3C3226) : hex(0x8B7B6B)
            default:
                iconColor = selected ? hex(0x1F211E) : hex(0x8F918B)
            }
            image = UIImage(systemName: "tray.full")?.withTintColor(iconColor, renderingMode: .alwaysOriginal)
        } else {
            let iconColor = palette(forSegment: index, theme: resolved).accent
            image = drawSemanticIcon(forSegment: index, color: iconColor, size: size)
        }
        if let image {
            verticalToolbarIconCache[cacheKey] = image
        }
        return image
    }

    /// IntelligenceFilterCalloutView.swift draws vector filter icons with `.alwaysOriginal` so iOS 26/27
    /// Liquid Glass and Mac Catalyst keep distinct Unread, Focus, and Saved tints.
    @objc(toolbarIconForSegment:active:size:)
    static func toolbarIcon(forSegment index: Int, active: Bool, size: CGFloat) -> UIImage? {
        let palette = palette(forSegment: index)
        let color = (index == 1 && !active) ? palette.unreadInactiveRing : palette.accent
        return drawSemanticIcon(forSegment: index, color: color, size: size)
    }

    private static func drawSemanticIcon(forSegment index: Int, color: UIColor, size: CGFloat) -> UIImage? {
        guard index >= 1 && index <= 3 else { return nil }
        let format = UIGraphicsImageRendererFormat.default()
        format.opaque = false
        let canvas = CGSize(width: size, height: size)
        let renderer = UIGraphicsImageRenderer(size: canvas, format: format)
        let image = renderer.image { ctx in
            let cg = ctx.cgContext
            switch index {
            case 1:
                // Hollow ring matching NewsBlur's modern unread indicator.
                let lineWidth = max(2.0, size * 0.165)
                let inset = (size - size * 0.72) / 2.0 + lineWidth / 2.0
                let rect = CGRect(origin: .zero, size: canvas).insetBy(dx: inset, dy: inset)
                cg.setStrokeColor(color.cgColor)
                cg.setLineWidth(lineWidth)
                cg.strokeEllipse(in: rect)
            case 2:
                // Concentric bullseye matching indicator-focus.svg.
                let ringWidth = max(1.6, size * 0.155)
                let ringRect = CGRect(origin: .zero, size: canvas).insetBy(dx: ringWidth / 2.0, dy: ringWidth / 2.0)
                cg.setStrokeColor(color.cgColor)
                cg.setLineWidth(ringWidth)
                cg.strokeEllipse(in: ringRect)
                let coreDiameter = size * 0.44
                let coreRect = CGRect(
                    x: (size - coreDiameter) / 2.0,
                    y: (size - coreDiameter) / 2.0,
                    width: coreDiameter,
                    height: coreDiameter
                )
                cg.setFillColor(color.cgColor)
                cg.fillEllipse(in: coreRect)
            case 3:
                // Filled clock face with transparent cut-out hands at 12:25 matching ic_saved.
                let circleInset = size * 0.08
                let circleRect = CGRect(origin: .zero, size: canvas).insetBy(dx: circleInset, dy: circleInset)
                cg.setFillColor(color.cgColor)
                cg.fillEllipse(in: circleRect)
                cg.setBlendMode(.clear)
                cg.setStrokeColor(UIColor.clear.cgColor)
                cg.setLineWidth(max(1.25, size * 0.105))
                cg.setLineCap(.round)
                cg.setLineJoin(.round)
                let center = CGPoint(x: size * 0.5, y: size * 0.5)
                cg.move(to: CGPoint(x: center.x, y: center.y - size * 0.22))
                cg.addLine(to: center)
                cg.addLine(to: CGPoint(x: center.x + size * 0.16, y: center.y + size * 0.16))
                cg.strokePath()
            default:
                break
            }
        }
        return image.withRenderingMode(.alwaysOriginal)
    }

    // MARK: - Presentation API

    @objc(presentSegment:previousSegment:title:countText:inView:anchorControl:toolbar:)
    static func present(
        segment index: Int,
        previousSegment: Int,
        title: String,
        countText: String?,
        in hostView: UIView?,
        anchorControl: UISegmentedControl?,
        toolbar: UIView?
    ) {
        guard let hostView, hostView.window != nil else { return }
        // IntelligenceFilterCalloutView.swift skips unattached headless test fixtures that have no toolbar window.
        guard anchorControl?.window != nil || toolbar?.window != nil else { return }
        let callout = sharedView(in: hostView)
        callout.frame = hostView.bounds
        callout.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        hostView.bringSubviewToFront(callout)
        callout.show(
            segment: index,
            previousSegment: previousSegment,
            title: title,
            countText: countText,
            anchorControl: anchorControl,
            toolbar: toolbar
        )
    }

    @objc(existingInView:)
    static func existing(in hostView: UIView?) -> IntelligenceFilterCalloutView? {
        guard let hostView else { return nil }
        return objc_getAssociatedObject(hostView, &hostKey) as? IntelligenceFilterCalloutView
    }

    @objc(dismissInView:)
    static func dismiss(in hostView: UIView?) {
        existing(in: hostView)?.hideImmediately()
    }

    private static func sharedView(in hostView: UIView) -> IntelligenceFilterCalloutView {
        if let existing = objc_getAssociatedObject(hostView, &hostKey) as? IntelligenceFilterCalloutView {
            if existing.superview !== hostView { hostView.addSubview(existing) }
            return existing
        }
        let view = IntelligenceFilterCalloutView(frame: hostView.bounds)
        hostView.addSubview(view)
        objc_setAssociatedObject(hostView, &hostKey, view, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        return view
    }

    private func show(
        segment index: Int,
        previousSegment: Int,
        title: String,
        countText: String?,
        anchorControl: UISegmentedControl?,
        toolbar: UIView?
    ) {
        dismissWorkItem?.cancel()
        dismissGeneration += 1
        let generation = dismissGeneration

        let wasVisible = isShowing && !isHidden
        let direction: CGFloat = index >= previousSegment ? 1 : -1
        let reduceMotion = ReaderMotion.reduceMotion
        let palette = Self.palette(forSegment: index)

        currentSegment = index
        displayedTitle = title
        let trimmedCount = countText?.trimmingCharacters(in: .whitespacesAndNewlines)
        displayedCount = (trimmedCount?.isEmpty == false) ? trimmedCount : nil
        accessibilityValue = displayedCount.map { "\(title) (\($0))" } ?? title

        #if !targetEnvironment(macCatalyst)
        hapticGenerator.selectionChanged()
        #endif

        if UIAccessibility.isVoiceOverRunning {
            let announcement = displayedCount.map { "\(title), \($0)" } ?? title
            UIAccessibility.post(notification: .announcement, argument: announcement)
        }

        // Compute anchor geometry relative to host bounds.
        let hostBounds = bounds
        let (targetX, targetY, pillBottomY, hasControlAnchor) = resolveAnchorGeometry(
            segment: index,
            anchorControl: anchorControl,
            toolbar: toolbar,
            hostBounds: hostBounds
        )

        // Update label & count chip contents before measuring.
        titleLabel.text = title
        titleLabel.textColor = palette.ink

        let hasCount = displayedCount != nil
        countChip.isHidden = !hasCount
        countLabel.text = displayedCount
        countLabel.textColor = palette.ink
        countChip.backgroundColor = palette.countFill
        badgeView.backgroundColor = palette.badgeFill
        highlightLayer.borderColor = palette.highlightBorder.cgColor
        pillView.layer.shadowOpacity = palette.isDark ? 0.48 : 0.24

        let badgeSize: CGFloat = 22
        let leftPad: CGFloat = 8
        let rightPad: CGFloat = hasCount ? 8 : 13
        let gap: CGFloat = 7
        let countChipHeight: CGFloat = 20
        let countSize: CGSize
        if hasCount {
            let textW = ceil(countLabel.sizeThatFits(CGSize(width: 140, height: countChipHeight)).width)
            countSize = CGSize(width: max(22, textW + 11), height: countChipHeight)
        } else {
            countSize = .zero
        }
        let naturalTitleW = ceil(titleLabel.sizeThatFits(CGSize(width: 260, height: 22)).width)
        let chromeW = leftPad + badgeSize + gap + rightPad + (hasCount ? gap + countSize.width : 0)
        let maxPillW = max(120, hostBounds.width - Self.edgeMargin * 2)
        let titleW = min(naturalTitleW, max(48, maxPillW - chromeW))
        let pillW = min(maxPillW, chromeW + titleW)

        let idealLeft = targetX - pillW / 2.0
        let clampedLeft = max(Self.edgeMargin, min(hostBounds.width - Self.edgeMargin - pillW, idealLeft))
        let anchorHeight = Self.pillHeight + (hasControlAnchor ? Self.stemDotGap + Self.stemDotSize : 0)
        let targetAnchorFrame = CGRect(
            x: clampedLeft,
            y: max(safeAreaInsets.top + 8, pillBottomY - Self.pillHeight),
            width: pillW,
            height: anchorHeight
        )
        let stemCenterX = max(14, min(pillW - 14, targetX - clampedLeft))
        let isRTL = effectiveUserInterfaceLayoutDirection == .rightToLeft

        let applyInternalLayout = {
            self.pillView.frame = CGRect(x: 0, y: 0, width: pillW, height: Self.pillHeight)
            self.highlightLayer.frame = self.pillView.bounds
            self.pillView.layer.shadowPath = UIBezierPath(roundedRect: self.pillView.bounds, cornerRadius: 12).cgPath
            if isRTL {
                var cursor = pillW - leftPad
                cursor -= badgeSize
                self.badgeView.frame = CGRect(x: cursor, y: (Self.pillHeight - badgeSize) / 2.0, width: badgeSize, height: badgeSize)
                cursor -= gap + titleW
                self.titleClipView.frame = CGRect(x: cursor, y: (Self.pillHeight - 20) / 2.0, width: titleW, height: 20)
                self.titleLabel.frame = self.titleClipView.bounds
                if hasCount {
                    cursor -= gap + countSize.width
                    self.countChip.frame = CGRect(x: cursor, y: (Self.pillHeight - countSize.height) / 2.0, width: countSize.width, height: countSize.height)
                    self.countChip.layer.cornerRadius = countSize.height / 2.0
                    self.countLabel.frame = self.countChip.bounds
                }
            } else {
                var cursor = leftPad
                self.badgeView.frame = CGRect(x: cursor, y: (Self.pillHeight - badgeSize) / 2.0, width: badgeSize, height: badgeSize)
                cursor += badgeSize + gap
                self.titleClipView.frame = CGRect(x: cursor, y: (Self.pillHeight - 20) / 2.0, width: titleW, height: 20)
                self.titleLabel.frame = self.titleClipView.bounds
                if hasCount {
                    cursor += titleW + gap
                    self.countChip.frame = CGRect(x: cursor, y: (Self.pillHeight - countSize.height) / 2.0, width: countSize.width, height: countSize.height)
                    self.countChip.layer.cornerRadius = countSize.height / 2.0
                    self.countLabel.frame = self.countChip.bounds
                }
            }
            self.emblemHost.frame = CGRect(x: 3.5, y: 3.5, width: 15, height: 15)
            self.stemDot.isHidden = !hasControlAnchor
            self.stemDot.frame = CGRect(
                x: stemCenterX - Self.stemDotSize / 2.0,
                y: Self.pillHeight + Self.stemDotGap,
                width: Self.stemDotSize,
                height: Self.stemDotSize
            )
        }

        rippleHost.frame = hostBounds
        stampAnchor.layer.removeAnimation(forKey: "stampExit")
        isHidden = false
        isShowing = true

        // Rebuild and animate the bespoke emblem vector inside the badge.
        rebuildEmblem(segment: index, palette: palette, animate: !reduceMotion)

        if reduceMotion {
            stampAnchor.layer.removeAllAnimations()
            stampAnchor.transform = .identity
            stampAnchor.frame = targetAnchorFrame
            pillView.backgroundColor = palette.accent
            stemDot.backgroundColor = palette.accent
            applyInternalLayout()
            if !wasVisible {
                stampAnchor.alpha = 0
                UIView.animate(withDuration: 0.16, delay: 0, options: [.curveEaseOut, .allowUserInteraction]) {
                    self.stampAnchor.alpha = 1
                }
            } else {
                stampAnchor.alpha = 1
            }
        } else {
            if hasControlAnchor {
                spawnInkRipple(at: CGPoint(x: targetX, y: targetY), palette: palette)
            }
            if wasVisible {
                // Morph the active stamp horizontally along a parabolic arc hop.
                stampAnchor.alpha = 1
                UIView.animate(
                    withDuration: 0.28,
                    delay: 0,
                    usingSpringWithDamping: 0.74,
                    initialSpringVelocity: 0.4,
                    options: [.beginFromCurrentState, .allowUserInteraction]
                ) {
                    self.stampAnchor.frame = targetAnchorFrame
                    self.pillView.backgroundColor = palette.accent
                    self.stemDot.backgroundColor = palette.accent
                    applyInternalLayout()
                }
                animateStampArcHop()
                animateTitleSlide(direction: isRTL ? -direction : direction)
            } else {
                stampAnchor.frame = targetAnchorFrame
                pillView.backgroundColor = palette.accent
                stemDot.backgroundColor = palette.accent
                applyInternalLayout()
                stampAnchor.alpha = 0
                UIView.animate(withDuration: 0.16, delay: 0, options: [.curveEaseOut, .beginFromCurrentState, .allowUserInteraction]) {
                    self.stampAnchor.alpha = 1
                }
                animateStampSquashHop()
            }
            if index == 2 || index == 3 {
                spawnSparkleMotes(pillWidth: pillW, color: palette.accent)
            }
        }

        let work = DispatchWorkItem { [weak self] in
            self?.dismissIfCurrent(generation: generation)
        }
        dismissWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.holdDuration, execute: work)
    }

    private func resolveAnchorGeometry(
        segment index: Int,
        anchorControl: UISegmentedControl?,
        toolbar: UIView?,
        hostBounds: CGRect
    ) -> (targetX: CGFloat, targetY: CGFloat, pillBottomY: CGFloat, hasControlAnchor: Bool) {
        if let control = anchorControl,
           control.window != nil,
           !control.isHidden,
           control.numberOfSegments > 0,
           control.bounds.width > 1 {
            let controlFrame = control.convert(control.bounds, to: self)
            let count = control.numberOfSegments
            let clampedIndex = max(0, min(count - 1, index))
            var widths = (0..<count).map { control.widthForSegment(at: $0) }
            let specifiedSum = widths.reduce(0, +)
            let zeroCount = widths.filter { $0 <= 0 }.count
            if zeroCount > 0 {
                let fallback = max(1, (controlFrame.width - specifiedSum) / CGFloat(zeroCount))
                widths = widths.map { $0 > 0 ? $0 : fallback }
            }
            let total = max(1, widths.reduce(0, +))
            let scale = controlFrame.width / total
            let isRTL = control.effectiveUserInterfaceLayoutDirection == .rightToLeft
            let visualIndex = isRTL ? (count - 1 - clampedIndex) : clampedIndex
            let leading: CGFloat = (0..<visualIndex).reduce(0) { sum, i in
                let sourceIndex = isRTL ? (count - 1 - i) : i
                return sum + widths[sourceIndex] * scale
            }
            let segWidth = widths[clampedIndex] * scale
            let targetX = controlFrame.minX + leading + segWidth / 2.0
            let targetY = controlFrame.midY
            let pillBottomY = controlFrame.minY - Self.verticalGapAboveAnchor
            return (targetX, targetY, pillBottomY, true)
        }

        if let toolbar, toolbar.window != nil, !toolbar.isHidden, toolbar.bounds.height > 1 {
            let barFrame = toolbar.convert(toolbar.bounds, to: self)
            return (barFrame.midX, barFrame.midY, barFrame.minY - Self.verticalGapAboveAnchor, false)
        }

        let bottomY = hostBounds.height - safeAreaInsets.bottom - 72
        return (hostBounds.midX, bottomY + 24, bottomY, false)
    }

    // MARK: - Kinetic Animations

    private func animateStampSquashHop() {
        stampAnchor.layer.removeAnimation(forKey: "stampHop")
        let anim = CAKeyframeAnimation(keyPath: "transform")
        anim.values = [
            CATransform3DScale(CATransform3DMakeTranslation(0, 16, 0), 0.80, 1.16, 1),
            CATransform3DScale(CATransform3DMakeTranslation(0, -6, 0), 1.05, 0.94, 1),
            CATransform3DScale(CATransform3DMakeTranslation(0, 1, 0), 0.985, 1.015, 1),
            CATransform3DIdentity
        ]
        anim.keyTimes = [0, 0.42, 0.74, 1.0]
        anim.timingFunctions = [
            CAMediaTimingFunction(controlPoints: 0.22, 1.0, 0.36, 1.0),
            CAMediaTimingFunction(name: .easeInEaseOut),
            CAMediaTimingFunction(name: .easeOut)
        ]
        anim.duration = 0.41
        stampAnchor.layer.add(anim, forKey: "stampHop")
    }

    private func animateStampArcHop() {
        stampAnchor.layer.removeAnimation(forKey: "stampHop")
        let anim = CAKeyframeAnimation(keyPath: "transform")
        anim.values = [
            CATransform3DScale(CATransform3DIdentity, 0.95, 1.05, 1),
            CATransform3DScale(CATransform3DMakeTranslation(0, -8, 0), 1.04, 0.96, 1),
            CATransform3DIdentity
        ]
        anim.keyTimes = [0, 0.45, 1.0]
        anim.timingFunctions = [
            CAMediaTimingFunction(controlPoints: 0.22, 1.0, 0.36, 1.0),
            CAMediaTimingFunction(name: .easeOut)
        ]
        anim.duration = 0.31
        stampAnchor.layer.add(anim, forKey: "stampHop")
    }

    private func animateTitleSlide(direction: CGFloat) {
        titleLabel.layer.removeAnimation(forKey: "titleSlide")
        let slide = CABasicAnimation(keyPath: "transform.translation.x")
        slide.fromValue = direction * 11
        slide.toValue = 0
        slide.isAdditive = true
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0.15
        fade.toValue = 1
        let group = CAAnimationGroup()
        group.animations = [slide, fade]
        group.duration = 0.21
        group.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.3, 1.0)
        titleLabel.layer.add(group, forKey: "titleSlide")
    }

    private func spawnInkRipple(at center: CGPoint, palette: Palette) {
        let diameter: CGFloat = 38
        let layer = CAShapeLayer()
        layer.bounds = CGRect(x: 0, y: 0, width: diameter, height: diameter)
        layer.position = center
        layer.path = UIBezierPath(ovalIn: layer.bounds).cgPath
        layer.fillColor = palette.rippleFill.cgColor
        layer.strokeColor = palette.accent.cgColor
        layer.lineWidth = 2.0
        layer.opacity = 0
        rippleHost.layer.addSublayer(layer)

        let scale = CABasicAnimation(keyPath: "transform.scale")
        scale.fromValue = 0.42
        scale.toValue = 2.10
        let opacity = CAKeyframeAnimation(keyPath: "opacity")
        opacity.values = [0.80, 0.26, 0.0]
        opacity.keyTimes = [0, 0.68, 1.0]
        let group = CAAnimationGroup()
        group.animations = [scale, opacity]
        group.duration = 0.48
        group.timingFunction = CAMediaTimingFunction(controlPoints: 0.16, 0.88, 0.32, 1.0)
        group.isRemovedOnCompletion = true

        CATransaction.begin()
        CATransaction.setCompletionBlock { [weak layer] in layer?.removeFromSuperlayer() }
        layer.add(group, forKey: "inkRipple")
        CATransaction.commit()
    }

    private func spawnSparkleMotes(pillWidth: CGFloat, color: UIColor) {
        let specs: [(xFrac: CGFloat, size: CGFloat, dx: CGFloat, dy: CGFloat, dur: Double)] = [
            (0.16, 4.5, -11, -13, 0.44),
            (0.84, 3.5, 11, -12, 0.46),
            (0.52, 3.0, 2, -16, 0.42),
        ]
        for spec in specs {
            let mote = CALayer()
            mote.bounds = CGRect(x: 0, y: 0, width: spec.size, height: spec.size)
            mote.position = CGPoint(x: pillWidth * spec.xFrac, y: -1)
            mote.cornerRadius = spec.size / 2.0
            mote.backgroundColor = color.cgColor
            mote.opacity = 0
            stampAnchor.layer.addSublayer(mote)

            let move = CABasicAnimation(keyPath: "position")
            move.fromValue = NSValue(cgPoint: CGPoint(x: mote.position.x, y: 2))
            move.toValue = NSValue(cgPoint: CGPoint(x: mote.position.x + spec.dx, y: spec.dy))
            let scale = CABasicAnimation(keyPath: "transform.scale")
            scale.fromValue = 0.4
            scale.toValue = 1.05
            let opacity = CABasicAnimation(keyPath: "opacity")
            opacity.fromValue = 0.92
            opacity.toValue = 0.0
            let group = CAAnimationGroup()
            group.animations = [move, scale, opacity]
            group.duration = spec.dur
            group.timingFunction = CAMediaTimingFunction(controlPoints: 0.16, 0.88, 0.32, 1.0)

            CATransaction.begin()
            CATransaction.setCompletionBlock { [weak mote] in mote?.removeFromSuperlayer() }
            mote.add(group, forKey: "spark")
            CATransaction.commit()
        }
    }

    // MARK: - Bespoke Animated Emblems

    private func rebuildEmblem(segment index: Int, palette: Palette, animate: Bool) {
        emblemHost.layer.sublayers?.forEach { $0.removeFromSuperlayer() }
        let s: CGFloat = 15
        let bounds = CGRect(x: 0, y: 0, width: s, height: s)
        let ink = palette.ink.cgColor

        switch index {
        case 0:
            // Globe with spring tilt.
            let container = CALayer()
            container.frame = bounds
            let globe = CAShapeLayer()
            globe.frame = bounds
            let path = UIBezierPath(ovalIn: bounds.insetBy(dx: 1.4, dy: 1.4))
            path.append(UIBezierPath(ovalIn: CGRect(x: s * 0.31, y: 1.4, width: s * 0.38, height: s - 2.8)))
            path.move(to: CGPoint(x: 1.8, y: s * 0.38))
            path.addLine(to: CGPoint(x: s - 1.8, y: s * 0.38))
            path.move(to: CGPoint(x: 1.8, y: s * 0.62))
            path.addLine(to: CGPoint(x: s - 1.8, y: s * 0.62))
            globe.path = path.cgPath
            globe.fillColor = UIColor.clear.cgColor
            globe.strokeColor = ink
            globe.lineWidth = 1.25
            container.addSublayer(globe)
            emblemHost.layer.addSublayer(container)

            if animate {
                let rot = CAKeyframeAnimation(keyPath: "transform.rotation.z")
                rot.values = [-0.56, 0.11, 0.0]
                rot.keyTimes = [0, 0.62, 1.0]
                let sc = CAKeyframeAnimation(keyPath: "transform.scale")
                sc.values = [0.72, 1.12, 1.0]
                sc.keyTimes = [0, 0.62, 1.0]
                let group = CAAnimationGroup()
                group.animations = [rot, sc]
                group.duration = 0.42
                group.timingFunction = CAMediaTimingFunction(controlPoints: 0.24, 1.28, 0.42, 1.0)
                container.add(group, forKey: "emblemAll")
            }

        case 1:
            // Hollow unread ring with radial stroke sweep.
            let ringRect = bounds.insetBy(dx: 2.3, dy: 2.3)
            let center = CGPoint(x: s / 2.0, y: s / 2.0)
            let ringPath = UIBezierPath(
                arcCenter: center,
                radius: ringRect.width / 2.0,
                startAngle: -.pi / 2.0,
                endAngle: .pi * 1.5,
                clockwise: true
            ).cgPath
            let track = CAShapeLayer()
            track.frame = bounds
            track.path = ringPath
            track.fillColor = UIColor.clear.cgColor
            track.strokeColor = palette.ink.withAlphaComponent(0.26).cgColor
            track.lineWidth = 2.4
            emblemHost.layer.addSublayer(track)

            let stroke = CAShapeLayer()
            stroke.frame = bounds
            stroke.path = ringPath
            stroke.fillColor = UIColor.clear.cgColor
            stroke.strokeColor = ink
            stroke.lineWidth = 2.4
            stroke.lineCap = .round
            emblemHost.layer.addSublayer(stroke)

            if animate {
                let draw = CABasicAnimation(keyPath: "strokeEnd")
                draw.fromValue = 0.0
                draw.toValue = 1.0
                let sc = CAKeyframeAnimation(keyPath: "transform.scale")
                sc.values = [0.80, 1.10, 1.0]
                sc.keyTimes = [0, 0.65, 1.0]
                let group = CAAnimationGroup()
                group.animations = [draw, sc]
                group.duration = 0.43
                group.timingFunction = CAMediaTimingFunction(controlPoints: 0.22, 1.18, 0.36, 1.0)
                stroke.add(group, forKey: "emblemUnread")
            }

        case 2:
            // Focus bullseye + expanding sonar ripple.
            if animate {
                let sonar = CAShapeLayer()
                sonar.frame = bounds
                sonar.path = UIBezierPath(ovalIn: bounds.insetBy(dx: 0.5, dy: 0.5)).cgPath
                sonar.fillColor = UIColor.clear.cgColor
                sonar.strokeColor = ink
                sonar.lineWidth = 1.4
                sonar.opacity = 0
                emblemHost.layer.addSublayer(sonar)

                let sc = CABasicAnimation(keyPath: "transform.scale")
                sc.fromValue = 0.78
                sc.toValue = 1.95
                let op = CABasicAnimation(keyPath: "opacity")
                op.fromValue = 0.72
                op.toValue = 0.0
                let group = CAAnimationGroup()
                group.animations = [sc, op]
                group.duration = 0.54
                group.timingFunction = CAMediaTimingFunction(controlPoints: 0.16, 0.88, 0.32, 1.0)
                CATransaction.begin()
                CATransaction.setCompletionBlock { [weak sonar] in sonar?.removeFromSuperlayer() }
                sonar.add(group, forKey: "emblemSonar")
                CATransaction.commit()
            }

            let outer = CAShapeLayer()
            outer.frame = bounds
            outer.path = UIBezierPath(ovalIn: bounds.insetBy(dx: 1.2, dy: 1.2)).cgPath
            outer.fillColor = UIColor.clear.cgColor
            outer.strokeColor = ink
            outer.lineWidth = 2.0
            emblemHost.layer.addSublayer(outer)

            let core = CAShapeLayer()
            core.frame = bounds
            core.path = UIBezierPath(ovalIn: bounds.insetBy(dx: 4.3, dy: 4.3)).cgPath
            core.fillColor = ink
            emblemHost.layer.addSublayer(core)

            if animate {
                let pop = CAKeyframeAnimation(keyPath: "transform.scale")
                pop.values = [0.25, 1.28, 1.0]
                pop.keyTimes = [0, 0.55, 1.0]
                pop.duration = 0.39
                pop.timingFunction = CAMediaTimingFunction(controlPoints: 0.22, 1.35, 0.4, 1.0)
                core.add(pop, forKey: "emblemFocus")
            }

        default:
            // Saved clock face with ticking hands.
            let face = CAShapeLayer()
            face.frame = bounds
            face.path = UIBezierPath(ovalIn: bounds.insetBy(dx: 1.0, dy: 1.0)).cgPath
            face.fillColor = ink
            emblemHost.layer.addSublayer(face)

            let hands = CAShapeLayer()
            hands.frame = bounds
            let center = CGPoint(x: s / 2.0, y: s / 2.0)
            let hp = UIBezierPath()
            hp.move(to: CGPoint(x: center.x, y: center.y - 3.6))
            hp.addLine(to: center)
            hp.addLine(to: CGPoint(x: center.x + 2.5, y: center.y + 2.5))
            hands.path = hp.cgPath
            hands.fillColor = UIColor.clear.cgColor
            hands.strokeColor = palette.accent.cgColor
            hands.lineWidth = 1.55
            hands.lineCap = .round
            hands.lineJoin = .round
            emblemHost.layer.addSublayer(hands)

            if animate {
                let tick = CAKeyframeAnimation(keyPath: "transform.rotation.z")
                tick.values = [-0.84, 0.18, -0.05, 0.0]
                tick.keyTimes = [0, 0.58, 0.82, 1.0]
                tick.duration = 0.44
                tick.timingFunction = CAMediaTimingFunction(controlPoints: 0.22, 1.32, 0.42, 1.0)
                hands.add(tick, forKey: "emblemClock")
            }
        }
    }

    // MARK: - Dismissal

    private func dismissIfCurrent(generation: Int) {
        guard generation == dismissGeneration, isShowing else { return }
        isShowing = false
        let reduceMotion = ReaderMotion.reduceMotion
        let duration = reduceMotion ? 0.16 : 0.24
        UIView.animate(
            withDuration: duration,
            delay: 0,
            options: [.curveEaseIn, .beginFromCurrentState, .allowUserInteraction]
        ) {
            self.stampAnchor.alpha = 0
            if !reduceMotion {
                self.stampAnchor.transform = CGAffineTransform(translationX: 0, y: -10).scaledBy(x: 0.92, y: 0.92)
            }
        } completion: { _ in
            guard generation == self.dismissGeneration else { return }
            self.isHidden = true
            self.stampAnchor.transform = .identity
            self.stampAnchor.alpha = 1
        }
    }

    private func hideImmediately() {
        dismissWorkItem?.cancel()
        dismissGeneration += 1
        isShowing = false
        stampAnchor.layer.removeAllAnimations()
        stampAnchor.transform = .identity
        stampAnchor.alpha = 0
        isHidden = true
    }
}
