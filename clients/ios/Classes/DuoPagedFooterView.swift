//
//  DuoPagedFooterView.swift
//  NewsBlur
//
//  Kindle-style customizable left & right bottom footers, Matter-inspired fade-in page scrubber
//  with "< Page N" jump-back pill, and the Reading Footer picker pushed from FontSettingsViewController.m.
//

import UIKit

// MARK: - Theme Helper

private enum DuoPagedThemePalette {
    static var isDark: Bool {
        let theme = ThemeManager.shared?.effectiveTheme
        return theme == ThemeStyleMedium || theme == ThemeStyleDark
    }

    static var paperColor: UIColor {
        DuoPagedReaderPreferences.paperColor()
    }

    static var footerTextColor: UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia { return UIColor(hex: 0x8B7B6B) }
        if theme == ThemeStyleMedium { return UIColor(hex: 0xA8AAA8) }
        if theme == ThemeStyleDark { return UIColor(hex: 0x8E9094) }
        return UIColor(hex: 0x80848A)
    }

    static var hudSurfaceColor: UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia { return UIColor(hex: 0xF3E7D4).withAlphaComponent(0.95) }
        if theme == ThemeStyleMedium { return UIColor(hex: 0x262626).withAlphaComponent(0.94) }
        if theme == ThemeStyleDark { return UIColor(hex: 0x1C1C1E).withAlphaComponent(0.94) }
        return UIColor(hex: 0xFFFFFF).withAlphaComponent(0.95)
    }

    static var hudBorderColor: UIColor {
        isDark ? UIColor.white.withAlphaComponent(0.14) : UIColor.black.withAlphaComponent(0.10)
    }

    static var hudPrimaryTextColor: UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia { return UIColor(hex: 0x4A3C2C) }
        if theme == ThemeStyleMedium { return UIColor(hex: 0xE8EAE6) }
        if theme == ThemeStyleDark { return UIColor(hex: 0xF2F2F7) }
        return UIColor(hex: 0x22252A)
    }

    static var hudSecondaryTextColor: UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia { return UIColor(hex: 0x7A6958) }
        if theme == ThemeStyleMedium { return UIColor(hex: 0xB0B3B0) }
        if theme == ThemeStyleDark { return UIColor(hex: 0x989A9F) }
        return UIColor(hex: 0x6A6E75)
    }

    static var trackFillColor: UIColor {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia { return UIColor(hex: 0x8B6E4E) }
        if theme == ThemeStyleMedium { return UIColor(hex: 0x8CB8E8) }
        if theme == ThemeStyleDark { return UIColor(hex: 0x6BA4E8) }
        return UIColor(hex: 0x2F6FE4)
    }

    static var trackRemainingColor: UIColor {
        isDark ? UIColor.white.withAlphaComponent(0.18) : UIColor.black.withAlphaComponent(0.12)
    }
}

private extension UIColor {
    convenience init(hex: Int) {
        self.init(
            red: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )
    }
}

// MARK: - Procedural Full-Bleed Paper Grain / Texture Overlay

/// Renders a GPU-tiled tactile paper surface (`Cotton`, `Linen`, or `Watercolor`) across 100% of
/// the reading canvas for all four NewsBlur themes (Light, Sepia, Medium, Dark). Supports per-spread
/// phase offsets so the paper tooth stays physically glued to each page as it swipes, curls, or flips.
@objcMembers
final class DuoPaperTextureOverlayView: UIView {
    private static var tileCache: [String: UIImage] = [:]
    private static var heightfieldCache: [String: [Float]] = [:]
    private static let tilePixelSize = 512
    private static let tileScale: CGFloat = 2.5
    static let tilePointSize: CGFloat = CGFloat(tilePixelSize) / tileScale

    private let patternTileView = UIView()
    private var lastRenderedCacheKey: String?
    private(set) var phaseOffset: CGPoint = .zero

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        accessibilityElementsHidden = true
        isOpaque = false
        clipsToBounds = true
        backgroundColor = .clear

        patternTileView.isUserInteractionEnabled = false
        patternTileView.isOpaque = false
        patternTileView.backgroundColor = .clear
        addSubview(patternTileView)

