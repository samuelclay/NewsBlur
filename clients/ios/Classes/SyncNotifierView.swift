//
//  SyncNotifierView.swift
//  NewsBlur
//
//  Created by Samuel Clay on 2025-01-12.
//  Copyright (c) 2025 NewsBlur. All rights reserved.
//

import UIKit

@objc enum SyncNotifierStyle: Int {
    case offline = 1
    case loading = 2
    case syncing = 3
    case syncingProgress = 4
    case done = 5
}

@objcMembers
class SyncNotifierView: UIView {
    
    // MARK: - Properties

    private enum BandColor {
        static let sunriseGold = UIColor(red: 0xD9 / 255.0, green: 0xA6 / 255.0, blue: 0x21 / 255.0, alpha: 1)
        static let doneGreen = UIColor(red: 0x3D / 255.0, green: 0x8B / 255.0, blue: 0x40 / 255.0, alpha: 1)
        static let offlineCrimson = UIColor(red: 0xC9 / 255.0, green: 0x4A / 255.0, blue: 0x38 / 255.0, alpha: 1)
    }

    private let blurView: UIVisualEffectView = {
        let blur = UIBlurEffect(style: .systemChromeMaterialLight)
        let view = UIVisualEffectView(effect: blur)
        view.translatesAutoresizingMaskIntoConstraints = false
        return view
    }()

