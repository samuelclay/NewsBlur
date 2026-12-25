//
//  DuoPagedCurlTransitionView.swift
//  NewsBlur
//
//  Hardware-accelerated interactive page turn transitions for iPhone Duo 2-up reading:
//  - `Curl`: Metal-backed CoreImage `CIPageCurlWithShadowTransition` with translucent paper
//    backside bleed-through, grab-point angle tilt, and real curved shadow.
//  - `Book flip`: True 3D perspective center-spine leaf flip aligned to Duo's crease with
//    overhead leaf lighting and sweeping cast shadows.
//  Both modes support 120fps finger-tracked scrubbing and critically damped velocity handoff.
//

import CoreImage
import Metal
import MetalKit
import QuartzCore
import UIKit

/// Pure CoreImage `CIPageCurlWithShadowTransition` filter builder shared by live Metal rendering
/// and deterministic unit tests.
enum DuoPageCurlRenderer {
    /// Computes the CoreImage `inputAngle` (radians, bottom-left origin) for a physical curl turn.
    /// Forward horizontal LTR curls right -> left (`pi`); forward vertical curls bottom -> top (`pi/2`).
    /// Backward turns run the exact reverse (`time = 1 - progress`) at the same base angle so forward
    /// and backward feel like lifting and laying down the same physical sheet of paper.
    static func curlAngle(horizontal: Bool, rightToLeft: Bool, grabCrossFraction: CGFloat) -> CGFloat {
        let clampedGrab = min(1, max(0, grabCrossFraction))
        // Subtle corner tilt (±11 deg) when grabbing near the top or bottom corner vs middle.
        let tilt = (clampedGrab - 0.5) * 0.38
        if horizontal {
            let base: CGFloat = rightToLeft ? 0.0 : .pi
            return base + (rightToLeft ? -tilt : tilt)
        } else {
            // Vertical forward swipe moves finger upward (bottom edge peels toward top: +pi/2).
            let base: CGFloat = .pi * 0.5
            return base - tilt
        }
    }

    /// Creates a translucent mirrored paper backside image (16% ink bleed-through over tinted paper)
    /// so the underside of the curling sheet looks like real absorbent watercolor/rag paper.
    static func makeBacksideImage(from front: CIImage,
                                  paperColor: UIColor,
                                  isDarkTheme: Bool,
                                  horizontal: Bool) -> CIImage {
        let extent = front.extent
        let mirrored: CIImage
        if horizontal {
            let flip = CGAffineTransform(translationX: extent.width, y: 0).scaledBy(x: -1, y: 1)
            mirrored = front.transformed(by: flip)
        } else {
            let flip = CGAffineTransform(translationX: 0, y: extent.height).scaledBy(x: 1, y: -1)
            mirrored = front.transformed(by: flip)
        }

        // Slightly shift backside paper tone so the lifted paper lip reads crisply against the flat page.
        var r: CGFloat = 1, g: CGFloat = 1, b: CGFloat = 1, a: CGFloat = 1
        paperColor.getRed(&r, green: &g, blue: &b, alpha: &a)
        let shade: CGFloat = isDarkTheme ? 0.06 : -0.025
        let backPaper = CIColor(
            red: min(1, max(0, r + shade)),
            green: min(1, max(0, g + shade)),
            blue: min(1, max(0, b + shade)),
            alpha: 1.0
        )
        let paperBase = CIImage(color: backPaper).cropped(to: extent)

        // Blend mirrored page at 16% opacity onto the backside paper sheet.
        guard let alphaMatrix = CIFilter(name: "CIColorMatrix") else {
            return paperBase
        }
        alphaMatrix.setValue(mirrored, forKey: kCIInputImageKey)
        alphaMatrix.setValue(CIVector(x: 0, y: 0, z: 0, w: 0.16), forKey: "inputAVector")
        guard let faintInk = alphaMatrix.outputImage else {
            return paperBase
        }
        return faintInk.composited(over: paperBase).cropped(to: extent)
    }