        applyThemeAndIntensity()
    }

    required init?(coder: NSCoder) {
        fatalError("DuoPaperTextureOverlayView in DuoPagedFooterView.swift is constructed programmatically")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layoutPatternTileView()
    }

    /// Computes the deterministic seamless tile phase offset for a spread seed.
    static func phaseOffset(forSpreadSeed seed: Int) -> CGPoint {
        let span = tilePointSize
        let rawX = abs(seed &* 73 &+ 19)
        let rawY = abs(seed &* 137 &+ 41)
        let ox = CGFloat(rawX).truncatingRemainder(dividingBy: span)
        let oy = CGFloat(rawY).truncatingRemainder(dividingBy: span)
        return CGPoint(x: ox, y: oy)
    }

    /// Shifts the tiled paper sheet deterministically per spread so each turned page carries
    /// its own distinct section of the paper anchored 1:1 with the text.
    func setPhaseOffset(forSpreadSeed seed: Int) {
        updatePhaseOffset(Self.phaseOffset(forSpreadSeed: seed))
    }

    func updatePhaseOffset(_ offset: CGPoint) {
        let span = Self.tilePointSize
        var ox = offset.x.truncatingRemainder(dividingBy: span)
        var oy = offset.y.truncatingRemainder(dividingBy: span)
        if ox < 0 { ox += span }
        if oy < 0 { oy += span }
        let normalized = CGPoint(x: ox, y: oy)
        guard abs(normalized.x - phaseOffset.x) > 0.25 || abs(normalized.y - phaseOffset.y) > 0.25 else {
            return
        }
        phaseOffset = normalized
        layoutPatternTileView()
    }

    private func layoutPatternTileView() {
        let span = Self.tilePointSize
        // Oversize by one full tile width/height so shifting by -phaseOffset always covers 100% of bounds.
        patternTileView.frame = CGRect(
            x: -phaseOffset.x,
            y: -phaseOffset.y,
            width: bounds.width + span,
            height: bounds.height + span
        )
    }

    func applyThemeAndIntensity(defaults: UserDefaults = .standard) {
        let intensity = DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults)
        guard intensity > 0.001 else {
            alpha = 0
            isHidden = true
            return
        }

        let theme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
        let style = DuoPagedReaderPreferences.paperTextureStyle(defaults: defaults)
        let cacheKey = "\(style.rawValue):\(theme)"
        if lastRenderedCacheKey != cacheKey || patternTileView.backgroundColor == .clear {
            lastRenderedCacheKey = cacheKey
            let tile = Self.cachedTileImage(forStyle: style, theme: theme)
            patternTileView.backgroundColor = UIColor(patternImage: tile)
        }

        isHidden = false
        alpha = CGFloat(intensity) * Self.maxAlpha(forTheme: theme)
        layoutPatternTileView()
    }

    /// Draws the seamless paper texture tile into `cgContext` over `rect` anchored at `phaseOffset`
    /// so captured spread snapshots match `DuoPaperTextureOverlayView` pixel-for-pixel.
    static func drawPaperTexture(in cgContext: CGContext,
                                 rect: CGRect,
                                 phaseOffset: CGPoint = .zero,
                                 defaults: UserDefaults = .standard) {
        let intensity = DuoPagedReaderPreferences.paperTextureIntensity(defaults: defaults)
        guard intensity > 0.001, rect.width > 0, rect.height > 0 else { return }

        let theme = ThemeManager.shared?.effectiveTheme ?? ThemeStyleLight
        let style = DuoPagedReaderPreferences.paperTextureStyle(defaults: defaults)
        let tile = cachedTileImage(forStyle: style, theme: theme)
        let tileAlpha = CGFloat(intensity) * maxAlpha(forTheme: theme)
        let span = tilePointSize
        var ox = phaseOffset.x.truncatingRemainder(dividingBy: span)
        var oy = phaseOffset.y.truncatingRemainder(dividingBy: span)
        if ox < 0 { ox += span }
        if oy < 0 { oy += span }

        let needsPush = (UIGraphicsGetCurrentContext() !== cgContext)
        if needsPush {
            UIGraphicsPushContext(cgContext)
        }
        defer {
            if needsPush {
                UIGraphicsPopContext()
            }
        }

        cgContext.saveGState()
        cgContext.clip(to: rect)
        cgContext.setAlpha(tileAlpha)
        cgContext.translateBy(x: rect.minX - ox, y: rect.minY - oy)
        tile.drawAsPattern(in: CGRect(
            x: 0,
            y: 0,
            width: rect.width + span,
            height: rect.height + span
        ))
        cgContext.restoreGState()
    }

    /// Renders a lightweight opaque paper-colored + textured placeholder spread image
    /// used during the first ~16ms of an interactive curl/book-flip while WebKit commits the incoming spread.
    static func makePaperPlaceholderImage(size: CGSize,
                                          scale: CGFloat,
                                          phaseOffset: CGPoint = .zero,
                                          defaults: UserDefaults = .standard) -> UIImage {
        let format = UIGraphicsImageRendererFormat()
        format.scale = max(1, scale)
        format.opaque = true
        let renderer = UIGraphicsImageRenderer(size: size, format: format)
        let paper = DuoPagedReaderPreferences.paperColor()

        return renderer.image { ctx in
            let bounds = CGRect(origin: .zero, size: size)
            paper.setFill()
            ctx.fill(bounds)
            drawPaperTexture(in: ctx.cgContext, rect: bounds, phaseOffset: phaseOffset, defaults: defaults)
        }
    }

    /// Capped at ~42% of raw relief strength so 100% on the slider stays refined and legible on all 4 themes.
    private static func maxAlpha(forTheme theme: String) -> CGFloat {
        if theme == ThemeStyleSepia {
            return 0.18
        } else if theme == ThemeStyleMedium {
            return 0.16
        } else if theme == ThemeStyleDark {
            return 0.10
        } else {
            return 0.15
        }
    }

    private static func makePeriodicNoiseGrid(period: Int, seed: UInt64) -> [Float] {
        var s = seed
        var grid = [Float](repeating: 0, count: period * period)
        let scale: Float = 1.0 / Float(1 << 24)
        for i in 0..<grid.count {
            s ^= s >> 12
            s ^= s << 25
            s ^= s >> 27
            let val = (s &* 0x2545_F491_4F6C_DD1D) >> 40
            grid[i] = Float(val) * scale
        }
        return grid
    }

    @inline(__always)
    private static func samplePeriodic(_ grid: [Float], period: Int, u: Float, v: Float) -> Float {
        var uf = u - floorf(u)
        var vf = v - floorf(v)
        if uf < 0 { uf += 1 }
        if vf < 0 { vf += 1 }
        let x = uf * Float(period)
        let y = vf * Float(period)
        let x0 = Int(x) % period
        let y0 = Int(y) % period
        let x1 = (x0 + 1) % period
        let y1 = (y0 + 1) % period
        let fx = x - floorf(x)
        let fy = y - floorf(y)
        // Quintic C2 smoothstep eliminates all grid axis creases.
        let sx = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
        let sy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)
        let row0 = y0 * period
        let row1 = y1 * period
        let v00 = grid[row0 + x0]
        let v10 = grid[row0 + x1]
        let v01 = grid[row1 + x0]
        let v11 = grid[row1 + x1]
        let ix0 = v00 + (v10 - v00) * sx
        let ix1 = v01 + (v11 - v01) * sx
        return ix0 + (ix1 - ix0) * sy
    }

    /// Generates and caches a seamless toroidal heightfield for the chosen paper surface style.
    private static func heightfield(forStyle style: DuoPagedPaperTextureStyle) -> [Float] {
        if let existing = heightfieldCache[style.rawValue] {
            return existing
        }

        let n = tilePixelSize
        let count = n * n
        var height = [Float](repeating: 0, count: count)
        let invN: Float = 1.0 / Float(n)

        switch style {
        case .cotton:
            // Even, velvety matte cotton press (uniform micro-dimples, zero blotches or scratch lines).
            let g1 = makePeriodicNoiseGrid(period: 96, seed: 0xA076_1D64_78BD_642F)
            let g2 = makePeriodicNoiseGrid(period: 176, seed: 0xE703_7ED1_A0B4_28DB)
            let g3 = makePeriodicNoiseGrid(period: 256, seed: 0x8EBC_6AF0_9C88_C6E3)
            for y in 0..<n {
                let v = Float(y) * invN
                let row = y * n
                for x in 0..<n {
                    let u = Float(x) * invN
                    let d1 = samplePeriodic(g1, period: 96, u: u, v: v)
                    let d2 = samplePeriodic(g2, period: 176, u: u + 0.19, v: v + 0.37)
                    let d3 = samplePeriodic(g3, period: 256, u: u + 0.43, v: v + 0.11)
                    height[row + x] = d1 * 0.42 + d2 * 0.36 + d3 * 0.22
                }
            }

        case .linen:
            // Fine woven book-cloth / laid stationery paper with subtle organic thread slubs.
            let gWarpX = makePeriodicNoiseGrid(period: 24, seed: 0x1111_2222_3333_4445)
            let gWarpY = makePeriodicNoiseGrid(period: 24, seed: 0x5555_6666_7777_8889)
            let gSlubX = makePeriodicNoiseGrid(period: 128, seed: 0x9E37_79B9_7F4A_7C15)
            let gSlubY = makePeriodicNoiseGrid(period: 128, seed: 0x6A09_E667_F3BC_C909)
            let gTooth = makePeriodicNoiseGrid(period: 192, seed: 0xBB67_AE85_84CA_A73B)
            let twoPi: Float = Float.pi * 2.0
            let freq: Float = 96.0
            for y in 0..<n {
                let v = Float(y) * invN
                let row = y * n
                for x in 0..<n {
                    let u = Float(x) * invN
                    let jx = (samplePeriodic(gWarpX, period: 24, u: u, v: v) - 0.5) * 0.0045
                    let jy = (samplePeriodic(gWarpY, period: 24, u: u, v: v) - 0.5) * 0.0045
                    let slubH = 0.72 + 0.56 * samplePeriodic(gSlubX, period: 128, u: u * 0.25, v: v)
                    let slubV = 0.72 + 0.56 * samplePeriodic(gSlubY, period: 128, u: u, v: v * 0.25)
                    let wx = 0.5 + 0.5 * sinf((u + jx) * freq * twoPi)
                    let wy = 0.5 + 0.5 * sinf((v + jy) * freq * twoPi)
                    let weave = (wx * slubV + wy * slubH) * 0.38
                    let cross = sinf((u + jx) * freq * Float.pi) * sinf((v + jy) * freq * Float.pi)
                    let tooth = samplePeriodic(gTooth, period: 192, u: u, v: v)
                    let h = 0.5 + (weave - 0.38) * 0.95 + cross * 0.14 + (tooth - 0.5) * 0.28
                    height[row + x] = min(1.0, max(0.0, h))
                }
            }

        case .watercolor:
            // Cold-pressed Arches 300gsm watercolor paper: rounded felt dimples without dark blotches.
            let gWarpX = makePeriodicNoiseGrid(period: 32, seed: 0x1234_5678_9ABC_DEF1)
            let gWarpY = makePeriodicNoiseGrid(period: 32, seed: 0xFEDC_BA98_7654_3217)
            let gDimple = makePeriodicNoiseGrid(period: 52, seed: 0xA076_1D64_78BD_642F)
            let gMid = makePeriodicNoiseGrid(period: 104, seed: 0xE703_7ED1_A0B4_28DB)
            let gFine = makePeriodicNoiseGrid(period: 196, seed: 0x8EBC_6AF0_9C88_C6E3)
            for y in 0..<n {
                let v = Float(y) * invN
                let row = y * n
                for x in 0..<n {
                    let u = Float(x) * invN
                    let wx = (samplePeriodic(gWarpX, period: 32, u: u, v: v) - 0.5) * 0.014
                    let wy = (samplePeriodic(gWarpY, period: 32, u: u, v: v) - 0.5) * 0.014
                    let uw = u + wx
                    let vw = v + wy
                    let d1 = samplePeriodic(gDimple, period: 52, u: uw, v: vw)
                    let d2 = samplePeriodic(gMid, period: 104, u: uw + 0.17, v: vw + 0.31)
                    let d3 = samplePeriodic(gFine, period: 196, u: uw + 0.41, v: vw + 0.09)
                    let base = d1 * 0.50 + d2 * 0.32 + d3 * 0.18
                    height[row + x] = base * base * (3.0 - 2.0 * base)
                }
            }
        }

        heightfieldCache[style.rawValue] = height
        return height
    }

    /// Shades the selected paper surface for the active NewsBlur theme into a seamless
    /// 205x205pt (@2.5x = 512x512px) pattern tile.
    private static func cachedTileImage(forStyle style: DuoPagedPaperTextureStyle, theme: String) -> UIImage {
        let key = "\(style.rawValue):\(theme)"
        if let cached = tileCache[key] {
            return cached
        }

        let n = tilePixelSize
        let count = n * n
        let hBuf = heightfield(forStyle: style)

        var pixels = [UInt8](repeating: 0, count: count * 4)
        let isDark = (theme == ThemeStyleDark)
        let isMedium = (theme == ThemeStyleMedium)
        let isSepia = (theme == ThemeStyleSepia)

        for y in 0..<n {
            let row = y * n
            let ym = ((y - 1 + n) % n) * n
            let yp = ((y + 1) % n) * n
            for x in 0..<n {
                let xm = (x - 1 + n) % n
                let xp = (x + 1) % n
                let h = hBuf[row + x]
                let gx = hBuf[row + xp] - hBuf[row + xm]
                let gy = hBuf[yp + x] - hBuf[ym + x]
                let slope = -(gx * 0.52 + gy * 0.85)
                let valley = max(0.0, 0.56 - h)
                let ridge = max(0.0, h - 0.51)
                let idx = (row + x) * 4

                if isDark {
                    let lit = max(0.0, ridge * 1.15 + max(0.0, slope) * 1.45)
                    pixels[idx] = 206
                    pixels[idx + 1] = 202
                    pixels[idx + 2] = 194
                    pixels[idx + 3] = UInt8(min(255.0, lit * 215.0))
                } else if isMedium {
                    let tone = (h - 0.50) * 1.10 + slope * 1.50
                    if tone >= 0 {
                        pixels[idx] = 220
                        pixels[idx + 1] = 217
                        pixels[idx + 2] = 210
                        pixels[idx + 3] = UInt8(min(255.0, tone * 210.0))
                    } else {
                        pixels[idx] = 18
                        pixels[idx + 1] = 18
                        pixels[idx + 2] = 17
                        pixels[idx + 3] = UInt8(min(255.0, (-tone) * 235.0))
                    }
                } else if isSepia {
                    let tone = ridge * 0.80 + slope * 1.35 - valley * 1.15
                    if tone >= 0 {
                        pixels[idx] = 255
                        pixels[idx + 1] = 253
                        pixels[idx + 2] = 246
                        pixels[idx + 3] = UInt8(min(255.0, tone * 175.0))
                    } else {
                        pixels[idx] = 132
                        pixels[idx + 1] = 108
                        pixels[idx + 2] = 80
                        pixels[idx + 3] = UInt8(min(255.0, (-tone) * 235.0))
                    }
                } else {
                    let shadow = max(0.0, valley * 1.05 + max(0.0, -slope) * 1.35)
                    pixels[idx] = 118
                    pixels[idx + 1] = 114
                    pixels[idx + 2] = 106
                    pixels[idx + 3] = UInt8(min(255.0, shadow * 205.0))
                }
            }
        }

        let colorSpace = CGColorSpaceCreateDeviceRGB()
        let bitmapInfo = CGBitmapInfo(rawValue: CGImageAlphaInfo.last.rawValue)
        let image: UIImage
        if let provider = CGDataProvider(data: Data(pixels) as CFData),
           let cgImage = CGImage(
            width: n,
            height: n,
            bitsPerComponent: 8,
            bitsPerPixel: 32,
            bytesPerRow: n * 4,
            space: colorSpace,
            bitmapInfo: bitmapInfo,
            provider: provider,
            decode: nil,
            shouldInterpolate: true,
            intent: .defaultIntent
           ) {
            image = UIImage(cgImage: cgImage, scale: Self.tileScale, orientation: .up)
        } else {
            image = UIImage()
        }

        tileCache[key] = image
        return image
    }
}

