//
//  ReaderToastCardView.swift
//  NewsBlur
//
//  Unified 6F Top Band-Strip Card toast for story reader, story list, and status notifications
//  on iOS and Mac Catalyst. Replaces legacy 2013 NBNotifier and centered MBProgressHUD toasts.
//

import UIKit

@objc enum ReaderToastStyle: Int {
    case loading = 0
    case saved = 1
    case success = 2
    case info = 3
    case error = 4
}

/// ReaderToastCardView.swift: floating bottom toast card in the 6F Top Band-Strip style.
/// Crowns a frosted themed card with a 3.5pt top accent band (in the active feed's Band site color
/// while loading, or semantic gold/green/crimson for saved/success/error), a concentric 32pt icon well,
/// 1- or 2-line typography, and an optional outlined Cancel button (loading) or × dismiss button (error).
@objcMembers
final class ReaderToastCardView: UIView {

    // MARK: - Palette

    private enum SemanticColor {
        static let sunriseGold = UIColor(red: 0xD9 / 255.0, green: 0xA6 / 255.0, blue: 0x21 / 255.0, alpha: 1)
        static let successGreen = UIColor(red: 0x3D / 255.0, green: 0x8B / 255.0, blue: 0x40 / 255.0, alpha: 1)
        static let errorCrimson = UIColor(red: 0xC9 / 255.0, green: 0x4A / 255.0, blue: 0x38 / 255.0, alpha: 1)
        static let infoSteel = UIColor(red: 0x2C / 255.0, green: 0x5E / 255.0, blue: 0x8A / 255.0, alpha: 1)
    }

    private struct ThemePalette {
        let blurStyle: UIBlurEffect.Style
        let surfaceOverlay: UIColor
        let borderColor: UIColor
        let titleColor: UIColor
        let subtitleColor: UIColor
        let buttonBorderColor: UIColor
        let buttonTextColor: UIColor
        let dismissBackground: UIColor
        let shadowOpacity: Float
        let isDark: Bool
    }

    private static let cardCornerRadius: CGFloat = 15
    private static let topBandHeight: CGFloat = 3.5
    private static let iconWellSize: CGFloat = 32
    private static let iconWellCornerRadius: CGFloat = 9
    private static let horizontalMargin: CGFloat = 13
    private static let maxCardWidth: CGFloat = 400
    private static let viewTag = 948_606

    // MARK: - Subviews

    /// ReaderToastCardView.swift: clipped inner card holding blur, top band strip, border, and content,
    /// while outer `self` casts the unclipped elevation shadow.
    private let cardContainer = UIView()
    private let blurView = UIVisualEffectView(effect: nil)
    private let surfaceTintView = UIView()
    private let topBandView = UIView()
    private let shimmerLayer = CAGradientLayer()

    private let iconWell = UIView()
    private let spinnerView = ReaderToastSpinnerView()
    private let badgeImageView = UIImageView()

    private let textStack = UIStackView()
    private let titleLabel = UILabel()
    private let subtitleLabel = UILabel()

    private let cancelButton = UIButton(type: .system)
    private let dismissButton = UIButton(type: .system)

    // MARK: - State

    private(set) var style: ReaderToastStyle = .loading
    private(set) var accentColor: UIColor?
    private var cancelHandler: (() -> Void)?
    private var dismissWorkItem: DispatchWorkItem?
    private var presentationGeneration: UInt64 = 0
    private var bottomConstraint: NSLayoutConstraint?
    private var themeObserver: NSObjectProtocol?

    var titleText: String? { titleLabel.text }
    var subtitleText: String? { subtitleLabel.text }
    var isCancelButtonVisible: Bool { !cancelButton.isHidden }
    var isDismissButtonVisible: Bool { !dismissButton.isHidden }
    var topBandBackgroundColor: UIColor? { topBandView.backgroundColor }

    // MARK: - Init

    override init(frame: CGRect) {
        super.init(frame: frame)
        setupView()
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        setupView()
    }