    /// Evaluates `CIPageCurlWithShadowTransition` for `progress` in `0...1`.
    static func renderCurlImage(outgoing: CIImage,
                                incoming: CIImage,
                                outgoingBackside: CIImage?,
                                incomingBackside: CIImage?,
                                progress: CGFloat,
                                forward: Bool,
                                horizontal: Bool,
                                rightToLeft: Bool,
                                grabCrossFraction: CGFloat,
                                isDarkTheme: Bool) -> CIImage {
        let extent = outgoing.extent
        let clamped = min(1.0, max(0.0, progress))
        if clamped <= 0.0005 {
            return outgoing
        }
        if clamped >= 0.9995 {
            return incoming
        }

        // Forward peels `outgoing` off revealing `incoming` (t: 0 -> 1).
        // Backward lays `incoming` back down over `outgoing` (t: 1 -> 0).
        let frontImage = forward ? outgoing : incoming
        let targetImage = forward ? incoming : outgoing
        let backside = (forward ? outgoingBackside : incomingBackside) ?? frontImage
        let curlTime = forward ? clamped : (1.0 - clamped)

        guard let filter = CIFilter(name: "CIPageCurlWithShadowTransition") else {
            return forward ? incoming : outgoing
        }
        let angle = curlAngle(horizontal: horizontal, rightToLeft: rightToLeft, grabCrossFraction: grabCrossFraction)
        let radius = min(extent.width, extent.height) * 0.14

        filter.setValue(frontImage, forKey: kCIInputImageKey)
        filter.setValue(targetImage, forKey: kCIInputTargetImageKey)
        filter.setValue(backside, forKey: "inputBacksideImage")
        filter.setValue(CIVector(cgRect: extent), forKey: kCIInputExtentKey)
        filter.setValue(NSNumber(value: Double(curlTime)), forKey: kCIInputTimeKey)
        filter.setValue(NSNumber(value: Double(angle)), forKey: kCIInputAngleKey)
        filter.setValue(NSNumber(value: Double(radius)), forKey: kCIInputRadiusKey)
        filter.setValue(NSNumber(value: 0.52), forKey: "inputShadowSize")
        filter.setValue(NSNumber(value: isDarkTheme ? 0.82 : 0.58), forKey: "inputShadowAmount")
        filter.setValue(CIVector(cgRect: extent), forKey: "inputShadowExtent")

        guard let output = filter.outputImage else {
            return frontImage
        }
        // Composite over the target page so curved edge antialiasing never exposes transparent fringes.
        return output.composited(over: targetImage).cropped(to: extent)
    }
}

/// Interactive transition overlay view for iPhone Duo 2-up `.curl` and `.bookFlip` page turns.
/// Hosted above `activeSpreadMount` only while a turn is active, then removed cleanly on finish.
final class DuoPagedTurnTransitionView: UIView {
    private let style: DuoPagedTurnAnimation
    private let horizontal: Bool
    private let rightToLeft: Bool
    private let spinePosition: CGFloat
    private let pagesPerSpread: Int
    private let paperColor: UIColor
    private let isDarkTheme: Bool

    private var forward: Bool
    private var grabCrossFraction: CGFloat = 0.5
    private(set) var progress: CGFloat = 0

    // Curl mode (Metal MTKView + CIContext, with CPU UIImageView fallback if Metal unavailable)
    private let metalDevice: MTLDevice?
    private let commandQueue: MTLCommandQueue?
    private let ciContext: CIContext
    private let colorSpace = CGColorSpaceCreateDeviceRGB()
    private var metalView: MTKView?
    private var fallbackImageView: UIImageView?
    private var outgoingCI: CIImage?
    private var incomingCI: CIImage?
    private var outgoingBacksideCI: CIImage?
    private var incomingBacksideCI: CIImage?

    // Book flip mode (3D CATransform3D center-spine open-book leaf turn)
    private let flipStageView = UIView()
    private let staticLeadLayer = CALayer()
    private let staticTrailLayer = CALayer()
    private let leadShadowLayer = CALayer()
    private let trailShadowLayer = CALayer()
    private let turningFrontLayer = CALayer()
    private let turningBackLayer = CALayer()
    private let turningFrontShadeLayer = CAGradientLayer()
    private let turningBackShadeLayer = CAGradientLayer()
    private let spineCreaseLayer = CAGradientLayer()
    private var outgoingCG: CGImage?
    private var incomingCG: CGImage?

    // Critically damped CADisplayLink spring for velocity-matched commit / snap-back
    private var displayLink: CADisplayLink?
    private var lastFrameTimestamp: CFTimeInterval = 0
    private var springVelocity: CGFloat = 0
    private var springTarget: CGFloat = 0
    private var springAngularFreq: CGFloat = 18.0
    private var completionHandler: ((Bool) -> Void)?
    private var onProgressChanged: ((CGFloat) -> Void)?

    /// Exposed for unit tests inspecting 3D Book flip leaf visibility at intermediate progress values.
    var isBookFlipFrontLeafVisible: Bool { !turningFrontLayer.isHidden }
    var isBookFlipBackLeafVisible: Bool { !turningBackLayer.isHidden }

    init(frame: CGRect,
         style: DuoPagedTurnAnimation,
         outgoingImage: UIImage,
         incomingImage: UIImage,
         forward: Bool,
         horizontal: Bool,
         rightToLeft: Bool,
         spinePosition: CGFloat,
         grabCrossFraction: CGFloat,
         paperColor: UIColor,
         isDarkTheme: Bool,
         pagesPerSpread: Int = 2) {
        self.style = style
        self.forward = forward
        self.horizontal = horizontal
        self.rightToLeft = rightToLeft
        self.spinePosition = spinePosition
        self.pagesPerSpread = pagesPerSpread <= 1 ? 1 : 2
        self.grabCrossFraction = grabCrossFraction
        self.paperColor = paperColor
        self.isDarkTheme = isDarkTheme

        let device = (style == .curl) ? MTLCreateSystemDefaultDevice() : nil
        self.metalDevice = device
        self.commandQueue = device?.makeCommandQueue()
        if let device {
            self.ciContext = CIContext(mtlDevice: device, options: [.cacheIntermediates: false])
        } else {
            self.ciContext = CIContext(options: [.useSoftwareRenderer: false])
        }

        super.init(frame: frame)
        isUserInteractionEnabled = false
        isOpaque = true
        backgroundColor = paperColor
        clipsToBounds = true

        switch style {
        case .curl:
            setupCurlViews(outgoingImage: outgoingImage, incomingImage: incomingImage)
        case .bookFlip, .swipe:
            setupBookFlipViews(outgoingImage: outgoingImage, incomingImage: incomingImage)
        }
        setProgress(0)
    }