// MARK: - Kindle-Style Left & Right Reading Footer

/// Displays independently customizable left and right reading progress footers beneath each 2-up column.
/// Tapping either side cycles its metric (like the native Kindle app); long-pressing opens a direct picker menu.
final class DuoPagedFooterBarView: UIView {
    var onCycleSide: ((DuoBookSide) -> Void)?
    var onSelectMetric: ((DuoBookSide, DuoPagedFooterMetric) -> Void)?
    var onToggleFooterEnabled: ((Bool) -> Void)?

    private let leftButton = UIButton(type: .custom)
    private let rightButton = UIButton(type: .custom)
    private var clockTimer: Timer?
    private var lastLeftContext: DuoPagedFooterContext?
    private var lastRightContext: DuoPagedFooterContext?

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        accessibilityIdentifier = "duo-paged-footer-bar"
        configureButton(leftButton, alignment: .left, side: .left, identifier: "duo-paged-footer-left")
        configureButton(rightButton, alignment: .right, side: .right, identifier: "duo-paged-footer-right")
        addSubview(leftButton)
        addSubview(rightButton)
        applyTheme()
    }

    required init?(coder: NSCoder) {
        fatalError("DuoPagedFooterBarView in DuoPagedFooterView.swift is constructed programmatically")
    }

    deinit {
        clockTimer?.invalidate()
    }

    private func configureButton(_ button: UIButton,
                                 alignment: UIControl.ContentHorizontalAlignment,
                                 side: DuoBookSide,
                                 identifier: String) {
        button.accessibilityIdentifier = identifier
        button.contentHorizontalAlignment = alignment
        button.titleLabel?.font = UIFont.monospacedDigitSystemFont(ofSize: 11.5, weight: .regular)
        button.titleLabel?.lineBreakMode = .byTruncatingTail
        button.titleLabel?.numberOfLines = 1
        button.tintColor = DuoPagedThemePalette.footerTextColor
        button.addTarget(self, action: side == .left ? #selector(handleTapLeft) : #selector(handleTapRight), for: .touchUpInside)
        let interaction = UIContextMenuInteraction(delegate: self)
        button.addInteraction(interaction)
    }

    /// Pass-through touches outside the left/right footer buttons so page turns work cleanly across the gap.
    override func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? {
        guard !isHidden, alpha > 0.05 else { return nil }
        // DuoPagedFooterView.swift yields touches inside the bottom Home Indicator safe area so
        // footer buttons (and their UIContextMenuInteraction) never intercept Home Bar swipes.
        if safeAreaInsets.bottom > 0 && point.y >= bounds.height - safeAreaInsets.bottom {
            return nil
        }
        for button in [leftButton, rightButton] {
            let f = button.frame
            guard !f.isEmpty else { continue }
            // Expand hit target upward and horizontally only — never downward past button.frame.maxY
            // into the bottom Home Indicator strip.
            let expanded = CGRect(x: f.minX - 8, y: f.minY - 8, width: f.width + 16, height: f.height + 8)
            if expanded.contains(point) {
                return button
            }
        }
        return nil
    }

    func applyGeometry(_ geometry: DuoPagedSpreadGeometry) {
        leftButton.frame = geometry.leftFooterFrame
        rightButton.frame = geometry.rightFooterFrame
    }

    func applyTheme() {
        let color = DuoPagedThemePalette.footerTextColor
        leftButton.setTitleColor(color, for: .normal)
        rightButton.setTitleColor(color, for: .normal)
        leftButton.tintColor = color
        rightButton.tintColor = color
    }

    func update(leftContext: DuoPagedFooterContext?,
                rightContext: DuoPagedFooterContext?,
                defaults: UserDefaults = .standard) {
        lastLeftContext = leftContext
        lastRightContext = rightContext

        let enabled = DuoPagedReaderPreferences.isFooterEnabled(defaults: defaults)
        isHidden = !enabled
        guard enabled else {
            stopClockTimer()
            return
        }

        let leftMetric = DuoPagedReaderPreferences.leftFooterMetric(defaults: defaults)
        let rightMetric = DuoPagedReaderPreferences.rightFooterMetric(defaults: defaults)
        let now = Date()

        let leftText = leftContext.map { DuoPagedFooterFormatter.text(for: leftMetric, context: $0, now: now) } ?? ""
        let rightText = rightContext.map { DuoPagedFooterFormatter.text(for: rightMetric, context: $0, now: now) } ?? ""

        // Update titles without implicit UIButton crossfade animations so page turns update instantaneously.
        UIView.performWithoutAnimation {
            if leftButton.title(for: .normal) != leftText {
                leftButton.setTitle(leftText, for: .normal)
                leftButton.layoutIfNeeded()
            }
            if rightButton.title(for: .normal) != rightText {
                rightButton.setTitle(rightText, for: .normal)
                rightButton.layoutIfNeeded()
            }
        }

        leftButton.accessibilityLabel = leftMetric == .off
            ? NBLocalization.text("Left footer hidden. Tap to show reading progress.")
            : "\(leftMetric.displayName): \(leftText)"
        rightButton.accessibilityLabel = rightMetric == .off
            ? NBLocalization.text("Right footer hidden. Tap to show reading progress.")
            : "\(rightMetric.displayName): \(rightText)"

        if leftMetric == .clock || rightMetric == .clock {
            startClockTimerIfNeeded()
        } else {
            stopClockTimer()
        }
    }

    private func startClockTimerIfNeeded() {
        guard clockTimer == nil else { return }
        clockTimer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in
            guard let self else { return }
            self.update(leftContext: self.lastLeftContext, rightContext: self.lastRightContext)
        }
    }

    private func stopClockTimer() {
        clockTimer?.invalidate()
        clockTimer = nil
    }

    private func pulse(_ button: UIButton) {
        UIView.animate(withDuration: 0.10, animations: {
            button.alpha = 0.4
        }) { _ in
            UIView.animate(withDuration: 0.16) {
                button.alpha = 1.0
            }
        }
    }

    @objc private func handleTapLeft() {
        pulse(leftButton)
        onCycleSide?(.left)
    }

    @objc private func handleTapRight() {
        pulse(rightButton)
        onCycleSide?(.right)
    }
}