    deinit {
        dismissWorkItem?.cancel()
        if let themeObserver {
            NotificationCenter.default.removeObserver(themeObserver)
        }
    }

    // MARK: - Setup

    private func setupView() {
        translatesAutoresizingMaskIntoConstraints = false
        tag = Self.viewTag
        accessibilityIdentifier = "reader-toast-card"
        clipsToBounds = false

        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOffset = CGSize(width: 0, height: 8)
        layer.shadowRadius = 18

        cardContainer.translatesAutoresizingMaskIntoConstraints = false
        cardContainer.clipsToBounds = true
        cardContainer.layer.cornerRadius = Self.cardCornerRadius
        cardContainer.layer.cornerCurve = .continuous
        cardContainer.layer.borderWidth = 1.0 / UIScreen.main.scale
        addSubview(cardContainer)

        blurView.translatesAutoresizingMaskIntoConstraints = false
        cardContainer.addSubview(blurView)

        surfaceTintView.translatesAutoresizingMaskIntoConstraints = false
        surfaceTintView.isUserInteractionEnabled = false
        cardContainer.addSubview(surfaceTintView)

        topBandView.translatesAutoresizingMaskIntoConstraints = false
        topBandView.clipsToBounds = true
        topBandView.isUserInteractionEnabled = false
        topBandView.accessibilityIdentifier = "reader-toast-top-band"
        cardContainer.addSubview(topBandView)

        shimmerLayer.colors = [
            UIColor.white.withAlphaComponent(0).cgColor,
            UIColor.white.withAlphaComponent(0.75).cgColor,
            UIColor.white.withAlphaComponent(0).cgColor,
        ]
        shimmerLayer.startPoint = CGPoint(x: 0, y: 0.5)
        shimmerLayer.endPoint = CGPoint(x: 1, y: 0.5)
        topBandView.layer.addSublayer(shimmerLayer)

        iconWell.translatesAutoresizingMaskIntoConstraints = false
        iconWell.layer.cornerRadius = Self.iconWellCornerRadius
        iconWell.layer.cornerCurve = .continuous
        iconWell.isUserInteractionEnabled = false

        spinnerView.translatesAutoresizingMaskIntoConstraints = false
        iconWell.addSubview(spinnerView)

        badgeImageView.translatesAutoresizingMaskIntoConstraints = false
        badgeImageView.contentMode = .scaleAspectFit
        iconWell.addSubview(badgeImageView)

        textStack.translatesAutoresizingMaskIntoConstraints = false
        textStack.axis = .vertical
        textStack.alignment = .fill
        textStack.spacing = 2
        textStack.setContentHuggingPriority(.defaultLow, for: .horizontal)
        textStack.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        titleLabel.font = UIFont(name: "WhitneySSm-Semibold", size: 13.5)
            ?? .systemFont(ofSize: 13.5, weight: .semibold)
        titleLabel.numberOfLines = 2
        titleLabel.lineBreakMode = .byTruncatingTail
        titleLabel.accessibilityIdentifier = "reader-toast-title"
        titleLabel.setContentCompressionResistancePriority(.defaultHigh, for: .vertical)
        textStack.addArrangedSubview(titleLabel)

        subtitleLabel.font = UIFont(name: "WhitneySSm-Book", size: 11.5)
            ?? .systemFont(ofSize: 11.5, weight: .regular)
        subtitleLabel.numberOfLines = 1
        subtitleLabel.lineBreakMode = .byTruncatingTail
        subtitleLabel.accessibilityIdentifier = "reader-toast-subtitle"
        subtitleLabel.isHidden = true
        textStack.addArrangedSubview(subtitleLabel)

        cancelButton.translatesAutoresizingMaskIntoConstraints = false
        cancelButton.setTitle(NBLocalization.text("Cancel"), for: .normal)
        cancelButton.titleLabel?.font = UIFont(name: "WhitneySSm-Medium", size: 12)
            ?? .systemFont(ofSize: 12, weight: .semibold)
        cancelButton.contentEdgeInsets = UIEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
        cancelButton.layer.cornerRadius = 8
        cancelButton.layer.cornerCurve = .continuous
        cancelButton.layer.borderWidth = 1
        cancelButton.backgroundColor = .clear
        cancelButton.accessibilityIdentifier = "reader-toast-cancel"
        cancelButton.setContentHuggingPriority(.required, for: .horizontal)
        cancelButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        cancelButton.addTarget(self, action: #selector(handleCancelTap), for: .touchUpInside)
        cancelButton.isHidden = true

        dismissButton.translatesAutoresizingMaskIntoConstraints = false
        let xConfig = UIImage.SymbolConfiguration(pointSize: 11, weight: .semibold)
        dismissButton.setImage(UIImage(systemName: "xmark", withConfiguration: xConfig), for: .normal)
        dismissButton.layer.cornerRadius = 8
        dismissButton.layer.cornerCurve = .continuous
        dismissButton.accessibilityIdentifier = "reader-toast-dismiss"
        dismissButton.accessibilityLabel = NBLocalization.text("Dismiss")
        dismissButton.setContentHuggingPriority(.required, for: .horizontal)
        dismissButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        dismissButton.addTarget(self, action: #selector(handleDismissTap), for: .touchUpInside)
        dismissButton.isHidden = true

        let contentStack = UIStackView(arrangedSubviews: [iconWell, textStack, cancelButton, dismissButton])
        contentStack.translatesAutoresizingMaskIntoConstraints = false
        contentStack.axis = .horizontal
        contentStack.alignment = .center
        contentStack.spacing = 10
        cardContainer.addSubview(contentStack)

        NSLayoutConstraint.activate([
            cardContainer.topAnchor.constraint(equalTo: topAnchor),
            cardContainer.leadingAnchor.constraint(equalTo: leadingAnchor),
            cardContainer.trailingAnchor.constraint(equalTo: trailingAnchor),
            cardContainer.bottomAnchor.constraint(equalTo: bottomAnchor),

            blurView.topAnchor.constraint(equalTo: cardContainer.topAnchor),
            blurView.leadingAnchor.constraint(equalTo: cardContainer.leadingAnchor),
            blurView.trailingAnchor.constraint(equalTo: cardContainer.trailingAnchor),
            blurView.bottomAnchor.constraint(equalTo: cardContainer.bottomAnchor),

            surfaceTintView.topAnchor.constraint(equalTo: cardContainer.topAnchor),
            surfaceTintView.leadingAnchor.constraint(equalTo: cardContainer.leadingAnchor),
            surfaceTintView.trailingAnchor.constraint(equalTo: cardContainer.trailingAnchor),
            surfaceTintView.bottomAnchor.constraint(equalTo: cardContainer.bottomAnchor),

            topBandView.topAnchor.constraint(equalTo: cardContainer.topAnchor),
            topBandView.leadingAnchor.constraint(equalTo: cardContainer.leadingAnchor),
            topBandView.trailingAnchor.constraint(equalTo: cardContainer.trailingAnchor),
            topBandView.heightAnchor.constraint(equalToConstant: Self.topBandHeight),

            iconWell.widthAnchor.constraint(equalToConstant: Self.iconWellSize),
            iconWell.heightAnchor.constraint(equalToConstant: Self.iconWellSize),

            spinnerView.centerXAnchor.constraint(equalTo: iconWell.centerXAnchor),
            spinnerView.centerYAnchor.constraint(equalTo: iconWell.centerYAnchor),
            spinnerView.widthAnchor.constraint(equalToConstant: 16),
            spinnerView.heightAnchor.constraint(equalToConstant: 16),

            badgeImageView.centerXAnchor.constraint(equalTo: iconWell.centerXAnchor),
            badgeImageView.centerYAnchor.constraint(equalTo: iconWell.centerYAnchor),
            badgeImageView.widthAnchor.constraint(equalToConstant: 16),
            badgeImageView.heightAnchor.constraint(equalToConstant: 16),

            contentStack.leadingAnchor.constraint(equalTo: cardContainer.leadingAnchor, constant: 11),
            contentStack.trailingAnchor.constraint(equalTo: cardContainer.trailingAnchor, constant: -11),
            contentStack.topAnchor.constraint(equalTo: topBandView.bottomAnchor, constant: 10),
            contentStack.bottomAnchor.constraint(equalTo: cardContainer.bottomAnchor, constant: -10),

            dismissButton.widthAnchor.constraint(equalToConstant: 26),
            dismissButton.heightAnchor.constraint(equalToConstant: 26),
        ])

        themeObserver = NotificationCenter.default.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: UserDefaults.standard,
            queue: .main
        ) { [weak self] _ in
            self?.applyThemeAndStyle()
        }

        applyThemeAndStyle()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layer.shadowPath = UIBezierPath(
            roundedRect: bounds,
            cornerRadius: Self.cardCornerRadius
        ).cgPath
        updateShimmerGeometry()
    }

    override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        applyThemeAndStyle()
    }