    required init?(coder: NSCoder) {
        fatalError("DuoPagedTurnTransitionView in DuoPagedCurlTransitionView.swift is constructed programmatically")
    }

    deinit {
        stopSpringAnimation()
    }

    // MARK: - Live Direction & Incoming Image Updates

    /// Updates the destination spread image as soon as WebKit finishes painting the incoming spread.
    func updateIncomingImage(_ image: UIImage) {
        switch style {
        case .curl:
            let ci = Self.normalizedCIImage(from: image)
            incomingCI = ci
            if let ci {
                incomingBacksideCI = DuoPageCurlRenderer.makeBacksideImage(
                    from: ci,
                    paperColor: paperColor,
                    isDarkTheme: isDarkTheme,
                    horizontal: horizontal
                )
            }
            requestCurlRedraw()
        case .bookFlip, .swipe:
            incomingCG = image.cgImage
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            applyBookFlipLayerImages()
            CATransaction.commit()
        }
    }

    /// Switches turn direction mid-drag (e.g. user starts dragging left then drags back past origin right).
    func updateDirection(forward: Bool, incomingImage: UIImage) {
        self.forward = forward
        switch style {
        case .curl:
            let ci = Self.normalizedCIImage(from: incomingImage)
            incomingCI = ci
            if let ci {
                incomingBacksideCI = DuoPageCurlRenderer.makeBacksideImage(
                    from: ci,
                    paperColor: paperColor,
                    isDarkTheme: isDarkTheme,
                    horizontal: horizontal
                )
            }
            requestCurlRedraw()
        case .bookFlip, .swipe:
            incomingCG = incomingImage.cgImage
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layoutBookFlipLayers()
            applyBookFlipLayerImages()
            applyBookFlipProgress(progress)
            CATransaction.commit()
        }
    }

    func updateGrabCrossFraction(_ fraction: CGFloat) {
        let clamped = min(1, max(0, fraction))
        guard abs(clamped - grabCrossFraction) > 0.005 else { return }
        grabCrossFraction = clamped
        if style == .curl {
            requestCurlRedraw()
        }
    }

    /// Sets interactive turn progress in `0...1` (`0` = resting on outgoing spread, `1` = fully on incoming spread).
    func setProgress(_ value: CGFloat) {
        let clamped = min(1.0, max(0.0, value))
        progress = clamped
        switch style {
        case .curl:
            requestCurlRedraw()
        case .bookFlip, .swipe:
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            applyBookFlipProgress(clamped)
            CATransaction.commit()
        }
        onProgressChanged?(clamped)
    }

    /// Animates from current `progress` to `target` (`0` or `1`) using an analytical critically damped
    /// spring (`zeta = 1.0`) driven by `CADisplayLink` at native 120Hz ProMotion with zero overshoot.
    func animate(to target: CGFloat,
                 initialProgressVelocity: CGFloat,
                 durationHint: TimeInterval = 0.34,
                 onProgress: ((CGFloat) -> Void)? = nil,
                 completion: @escaping (Bool) -> Void) {
        stopSpringAnimation()
        let clampedTarget = min(1.0, max(0.0, target))
        onProgressChanged = onProgress

        if abs(clampedTarget - progress) < 0.002 || durationHint <= 0 || ReaderMotion.reduceMotion {
            setProgress(clampedTarget)
            completion(true)
            return
        }

        springTarget = clampedTarget
        // Clamp initial velocity so cancelled turns glide monotonically back to 0 without any bounce.
        let towardsTarget = (clampedTarget - progress) >= 0
        if towardsTarget {
            springVelocity = max(-1.5, min(6.5, initialProgressVelocity))
        } else {
            springVelocity = max(-6.5, min(1.5, initialProgressVelocity))
        }
        // Critically damped omega ~= 5.8 / duration settles smoothly within ~durationHint.
        springAngularFreq = CGFloat(5.8 / max(0.16, durationHint))
        completionHandler = completion
        lastFrameTimestamp = 0

        let link = CADisplayLink(target: self, selector: #selector(handleDisplayLink(_:)))
        if #available(iOS 15.0, *) {
            link.preferredFrameRateRange = CAFrameRateRange(minimum: 60, maximum: 120, preferred: 120)
        }
        link.add(to: .main, forMode: .common)
        displayLink = link
    }