extension DuoPagedFooterBarView: UIContextMenuInteractionDelegate {
    func contextMenuInteraction(_ interaction: UIContextMenuInteraction,
                                configurationForMenuAtLocation location: CGPoint) -> UIContextMenuConfiguration? {
        let side: DuoBookSide = (interaction.view === leftButton) ? .left : .right
        let title = side == .left ? NBLocalization.text("Left Footer") : NBLocalization.text("Right Footer")
        let selected = side == .left
            ? DuoPagedReaderPreferences.leftFooterMetric()
            : DuoPagedReaderPreferences.rightFooterMetric()

        return UIContextMenuConfiguration(identifier: nil, previewProvider: nil) { [weak self] _ in
            let metricActions = DuoPagedFooterMetric.allCases.map { metric in
                UIAction(
                    title: metric.displayName,
                    state: metric == selected ? .on : .off
                ) { [weak self] _ in
                    self?.onSelectMetric?(side, metric)
                }
            }
            let hideAll = UIAction(
                title: NBLocalization.text("Hide Reading Footer"),
                image: UIImage(systemName: "eye.slash"),
                attributes: .destructive
            ) { [weak self] _ in
                self?.onToggleFooterEnabled?(false)
            }
            let metricMenu = UIMenu(options: .displayInline, children: metricActions)
            return UIMenu(title: title, children: [metricMenu, hideAll])
        }
    }
}