    private let surfaceTintView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.isUserInteractionEnabled = false
        return view
    }()

    // SyncNotifierView.swift: 2.5pt top accent band matching ReaderToastCardView.swift (6F Top Band-Strip Card).
    private let topBandTrackView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.clipsToBounds = true
        view.isUserInteractionEnabled = false
        view.accessibilityIdentifier = "sync-notifier-top-band"
        return view
    }()

    private let shimmerLayer: CAGradientLayer = {
        let layer = CAGradientLayer()
        layer.colors = [
            UIColor.white.withAlphaComponent(0).cgColor,
            UIColor.white.withAlphaComponent(0.72).cgColor,
            UIColor.white.withAlphaComponent(0).cgColor,
        ]
        layer.startPoint = CGPoint(x: 0, y: 0.5)
        layer.endPoint = CGPoint(x: 1, y: 0.5)
        return layer
    }()

    private let contentView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.backgroundColor = .clear
        return view
    }()

    private let titleLabel: UILabel = {
        let label = UILabel()
        label.translatesAutoresizingMaskIntoConstraints = false
        label.font = UIFont(name: "WhitneySSm-Medium", size: 12.5) ?? .systemFont(ofSize: 12.5, weight: .medium)
        label.textColor = .label
        label.accessibilityIdentifier = "feed-list-sync-status"
        return label
    }()

    private let accessoryContainer: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        return view
    }()

    private let activityIndicator: UIActivityIndicatorView = {
        let indicator = UIActivityIndicatorView(style: .medium)
        indicator.translatesAutoresizingMaskIntoConstraints = false
        indicator.transform = CGAffineTransform(scaleX: 0.78, y: 0.78)
        indicator.hidesWhenStopped = true
        return indicator
    }()

    private let iconImageView: UIImageView = {
        let imageView = UIImageView()
        imageView.translatesAutoresizingMaskIntoConstraints = false
        imageView.contentMode = .scaleAspectFit
        return imageView
    }()

    private let progressBar: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.backgroundColor = BandColor.sunriseGold
        view.isHidden = true
        return view
    }()

    private let offlineTintView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.backgroundColor = BandColor.offlineCrimson.withAlphaComponent(0.10)
        view.isHidden = true
        return view
    }()

    private let passiveTintView: UIView = {
        let view = UIView()
        view.translatesAutoresizingMaskIntoConstraints = false
        view.backgroundColor = .clear
        view.isHidden = true
        return view
    }()

    private var themeObserver: NSObjectProtocol?
    
    private var progressWidthConstraint: NSLayoutConstraint?
    private var isShowing = false
    private var pendingHide = false
    private var pendingShow = false
    private var pendingShowDuration: TimeInterval = 0
    private var hideWorkItem: DispatchWorkItem?
    private var visibilityGeneration = 0
    
    private var lastSuperviewBounds: CGRect = .zero
    private var lastTrailingAccessoryFrame: CGRect = .null
    // FeedsObjCViewController.m supplies the column because its navigation title view can be narrower.
    weak var horizontalLayoutView: UIView?
    // SyncNotifierView.swift keeps the sync pill clear of a trailing top-bar control such as the Style button.
    weak var trailingAccessoryView: UIView? {
        didSet {
            lastTrailingAccessoryFrame = .null
            updateFrameInSuperview()
        }
    }
    // SyncNotifierView.swift reserves this trailing space while a navigation bar control is not yet laid out.
    var trailingReservedWidth: CGFloat = 0 {
        didSet { updateFrameInSuperview() }
    }
    // FeedsObjCViewController.m uses the navigation title's actual available space on iPad.
    weak var accountNameLabel: UILabel? {
        didSet {
            titleLabel.font = UIFont(name: "WhitneySSm-Medium", size: accountNameLabel == nil ? 12.5 : 11)
                ?? .systemFont(ofSize: accountNameLabel == nil ? 12.5 : 11, weight: .medium)
            activityIndicator.transform = accountNameLabel == nil
                ? CGAffineTransform(scaleX: 0.78, y: 0.78)
                : CGAffineTransform(scaleX: 0.68, y: 0.68)
            layer.cornerRadius = cardCornerRadius
            updateFrameInSuperview()
        }
    }
    var isPresentationSuppressed = false {
        didSet {
            isHidden = isPresentationSuppressed || !isShowing
            updateFrameInSuperview()
        }
    }
    
    var title: String = "" {
        didSet {
            titleLabel.text = title
            titleLabel.accessibilityLabel = title
        }
    }
    
    var style: SyncNotifierStyle = .loading {
        didSet {
            updateStyle()
        }
    }
    
    // MARK: - Constants
    
    private var pillHeight: CGFloat { accountNameLabel == nil ? 28 : 22 }
    private var cardCornerRadius: CGFloat { accountNameLabel == nil ? 9 : 7 }
    private let topBandHeight: CGFloat = 2.5
    private let horizontalPadding: CGFloat = 10
    private let iconSize: CGFloat = 16
    private let animationDuration: TimeInterval = 0.3
    private let screenEdgePadding: CGFloat = 12
    
    // MARK: - Initialization
    
    override init(frame: CGRect) {
        super.init(frame: frame)
        setupView()
    }
    
    required init?(coder: NSCoder) {
        super.init(coder: coder)
        setupView()
    }

    deinit {
        if let themeObserver {
            NotificationCenter.default.removeObserver(themeObserver)
        }
    }
    
    @objc convenience init(title: String) {
        self.init(frame: .zero)
        self.title = title
        self.titleLabel.text = title
        updateFrameInSuperview()
    }
    
    // MARK: - Setup
    
    private func setupView() {
        // Use frame-based layout for outer view positioning (overlay)
        translatesAutoresizingMaskIntoConstraints = true
        clipsToBounds = true
        layer.cornerRadius = cardCornerRadius
        layer.cornerCurve = .continuous

        // Set initial frame (will be repositioned by parent)
        frame = CGRect(x: 0, y: 0, width: 150, height: pillHeight)

        // Add blur background + themed translucent surface
        addSubview(blurView)
        blurView.contentView.addSubview(surfaceTintView)

        // Add tint overlays (hidden by default)
        blurView.contentView.addSubview(offlineTintView)
        blurView.contentView.addSubview(passiveTintView)

        // Add content view on top of blur
        blurView.contentView.addSubview(contentView)

        // Add 6F top band strip (carries shimmer on active sync and progress fill on caching)
        addSubview(topBandTrackView)
        topBandTrackView.layer.addSublayer(shimmerLayer)
        topBandTrackView.addSubview(progressBar)

        // Add label and accessory container
        contentView.addSubview(titleLabel)
        contentView.addSubview(accessoryContainer)

        // Add spinner and icon to accessory container
        accessoryContainer.addSubview(activityIndicator)
        accessoryContainer.addSubview(iconImageView)

        // Crisp hairline border matching ReaderToastCardView.swift
        layer.borderWidth = 1.0 / UIScreen.main.scale

        setupConstraints()
        applyTheme()
        updateStyle()

        themeObserver = NotificationCenter.default.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: UserDefaults.standard,
            queue: .main
        ) { [weak self] _ in
            self?.applyTheme()
            self?.updateStyle()
        }

        // Start hidden and off-screen
        alpha = 0
        transform = CGAffineTransform(translationX: 100, y: 0)
    }

    private func setupConstraints() {
        NSLayoutConstraint.activate([
            blurView.topAnchor.constraint(equalTo: topAnchor),
            blurView.leadingAnchor.constraint(equalTo: leadingAnchor),
            blurView.trailingAnchor.constraint(equalTo: trailingAnchor),
            blurView.bottomAnchor.constraint(equalTo: bottomAnchor),

            surfaceTintView.topAnchor.constraint(equalTo: blurView.contentView.topAnchor),
            surfaceTintView.leadingAnchor.constraint(equalTo: blurView.contentView.leadingAnchor),
            surfaceTintView.trailingAnchor.constraint(equalTo: blurView.contentView.trailingAnchor),
            surfaceTintView.bottomAnchor.constraint(equalTo: blurView.contentView.bottomAnchor),

            offlineTintView.topAnchor.constraint(equalTo: blurView.contentView.topAnchor),
            offlineTintView.leadingAnchor.constraint(equalTo: blurView.contentView.leadingAnchor),
            offlineTintView.trailingAnchor.constraint(equalTo: blurView.contentView.trailingAnchor),
            offlineTintView.bottomAnchor.constraint(equalTo: blurView.contentView.bottomAnchor),

            passiveTintView.topAnchor.constraint(equalTo: blurView.contentView.topAnchor),
            passiveTintView.leadingAnchor.constraint(equalTo: blurView.contentView.leadingAnchor),
            passiveTintView.trailingAnchor.constraint(equalTo: blurView.contentView.trailingAnchor),
            passiveTintView.bottomAnchor.constraint(equalTo: blurView.contentView.bottomAnchor),

            topBandTrackView.topAnchor.constraint(equalTo: topAnchor),
            topBandTrackView.leadingAnchor.constraint(equalTo: leadingAnchor),
            topBandTrackView.trailingAnchor.constraint(equalTo: trailingAnchor),
            topBandTrackView.heightAnchor.constraint(equalToConstant: topBandHeight),

            progressBar.leadingAnchor.constraint(equalTo: topBandTrackView.leadingAnchor),
            progressBar.topAnchor.constraint(equalTo: topBandTrackView.topAnchor),
            progressBar.bottomAnchor.constraint(equalTo: topBandTrackView.bottomAnchor),

            contentView.topAnchor.constraint(equalTo: topBandTrackView.bottomAnchor),
            contentView.leadingAnchor.constraint(equalTo: blurView.contentView.leadingAnchor, constant: horizontalPadding),
            contentView.trailingAnchor.constraint(equalTo: blurView.contentView.trailingAnchor, constant: -horizontalPadding),
            contentView.bottomAnchor.constraint(equalTo: blurView.contentView.bottomAnchor),

            titleLabel.leadingAnchor.constraint(equalTo: contentView.leadingAnchor),
            titleLabel.centerYAnchor.constraint(equalTo: contentView.centerYAnchor),
            titleLabel.trailingAnchor.constraint(lessThanOrEqualTo: accessoryContainer.leadingAnchor, constant: -6),

            accessoryContainer.trailingAnchor.constraint(equalTo: contentView.trailingAnchor),
            accessoryContainer.centerYAnchor.constraint(equalTo: contentView.centerYAnchor),
            accessoryContainer.widthAnchor.constraint(equalToConstant: iconSize),
            accessoryContainer.heightAnchor.constraint(equalToConstant: iconSize),

            activityIndicator.centerXAnchor.constraint(equalTo: accessoryContainer.centerXAnchor),
            activityIndicator.centerYAnchor.constraint(equalTo: accessoryContainer.centerYAnchor),

            iconImageView.centerXAnchor.constraint(equalTo: accessoryContainer.centerXAnchor),
            iconImageView.centerYAnchor.constraint(equalTo: accessoryContainer.centerYAnchor),
            iconImageView.widthAnchor.constraint(equalToConstant: iconSize - 2),
            iconImageView.heightAnchor.constraint(equalToConstant: iconSize - 2),
        ])

        progressWidthConstraint = progressBar.widthAnchor.constraint(equalToConstant: 0)
        progressWidthConstraint?.isActive = true
    }

    private func applyTheme() {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleDark {
            blurView.effect = UIBlurEffect(style: .systemChromeMaterialDark)
            surfaceTintView.backgroundColor = UIColor(red: 28 / 255.0, green: 29 / 255.0, blue: 33 / 255.0, alpha: 0.90)
            layer.borderColor = UIColor.white.withAlphaComponent(0.16).cgColor
            titleLabel.textColor = UIColor(red: 245 / 255.0, green: 243 / 255.0, blue: 238 / 255.0, alpha: 1)
        } else if theme == ThemeStyleMedium {
            blurView.effect = UIBlurEffect(style: .systemChromeMaterialDark)
            surfaceTintView.backgroundColor = UIColor(red: 46 / 255.0, green: 48 / 255.0, blue: 53 / 255.0, alpha: 0.88)
            layer.borderColor = UIColor.white.withAlphaComponent(0.14).cgColor
            titleLabel.textColor = UIColor(red: 243 / 255.0, green: 240 / 255.0, blue: 235 / 255.0, alpha: 1)
        } else if theme == ThemeStyleSepia {
            blurView.effect = UIBlurEffect(style: .systemChromeMaterialLight)
            surfaceTintView.backgroundColor = UIColor(red: 252 / 255.0, green: 244 / 255.0, blue: 230 / 255.0, alpha: 0.93)
            layer.borderColor = UIColor(red: 95 / 255.0, green: 72 / 255.0, blue: 32 / 255.0, alpha: 0.18).cgColor
            titleLabel.textColor = UIColor(red: 44 / 255.0, green: 35 / 255.0, blue: 22 / 255.0, alpha: 1)
        } else {
            blurView.effect = UIBlurEffect(style: .systemChromeMaterialLight)
            surfaceTintView.backgroundColor = UIColor(white: 1.0, alpha: 0.92)
            layer.borderColor = UIColor.black.withAlphaComponent(0.11).cgColor
            titleLabel.textColor = UIColor(red: 29 / 255.0, green: 27 / 255.0, blue: 24 / 255.0, alpha: 1)
        }
    }
    
    // MARK: - Attachment
    
    @objc(attachToView:)
    func attach(to superview: UIView) {
        if self.superview !== superview {
            removeFromSuperview()
            superview.addSubview(self)
        }
        
        superview.bringSubviewToFront(self)
        
        lastSuperviewBounds = superview.bounds
        updateFrameInSuperview()
    }
    
    // MARK: - Sizing
    
    override var intrinsicContentSize: CGSize {
        let labelWidth = titleLabel.intrinsicContentSize.width
        let totalWidth = horizontalPadding + labelWidth + 6 + iconSize + horizontalPadding
        return CGSize(width: totalWidth, height: pillHeight)
    }
    
    private func intrinsicContentSize(for title: String) -> CGSize {
        let font = titleLabel.font ?? UIFont.systemFont(ofSize: 13)
        let labelWidth = (title as NSString).size(withAttributes: [.font: font]).width.rounded(.up)
        let totalWidth = horizontalPadding + labelWidth + 6 + iconSize + horizontalPadding
        return CGSize(width: totalWidth, height: pillHeight)
    }

    private func visibleContentFrame(in superview: UIView) -> CGRect {
        let container = horizontalLayoutView ?? superview
        let safeBounds = superview.convert(container.bounds.inset(by: container.safeAreaInsets), from: container)

        #if targetEnvironment(macCatalyst)
        // SyncNotifierView.swift uses the sidebar margins supplied by FeedsObjCViewController.m, not the window edge.
        return safeBounds.insetBy(dx: superview.directionalLayoutMargins.trailing, dy: 0)
        #else
        guard let window = window else {
            return safeBounds.insetBy(dx: screenEdgePadding, dy: 0)
        }

        let windowSafeBounds = window.bounds
            .inset(by: window.safeAreaInsets)
            .insetBy(dx: screenEdgePadding, dy: 0)
        let windowSafeBoundsInSuperview = superview.convert(windowSafeBounds, from: window)
        let visibleFrame = safeBounds.intersection(windowSafeBoundsInSuperview)

        if visibleFrame.isNull || visibleFrame.width <= 0 {
            return safeBounds.insetBy(dx: screenEdgePadding, dy: 0)
        }

        return visibleFrame
        #endif
    }

    // SyncNotifierView.swift slides the overlay in from the trailing screen edge.
    private var offscreenTransform: CGAffineTransform {
        let distance = frame.width + 20
        return CGAffineTransform(translationX: nbIsRightToLeft ? -distance : distance, y: 0)
    }

    private func measuredTrailingAccessoryFrame(in superview: UIView) -> CGRect? {
        guard let accessory = trailingAccessoryView, !accessory.isHidden, accessory.alpha > 0,
              !accessory.bounds.isEmpty else {
            return nil
        }
        guard accessory.superview === superview ||
              (accessory.window != nil && accessory.window === superview.window) else {
            return nil
        }
        return superview.convert(accessory.bounds, from: accessory)
    }

    private func trailingAccessoryClearance(for accessoryFrame: CGRect, in superview: UIView) -> CGFloat {
        let gap: CGFloat = 8
        #if !targetEnvironment(macCatalyst)
        if #available(iOS 26.0, *), trailingAccessoryView?.superview !== superview {
            // SyncNotifierView.swift accounts for iOS 26/27 Liquid Glass's circular bezel around a 30pt nav bar button.
            return gap + max(0, (44 - accessoryFrame.width) / 2)
        }
        #endif
        return gap
    }

    private func frameInSuperview(for size: CGSize) -> CGRect? {
        guard let superview = superview else { return nil }

        let measuredAccessoryFrame = measuredTrailingAccessoryFrame(in: superview)
        lastTrailingAccessoryFrame = measuredAccessoryFrame ?? .null

        if let accountNameLabel = accountNameLabel, accountNameLabel.superview === superview {
            // SyncNotifierView.swift shares only the account-name row, leaving unread counts below untouched.
            // UIKit has already excluded navigation bar items from this title view's bounds; header subviews
            // such as the Mac Style button are excluded explicitly via trailingAccessoryView.
            // SyncNotifierView.swift places the pill after the name in reading order, so it sits to the left of
            // the name in a right-to-left header.
            let rightToLeft = superview.nbIsRightToLeft
            let nameFrame = accountNameLabel.frame
            var trailingLimit = rightToLeft ? superview.bounds.minX + 4 : superview.bounds.maxX - 4
            if let accessoryFrame = measuredAccessoryFrame {
                let clearance = trailingAccessoryClearance(for: accessoryFrame, in: superview)
                if rightToLeft {
                    if accessoryFrame.maxX < nameFrame.maxX {
                        trailingLimit = max(trailingLimit, accessoryFrame.maxX + clearance)
                    }
                } else if accessoryFrame.minX > nameFrame.minX {
                    trailingLimit = min(trailingLimit, accessoryFrame.minX - clearance)
                }
            } else if trailingReservedWidth > 0,
                      trailingAccessoryView == nil || trailingAccessoryView?.superview === superview {
                if rightToLeft {
                    trailingLimit = max(trailingLimit, superview.bounds.minX + trailingReservedWidth)
                } else {
                    trailingLimit = min(trailingLimit, superview.bounds.maxX - trailingReservedWidth)
                }
            }
            let availableWidth = rightToLeft ? max(0, nameFrame.maxX - trailingLimit)
                : max(0, trailingLimit - nameFrame.minX)
            let nameWidth = accountNameLabel.intrinsicContentSize.width
            let gap: CGFloat = 8
            let showing = (isShowing || pendingShow) && !isPresentationSuppressed
            let minimumStatusWidth = horizontalPadding * 2 + iconSize + 6
            let statusWidth = min(size.width, 130, max(0, availableWidth - gap),
                                  max(minimumStatusWidth, availableWidth - gap - min(nameWidth, 60)))
            let fittedNameWidth = min(nameWidth, max(0, availableWidth - (showing ? statusWidth + gap : 0)))
            accountNameLabel.frame.size.width = fittedNameWidth
            if rightToLeft {
                // SyncNotifierView.swift keeps a right-to-left name attached to its avatar while it narrows.
                accountNameLabel.frame.origin.x = nameFrame.maxX - fittedNameWidth
            }
            titleLabel.isHidden = statusWidth < horizontalPadding * 2 + iconSize + 20
            isAccessibilityElement = titleLabel.isHidden
            accessibilityLabel = titleLabel.isHidden ? title : nil
            let x = rightToLeft ? accountNameLabel.frame.minX - gap - statusWidth : accountNameLabel.frame.maxX + gap
            return CGRect(x: x,
                          y: accountNameLabel.frame.midY - size.height / 2,
                          width: statusWidth, height: size.height)
        }

        titleLabel.isHidden = false
        var visibleFrame = visibleContentFrame(in: superview)
        let rightToLeft = superview.nbIsRightToLeft
        var appliedAccessory = false
        if let accessoryFrame = measuredAccessoryFrame {
            let isOnTrailingSide = rightToLeft
                ? (accessoryFrame.midX < visibleFrame.midX)
                : (accessoryFrame.midX > visibleFrame.midX)
            if isOnTrailingSide {
                let clearance = trailingAccessoryClearance(for: accessoryFrame, in: superview)
                if rightToLeft {
                    let minTrailingX = accessoryFrame.maxX + clearance
                    if minTrailingX > visibleFrame.minX {
                        let delta = minTrailingX - visibleFrame.minX
                        visibleFrame.origin.x = minTrailingX
                        visibleFrame.size.width = max(0, visibleFrame.size.width - delta)
                    }
                } else {
                    let maxTrailingX = accessoryFrame.minX - clearance
                    if maxTrailingX < visibleFrame.maxX {
                        visibleFrame.size.width = max(0, maxTrailingX - visibleFrame.minX)
                    }
                }
                appliedAccessory = true
            }
        }
        if !appliedAccessory && trailingReservedWidth > 0 {
            if rightToLeft {
                visibleFrame.origin.x += trailingReservedWidth
                visibleFrame.size.width = max(0, visibleFrame.size.width - trailingReservedWidth)
            } else {
                visibleFrame.size.width = max(0, visibleFrame.size.width - trailingReservedWidth)
            }
        }
        let safeBounds = superview.bounds.inset(by: superview.safeAreaInsets)
        let width = min(size.width, visibleFrame.width)
        // SyncNotifierView.swift pins the overlay to the trailing edge, which is the left edge right to left.
        let x = rightToLeft ? visibleFrame.minX : max(visibleFrame.minX, visibleFrame.maxX - width)
        let y = safeBounds.minY + (safeBounds.height - size.height) / 2

        return CGRect(x: x, y: y, width: width, height: size.height)
    }

    private func setFrameInSuperview(for size: CGSize) {
        guard let newFrame = frameInSuperview(for: size) else { return }

        // SyncNotifierView.swift must not assign frame while its slide transform is active.
        bounds.size = newFrame.size
        center = CGPoint(x: newFrame.midX, y: newFrame.midY)
    }
    
    private func updateFrameInSuperview(animated: Bool, duration: TimeInterval, targetSize: CGSize) {
        if animated {
            UIView.animate(withDuration: duration) {
                self.setFrameInSuperview(for: targetSize)
                self.layoutIfNeeded()
            }
        } else {
            setFrameInSuperview(for: targetSize)
        }
    }
    
    override func sizeToFit() {
        let size = intrinsicContentSize
        bounds.size = size
    }
    
    @objc func updateFrameInSuperview() {
        updateFrameInSuperview(animated: false, duration: 0, targetSize: intrinsicContentSize)
    }
    
    private func updateFrameInSuperview(animated: Bool, duration: TimeInterval = 0.2) {
        guard superview != nil else { return }
        
        let newSize = intrinsicContentSize
        if animated {
            UIView.animate(withDuration: duration) {
                self.setFrameInSuperview(for: newSize)
                self.layoutIfNeeded()
            }
        } else {
            setFrameInSuperview(for: newSize)
        }
        
        // Keep the offscreen transform correct if we're hidden/not showing (optional safety)
        if !isShowing && alpha == 0 {
            transform = offscreenTransform
        }
    }
    
    // MARK: - Style Updates
    
    private func updateStyle() {
        applyTheme()
        activityIndicator.stopAnimating()
        iconImageView.isHidden = true
        progressBar.isHidden = true
        offlineTintView.isHidden = true
        passiveTintView.isHidden = true
        stopTopBandShimmer()

        let isDark = ThemeManager.shared?.effectiveTheme == ThemeStyleDark
            || ThemeManager.shared?.effectiveTheme == ThemeStyleMedium

        switch style {
            case .loading, .syncing:
                topBandTrackView.backgroundColor = BandColor.sunriseGold
                activityIndicator.color = isDark
                    ? ReaderAppearance.mix(BandColor.sunriseGold, .white, amount: 0.35)
                    : BandColor.sunriseGold
                activityIndicator.startAnimating()
                startTopBandShimmerIfNeeded()

            case .syncingProgress:
                topBandTrackView.backgroundColor = BandColor.sunriseGold.withAlphaComponent(0.24)
                progressBar.backgroundColor = BandColor.sunriseGold
                progressBar.isHidden = false
                iconImageView.image = UIImage(systemName: "arrow.down.circle.fill")
                    ?? UIImage(named: "g_icn_offline")?.withRenderingMode(.alwaysTemplate)
                iconImageView.tintColor = isDark
                    ? ReaderAppearance.mix(BandColor.sunriseGold, .white, amount: 0.35)
                    : BandColor.sunriseGold
                iconImageView.isHidden = false
                passiveTintView.isHidden = false

            case .offline:
                topBandTrackView.backgroundColor = BandColor.offlineCrimson
                iconImageView.image = UIImage(systemName: "wifi.slash")
                    ?? UIImage(named: "g_icn_offline")?.withRenderingMode(.alwaysTemplate)
                iconImageView.tintColor = isDark
                    ? ReaderAppearance.mix(BandColor.offlineCrimson, .white, amount: 0.35)
                    : BandColor.offlineCrimson
                iconImageView.isHidden = false
                offlineTintView.isHidden = false

            case .done:
                topBandTrackView.backgroundColor = BandColor.doneGreen
                iconImageView.image = UIImage(systemName: "checkmark.circle.fill")
                    ?? UIImage(named: "checkmark")?.withRenderingMode(.alwaysTemplate)
                iconImageView.tintColor = isDark
                    ? ReaderAppearance.mix(BandColor.doneGreen, .white, amount: 0.35)
                    : BandColor.doneGreen
                iconImageView.isHidden = false
                passiveTintView.isHidden = false
        }
    }

    private func updateTopBandShimmerGeometry() {
        let bandWidth = topBandTrackView.bounds.width
        let bandHeight = topBandTrackView.bounds.height
        guard bandWidth > 0, bandHeight > 0 else { return }
        let shimmerWidth = max(36, bandWidth * 0.45)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        shimmerLayer.frame = CGRect(x: -shimmerWidth, y: 0, width: shimmerWidth, height: bandHeight)
        CATransaction.commit()
        if style == .loading || style == .syncing {
            startTopBandShimmerIfNeeded()
        }
    }

    private func startTopBandShimmerIfNeeded() {
        guard style == .loading || style == .syncing else { return }
        if UIAccessibility.isReduceMotionEnabled {
            stopTopBandShimmer()
            return
        }
        shimmerLayer.isHidden = false
        let bandWidth = topBandTrackView.bounds.width
        guard bandWidth > 0 else { return }
        let animation = CABasicAnimation(keyPath: "transform.translation.x")
        animation.fromValue = 0
        animation.toValue = bandWidth + shimmerLayer.bounds.width
        animation.duration = 1.35
        animation.repeatCount = .infinity
        animation.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        shimmerLayer.removeAnimation(forKey: "syncBandShimmer")
        shimmerLayer.add(animation, forKey: "syncBandShimmer")
    }

    private func stopTopBandShimmer() {
        shimmerLayer.isHidden = true
        shimmerLayer.removeAllAnimations()
    }
    
    // MARK: - Progress
    
    @objc func setProgress(_ progress: CGFloat) {
        progressWidthConstraint?.isActive = false
        progressWidthConstraint = progressBar.widthAnchor.constraint(equalTo: widthAnchor, multiplier: progress)
        progressWidthConstraint?.isActive = true
        
        UIView.animate(withDuration: 0.5) {
            self.layoutIfNeeded()
        }
    }
    
    // MARK: - Layout
    
    override func layoutSubviews() {
        super.layoutSubviews()
        updateTopBandShimmerGeometry()

        guard let superview = superview else { return }

        let currentAccessoryFrame = measuredTrailingAccessoryFrame(in: superview) ?? .null
        if superview.bounds != lastSuperviewBounds || currentAccessoryFrame != lastTrailingAccessoryFrame {
            lastSuperviewBounds = superview.bounds
            updateFrameInSuperview()
        }
    }
    
    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil {
            updateFrameInSuperview()
            superview?.bringSubviewToFront(self)
            if trailingAccessoryView != nil {
                DispatchQueue.main.async { [weak self] in
                    self?.updateFrameInSuperview()
                }
            }
            if pendingShow {
                let duration = pendingShowDuration
                pendingShow = false
                showIn(duration)
                return
            }
        }
        // Execute pending hide when we get a window
        if window != nil && pendingHide {
            hide()
        }
    }
    
    override func didMoveToSuperview() {
        super.didMoveToSuperview()
        lastSuperviewBounds = superview?.bounds ?? .zero
        updateFrameInSuperview()
        superview?.bringSubviewToFront(self)
    }
    
    // MARK: - Show/Hide Animation
    
    @objc func show() {
        showIn(animationDuration)
    }
    
    @objc func showIn(_ duration: TimeInterval) {
        guard window != nil else {
            pendingHide = false
            pendingShow = true
            pendingShowDuration = duration
            return
        }
        
        // If already showing, don't animate - just ensure visible
        if isShowing {
            return
        }
        
        isShowing = true
        visibilityGeneration += 1
        pendingHide = false
        pendingShow = false
        isHidden = isPresentationSuppressed
        
        // Update frame and z-order before animating
        updateFrameInSuperview()
        superview?.bringSubviewToFront(self)
        
        // Start off-screen to the right
        transform = accountNameLabel == nil ? offscreenTransform : .identity
        alpha = 0
        
        UIView.animate(
            withDuration: duration,
            delay: 0,
            usingSpringWithDamping: 0.8,
            initialSpringVelocity: 0.5,
            options: [.curveEaseOut]
        ) {
            self.alpha = 1
            self.transform = .identity
        }
    }
    
    @objc func hide() {
        hideIn(animationDuration)
    }
    
    @objc func hideNow() {
        hideIn(0)
    }
    
    @objc func hideIn(_ duration: TimeInterval) {
        if pendingShow {
            pendingShow = false
        }
        guard isShowing else { return }
        
        // If no window yet, mark as pending and it will hide when window is set
        guard window != nil else {
            pendingHide = true
            return
        }
        
        pendingHide = false
        isShowing = false
        visibilityGeneration += 1
        let generation = visibilityGeneration
        
        UIView.animate(
            withDuration: duration,
            delay: 0,
            options: [.curveEaseIn]
        ) {
            self.alpha = 0
            self.transform = self.accountNameLabel == nil ? self.offscreenTransform : .identity
            self.updateFrameInSuperview()
        } completion: { _ in
            guard self.visibilityGeneration == generation else { return }
            self.isHidden = true
        }
    }
    
    // MARK: - Convenience Methods for ObjC
    
    @objc func showWithStyle(_ style: SyncNotifierStyle, title: String) {
        showWithStyle(style, title: title, progress: 0)
    }
    
    @objc func showWithStyle(_ style: SyncNotifierStyle, title: String, progress: CGFloat) {
        // Cancel any pending hide timer when showing new content
        cancelPendingHide()
        
        let wasShowing = isShowing
        
        self.style = style
        self.title = title
        setProgress(progress)
        
        if wasShowing {
            // Already visible - animate the content and size change together
            let targetSize = intrinsicContentSize(for: title)
            
            UIView.animate(withDuration: 0.2) {
                self.style = style
                self.title = title
                self.setFrameInSuperview(for: targetSize)
                self.layoutIfNeeded()
            }
        } else {
            // Not visible - animate in
            self.style = style
            self.title = title
            show()
        }
    }
    
    // MARK: - Delayed Hide
    
    /// Cancels any pending hide timer
    private func cancelPendingHide() {
        hideWorkItem?.cancel()
        hideWorkItem = nil
    }
    
    /// Hides the notifier after a delay, canceling any previously scheduled hide
    @objc func hideAfter(_ delay: TimeInterval) {
        // Cancel any existing pending hide
        cancelPendingHide()
        
        // Create new work item for delayed hide
        let workItem = DispatchWorkItem { [weak self] in
            self?.hide()
        }
        hideWorkItem = workItem
        
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: workItem)
    }
}