    func stopSpringAnimation() {
        displayLink?.invalidate()
        displayLink = nil
        completionHandler = nil
        onProgressChanged = nil
        lastFrameTimestamp = 0
    }

    @objc private func handleDisplayLink(_ link: CADisplayLink) {
        let now = link.timestamp
        let dt: CGFloat
        if lastFrameTimestamp == 0 {
            dt = CGFloat(min(1.0 / 60.0, link.targetTimestamp - now))
        } else {
            dt = CGFloat(min(1.0 / 24.0, max(1.0 / 240.0, now - lastFrameTimestamp)))
        }
        lastFrameTimestamp = now

        // Exact analytical integration of critically damped harmonic oscillator: x'' + 2*w*x' + w^2*(x - target) = 0
        let w = springAngularFreq
        let x0 = progress - springTarget
        let v0 = springVelocity
        let decay = exp(-w * dt)
        let xNext = (x0 + (v0 + w * x0) * dt) * decay
        let vNext = (v0 - w * (v0 + w * x0) * dt) * decay

        let nextProgress = springTarget + xNext
        springVelocity = vNext

        // Clamp monotonically to [0, 1] and finish once settled within 0.3% of target.
        if abs(xNext) < 0.003 && abs(vNext) < 0.04 {
            let handler = completionHandler
            setProgress(springTarget)
            stopSpringAnimation()
            handler?(true)
            return
        }

        setProgress(nextProgress)
    }

    // MARK: - Curl Setup & Metal Rendering

    private static func normalizedCIImage(from image: UIImage) -> CIImage? {
        guard let cg = image.cgImage else { return nil }
        return CIImage(cgImage: cg)
    }

    private func setupCurlViews(outgoingImage: UIImage, incomingImage: UIImage) {
        outgoingCI = Self.normalizedCIImage(from: outgoingImage)
        incomingCI = Self.normalizedCIImage(from: incomingImage)
        if let outgoingCI {
            outgoingBacksideCI = DuoPageCurlRenderer.makeBacksideImage(
                from: outgoingCI,
                paperColor: paperColor,
                isDarkTheme: isDarkTheme,
                horizontal: horizontal
            )
        }
        if let incomingCI {
            incomingBacksideCI = DuoPageCurlRenderer.makeBacksideImage(
                from: incomingCI,
                paperColor: paperColor,
                isDarkTheme: isDarkTheme,
                horizontal: horizontal
            )
        }

        if let device = metalDevice {
            let mtk = MTKView(frame: bounds, device: device)
            mtk.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            mtk.contentScaleFactor = min(UIScreen.main.scale, 2.0)
            mtk.isOpaque = true
            mtk.backgroundColor = paperColor
            mtk.framebufferOnly = false
            mtk.colorPixelFormat = .bgra8Unorm
            mtk.isPaused = true
            mtk.enableSetNeedsDisplay = true
            mtk.delegate = self
            addSubview(mtk)
            metalView = mtk
        } else {
            let imageView = UIImageView(frame: bounds)
            imageView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            imageView.contentMode = .scaleToFill
            imageView.isOpaque = true
            imageView.backgroundColor = paperColor
            addSubview(imageView)
            fallbackImageView = imageView
        }
    }

    private func requestCurlRedraw() {
        if let metalView {
            metalView.setNeedsDisplay()
        } else if let fallbackImageView, let outgoingCI, let incomingCI {
            let output = DuoPageCurlRenderer.renderCurlImage(
                outgoing: outgoingCI,
                incoming: incomingCI,
                outgoingBackside: outgoingBacksideCI,
                incomingBackside: incomingBacksideCI,
                progress: progress,
                forward: forward,
                horizontal: horizontal,
                rightToLeft: rightToLeft,
                grabCrossFraction: grabCrossFraction,
                isDarkTheme: isDarkTheme
            )
            if let cg = ciContext.createCGImage(output, from: outgoingCI.extent) {
                fallbackImageView.image = UIImage(cgImage: cg, scale: contentScaleFactor, orientation: .up)
            }
        }
    }

    // MARK: - 3D Book Flip Setup & Geometry