    // MARK: - Configuration & Styling

    func configure(title: String,
                   subtitle: String?,
                   style: ReaderToastStyle,
                   accentColor: UIColor?,
                   cancelHandler: (() -> Void)?,
                   showsDismissButton: Bool) {
        self.style = style
        self.accentColor = accentColor
        self.cancelHandler = cancelHandler

        titleLabel.text = title
        let trimmedSubtitle = subtitle?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        subtitleLabel.text = trimmedSubtitle
        subtitleLabel.isHidden = trimmedSubtitle.isEmpty

        let showsCancel = (style == .loading && cancelHandler != nil)
        cancelButton.isHidden = !showsCancel
        dismissButton.isHidden = showsCancel || !showsDismissButton

        applyThemeAndStyle()
        setNeedsLayout()
    }

    func applyThemeAndStyle() {
        let palette = Self.currentPalette()
        let bandColor = resolvedBandColor()

        blurView.effect = UIBlurEffect(style: palette.blurStyle)
        surfaceTintView.backgroundColor = palette.surfaceOverlay
        cardContainer.layer.borderColor = palette.borderColor.cgColor
        layer.shadowOpacity = palette.shadowOpacity

        topBandView.backgroundColor = bandColor

        let iconWellAlpha: CGFloat = palette.isDark ? 0.30 : 0.13
        iconWell.backgroundColor = bandColor.withAlphaComponent(iconWellAlpha)

        titleLabel.textColor = palette.titleColor
        subtitleLabel.textColor = palette.subtitleColor

        cancelButton.layer.borderColor = palette.buttonBorderColor.cgColor
        cancelButton.setTitleColor(palette.buttonTextColor, for: .normal)

        dismissButton.backgroundColor = palette.dismissBackground
        dismissButton.tintColor = palette.subtitleColor

        let foregroundAccent = palette.isDark
            ? ReaderAppearance.mix(bandColor, .white, amount: 0.45)
            : bandColor

        switch style {
        case .loading:
            spinnerView.isHidden = false
            badgeImageView.isHidden = true
            spinnerView.tintColor = foregroundAccent
            spinnerView.startAnimating()
            startShimmerIfNeeded()
        case .saved:
            spinnerView.stopAnimating()
            spinnerView.isHidden = true
            badgeImageView.isHidden = false
            badgeImageView.image = UIImage(
                systemName: "star.fill",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .semibold)
            )
            badgeImageView.tintColor = foregroundAccent
            stopShimmer()
        case .success:
            spinnerView.stopAnimating()
            spinnerView.isHidden = true
            badgeImageView.isHidden = false
            badgeImageView.image = UIImage(
                systemName: "checkmark.circle.fill",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 16, weight: .semibold)
            )
            badgeImageView.tintColor = foregroundAccent
            stopShimmer()
        case .info:
            spinnerView.stopAnimating()
            spinnerView.isHidden = true
            badgeImageView.isHidden = false
            badgeImageView.image = UIImage(
                systemName: "info.circle.fill",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 16, weight: .semibold)
            )
            badgeImageView.tintColor = foregroundAccent
            stopShimmer()
        case .error:
            spinnerView.stopAnimating()
            spinnerView.isHidden = true
            badgeImageView.isHidden = false
            badgeImageView.image = UIImage(
                systemName: "exclamationmark.circle.fill",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 16, weight: .semibold)
            )
            badgeImageView.tintColor = foregroundAccent
            stopShimmer()
        }
    }

    private func resolvedBandColor() -> UIColor {
        switch style {
        case .loading:
            return accentColor ?? SemanticColor.sunriseGold
        case .saved:
            return SemanticColor.sunriseGold
        case .success:
            return SemanticColor.successGreen
        case .info:
            return accentColor ?? SemanticColor.infoSteel
        case .error:
            return SemanticColor.errorCrimson
        }
    }

    private static func currentPalette() -> ThemePalette {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleDark {
            return ThemePalette(
                blurStyle: .systemChromeMaterialDark,
                surfaceOverlay: UIColor(red: 28 / 255.0, green: 29 / 255.0, blue: 33 / 255.0, alpha: 0.90),
                borderColor: UIColor.white.withAlphaComponent(0.15),
                titleColor: UIColor(red: 245 / 255.0, green: 243 / 255.0, blue: 238 / 255.0, alpha: 1),
                subtitleColor: UIColor(red: 245 / 255.0, green: 243 / 255.0, blue: 238 / 255.0, alpha: 0.56),
                buttonBorderColor: UIColor.white.withAlphaComponent(0.18),
                buttonTextColor: UIColor(red: 245 / 255.0, green: 243 / 255.0, blue: 238 / 255.0, alpha: 0.92),
                dismissBackground: UIColor.white.withAlphaComponent(0.10),
                shadowOpacity: 0.55,
                isDark: true
            )
        } else if theme == ThemeStyleMedium {
            return ThemePalette(
                blurStyle: .systemChromeMaterialDark,
                surfaceOverlay: UIColor(red: 46 / 255.0, green: 48 / 255.0, blue: 53 / 255.0, alpha: 0.88),
                borderColor: UIColor.white.withAlphaComponent(0.13),
                titleColor: UIColor(red: 243 / 255.0, green: 240 / 255.0, blue: 235 / 255.0, alpha: 1),
                subtitleColor: UIColor(red: 243 / 255.0, green: 240 / 255.0, blue: 235 / 255.0, alpha: 0.58),
                buttonBorderColor: UIColor.white.withAlphaComponent(0.16),
                buttonTextColor: UIColor(red: 243 / 255.0, green: 240 / 255.0, blue: 235 / 255.0, alpha: 0.92),
                dismissBackground: UIColor.white.withAlphaComponent(0.10),
                shadowOpacity: 0.42,
                isDark: true
            )
        } else if theme == ThemeStyleSepia {
            return ThemePalette(
                blurStyle: .systemChromeMaterialLight,
                surfaceOverlay: UIColor(red: 252 / 255.0, green: 244 / 255.0, blue: 230 / 255.0, alpha: 0.93),
                borderColor: UIColor(red: 95 / 255.0, green: 72 / 255.0, blue: 32 / 255.0, alpha: 0.18),
                titleColor: UIColor(red: 44 / 255.0, green: 35 / 255.0, blue: 22 / 255.0, alpha: 1),
                subtitleColor: UIColor(red: 44 / 255.0, green: 35 / 255.0, blue: 22 / 255.0, alpha: 0.58),
                buttonBorderColor: UIColor(red: 74 / 255.0, green: 55 / 255.0, blue: 24 / 255.0, alpha: 0.18),
                buttonTextColor: UIColor(red: 44 / 255.0, green: 35 / 255.0, blue: 22 / 255.0, alpha: 0.92),
                dismissBackground: UIColor(red: 74 / 255.0, green: 55 / 255.0, blue: 24 / 255.0, alpha: 0.08),
                shadowOpacity: 0.16,
                isDark: false
            )
        } else {
            return ThemePalette(
                blurStyle: .systemChromeMaterialLight,
                surfaceOverlay: UIColor(white: 1.0, alpha: 0.90),
                borderColor: UIColor.black.withAlphaComponent(0.10),
                titleColor: UIColor(red: 29 / 255.0, green: 27 / 255.0, blue: 24 / 255.0, alpha: 1),
                subtitleColor: UIColor(red: 29 / 255.0, green: 27 / 255.0, blue: 24 / 255.0, alpha: 0.56),
                buttonBorderColor: UIColor.black.withAlphaComponent(0.11),
                buttonTextColor: UIColor(red: 29 / 255.0, green: 27 / 255.0, blue: 24 / 255.0, alpha: 0.92),
                dismissBackground: UIColor.black.withAlphaComponent(0.06),
                shadowOpacity: 0.13,
                isDark: false
            )
        }
    }

    // MARK: - Shimmer

    private func updateShimmerGeometry() {
        let bandWidth = topBandView.bounds.width
        let bandHeight = topBandView.bounds.height
        guard bandWidth > 0, bandHeight > 0 else { return }

        let shimmerWidth = max(60, bandWidth * 0.45)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        shimmerLayer.frame = CGRect(x: -shimmerWidth, y: 0, width: shimmerWidth, height: bandHeight)
        CATransaction.commit()

        if style == .loading {
            startShimmerIfNeeded()
        }
    }

    private func startShimmerIfNeeded() {
        guard style == .loading else { return }
        if UIAccessibility.isReduceMotionEnabled {
            shimmerLayer.isHidden = true
            shimmerLayer.removeAllAnimations()
            return
        }
        shimmerLayer.isHidden = false
        let bandWidth = topBandView.bounds.width
        guard bandWidth > 0 else { return }
        let shimmerWidth = shimmerLayer.bounds.width
        let animation = CABasicAnimation(keyPath: "transform.translation.x")
        animation.fromValue = 0
        animation.toValue = bandWidth + shimmerWidth
        animation.duration = 1.35
        animation.repeatCount = .infinity
        animation.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        shimmerLayer.removeAnimation(forKey: "bandShimmer")
        shimmerLayer.add(animation, forKey: "bandShimmer")
    }

    private func stopShimmer() {
        shimmerLayer.isHidden = true
        shimmerLayer.removeAllAnimations()
    }

    // MARK: - Actions

    @objc private func handleCancelTap() {
        let handler = cancelHandler
        cancelHandler = nil
        dismiss(animated: true)
        handler?()
    }

    @objc private func handleDismissTap() {
        dismiss(animated: true)
    }

    // MARK: - Presentation & Dismissal

    func scheduleAutoDismiss(after delay: TimeInterval) {
        dismissWorkItem?.cancel()
        dismissWorkItem = nil
        guard delay > 0 else { return }
        let generation = presentationGeneration
        let item = DispatchWorkItem { [weak self] in
            guard let self, self.presentationGeneration == generation else { return }
            self.dismiss(animated: true)
        }
        dismissWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: item)
    }

    @objc var currentGeneration: UInt64 {
        return presentationGeneration
    }

    @objc(dismissIfGenerationMatches:animated:)
    func dismiss(ifGenerationMatches token: UInt64, animated: Bool) {
        guard presentationGeneration == token else { return }
        dismiss(animated: animated)
    }

    func dismiss(animated: Bool) {
        dismissWorkItem?.cancel()
        dismissWorkItem = nil
        presentationGeneration &+= 1
        spinnerView.stopAnimating()
        stopShimmer()

        let finish: () -> Void = { [weak self] in
            self?.removeFromSuperview()
        }
        if !animated || UIAccessibility.isReduceMotionEnabled || !UIView.areAnimationsEnabled {
            finish()
            return
        }
        let targetGeneration = presentationGeneration
        UIView.animate(
            withDuration: 0.2,
            delay: 0,
            options: [.curveEaseIn, .beginFromCurrentState, .allowUserInteraction],
            animations: {
                self.alpha = 0
                self.transform = CGAffineTransform(translationX: 0, y: 10).scaledBy(x: 0.98, y: 0.98)
            },
            completion: { _ in
                if self.presentationGeneration == targetGeneration {
                    finish()
                }
            }
        )
    }

    // MARK: - Class Helpers (ObjC & Swift API)

    /// ReaderToastCardView.swift: returns the currently attached toast card in `container`, if any.
    @objc(existingToastInView:)
    static func existingToast(in container: UIView) -> ReaderToastCardView? {
        container.subviews.compactMap { $0 as? ReaderToastCardView }.last
    }

    /// ReaderToastCardView.swift: formats a clean host subtitle like "theverge.com · Text View" from a story dictionary.
    @objc(hostSubtitleForStory:suffix:)
    static func hostSubtitle(forStory story: [AnyHashable: Any]?, suffix: String?) -> String? {
        let raw = (story?["story_permalink"] as? String) ?? ""
        var host = URL(string: raw)?.host?.lowercased() ?? ""
        if host.hasPrefix("www.") {
            host = String(host.dropFirst(4))
        }
        let cleanSuffix = suffix?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !host.isEmpty && !cleanSuffix.isEmpty {
            return "\(host) · \(cleanSuffix)"
        }
        if !host.isEmpty {
            return host
        }
        return cleanSuffix.isEmpty ? nil : cleanSuffix
    }

    /// ReaderToastCardView.swift: presents or updates a single 6F Top Band-Strip toast card anchored near the
    /// bottom of `container` at `bottomOffset` above the container's bottom safe area.
    @discardableResult
    @objc(showInView:title:subtitle:style:accentColor:cancelHandler:showsDismissButton:autoDismissAfter:bottomOffset:)
    static func show(in container: UIView,
                     title: String,
                     subtitle: String?,
                     style: ReaderToastStyle,
                     accentColor: UIColor?,
                     cancelHandler: (() -> Void)?,
                     showsDismissButton: Bool,
                     autoDismissAfter: TimeInterval,
                     bottomOffset: CGFloat) -> ReaderToastCardView {
        let existing = existingToast(in: container)
        let toast = existing ?? ReaderToastCardView(frame: .zero)
        let isNew = (existing == nil)

        toast.dismissWorkItem?.cancel()
        toast.dismissWorkItem = nil
        toast.presentationGeneration &+= 1
        toast.layer.removeAllAnimations()

        toast.configure(
            title: title,
            subtitle: subtitle,
            style: style,
            accentColor: accentColor,
            cancelHandler: cancelHandler,
            showsDismissButton: showsDismissButton
        )

        if isNew {
            container.addSubview(toast)
            let leading = toast.leadingAnchor.constraint(
                greaterThanOrEqualTo: container.safeAreaLayoutGuide.leadingAnchor,
                constant: horizontalMargin
            )
            let trailing = toast.trailingAnchor.constraint(
                lessThanOrEqualTo: container.safeAreaLayoutGuide.trailingAnchor,
                constant: -horizontalMargin
            )
            let preferredWidth = toast.widthAnchor.constraint(
                equalTo: container.safeAreaLayoutGuide.widthAnchor,
                constant: -(horizontalMargin * 2)
            )
            preferredWidth.priority = .defaultHigh
            let maxWidth = toast.widthAnchor.constraint(lessThanOrEqualToConstant: maxCardWidth)
            let centerX = toast.centerXAnchor.constraint(equalTo: container.safeAreaLayoutGuide.centerXAnchor)
            let bottom = toast.bottomAnchor.constraint(
                equalTo: container.safeAreaLayoutGuide.bottomAnchor,
                constant: -bottomOffset
            )
            toast.bottomConstraint = bottom

            NSLayoutConstraint.activate([leading, trailing, preferredWidth, maxWidth, centerX, bottom])
            container.bringSubviewToFront(toast)
            container.layoutIfNeeded()

            if UIAccessibility.isReduceMotionEnabled || !UIView.areAnimationsEnabled {
                toast.alpha = 1
                toast.transform = .identity
            } else {
                toast.alpha = 0
                toast.transform = CGAffineTransform(translationX: 0, y: 14).scaledBy(x: 0.97, y: 0.97)
                UIView.animate(
                    withDuration: 0.32,
                    delay: 0,
                    usingSpringWithDamping: 0.85,
                    initialSpringVelocity: 0.25,
                    options: [.beginFromCurrentState, .allowUserInteraction],
                    animations: {
                        toast.alpha = 1
                        toast.transform = .identity
                    }
                )
            }
        } else {
            toast.bottomConstraint?.constant = -bottomOffset
            container.bringSubviewToFront(toast)
            UIView.animate(
                withDuration: 0.18,
                delay: 0,
                options: [.beginFromCurrentState, .allowUserInteraction],
                animations: {
                    toast.alpha = 1
                    toast.transform = .identity
                    container.layoutIfNeeded()
                }
            )
        }

        toast.scheduleAutoDismiss(after: autoDismissAfter)
        return toast
    }

    @objc(hideInView:animated:)
    static func hide(in container: UIView, animated: Bool) {
        for subview in container.subviews {
            if let toast = subview as? ReaderToastCardView {
                toast.dismiss(animated: animated)
            }
        }
    }

    @objc(hideLoadingInView:animated:)
    static func hideLoading(in container: UIView, animated: Bool) {
        for subview in container.subviews {
            if let toast = subview as? ReaderToastCardView, toast.style == .loading {
                toast.dismiss(animated: animated)
            }
        }
    }
}