// MARK: - Bottom Spread Scrubber HUD (Fade-In Overlay)

/// Translucent bottom scrubber bar revealed on center tap, with live spread scrubbing and a Matter-style
/// "< Page N" jump-back pill so readers can peek ahead and snap back to their reading spot.
final class DuoPagedScrubberHUDView: UIView {
    var onScrubSpread: ((Int) -> Void)?
    var onJumpBack: ((Int) -> Void)?
    var onPreviousStory: (() -> Void)?
    var onNextStory: (() -> Void)?

    private let barContainer = UIView()
    private let slider = UISlider()
    private let countLabel = UILabel()
    private let prevStoryButton = UIButton(type: .system)
    private let nextStoryButton = UIButton(type: .system)

    private let jumpBackButton = UIButton(type: .system)
    private let previewPill = UILabel()

    private var totalSpreads = 1
    private var currentSpreadIndex = 0
    private var jumpBackState: DuoScrubberJumpBackState?
    private var isScrubbing = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        accessibilityIdentifier = "duo-paged-scrubber-hud"

        barContainer.layer.cornerRadius = 22
        barContainer.layer.borderWidth = 1
        barContainer.layer.shadowColor = UIColor.black.cgColor
        barContainer.layer.shadowOpacity = 0.14
        barContainer.layer.shadowRadius = 14
        barContainer.layer.shadowOffset = CGSize(width: 0, height: 4)
        addSubview(barContainer)