    private func setupBookFlipViews(outgoingImage: UIImage, incomingImage: UIImage) {
        outgoingCG = outgoingImage.cgImage
        incomingCG = incomingImage.cgImage

        flipStageView.frame = bounds
        flipStageView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        flipStageView.backgroundColor = paperColor
        flipStageView.isOpaque = true
        addSubview(flipStageView)

        var perspective = CATransform3DIdentity
        perspective.m34 = -1.0 / 1650.0
        flipStageView.layer.sublayerTransform = perspective

        for layer in [staticLeadLayer, staticTrailLayer, turningFrontLayer, turningBackLayer] {
            layer.contentsGravity = .resize
            layer.isOpaque = true
            layer.isDoubleSided = false
            layer.masksToBounds = true
            layer.backgroundColor = paperColor.cgColor
        }

        leadShadowLayer.backgroundColor = UIColor.black.cgColor
        leadShadowLayer.opacity = 0
        staticLeadLayer.addSublayer(leadShadowLayer)

        trailShadowLayer.backgroundColor = UIColor.black.cgColor
        trailShadowLayer.opacity = 0
        staticTrailLayer.addSublayer(trailShadowLayer)

        turningFrontShadeLayer.opacity = 0
        turningFrontLayer.addSublayer(turningFrontShadeLayer)

        turningBackShadeLayer.opacity = 0
        turningBackLayer.addSublayer(turningBackShadeLayer)

        spineCreaseLayer.colors = [
            UIColor.clear.cgColor,
            UIColor.black.withAlphaComponent(isDarkTheme ? 0.34 : 0.14).cgColor,
            UIColor.black.withAlphaComponent(isDarkTheme ? 0.42 : 0.18).cgColor,
            UIColor.clear.cgColor,
        ]
        spineCreaseLayer.locations = [0.0, 0.46, 0.54, 1.0]

        flipStageView.layer.addSublayer(staticLeadLayer)
        flipStageView.layer.addSublayer(staticTrailLayer)
        flipStageView.layer.addSublayer(spineCreaseLayer)
        flipStageView.layer.addSublayer(turningFrontLayer)
        flipStageView.layer.addSublayer(turningBackLayer)

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layoutBookFlipLayers()
        applyBookFlipLayerImages()
        CATransaction.commit()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        if style == .bookFlip || style == .swipe {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layoutBookFlipLayers()
            applyBookFlipProgress(progress)
            CATransaction.commit()
        } else {
            requestCurlRedraw()
        }
    }

    private var effectiveForward: Bool {
        (horizontal && rightToLeft) ? !forward : forward
    }