/// ReaderToastCardView.swift: crisp 16pt circular arc spinner matching the 6F Top Band-Strip card design.
private final class ReaderToastSpinnerView: UIView {
    private let trackLayer = CAShapeLayer()
    private let arcLayer = CAShapeLayer()
    private var animating = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        isUserInteractionEnabled = false
        trackLayer.fillColor = UIColor.clear.cgColor
        trackLayer.lineWidth = 2
        layer.addSublayer(trackLayer)

        arcLayer.fillColor = UIColor.clear.cgColor
        arcLayer.lineWidth = 2
        arcLayer.lineCap = .round
        arcLayer.strokeStart = 0
        arcLayer.strokeEnd = 0.28
        layer.addSublayer(arcLayer)
    }

    required init?(coder: NSCoder) {
        fatalError("ReaderToastSpinnerView in ReaderToastCardView.swift is constructed programmatically")
    }

    override func tintColorDidChange() {
        super.tintColorDidChange()
        updateColors()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        let path = UIBezierPath(
            arcCenter: CGPoint(x: bounds.midX, y: bounds.midY),
            radius: max(1, min(bounds.width, bounds.height) / 2 - 1),
            startAngle: -.pi / 2,
            endAngle: 1.5 * .pi,
            clockwise: true
        ).cgPath
        trackLayer.path = path
        arcLayer.path = path
        updateColors()
    }

    private func updateColors() {
        trackLayer.strokeColor = tintColor.withAlphaComponent(0.24).cgColor
        arcLayer.strokeColor = tintColor.cgColor
    }

    func startAnimating() {
        guard !animating else { return }
        animating = true
        if UIAccessibility.isReduceMotionEnabled {
            arcLayer.strokeEnd = 0.72
            return
        }
        arcLayer.strokeEnd = 0.28
        let spin = CABasicAnimation(keyPath: "transform.rotation.z")
        spin.fromValue = 0
        spin.toValue = Double.pi * 2
        spin.duration = 0.82
        spin.repeatCount = .infinity
        spin.isRemovedOnCompletion = false
        layer.add(spin, forKey: "toastSpin")
    }

    func stopAnimating() {
        animating = false
        layer.removeAnimation(forKey: "toastSpin")
    }
}