        let symbolConfig = UIImage.SymbolConfiguration(pointSize: 13, weight: .semibold)
        prevStoryButton.setImage(UIImage(systemName: "backward.end.fill", withConfiguration: symbolConfig), for: .normal)
        prevStoryButton.accessibilityLabel = NBLocalization.text("Previous story")
        prevStoryButton.accessibilityIdentifier = "duo-scrubber-prev-story"
        prevStoryButton.addTarget(self, action: #selector(handlePreviousStory), for: .touchUpInside)
        barContainer.addSubview(prevStoryButton)

        nextStoryButton.setImage(UIImage(systemName: "forward.end.fill", withConfiguration: symbolConfig), for: .normal)
        nextStoryButton.accessibilityLabel = NBLocalization.text("Next story")
        nextStoryButton.accessibilityIdentifier = "duo-scrubber-next-story"
        nextStoryButton.addTarget(self, action: #selector(handleNextStory), for: .touchUpInside)
        barContainer.addSubview(nextStoryButton)

        slider.minimumValue = 0
        slider.maximumValue = 1
        slider.isContinuous = true
        slider.accessibilityIdentifier = "duo-paged-scrubber-slider"
        slider.addTarget(self, action: #selector(sliderTouchDown), for: .touchDown)
        slider.addTarget(self, action: #selector(sliderValueChanged), for: .valueChanged)
        slider.addTarget(self, action: #selector(sliderTouchUp), for: [.touchUpInside, .touchUpOutside, .touchCancel])
        barContainer.addSubview(slider)

        countLabel.font = UIFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .medium)
        countLabel.textAlignment = .right
        countLabel.accessibilityIdentifier = "duo-paged-scrubber-count"
        barContainer.addSubview(countLabel)

        jumpBackButton.layer.cornerRadius = 15
        jumpBackButton.layer.borderWidth = 1
        jumpBackButton.titleLabel?.font = UIFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .medium)
        jumpBackButton.contentEdgeInsets = UIEdgeInsets(top: 5, left: 12, bottom: 5, right: 12)
        jumpBackButton.accessibilityIdentifier = "duo-paged-scrubber-jump-back"
        jumpBackButton.isHidden = true
        jumpBackButton.alpha = 0
        jumpBackButton.addTarget(self, action: #selector(handleJumpBack), for: .touchUpInside)
        addSubview(jumpBackButton)

        previewPill.layer.cornerRadius = 15
        previewPill.layer.masksToBounds = true
        previewPill.layer.borderWidth = 1
        previewPill.font = UIFont.monospacedDigitSystemFont(ofSize: 12.5, weight: .semibold)
        previewPill.textAlignment = .center
        previewPill.accessibilityIdentifier = "duo-paged-scrubber-preview"
        previewPill.isHidden = true
        previewPill.alpha = 0
        addSubview(previewPill)

        applyTheme()
    }

    required init?(coder: NSCoder) {
        fatalError("DuoPagedScrubberHUDView in DuoPagedFooterView.swift is constructed programmatically")
    }

    override func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? {
        guard !isHidden, alpha > 0.05 else { return nil }
        for target in [jumpBackButton, barContainer] {
            if !target.isHidden, target.alpha > 0.05, target.frame.contains(point) {
                return super.hitTest(point, with: event)
            }
        }
        return nil
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        let barHeight: CGFloat = 44
        // DuoPagedFooterView.swift trims side margins on narrow 1-up phones so the slider stays roomy.
        let horizontalMargin: CGFloat = bounds.width < 460 ? 14 : 48
        let barWidth = min(max(220, bounds.width - horizontalMargin * 2), 540)
        let bottomSafe = max(14, safeAreaInsets.bottom + 8)
        let barX = round((bounds.width - barWidth) * 0.5)
        let barY = bounds.height - bottomSafe - barHeight
        barContainer.frame = CGRect(x: barX, y: barY, width: barWidth, height: barHeight)

        let buttonSize: CGFloat = 30
        let pad: CGFloat = 10
        prevStoryButton.frame = CGRect(x: pad, y: (barHeight - buttonSize) * 0.5, width: buttonSize, height: buttonSize)

        let countWidth: CGFloat = 68
        nextStoryButton.frame = CGRect(x: barWidth - pad - buttonSize, y: (barHeight - buttonSize) * 0.5, width: buttonSize, height: buttonSize)
        countLabel.frame = CGRect(x: nextStoryButton.frame.minX - countWidth - 6, y: 0, width: countWidth, height: barHeight)

        let sliderMinX = prevStoryButton.frame.maxX + 8
        let sliderWidth = max(40, countLabel.frame.minX - sliderMinX - 8)
        slider.frame = CGRect(x: sliderMinX, y: 0, width: sliderWidth, height: barHeight)

        layoutPills()
    }

    private func layoutPills() {
        let pillY = barContainer.frame.minY - 38
        if !jumpBackButton.isHidden {
            jumpBackButton.sizeToFit()
            let width = max(84, ceil(jumpBackButton.bounds.width))
            jumpBackButton.frame = CGRect(x: barContainer.frame.minX + 6, y: pillY, width: width, height: 30)
        }
        if !previewPill.isHidden {
            previewPill.sizeToFit()
            let width = max(72, ceil(previewPill.bounds.width) + 24)
            let centerX = barContainer.frame.midX
            var x = round(centerX - width * 0.5)
            if !jumpBackButton.isHidden {
                x = max(x, jumpBackButton.frame.maxX + 10)
            }
            previewPill.frame = CGRect(x: x, y: pillY, width: width, height: 30)
        }
    }

    func applyTheme() {
        barContainer.backgroundColor = DuoPagedThemePalette.hudSurfaceColor
        barContainer.layer.borderColor = DuoPagedThemePalette.hudBorderColor.cgColor

        countLabel.textColor = DuoPagedThemePalette.hudSecondaryTextColor
        prevStoryButton.tintColor = DuoPagedThemePalette.hudSecondaryTextColor
        nextStoryButton.tintColor = DuoPagedThemePalette.hudSecondaryTextColor

        slider.minimumTrackTintColor = DuoPagedThemePalette.trackFillColor
        slider.maximumTrackTintColor = DuoPagedThemePalette.trackRemainingColor

        jumpBackButton.backgroundColor = DuoPagedThemePalette.hudSurfaceColor
        jumpBackButton.layer.borderColor = DuoPagedThemePalette.hudBorderColor.cgColor
        jumpBackButton.setTitleColor(DuoPagedThemePalette.hudPrimaryTextColor, for: .normal)
        jumpBackButton.tintColor = DuoPagedThemePalette.hudPrimaryTextColor

        previewPill.backgroundColor = DuoPagedThemePalette.hudSurfaceColor
        previewPill.layer.borderColor = DuoPagedThemePalette.hudBorderColor.cgColor
        previewPill.textColor = DuoPagedThemePalette.hudPrimaryTextColor
    }

    /// Resets the jump-back anchor whenever the HUD is freshly opened at the reader's current spread.
    func beginSession(spreadIndex: Int, totalSpreads: Int, canGoPreviousStory: Bool, canGoNextStory: Bool) {
        jumpBackState = DuoScrubberJumpBackState(originSpreadIndex: spreadIndex, currentSpreadIndex: spreadIndex)
        update(spreadIndex: spreadIndex,
               totalSpreads: totalSpreads,
               canGoPreviousStory: canGoPreviousStory,
               canGoNextStory: canGoNextStory)
    }

    func update(spreadIndex: Int, totalSpreads: Int, canGoPreviousStory: Bool, canGoNextStory: Bool) {
        self.totalSpreads = max(1, totalSpreads)
        self.currentSpreadIndex = min(max(0, spreadIndex), self.totalSpreads - 1)

        slider.minimumValue = 0
        slider.maximumValue = Float(max(1, self.totalSpreads - 1))
        slider.isEnabled = self.totalSpreads > 1
        if !isScrubbing {
            slider.value = self.totalSpreads > 1 ? Float(self.currentSpreadIndex) : 1
        }

        countLabel.text = String(format: NBLocalization.text("%ld of %ld"), self.currentSpreadIndex + 1, self.totalSpreads)
        prevStoryButton.isEnabled = canGoPreviousStory
        prevStoryButton.alpha = canGoPreviousStory ? 1.0 : 0.35
        nextStoryButton.isEnabled = canGoNextStory
        nextStoryButton.alpha = canGoNextStory ? 1.0 : 0.35

        if var state = jumpBackState {
            state.currentSpreadIndex = self.currentSpreadIndex
            jumpBackState = state
            updateJumpBackVisibility(state)
        }
    }

    private func updateJumpBackVisibility(_ state: DuoScrubberJumpBackState) {
        let shouldShow = state.showsJumpBackPill && totalSpreads > 1
        if shouldShow {
            let chevron = NBLocalization.isRightToLeft ? "› " : "‹ "
            jumpBackButton.setTitle(chevron + state.jumpBackTitle, for: .normal)
            jumpBackButton.isHidden = false
            layoutPills()
            UIView.animate(withDuration: 0.16) {
                self.jumpBackButton.alpha = 1
            }
        } else {
            UIView.animate(withDuration: 0.14, animations: {
                self.jumpBackButton.alpha = 0
            }) { _ in
                if self.jumpBackState?.showsJumpBackPill != true {
                    self.jumpBackButton.isHidden = true
                }
            }
        }
    }

    @objc private func sliderTouchDown() {
        isScrubbing = true
        if jumpBackState == nil {
            jumpBackState = DuoScrubberJumpBackState(originSpreadIndex: currentSpreadIndex, currentSpreadIndex: currentSpreadIndex)
        }
        previewPill.text = String(format: NBLocalization.text("Page %ld"), currentSpreadIndex + 1)
        previewPill.isHidden = false
        layoutPills()
        UIView.animate(withDuration: 0.14) {
            self.previewPill.alpha = 1
        }
    }

    @objc private func sliderValueChanged() {
        guard totalSpreads > 1 else { return }
        let target = min(max(0, Int(round(slider.value))), totalSpreads - 1)
        previewPill.text = String(format: NBLocalization.text("Page %ld"), target + 1)
        layoutPills()
        guard target != currentSpreadIndex else { return }
        currentSpreadIndex = target
        countLabel.text = String(format: NBLocalization.text("%ld of %ld"), target + 1, totalSpreads)
        if var state = jumpBackState {
            state.currentSpreadIndex = target
            jumpBackState = state
            updateJumpBackVisibility(state)
        }
        onScrubSpread?(target)
    }

    @objc private func sliderTouchUp() {
        isScrubbing = false
        slider.setValue(Float(currentSpreadIndex), animated: true)
        UIView.animate(withDuration: 0.18, animations: {
            self.previewPill.alpha = 0
        }) { _ in
            if !self.isScrubbing {
                self.previewPill.isHidden = true
            }
        }
    }

    @objc private func handleJumpBack() {
        guard let origin = jumpBackState?.originSpreadIndex else { return }
        let clamped = min(max(0, origin), max(0, totalSpreads - 1))
        currentSpreadIndex = clamped
        slider.setValue(Float(clamped), animated: true)
        countLabel.text = String(format: NBLocalization.text("%ld of %ld"), clamped + 1, totalSpreads)
        jumpBackState = DuoScrubberJumpBackState(originSpreadIndex: clamped, currentSpreadIndex: clamped)
        if let state = jumpBackState {
            updateJumpBackVisibility(state)
        }
        onJumpBack?(clamped)
    }

    @objc private func handlePreviousStory() {
        onPreviousStory?()
    }

    @objc private func handleNextStory() {
        onNextStory?()
    }
}

// MARK: - Floating Story-Skip Preview Pill (Edge Long-Press & Deep-Pull Detent)

/// Non-interactive floating pill shown while holding a page edge (~0.35s) or pulling past the
/// 55% deep-pull detent, previewing the destination story title before releasing to jump.
final class DuoStorySkipPillView: UIView {
    private let cardView = UIView()
    private let blurView = UIVisualEffectView(effect: nil)
    private let iconView = UIImageView()
    private let eyebrowLabel = UILabel()
    private let titleLabel = UILabel()
    private let textStack = UIStackView()
    private let contentStack = UIStackView()

    private(set) var isShowing: Bool = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        accessibilityIdentifier = "duo-story-skip-pill"
        alpha = 0
        isHidden = true

        cardView.layer.cornerRadius = 18
        cardView.layer.cornerCurve = .continuous
        cardView.layer.borderWidth = 0.75
        cardView.layer.shadowColor = UIColor.black.cgColor
        cardView.layer.shadowOffset = CGSize(width: 0, height: 6)
        cardView.layer.shadowRadius = 16
        cardView.translatesAutoresizingMaskIntoConstraints = false
        addSubview(cardView)

        blurView.layer.cornerRadius = 18
        blurView.layer.cornerCurve = .continuous
        blurView.clipsToBounds = true
        blurView.translatesAutoresizingMaskIntoConstraints = false
        cardView.addSubview(blurView)

        iconView.contentMode = .scaleAspectFit
        iconView.setContentHuggingPriority(.required, for: .horizontal)
        iconView.setContentCompressionResistancePriority(.required, for: .horizontal)

        eyebrowLabel.font = UIFont.systemFont(ofSize: 10.5, weight: .semibold)
        eyebrowLabel.numberOfLines = 1
        eyebrowLabel.lineBreakMode = .byTruncatingTail

        titleLabel.font = UIFont(name: "WhitneySSm-Medium", size: 14) ?? UIFont.systemFont(ofSize: 14, weight: .semibold)
        titleLabel.numberOfLines = 2
        titleLabel.lineBreakMode = .byTruncatingTail

        textStack.axis = .vertical
        textStack.spacing = 2
        textStack.alignment = .leading
        textStack.addArrangedSubview(eyebrowLabel)
        textStack.addArrangedSubview(titleLabel)

        contentStack.axis = .horizontal
        contentStack.spacing = 10
        contentStack.alignment = .center
        contentStack.translatesAutoresizingMaskIntoConstraints = false
        contentStack.addArrangedSubview(iconView)
        contentStack.addArrangedSubview(textStack)
        cardView.addSubview(contentStack)

        NSLayoutConstraint.activate([
            cardView.centerXAnchor.constraint(equalTo: centerXAnchor),
            cardView.topAnchor.constraint(equalTo: safeAreaLayoutGuide.topAnchor, constant: 20),
            cardView.widthAnchor.constraint(lessThanOrEqualTo: widthAnchor, constant: -48),
            cardView.widthAnchor.constraint(lessThanOrEqualToConstant: 420),
            cardView.widthAnchor.constraint(greaterThanOrEqualToConstant: 190),

            blurView.leadingAnchor.constraint(equalTo: cardView.leadingAnchor),
            blurView.trailingAnchor.constraint(equalTo: cardView.trailingAnchor),
            blurView.topAnchor.constraint(equalTo: cardView.topAnchor),
            blurView.bottomAnchor.constraint(equalTo: cardView.bottomAnchor),

            contentStack.leadingAnchor.constraint(equalTo: cardView.leadingAnchor, constant: 15),
            contentStack.trailingAnchor.constraint(equalTo: cardView.trailingAnchor, constant: -16),
            contentStack.topAnchor.constraint(equalTo: cardView.topAnchor, constant: 11),
            contentStack.bottomAnchor.constraint(equalTo: cardView.bottomAnchor, constant: -11),

            iconView.widthAnchor.constraint(equalToConstant: 20),
            iconView.heightAnchor.constraint(equalToConstant: 20),
        ])

        applyTheme()
    }

    required init?(coder: NSCoder) {
        fatalError("DuoStorySkipPillView in DuoPagedFooterView.swift is constructed programmatically")
    }

    func applyTheme() {
        let isDark = DuoPagedThemePalette.isDark
        blurView.effect = UIBlurEffect(style: isDark ? .systemChromeMaterialDark : .systemChromeMaterialLight)
        cardView.backgroundColor = DuoPagedThemePalette.hudSurfaceColor
        cardView.layer.borderColor = DuoPagedThemePalette.hudBorderColor.cgColor
        cardView.layer.shadowOpacity = isDark ? 0.42 : 0.16
        iconView.tintColor = DuoPagedThemePalette.trackFillColor
        eyebrowLabel.textColor = DuoPagedThemePalette.trackFillColor
        titleLabel.textColor = DuoPagedThemePalette.hudPrimaryTextColor
    }

    func show(eyebrow: String,
              storyTitle: String,
              forward: Bool,
              cancelled: Bool = false,
              atBoundary: Bool = false) {
        applyTheme()

        let symbolName: String
        if cancelled {
            symbolName = "xmark.circle.fill"
        } else if atBoundary {
            symbolName = forward ? "arrow.right.to.line" : "arrow.left.to.line"
        } else {
            symbolName = forward ? "chevron.forward.2" : "chevron.backward.2"
        }
        let cfg = UIImage.SymbolConfiguration(pointSize: 15, weight: .semibold)
        iconView.image = UIImage(systemName: symbolName, withConfiguration: cfg)
        eyebrowLabel.text = eyebrow.uppercased()
        titleLabel.text = storyTitle
        titleLabel.isHidden = storyTitle.isEmpty

        let muted = cancelled || atBoundary
        iconView.tintColor = muted ? DuoPagedThemePalette.hudSecondaryTextColor : DuoPagedThemePalette.trackFillColor
        eyebrowLabel.textColor = muted ? DuoPagedThemePalette.hudSecondaryTextColor : DuoPagedThemePalette.trackFillColor
        titleLabel.textColor = muted ? DuoPagedThemePalette.hudSecondaryTextColor : DuoPagedThemePalette.hudPrimaryTextColor

        if !isShowing {
            isShowing = true
            isHidden = false
            layer.removeAllAnimations()
            cardView.transform = CGAffineTransform(translationX: 0, y: -8).scaledBy(x: 0.94, y: 0.94)
            alpha = 0
            let duration: TimeInterval = ReaderMotion.reduceMotion ? 0 : 0.22
            if duration > 0 {
                UIView.animate(withDuration: duration,
                               delay: 0,
                               usingSpringWithDamping: 0.84,
                               initialSpringVelocity: 0.3,
                               options: [.beginFromCurrentState, .allowUserInteraction]) {
                    self.alpha = 1
                    self.cardView.transform = .identity
                }
            } else {
                alpha = 1
                cardView.transform = .identity
            }
        } else {
            let targetAlpha: CGFloat = cancelled ? 0.72 : 1.0
            UIView.animate(withDuration: 0.14, delay: 0, options: [.beginFromCurrentState]) {
                self.alpha = targetAlpha
            }
        }
    }

    func hide(animated: Bool = true) {
        guard isShowing || !isHidden else { return }
        isShowing = false
        let duration: TimeInterval = (animated && !ReaderMotion.reduceMotion) ? 0.16 : 0
        if duration > 0 {
            UIView.animate(withDuration: duration, delay: 0, options: [.beginFromCurrentState, .curveEaseOut]) {
                self.alpha = 0
                self.cardView.transform = CGAffineTransform(translationX: 0, y: -6).scaledBy(x: 0.96, y: 0.96)
            } completion: { _ in
                if !self.isShowing {
                    self.isHidden = true
                    self.cardView.transform = .identity
                }
            }
        } else {
            alpha = 0
            isHidden = true
            cardView.transform = .identity
        }
    }
}

// MARK: - Reading Footer Settings Picker (Pushed inside FontSettingsViewController)

/// Allows configuring the master footer toggle plus independent left and right footer metrics
/// from Story Options (`FontSettingsViewController.m`).
@objcMembers
final class DuoPagedFooterSettingsViewController: UITableViewController {
    private enum Section: Int, CaseIterable {
        case master
        case left
        case right
    }

    private let metrics = DuoPagedFooterMetric.allCases

    init() {
        super.init(style: .insetGrouped)
    }

    required init?(coder: NSCoder) {
        fatalError("DuoPagedFooterSettingsViewController in DuoPagedFooterView.swift is constructed programmatically")
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        title = NBLocalization.text("Reading Footer")
        tableView.accessibilityIdentifier = "duo-paged-footer-settings-table"
        applyTheme()
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        navigationController?.setNavigationBarHidden(false, animated: animated)
        applyTheme()
        tableView.reloadData()
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        // FontSettingsViewController.m expects its root Story Options menu without a navigation bar.
        if isMovingFromParent {
            navigationController?.setNavigationBarHidden(true, animated: animated)
        }
    }

    private func applyTheme() {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleSepia {
            tableView.backgroundColor = UIColor(hex: 0xE8DED0)
            tableView.separatorColor = UIColor(hex: 0xD4C8B8)
        } else if theme == ThemeStyleMedium {
            tableView.backgroundColor = UIColor(hex: 0x2B2B2B)
            tableView.separatorColor = UIColor(hex: 0x3D3D3D)
        } else if theme == ThemeStyleDark {
            tableView.backgroundColor = UIColor(hex: 0x000000)
            tableView.separatorColor = UIColor(hex: 0x222222)
        } else {
            tableView.backgroundColor = UIColor(hex: 0xECEEEA)
            tableView.separatorColor = UIColor(hex: 0xE0DFDC)
        }
    }

    override func numberOfSections(in tableView: UITableView) -> Int {
        DuoPagedReaderPreferences.isFooterEnabled() ? Section.allCases.count : 1
    }

    override func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        guard let sec = Section(rawValue: section) else { return 0 }
        switch sec {
        case .master:
            return 1
        case .left, .right:
            return metrics.count
        }
    }

    override func tableView(_ tableView: UITableView, titleForHeaderInSection section: Int) -> String? {
        guard let sec = Section(rawValue: section) else { return nil }
        switch sec {
        case .master:
            return nil
        case .left:
            return NBLocalization.text("Left Footer")
        case .right:
            return NBLocalization.text("Right Footer")
        }
    }

    override func tableView(_ tableView: UITableView, titleForFooterInSection section: Int) -> String? {
        guard section == Section.master.rawValue else { return nil }
        return NBLocalization.text("Tap either bottom footer while reading to cycle through options.")
    }

    override func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell {
        let cell = UITableViewCell(style: .default, reuseIdentifier: nil)
        cell.backgroundColor = DuoPagedThemePalette.paperColor
        cell.textLabel?.font = UIFont(name: "WhitneySSm-Medium", size: 15) ?? UIFont.systemFont(ofSize: 15, weight: .medium)
        cell.textLabel?.textColor = DuoPagedThemePalette.hudPrimaryTextColor
        cell.tintColor = DuoPagedThemePalette.trackFillColor

        guard let sec = Section(rawValue: indexPath.section) else { return cell }
        switch sec {
        case .master:
            cell.textLabel?.text = NBLocalization.text("Show Reading Footer")
            cell.selectionStyle = .none
            let toggle = UISwitch()
            toggle.isOn = DuoPagedReaderPreferences.isFooterEnabled()
            toggle.accessibilityIdentifier = "duo-paged-footer-master-switch"
            toggle.addTarget(self, action: #selector(handleMasterToggle(_:)), for: .valueChanged)
            cell.accessoryView = toggle
        case .left:
            let metric = metrics[indexPath.row]
            cell.textLabel?.text = metric.displayName
            cell.accessoryType = (metric == DuoPagedReaderPreferences.leftFooterMetric()) ? .checkmark : .none
        case .right:
            let metric = metrics[indexPath.row]
            cell.textLabel?.text = metric.displayName
            cell.accessoryType = (metric == DuoPagedReaderPreferences.rightFooterMetric()) ? .checkmark : .none
        }
        return cell
    }

    override func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath) {
        tableView.deselectRow(at: indexPath, animated: true)
        guard let sec = Section(rawValue: indexPath.section) else { return }
        switch sec {
        case .master:
            break
        case .left:
            DuoPagedReaderPreferences.setLeftFooterMetric(metrics[indexPath.row])
            tableView.reloadSections(IndexSet(integer: Section.left.rawValue), with: .none)
        case .right:
            DuoPagedReaderPreferences.setRightFooterMetric(metrics[indexPath.row])
            tableView.reloadSections(IndexSet(integer: Section.right.rawValue), with: .none)
        }
    }

    @objc private func handleMasterToggle(_ sender: UISwitch) {
        DuoPagedReaderPreferences.setFooterEnabled(sender.isOn)
        tableView.reloadData()
    }
}