    private func layoutBookFlipLayers() {
        let w = bounds.width
        let h = bounds.height
        guard w > 1, h > 1 else { return }

        if pagesPerSpread <= 1 {
            // DuoPagedCurlTransitionView.swift hinges 1-up Book flip on the leading binding edge
            // (left in LTR, right in RTL, top in vertical) so a full single sheet turns cleanly.
            staticLeadLayer.isHidden = true
            turningBackLayer.isHidden = true
            spineCreaseLayer.isHidden = true
            staticTrailLayer.isHidden = false
            turningFrontLayer.isHidden = false

            staticTrailLayer.transform = CATransform3DIdentity
            staticTrailLayer.anchorPoint = CGPoint(x: 0.5, y: 0.5)
            staticTrailLayer.frame = CGRect(x: 0, y: 0, width: w, height: h)
            staticTrailLayer.contentsRect = CGRect(x: 0, y: 0, width: 1, height: 1)
            trailShadowLayer.frame = staticTrailLayer.bounds

            turningFrontLayer.transform = CATransform3DIdentity
            turningFrontLayer.contentsRect = CGRect(x: 0, y: 0, width: 1, height: 1)

            if horizontal {
                let hingeOnRight = rightToLeft
                turningFrontLayer.anchorPoint = CGPoint(x: hingeOnRight ? 1 : 0, y: 0.5)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: w, height: h)
                turningFrontLayer.position = CGPoint(x: hingeOnRight ? w : 0, y: h * 0.5)
                turningFrontShadeLayer.startPoint = CGPoint(x: hingeOnRight ? 1 : 0, y: 0.5)
                turningFrontShadeLayer.endPoint = CGPoint(x: hingeOnRight ? 0 : 1, y: 0.5)
            } else {
                turningFrontLayer.anchorPoint = CGPoint(x: 0.5, y: 0)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: w, height: h)
                turningFrontLayer.position = CGPoint(x: w * 0.5, y: 0)
                turningFrontShadeLayer.startPoint = CGPoint(x: 0.5, y: 0)
                turningFrontShadeLayer.endPoint = CGPoint(x: 0.5, y: 1)
            }
            turningFrontShadeLayer.colors = [
                UIColor.black.withAlphaComponent(0.24).cgColor,
                UIColor.black.withAlphaComponent(0.05).cgColor,
                UIColor.white.withAlphaComponent(isDarkTheme ? 0.04 : 0.12).cgColor,
            ]
            turningFrontShadeLayer.frame = turningFrontLayer.bounds
            return
        }

        staticLeadLayer.isHidden = false
        staticTrailLayer.isHidden = false
        spineCreaseLayer.isHidden = false

        if horizontal {
            let spineX = min(w - 1, max(1, spinePosition > 1 ? spinePosition : w * 0.5))
            let leftW = spineX
            let rightW = w - spineX
            let leftFrac = leftW / w

            // Static halves beneath the flipping leaf
            staticLeadLayer.transform = CATransform3DIdentity
            staticLeadLayer.anchorPoint = CGPoint(x: 0.5, y: 0.5)
            staticLeadLayer.frame = CGRect(x: 0, y: 0, width: leftW, height: h)
            staticLeadLayer.contentsRect = CGRect(x: 0, y: 0, width: leftFrac, height: 1)
            leadShadowLayer.frame = staticLeadLayer.bounds

            staticTrailLayer.transform = CATransform3DIdentity
            staticTrailLayer.anchorPoint = CGPoint(x: 0.5, y: 0.5)
            staticTrailLayer.frame = CGRect(x: spineX, y: 0, width: rightW, height: h)
            staticTrailLayer.contentsRect = CGRect(x: leftFrac, y: 0, width: 1 - leftFrac, height: 1)
            trailShadowLayer.frame = staticTrailLayer.bounds

            // Center binding crease shadow
            spineCreaseLayer.startPoint = CGPoint(x: 0, y: 0.5)
            spineCreaseLayer.endPoint = CGPoint(x: 1, y: 0.5)
            spineCreaseLayer.frame = CGRect(x: spineX - 18, y: 0, width: 36, height: h)

            // Turning front & back leaves hinged directly on x = spineX
            turningFrontLayer.transform = CATransform3DIdentity
            turningBackLayer.transform = CATransform3DIdentity

            if effectiveForward {
                // Right leaf lifts from right -> left across spineX
                turningFrontLayer.anchorPoint = CGPoint(x: 0, y: 0.5)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: rightW, height: h)
                turningFrontLayer.position = CGPoint(x: spineX, y: h * 0.5)
                turningFrontLayer.contentsRect = CGRect(x: leftFrac, y: 0, width: 1 - leftFrac, height: 1)

                turningBackLayer.anchorPoint = CGPoint(x: 1, y: 0.5)
                turningBackLayer.bounds = CGRect(x: 0, y: 0, width: leftW, height: h)
                turningBackLayer.position = CGPoint(x: spineX, y: h * 0.5)
                turningBackLayer.contentsRect = CGRect(x: 0, y: 0, width: leftFrac, height: 1)

                turningFrontShadeLayer.startPoint = CGPoint(x: 0, y: 0.5)
                turningFrontShadeLayer.endPoint = CGPoint(x: 1, y: 0.5)
                turningFrontShadeLayer.colors = [
                    UIColor.black.withAlphaComponent(0.28).cgColor,
                    UIColor.black.withAlphaComponent(0.06).cgColor,
                    UIColor.white.withAlphaComponent(isDarkTheme ? 0.04 : 0.14).cgColor,
                ]

                turningBackShadeLayer.startPoint = CGPoint(x: 1, y: 0.5)
                turningBackShadeLayer.endPoint = CGPoint(x: 0, y: 0.5)
                turningBackShadeLayer.colors = [
                    UIColor.black.withAlphaComponent(0.26).cgColor,
                    UIColor.black.withAlphaComponent(0.05).cgColor,
                    UIColor.clear.cgColor,
                ]
            } else {
                // Left leaf lifts from left -> right across spineX
                turningFrontLayer.anchorPoint = CGPoint(x: 1, y: 0.5)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: leftW, height: h)
                turningFrontLayer.position = CGPoint(x: spineX, y: h * 0.5)
                turningFrontLayer.contentsRect = CGRect(x: 0, y: 0, width: leftFrac, height: 1)

                turningBackLayer.anchorPoint = CGPoint(x: 0, y: 0.5)
                turningBackLayer.bounds = CGRect(x: 0, y: 0, width: rightW, height: h)
                turningBackLayer.position = CGPoint(x: spineX, y: h * 0.5)
                turningBackLayer.contentsRect = CGRect(x: leftFrac, y: 0, width: 1 - leftFrac, height: 1)

                turningFrontShadeLayer.startPoint = CGPoint(x: 1, y: 0.5)
                turningFrontShadeLayer.endPoint = CGPoint(x: 0, y: 0.5)
                turningFrontShadeLayer.colors = [
                    UIColor.black.withAlphaComponent(0.28).cgColor,
                    UIColor.black.withAlphaComponent(0.06).cgColor,
                    UIColor.white.withAlphaComponent(isDarkTheme ? 0.04 : 0.14).cgColor,
                ]

                turningBackShadeLayer.startPoint = CGPoint(x: 0, y: 0.5)
                turningBackShadeLayer.endPoint = CGPoint(x: 1, y: 0.5)
                turningBackShadeLayer.colors = [
                    UIColor.black.withAlphaComponent(0.26).cgColor,
                    UIColor.black.withAlphaComponent(0.05).cgColor,
                    UIColor.clear.cgColor,
                ]
            }
            turningFrontShadeLayer.frame = turningFrontLayer.bounds
            turningBackShadeLayer.frame = turningBackLayer.bounds
        } else {
            // Vertical flip-notebook hinge at horizontal midline y = h * 0.5
            let spineY = h * 0.5
            let topH = spineY
            let bottomH = h - spineY

            staticLeadLayer.transform = CATransform3DIdentity
            staticLeadLayer.anchorPoint = CGPoint(x: 0.5, y: 0.5)
            staticLeadLayer.frame = CGRect(x: 0, y: 0, width: w, height: topH)
            staticLeadLayer.contentsRect = CGRect(x: 0, y: 0, width: 1, height: 0.5)
            leadShadowLayer.frame = staticLeadLayer.bounds

            staticTrailLayer.transform = CATransform3DIdentity
            staticTrailLayer.anchorPoint = CGPoint(x: 0.5, y: 0.5)
            staticTrailLayer.frame = CGRect(x: 0, y: spineY, width: w, height: bottomH)
            staticTrailLayer.contentsRect = CGRect(x: 0, y: 0.5, width: 1, height: 0.5)
            trailShadowLayer.frame = staticTrailLayer.bounds

            spineCreaseLayer.startPoint = CGPoint(x: 0.5, y: 0)
            spineCreaseLayer.endPoint = CGPoint(x: 0.5, y: 1)
            spineCreaseLayer.frame = CGRect(x: 0, y: spineY - 16, width: w, height: 32)

            turningFrontLayer.transform = CATransform3DIdentity
            turningBackLayer.transform = CATransform3DIdentity

            if forward {
                turningFrontLayer.anchorPoint = CGPoint(x: 0.5, y: 0)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: w, height: bottomH)
                turningFrontLayer.position = CGPoint(x: w * 0.5, y: spineY)
                turningFrontLayer.contentsRect = CGRect(x: 0, y: 0.5, width: 1, height: 0.5)

                turningBackLayer.anchorPoint = CGPoint(x: 0.5, y: 1)
                turningBackLayer.bounds = CGRect(x: 0, y: 0, width: w, height: topH)
                turningBackLayer.position = CGPoint(x: w * 0.5, y: spineY)
                turningBackLayer.contentsRect = CGRect(x: 0, y: 0, width: 1, height: 0.5)
            } else {
                turningFrontLayer.anchorPoint = CGPoint(x: 0.5, y: 1)
                turningFrontLayer.bounds = CGRect(x: 0, y: 0, width: w, height: topH)
                turningFrontLayer.position = CGPoint(x: w * 0.5, y: spineY)
                turningFrontLayer.contentsRect = CGRect(x: 0, y: 0, width: 1, height: 0.5)

                turningBackLayer.anchorPoint = CGPoint(x: 0.5, y: 0)
                turningBackLayer.bounds = CGRect(x: 0, y: 0, width: w, height: bottomH)
                turningBackLayer.position = CGPoint(x: w * 0.5, y: spineY)
                turningBackLayer.contentsRect = CGRect(x: 0, y: 0.5, width: 1, height: 0.5)
            }
            turningFrontShadeLayer.startPoint = CGPoint(x: 0.5, y: 0)
            turningFrontShadeLayer.endPoint = CGPoint(x: 0.5, y: 1)
            turningFrontShadeLayer.colors = [
                UIColor.black.withAlphaComponent(0.24).cgColor,
                UIColor.clear.cgColor,
            ]
            turningBackShadeLayer.startPoint = CGPoint(x: 0.5, y: 1)
            turningBackShadeLayer.endPoint = CGPoint(x: 0.5, y: 0)
            turningBackShadeLayer.colors = [
                UIColor.black.withAlphaComponent(0.24).cgColor,
                UIColor.clear.cgColor,
            ]
            turningFrontShadeLayer.frame = turningFrontLayer.bounds
            turningBackShadeLayer.frame = turningBackLayer.bounds
        }
    }

    private func applyBookFlipLayerImages() {
        if pagesPerSpread <= 1 {
            // Forward lifts outgoing off the binding edge to reveal incoming; backward lays incoming down over outgoing.
            if forward {
                staticTrailLayer.contents = incomingCG
                turningFrontLayer.contents = outgoingCG
            } else {
                staticTrailLayer.contents = outgoingCG
                turningFrontLayer.contents = incomingCG
            }
            return
        }
        let isForwardAxis = horizontal ? effectiveForward : forward
        if isForwardAxis {
            staticLeadLayer.contents = outgoingCG
            staticTrailLayer.contents = incomingCG
            turningFrontLayer.contents = outgoingCG
            turningBackLayer.contents = incomingCG
        } else {
            staticLeadLayer.contents = incomingCG
            staticTrailLayer.contents = outgoingCG
            turningFrontLayer.contents = outgoingCG
            turningBackLayer.contents = incomingCG
        }
    }

    private func applyBookFlipProgress(_ p: CGFloat) {
        let clamped = min(1.0, max(0.0, p))
        if pagesPerSpread <= 1 {
            let maxShadow: Float = isDarkTheme ? 0.52 : 0.28
            let lift = forward ? clamped : (1.0 - clamped)
            let angle = lift * (.pi * 0.5)
            turningFrontLayer.isHidden = lift >= 0.995
            turningBackLayer.isHidden = true
            if horizontal {
                let signed = rightToLeft ? angle : -angle
                turningFrontLayer.transform = CATransform3DMakeRotation(signed, 0, 1, 0)
            } else {
                turningFrontLayer.transform = CATransform3DMakeRotation(angle, 1, 0, 0)
            }
            turningFrontShadeLayer.opacity = Float(sin(lift * .pi * 0.5)) * 0.78
            trailShadowLayer.opacity = maxShadow * Float(1.0 - lift)
            leadShadowLayer.opacity = 0
            return
        }
        let isFirstHalf = clamped <= 0.5
        let isForwardAxis = horizontal ? effectiveForward : forward

        // Smooth sinusoidal lift/shadow envelope peaks at 90 degrees (progress = 0.5).
        let midPeak = sin(clamped * .pi)
        let maxShadow: Float = isDarkTheme ? 0.52 : 0.28

        spineCreaseLayer.opacity = Float(0.25 + 0.75 * midPeak)

        if isFirstHalf {
            turningFrontLayer.isHidden = false
            turningBackLayer.isHidden = true

            let angle = clamped * .pi // 0 ... pi/2
            if horizontal {
                let signed = isForwardAxis ? -angle : angle
                turningFrontLayer.transform = CATransform3DMakeRotation(signed, 0, 1, 0)
            } else {
                let signed = isForwardAxis ? angle : -angle
                turningFrontLayer.transform = CATransform3DMakeRotation(signed, 1, 0, 0)
            }

            // Dynamic overhead shading darkens the rising leaf subtly as it approaches 90 deg.
            let frontFrac = Float(clamped / 0.5)
            turningFrontShadeLayer.opacity = frontFrac * 0.85

            // Underlying page beneath the lifting leaf starts in shadow and clears as the leaf opens.
            let revealShadow = maxShadow * (1.0 - frontFrac)
            if isForwardAxis {
                trailShadowLayer.opacity = revealShadow
                leadShadowLayer.opacity = 0
            } else {
                leadShadowLayer.opacity = revealShadow
                trailShadowLayer.opacity = 0
            }
        } else {
            turningFrontLayer.isHidden = true
            turningBackLayer.isHidden = false

            let remaining = (1.0 - clamped) * .pi // pi/2 ... 0
            if horizontal {
                let signed = isForwardAxis ? remaining : -remaining
                turningBackLayer.transform = CATransform3DMakeRotation(signed, 0, 1, 0)
            } else {
                let signed = isForwardAxis ? -remaining : remaining
                turningBackLayer.transform = CATransform3DMakeRotation(signed, 1, 0, 0)
            }

            // Settling leaf brightens into flat ambient light as it lays down on the opposite page.
            let backFrac = Float((1.0 - clamped) / 0.5)
            turningBackShadeLayer.opacity = backFrac * 0.85

            // Cast shadow sweeps softly onto the covered page as the leaf lands.
            let coverShadow = maxShadow * (1.0 - backFrac)
            if isForwardAxis {
                leadShadowLayer.opacity = coverShadow
                trailShadowLayer.opacity = 0
            } else {
                trailShadowLayer.opacity = coverShadow
                leadShadowLayer.opacity = 0
            }
        }
    }
}

// MARK: - MTKViewDelegate

extension DuoPagedTurnTransitionView: MTKViewDelegate {
    func mtkView(_ view: MTKView, drawableSizeWillChange size: CGSize) {
        view.setNeedsDisplay()
    }

    func draw(in view: MTKView) {
        guard let outgoingCI,
              let incomingCI,
              let drawable = view.currentDrawable,
              let commandQueue,
              let commandBuffer = commandQueue.makeCommandBuffer() else {
            return
        }

        let drawableSize = view.drawableSize
        guard drawableSize.width > 0, drawableSize.height > 0 else { return }

        let rendered = DuoPageCurlRenderer.renderCurlImage(
            outgoing: outgoingCI,
            incoming: incomingCI,
            outgoingBackside: outgoingBacksideCI,
            incomingBackside: incomingBacksideCI,
            progress: progress,
            forward: forward,
            horizontal: horizontal,
            rightToLeft: rightToLeft,
            grabCrossFraction: grabCrossFraction,
            isDarkTheme: isDarkTheme
        )

        // Scale to match the exact Metal drawable dimensions if needed.
        let srcExtent = rendered.extent
        let finalImage: CIImage
        if abs(srcExtent.width - drawableSize.width) > 0.5 || abs(srcExtent.height - drawableSize.height) > 0.5 {
            let sx = drawableSize.width / max(1, srcExtent.width)
            let sy = drawableSize.height / max(1, srcExtent.height)
            finalImage = rendered.transformed(by: CGAffineTransform(scaleX: sx, y: sy))
        } else {
            finalImage = rendered
        }

        let destination = CIRenderDestination(
            width: Int(drawableSize.width),
            height: Int(drawableSize.height),
            pixelFormat: view.colorPixelFormat,
            commandBuffer: commandBuffer,
            mtlTextureProvider: { () -> MTLTexture in
                drawable.texture
            }
        )
        // CoreImage origin is bottom-left while Metal texture row 0 is top-left; flip on render.
        destination.isFlipped = true
        destination.colorSpace = colorSpace

        do {
            try ciContext.startTask(toRender: finalImage, from: CGRect(origin: .zero, size: drawableSize), to: destination, at: .zero)
        } catch {
            return
        }

        commandBuffer.present(drawable)
        commandBuffer.commit()
    }
}
