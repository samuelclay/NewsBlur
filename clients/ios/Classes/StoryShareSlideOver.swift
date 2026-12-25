//
//  StoryShareSlideOver.swift
//  NewsBlur
//
//  S10 Native Undimmed Story Share slide-over UI and presenter:
//  - iPhone: native undimmed UISheetPresentationController (compact peek + medium detents,
//    live-scrollable story behind, Expand/Compact toggle synced with native grabber).
//  - iPad & macOS Catalyst: undimmed, non-blocking floating bottom-right corner slide-over card
//    (344pt wide, 16pt margins above software keyboard, 18pt continuous corners, hairline border,
//    soft elevation shadow, Compact ↔ Expand toggle).
//

import UIKit
import WebKit

// MARK: - Composer Mode

/// StoryShareSlideOver.swift: normalized composer modes for the S10 Story Share slide-over.
@objc enum StoryShareComposerMode: Int {
    case share = 0
    case editShare = 1
    case reply = 2
    case editReply = 3

    init(typeString: String?) {
        switch typeString {
        case "edit-share":
            self = .editShare
        case "reply":
            self = .reply
        case "edit-reply":
            self = .editReply
        default:
            self = .share
        }
    }

    var isShareMode: Bool {
        self == .share || self == .editShare
    }

    var isReplyMode: Bool {
        self == .reply || self == .editReply
    }

    func headerTitle(replyUsername: String?) -> String {
        switch self {
        case .share:
            return NBLocalization.text("Share to Blurblog")
        case .editShare:
            return NBLocalization.text("Edit share")
        case .reply:
            let clean = (replyUsername ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if clean.isEmpty {
                return NBLocalization.text("Reply")
            }
            let handle = clean.hasPrefix("@") ? clean : "@\(clean)"
            return String(format: NBLocalization.text("Reply to %@"), handle)
        case .editReply:
            return NBLocalization.text("Edit reply")
        }
    }

    var placeholderText: String {
        isReplyMode
            ? NBLocalization.text("Write a reply…")
            : NBLocalization.text("Add a comment (optional)…")
    }

    func submitTitle(hasComment: Bool, hasQuote: Bool) -> String {
        switch self {
        case .share:
            return (hasComment || hasQuote)
                ? NBLocalization.text("Share with comment")
                : NBLocalization.text("Share")
        case .editShare:
            return NBLocalization.text("Update")
        case .reply:
            return NBLocalization.text("Reply")
        case .editReply:
            return NBLocalization.text("Save reply")
        }
    }

    func isSubmitEnabled(hasComment: Bool) -> Bool {
        isShareMode ? true : hasComment
    }
}

// MARK: - Composer UI

/// StoryShareSlideOver.swift: builds, lays out, and themes the S10 composer hierarchy inside
/// ShareViewController's view across Light, Sepia, Gray (Medium), and Dark (Black) themes.
@objcMembers
final class StoryShareComposerUI: NSObject {

    private weak var owner: ShareViewController?
    private weak var hostView: UIView?

    private let contentStack = UIStackView()
    private let headerRow = UIStackView()
    private let expandToggleButton = UIButton(type: .system)
    private var closeButton: UIButton?

    // Quote card: square left edge with a crisp straight 3pt vertical accent bar (NEVER curved!).
    private let quoteCardContainer = UIView()
    private let quoteAccentBar = UIView()
    private let quoteLabel = UILabel()
    private let removeQuoteButton = UIButton(type: .system)

    private let commentPlaceholderLabel = UILabel()
    private let quoteHintContainer = UIStackView()
    private let quoteHintIcon = UIImageView()
    private let quoteHintLabel = UILabel()

    private let footerRow = UIStackView()
    private let leadingActionsStack = UIStackView()
    private let quotePickerButton = UIButton(type: .system)
    private let deleteShareButton = UIButton(type: .system)

    private var stackTopConstraint: NSLayoutConstraint?
    private var stackBottomConstraint: NSLayoutConstraint?
    private var commentMinHeightConstraint: NSLayoutConstraint?

    private var currentMode: StoryShareComposerMode = .share
    private var replyUsername: String?
    private var isExpanded = false
    private var hasQuote = false
    private var keyboardOverlap: CGFloat = 0
    private var hintDismissWorkItem: DispatchWorkItem?
    private var themeObserver: NSObjectProtocol?

    var isQuoteCardVisible: Bool {
        !quoteCardContainer.isHidden
    }

    var isDeleteButtonVisible: Bool {
        !deleteShareButton.isHidden
    }

    var isQuoteButtonVisible: Bool {
        !quotePickerButton.isHidden
    }

    var expandToggleTitle: String? {
        expandToggleButton.title(for: .normal)
    }

    var quotePreviewText: String? {
        quoteLabel.text
    }

    var isQuoteHintVisible: Bool {
        !quoteHintContainer.isHidden
    }

    var quotePickerMenu: UIMenu? {
        quotePickerButton.menu
    }

    var quotePickerShowsMenuAsPrimaryAction: Bool {
        quotePickerButton.showsMenuAsPrimaryAction
    }

    deinit {
        hintDismissWorkItem?.cancel()
        if let themeObserver {
            NotificationCenter.default.removeObserver(themeObserver)
        }
    }

    func install(in controller: ShareViewController) {
        owner = controller
        guard let rootView = controller.view else { return }
        hostView = rootView

        // S10 design intentionally omits redundant story title previews from the share sheet.
        if let redundantTitle = controller.storyTitle {
            redundantTitle.isHidden = true
            redundantTitle.text = nil
            redundantTitle.removeFromSuperview()
        }

        if controller.commentField == nil {
            let textView = UITextView(frame: .zero)
            textView.autocapitalizationType = .sentences
            controller.commentField = textView
        }
        guard let commentField = controller.commentField else { return }

        // Header label
        let headerLabel = UILabel()
        headerLabel.translatesAutoresizingMaskIntoConstraints = false
        headerLabel.text = StoryShareComposerMode.share.headerTitle(replyUsername: nil)
        headerLabel.font = .systemFont(ofSize: 17.5, weight: .bold)
        headerLabel.textAlignment = .left
        headerLabel.numberOfLines = 1
        headerLabel.adjustsFontSizeToFitWidth = true
        headerLabel.minimumScaleFactor = 0.82
        headerLabel.accessibilityIdentifier = "share-header-title"
        headerLabel.setContentHuggingPriority(.defaultLow, for: .horizontal)
        headerLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        controller.headerLabel = headerLabel

        // Expand / Compact detent toggle button
        expandToggleButton.translatesAutoresizingMaskIntoConstraints = false
        expandToggleButton.titleLabel?.font = .systemFont(ofSize: 12, weight: .semibold)
        expandToggleButton.contentEdgeInsets = UIEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
        expandToggleButton.imageEdgeInsets = UIEdgeInsets(top: 0, left: -2, bottom: 0, right: 4)
        expandToggleButton.layer.cornerRadius = 13
        expandToggleButton.layer.cornerCurve = .continuous
        expandToggleButton.accessibilityIdentifier = "share-expand-toggle"
        expandToggleButton.setContentHuggingPriority(.required, for: .horizontal)
        expandToggleButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        expandToggleButton.addTarget(controller, action: #selector(ShareViewController.toggleExpandedDetent), for: .touchUpInside)

        // Circular × close button matching WindowLightSheetHeader
        let closeBtn = WindowLightSheetHelper.makeCloseButton(
            target: controller,
            action: #selector(ShareViewController.doCancelButton(_:))
        )
        closeBtn.tag = 9201
        closeBtn.accessibilityIdentifier = "share-close-button"
        closeBtn.setContentHuggingPriority(.required, for: .horizontal)
        closeBtn.setContentCompressionResistancePriority(.required, for: .horizontal)
        self.closeButton = closeBtn

        headerRow.translatesAutoresizingMaskIntoConstraints = false
        headerRow.axis = .horizontal
        headerRow.alignment = .center
        headerRow.spacing = 6
        headerRow.addArrangedSubview(headerLabel)
        headerRow.addArrangedSubview(expandToggleButton)
        headerRow.addArrangedSubview(closeBtn)

        // Quote card: crisp straight vertical 3pt bar on the square left edge (NO curved left border!).
        quoteCardContainer.translatesAutoresizingMaskIntoConstraints = false
        quoteCardContainer.clipsToBounds = true
        quoteCardContainer.layer.cornerRadius = 10
        quoteCardContainer.layer.cornerCurve = .continuous
        quoteCardContainer.layer.maskedCorners = [.layerMaxXMinYCorner, .layerMaxXMaxYCorner]
        quoteCardContainer.accessibilityIdentifier = "share-quote-card"
        quoteCardContainer.isHidden = true

        quoteAccentBar.translatesAutoresizingMaskIntoConstraints = false
        quoteAccentBar.layer.cornerRadius = 0
        quoteAccentBar.isUserInteractionEnabled = false
        quoteAccentBar.accessibilityIdentifier = "share-quote-accent-bar"
        quoteCardContainer.addSubview(quoteAccentBar)

        quoteLabel.translatesAutoresizingMaskIntoConstraints = false
        quoteLabel.font = .italicSystemFont(ofSize: 13.5)
        quoteLabel.numberOfLines = 2
        quoteLabel.lineBreakMode = .byTruncatingTail
        quoteLabel.accessibilityIdentifier = "share-quote-label"
        quoteLabel.setContentCompressionResistancePriority(.required, for: .vertical)
        quoteCardContainer.addSubview(quoteLabel)

        let removeConfig = UIImage.SymbolConfiguration(pointSize: 11, weight: .bold)
        removeQuoteButton.translatesAutoresizingMaskIntoConstraints = false
        removeQuoteButton.setImage(UIImage(systemName: "xmark", withConfiguration: removeConfig), for: .normal)
        removeQuoteButton.accessibilityIdentifier = "share-remove-quote-button"
        removeQuoteButton.accessibilityLabel = NBLocalization.text("Remove quote")
        removeQuoteButton.addTarget(self, action: #selector(handleRemoveQuoteTap), for: .touchUpInside)
        quoteCardContainer.addSubview(removeQuoteButton)

        NSLayoutConstraint.activate([
            quoteAccentBar.leadingAnchor.constraint(equalTo: quoteCardContainer.leadingAnchor),
            quoteAccentBar.topAnchor.constraint(equalTo: quoteCardContainer.topAnchor),
            quoteAccentBar.bottomAnchor.constraint(equalTo: quoteCardContainer.bottomAnchor),
            quoteAccentBar.widthAnchor.constraint(equalToConstant: 3),

            quoteLabel.leadingAnchor.constraint(equalTo: quoteAccentBar.trailingAnchor, constant: 10),
            quoteLabel.topAnchor.constraint(equalTo: quoteCardContainer.topAnchor, constant: 8),
            quoteLabel.bottomAnchor.constraint(equalTo: quoteCardContainer.bottomAnchor, constant: -8),
            quoteLabel.trailingAnchor.constraint(equalTo: removeQuoteButton.leadingAnchor, constant: -4),

            removeQuoteButton.trailingAnchor.constraint(equalTo: quoteCardContainer.trailingAnchor, constant: -4),
            removeQuoteButton.centerYAnchor.constraint(equalTo: quoteCardContainer.centerYAnchor),
            removeQuoteButton.widthAnchor.constraint(equalToConstant: 28),
            removeQuoteButton.heightAnchor.constraint(equalToConstant: 28),
        ])

        // Comment UITextView
        commentField.removeFromSuperview()
        commentField.translatesAutoresizingMaskIntoConstraints = false
        commentField.layer.borderWidth = 0.75
        commentField.layer.cornerRadius = 12
        commentField.layer.cornerCurve = .continuous
        commentField.textContainerInset = UIEdgeInsets(top: 10, left: 10, bottom: 10, right: 10)
        commentField.font = .systemFont(ofSize: 15)
        commentField.isScrollEnabled = true
        commentField.alwaysBounceVertical = false
        commentField.accessibilityIdentifier = "share-comment-field"
        commentField.setContentHuggingPriority(.defaultLow, for: .vertical)
        commentField.setContentCompressionResistancePriority(.defaultLow, for: .vertical)

        commentPlaceholderLabel.translatesAutoresizingMaskIntoConstraints = false
        commentPlaceholderLabel.font = .systemFont(ofSize: 15)
        commentPlaceholderLabel.numberOfLines = 1
        commentPlaceholderLabel.isUserInteractionEnabled = false
        commentPlaceholderLabel.accessibilityIdentifier = "share-comment-placeholder"
        commentField.addSubview(commentPlaceholderLabel)
        NSLayoutConstraint.activate([
            commentPlaceholderLabel.topAnchor.constraint(equalTo: commentField.topAnchor, constant: 10),
            commentPlaceholderLabel.leadingAnchor.constraint(equalTo: commentField.leadingAnchor, constant: 15),
            commentPlaceholderLabel.trailingAnchor.constraint(lessThanOrEqualTo: commentField.trailingAnchor, constant: -15),
        ])

        // Gentle inline quote hint (shown only when tapping Quote with 0 highlights & no active selection)
        let hintIconConfig = UIImage.SymbolConfiguration(pointSize: 11, weight: .semibold)
        quoteHintIcon.translatesAutoresizingMaskIntoConstraints = false
        quoteHintIcon.image = UIImage(systemName: "quote.opening", withConfiguration: hintIconConfig)
        quoteHintIcon.contentMode = .scaleAspectFit
        quoteHintIcon.setContentHuggingPriority(.required, for: .horizontal)

        quoteHintLabel.translatesAutoresizingMaskIntoConstraints = false
        quoteHintLabel.text = NBLocalization.text("Select text in the story above to quote")
        quoteHintLabel.font = .systemFont(ofSize: 12, weight: .medium)
        quoteHintLabel.numberOfLines = 1
        quoteHintLabel.adjustsFontSizeToFitWidth = true
        quoteHintLabel.minimumScaleFactor = 0.85

        quoteHintContainer.translatesAutoresizingMaskIntoConstraints = false
        quoteHintContainer.axis = .horizontal
        quoteHintContainer.alignment = .center
        quoteHintContainer.spacing = 6
        quoteHintContainer.accessibilityIdentifier = "share-quote-hint"
        quoteHintContainer.addArrangedSubview(quoteHintIcon)
        quoteHintContainer.addArrangedSubview(quoteHintLabel)
        quoteHintContainer.isHidden = true

        // Footer leading actions: Quote + Delete share
        let quoteIconConfig = UIImage.SymbolConfiguration(pointSize: 12, weight: .semibold)
        quotePickerButton.translatesAutoresizingMaskIntoConstraints = false
        quotePickerButton.setImage(UIImage(systemName: "quote.opening", withConfiguration: quoteIconConfig), for: .normal)
        quotePickerButton.setTitle(NBLocalization.text("Quote"), for: .normal)
        quotePickerButton.titleLabel?.font = .systemFont(ofSize: 13.5, weight: .semibold)
        quotePickerButton.contentEdgeInsets = UIEdgeInsets(top: 7, left: 10, bottom: 7, right: 11)
        quotePickerButton.imageEdgeInsets = UIEdgeInsets(top: 0, left: -2, bottom: 0, right: 4)
        quotePickerButton.layer.cornerRadius = 10
        quotePickerButton.layer.cornerCurve = .continuous
        quotePickerButton.layer.borderWidth = 0.75
        quotePickerButton.accessibilityIdentifier = "share-quote-button"
        quotePickerButton.setContentHuggingPriority(.required, for: .horizontal)
        quotePickerButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        quotePickerButton.addTarget(self, action: #selector(handleQuotePickerTap), for: .touchUpInside)

        deleteShareButton.translatesAutoresizingMaskIntoConstraints = false
        deleteShareButton.setTitle(NBLocalization.text("Delete share"), for: .normal)
        deleteShareButton.titleLabel?.font = .systemFont(ofSize: 13.5, weight: .semibold)
        deleteShareButton.contentEdgeInsets = UIEdgeInsets(top: 7, left: 6, bottom: 7, right: 6)
        deleteShareButton.accessibilityIdentifier = "share-delete-button"
        deleteShareButton.setContentHuggingPriority(.required, for: .horizontal)
        deleteShareButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        deleteShareButton.addTarget(controller, action: #selector(ShareViewController.doDeleteShare(_:)), for: .touchUpInside)
        deleteShareButton.isHidden = true

        leadingActionsStack.translatesAutoresizingMaskIntoConstraints = false
        leadingActionsStack.axis = .horizontal
        leadingActionsStack.alignment = .center
        leadingActionsStack.spacing = 6
        leadingActionsStack.addArrangedSubview(quotePickerButton)
        leadingActionsStack.addArrangedSubview(deleteShareButton)

        // Primary CTA button (NewsBlur green)
        let submitBtn = UIButton(type: .custom)
        submitBtn.translatesAutoresizingMaskIntoConstraints = false
        submitBtn.setTitle(NBLocalization.text("Share"), for: .normal)
        submitBtn.titleLabel?.font = .systemFont(ofSize: 14, weight: .semibold)
        submitBtn.setTitleColor(.white, for: .normal)
        submitBtn.layer.cornerRadius = 11
        submitBtn.layer.cornerCurve = .continuous
        submitBtn.contentEdgeInsets = UIEdgeInsets(top: 9, left: 16, bottom: 9, right: 16)
        submitBtn.accessibilityIdentifier = "share-submit-button"
        submitBtn.setContentHuggingPriority(.required, for: .horizontal)
        submitBtn.setContentCompressionResistancePriority(.required, for: .horizontal)
        submitBtn.addTarget(controller, action: #selector(ShareViewController.doShareThisStory(_:)), for: .touchUpInside)
        controller.inlineSubmitButton = submitBtn

        let footerSpacer = UIView()
        footerSpacer.translatesAutoresizingMaskIntoConstraints = false
        footerSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        footerSpacer.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        footerRow.translatesAutoresizingMaskIntoConstraints = false
        footerRow.axis = .horizontal
        footerRow.alignment = .center
        footerRow.spacing = 8
        footerRow.addArrangedSubview(leadingActionsStack)
        footerRow.addArrangedSubview(footerSpacer)
        footerRow.addArrangedSubview(submitBtn)

        // Main vertical stack
        contentStack.translatesAutoresizingMaskIntoConstraints = false
        contentStack.axis = .vertical
        contentStack.alignment = .fill
        contentStack.spacing = 8
        contentStack.addArrangedSubview(headerRow)
        contentStack.addArrangedSubview(quoteCardContainer)
        contentStack.addArrangedSubview(commentField)
        contentStack.addArrangedSubview(quoteHintContainer)
        contentStack.addArrangedSubview(footerRow)
        contentStack.setCustomSpacing(10, after: commentField)
        rootView.addSubview(contentStack)

        let topConstraint = contentStack.topAnchor.constraint(equalTo: rootView.safeAreaLayoutGuide.topAnchor, constant: 12)
        let bottomConstraint = contentStack.bottomAnchor.constraint(equalTo: rootView.bottomAnchor, constant: -12)
        let minHeight = commentField.heightAnchor.constraint(greaterThanOrEqualToConstant: 56)
        minHeight.priority = .defaultHigh
        let submitHeight = submitBtn.heightAnchor.constraint(equalToConstant: 38)
        let submitMinWidth = submitBtn.widthAnchor.constraint(greaterThanOrEqualToConstant: 78)
        let headerHeight = headerRow.heightAnchor.constraint(equalToConstant: 34)

        stackTopConstraint = topConstraint
        stackBottomConstraint = bottomConstraint
        commentMinHeightConstraint = minHeight

        NSLayoutConstraint.activate([
            topConstraint,
            bottomConstraint,
            contentStack.leadingAnchor.constraint(equalTo: rootView.leadingAnchor, constant: 16),
            contentStack.trailingAnchor.constraint(equalTo: rootView.trailingAnchor, constant: -16),
            headerHeight,
            minHeight,
            submitHeight,
            submitMinWidth,
        ])

        // Trim negative trailing padding on close button so circular 30pt badge aligns cleanly with right margin.
        headerRow.isLayoutMarginsRelativeArrangement = true
        headerRow.directionalLayoutMargins = NSDirectionalEdgeInsets(top: 0, leading: 2, bottom: 0, trailing: -7)

        themeObserver = NotificationCenter.default.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: UserDefaults.standard,
            queue: .main
        ) { [weak self] _ in
            self?.applyTheme()
        }

        updateExpandToggleAppearance()
        applyTheme()
    }

    // MARK: - State Updates

    func applyMode(_ typeString: String?, replyUsername: String?) {
        currentMode = StoryShareComposerMode(typeString: typeString)
        self.replyUsername = replyUsername

        owner?.headerLabel?.text = currentMode.headerTitle(replyUsername: replyUsername)
        commentPlaceholderLabel.text = currentMode.placeholderText

        quotePickerButton.isHidden = !currentMode.isShareMode
        deleteShareButton.isHidden = (currentMode != .editShare)

        if !currentMode.isShareMode {
            setQuoteText(nil, animated: false)
            hideQuoteHint(animated: false)
        }

        updateSubmitAndPlaceholderState()
    }

    func setQuoteText(_ quote: String?, animated: Bool) {
        let trimmed = (quote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let shouldShow = currentMode.isShareMode && !trimmed.isEmpty
        hasQuote = shouldShow
        quoteLabel.text = shouldShow ? trimmed : nil

        if shouldShow {
            hideQuoteHint(animated: animated)
        }

        let applyVisibility = {
            self.quoteCardContainer.isHidden = !shouldShow
            self.hostView?.layoutIfNeeded()
        }

        if animated && UIView.areAnimationsEnabled && !UIAccessibility.isReduceMotionEnabled {
            UIView.animate(withDuration: 0.22, delay: 0, options: [.curveEaseInOut, .beginFromCurrentState]) {
                applyVisibility()
            }
        } else {
            applyVisibility()
        }

        updateSubmitAndPlaceholderState()
    }

    func setExpanded(_ expanded: Bool) {
        isExpanded = expanded
        quoteLabel.numberOfLines = expanded ? 3 : 2
        updateExpandToggleAppearance()
    }

    func updateKeyboardOverlap(_ overlap: CGFloat, safeAreaBottom: CGFloat, isFloatingCard: Bool) {
        keyboardOverlap = isFloatingCard ? 0 : max(0, overlap)
        let topPad: CGFloat = isFloatingCard ? 12 : 16
        stackTopConstraint?.constant = topPad
        let effectiveBottom = isFloatingCard ? 14 : max(keyboardOverlap, safeAreaBottom) + 12
        stackBottomConstraint?.constant = -effectiveBottom
    }

    func updateSubmitAndPlaceholderState() {
        guard let owner else { return }
        let rawText = owner.commentField?.text ?? ""
        let trimmed = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        let hasComment = !trimmed.isEmpty
        commentPlaceholderLabel.isHidden = !rawText.isEmpty

        let title = currentMode.submitTitle(hasComment: hasComment, hasQuote: hasQuote)
        let enabled = currentMode.isSubmitEnabled(hasComment: hasComment)
        owner.inlineSubmitButton?.setTitle(title, for: .normal)
        owner.inlineSubmitButton?.isEnabled = enabled
        updateSubmitButtonColors()
    }

    func refreshHighlights(_ highlights: [String], currentQuote: String?) {
        guard currentMode.isShareMode else {
            quotePickerButton.menu = nil
            quotePickerButton.showsMenuAsPrimaryAction = false
            return
        }

        let normalizedCurrent = (currentQuote ?? "").trimmingCharacters(in: .whitespacesAndNewlines)

        if highlights.count >= 2 {
            let actions = highlights.map { passage -> UIAction in
                let preview = Self.truncatedMenuPreview(for: passage)
                let isSelected = !normalizedCurrent.isEmpty && normalizedCurrent == passage
                return UIAction(
                    title: preview,
                    image: UIImage(systemName: "quote.opening"),
                    state: isSelected ? .on : .off
                ) { [weak self] _ in
                    self?.owner?.quotedText = passage
                }
            }
            quotePickerButton.menu = UIMenu(
                title: NBLocalization.text("Quote a highlight"),
                children: actions
            )
            quotePickerButton.showsMenuAsPrimaryAction = true
        } else {
            quotePickerButton.menu = nil
            quotePickerButton.showsMenuAsPrimaryAction = false
        }
    }

    func showQuoteHint() {
        hintDismissWorkItem?.cancel()
        quoteHintContainer.isHidden = false
        hostView?.layoutIfNeeded()

        let workItem = DispatchWorkItem { [weak self] in
            self?.hideQuoteHint(animated: true)
        }
        hintDismissWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + 3.2, execute: workItem)
    }

    func hideQuoteHint(animated: Bool) {
        hintDismissWorkItem?.cancel()
        hintDismissWorkItem = nil
        guard !quoteHintContainer.isHidden else { return }
        let hide = {
            self.quoteHintContainer.isHidden = true
            self.hostView?.layoutIfNeeded()
        }
        if animated && UIView.areAnimationsEnabled && !UIAccessibility.isReduceMotionEnabled {
            UIView.animate(withDuration: 0.18, animations: hide)
        } else {
            hide()
        }
    }

    // MARK: - Theme

    func applyTheme() {
        hostView?.backgroundColor = WindowLightSheetPalette.uiBackground

        owner?.headerLabel?.textColor = WindowLightSheetPalette.uiTextPrimary

        expandToggleButton.backgroundColor = WindowLightSheetPalette.uiCloseFill
        expandToggleButton.tintColor = WindowLightSheetPalette.uiTextSecondary
        expandToggleButton.setTitleColor(WindowLightSheetPalette.uiTextSecondary, for: .normal)

        if let closeCircle = closeButton?.subviews.first {
            closeCircle.backgroundColor = WindowLightSheetPalette.uiCloseFill
            if let imageView = closeCircle.subviews.first as? UIImageView {
                imageView.tintColor = WindowLightSheetPalette.uiTextSecondary
            }
        }

        // Quote card colors across Light, Sepia, Gray (Medium), Dark (Black)
        let quoteFill: UIColor
        if WindowLightSheetPalette.isBlack {
            quoteFill = WindowLightSheetPalette.uiPrimaryAction.withAlphaComponent(0.14)
        } else if WindowLightSheetPalette.isDark {
            quoteFill = WindowLightSheetPalette.uiPrimaryAction.withAlphaComponent(0.16)
        } else if WindowLightSheetPalette.isSepia {
            quoteFill = WindowLightSheetPalette.uiPrimaryAction.withAlphaComponent(0.10)
        } else {
            quoteFill = WindowLightSheetPalette.uiPrimaryAction.withAlphaComponent(0.08)
        }
        quoteCardContainer.backgroundColor = quoteFill
        quoteAccentBar.backgroundColor = WindowLightSheetPalette.uiPrimaryAction
        quoteLabel.textColor = WindowLightSheetPalette.uiTextPrimary.withAlphaComponent(0.88)
        removeQuoteButton.tintColor = WindowLightSheetPalette.uiTextSecondary

        owner?.commentField?.backgroundColor = WindowLightSheetPalette.uiSurface
        owner?.commentField?.layer.borderColor = WindowLightSheetPalette.uiBorder.cgColor
        owner?.commentField?.textColor = WindowLightSheetPalette.uiTextPrimary
        owner?.commentField?.tintColor = WindowLightSheetPalette.uiPrimaryAction
        owner?.commentField?.keyboardAppearance = WindowLightSheetPalette.isDark ? .dark : .light
        commentPlaceholderLabel.textColor = WindowLightSheetPalette.uiTextTertiary

        quoteHintIcon.tintColor = WindowLightSheetPalette.uiPrimaryAction
        quoteHintLabel.textColor = WindowLightSheetPalette.uiTextSecondary

        quotePickerButton.backgroundColor = WindowLightSheetPalette.uiSurface
        quotePickerButton.layer.borderColor = WindowLightSheetPalette.uiBorder.cgColor
        quotePickerButton.tintColor = WindowLightSheetPalette.uiTextPrimary
        quotePickerButton.setTitleColor(WindowLightSheetPalette.uiTextPrimary, for: .normal)

        deleteShareButton.setTitleColor(WindowLightSheetPalette.uiErrorForeground, for: .normal)

        updateSubmitButtonColors()
    }

    private func updateSubmitButtonColors() {
        guard let submit = owner?.inlineSubmitButton else { return }
        if submit.isEnabled {
            submit.backgroundColor = WindowLightSheetPalette.uiPrimaryAction
            submit.setTitleColor(.white, for: .normal)
        } else {
            submit.backgroundColor = WindowLightSheetPalette.uiDisabledActionBackground
            submit.setTitleColor(WindowLightSheetPalette.uiDisabledActionForeground, for: .disabled)
        }
    }

    private func updateExpandToggleAppearance() {
        let symbolName = isExpanded ? "chevron.down" : "chevron.up"
        let config = UIImage.SymbolConfiguration(pointSize: 10, weight: .bold)
        expandToggleButton.setImage(UIImage(systemName: symbolName, withConfiguration: config), for: .normal)
        let title = isExpanded ? NBLocalization.text("Compact") : NBLocalization.text("Expand")
        expandToggleButton.setTitle(title, for: .normal)
        expandToggleButton.accessibilityLabel = title
    }

    // MARK: - Actions

    @objc private func handleRemoveQuoteTap() {
        owner?.quotedText = nil
    }

    @objc private func handleQuotePickerTap() {
        guard let owner, let app = owner.appDelegate else { return }
        let highlights = StoryShareQuoteHelper.storyHighlights(from: app.activeStory)
        if highlights.count == 1 {
            owner.quotedText = highlights[0]
            return
        }
        guard highlights.isEmpty else { return }

        // 0 highlights: check live story WKWebView for an active text selection inside #NB-story.
        guard let webView = app.storyPagesViewController?.currentPage?.webView else {
            showQuoteHint()
            return
        }
        let script = """
        (() => {
            const selection = window.getSelection();
            const story = document.getElementById('NB-story');
            if (!story || !selection || !selection.rangeCount || !story.contains(selection.getRangeAt(0).commonAncestorContainer)) return '';
            const text = selection.toString().trim();
            if (text) selection.removeAllRanges();
            return text;
        })()
        """
        webView.evaluateJavaScript(script) { [weak self] result, _ in
            DispatchQueue.main.async {
                guard let self else { return }
                let selected = (result as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if !selected.isEmpty {
                    self.owner?.quotedText = selected
                } else {
                    self.showQuoteHint()
                }
            }
        }
    }

    private static func truncatedMenuPreview(for text: String) -> String {
        let singleLine = text
            .replacingOccurrences(of: "\n", with: " ")
            .replacingOccurrences(of: "\r", with: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let limit = 62
        if singleLine.count <= limit {
            return "\u{201C}\(singleLine)\u{201D}"
        }
        let prefix = String(singleLine.prefix(limit - 1)).trimmingCharacters(in: .whitespaces)
        return "\u{201C}\(prefix)\u{2026}\u{201D}"
    }
}

// MARK: - Floating Corner Card (iPad & macOS Catalyst)

/// StoryShareSlideOver.swift: non-blocking, undimmed bottom-right floating corner slide-over card
/// for iPad and macOS Catalyst. Casts an unclipped elevation shadow around a 18pt continuous card.
private final class StoryShareFloatingCardView: UIView {
    static let cardWidth: CGFloat = 344
    static let cardMargin: CGFloat = 16
    static let cornerRadius: CGFloat = 18

    let clipContainer = UIView()
    private var themeObserver: NSObjectProtocol?

    override init(frame: CGRect) {
        super.init(frame: frame)
        translatesAutoresizingMaskIntoConstraints = false
        clipsToBounds = false
        accessibilityIdentifier = "share-floating-slideover-card"

        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOffset = CGSize(width: 0, height: 10)
        layer.shadowRadius = 22

        clipContainer.translatesAutoresizingMaskIntoConstraints = false
        clipContainer.clipsToBounds = true
        clipContainer.layer.cornerRadius = Self.cornerRadius
        clipContainer.layer.cornerCurve = .continuous
        clipContainer.layer.borderWidth = 0.75
        addSubview(clipContainer)

        NSLayoutConstraint.activate([
            clipContainer.topAnchor.constraint(equalTo: topAnchor),
            clipContainer.leadingAnchor.constraint(equalTo: leadingAnchor),
            clipContainer.trailingAnchor.constraint(equalTo: trailingAnchor),
            clipContainer.bottomAnchor.constraint(equalTo: bottomAnchor),
        ])

        themeObserver = NotificationCenter.default.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: UserDefaults.standard,
            queue: .main
        ) { [weak self] _ in
            self?.applyTheme()
        }

        applyTheme()
    }

    required init?(coder: NSCoder) {
        fatalError("StoryShareFloatingCardView in StoryShareSlideOver.swift is constructed programmatically")
    }

    deinit {
        if let themeObserver {
            NotificationCenter.default.removeObserver(themeObserver)
        }
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        layer.shadowPath = UIBezierPath(
            roundedRect: bounds,
            cornerRadius: Self.cornerRadius
        ).cgPath
    }

    override func traitCollectionDidChange(_ previousTraitCollection: UITraitCollection?) {
        super.traitCollectionDidChange(previousTraitCollection)
        applyTheme()
    }

    func applyTheme() {
        clipContainer.backgroundColor = WindowLightSheetPalette.uiBackground
        clipContainer.layer.borderColor = WindowLightSheetPalette.uiBorderStrong.cgColor
        if WindowLightSheetPalette.isBlack {
            layer.shadowOpacity = 0.52
        } else if WindowLightSheetPalette.isDark {
            layer.shadowOpacity = 0.38
        } else if WindowLightSheetPalette.isSepia {
            layer.shadowOpacity = 0.16
        } else {
            layer.shadowOpacity = 0.14
        }
    }
}

// MARK: - Slide-Over Presenter

/// StoryShareSlideOver.swift: coordinates S10 presentation across iPhone (native undimmed
/// UISheetPresentationController) and iPad/Mac Catalyst (undimmed floating corner slide-over).
@objcMembers
final class StoryShareSlideOverPresenter: NSObject, UISheetPresentationControllerDelegate {

    static let shared = StoryShareSlideOverPresenter()

    static let compactDetentIdentifier = UISheetPresentationController.Detent.Identifier("newsblur.storyShare.compact")

    static func compactHeight(hasQuote: Bool) -> CGFloat {
        hasQuote ? 276 : 224
    }

    static func expandedHeight(hasQuote: Bool) -> CGFloat {
        hasQuote ? 436 : 386
    }

    private weak var floatingHostController: UIViewController?
    private weak var floatingShareController: ShareViewController?
    private var floatingCardView: StoryShareFloatingCardView?
    private var floatingHeightConstraint: NSLayoutConstraint?
    private var floatingBottomConstraint: NSLayoutConstraint?
    private var floatingKeyboardOverlap: CGFloat = 0
    private var keyboardObservers: [NSObjectProtocol] = []

    var isFloatingOverlayVisible: Bool {
        floatingCardView?.superview != nil
    }

    func isFloatingOverlayVisible(for shareController: UIViewController?) -> Bool {
        guard let card = floatingCardView, card.superview != nil else { return false }
        if let shareController {
            return floatingShareController === shareController
        }
        return true
    }

    func isSharePresented(appDelegate: NewsBlurAppDelegate) -> Bool {
        if isFloatingOverlayVisible {
            return true
        }
        if let shareNav = appDelegate.shareNavigationController,
           shareNav.presentingViewController != nil {
            return true
        }
        if let shareVC = appDelegate.shareViewController,
           shareVC.presentingViewController != nil {
            return true
        }
        return false
    }

    /// Presents (or smoothly updates in place) the S10 share slide-over for `appDelegate`.
    @objc(presentForAppDelegate:type:userId:username:replyId:quotedText:)
    func present(
        appDelegate: NewsBlurAppDelegate,
        type: String,
        userId: String?,
        username: String?,
        replyId: String?,
        quotedText: String?
    ) {
        guard let shareVC = appDelegate.shareViewController else { return }
        shareVC.loadViewIfNeeded()

        let activeStoryHash = appDelegate.activeStory?["story_hash"] as? String
        let alreadyVisible = isSharePresented(appDelegate: appDelegate)
        let sameStoryAndShareMode = alreadyVisible
            && StoryShareComposerMode(typeString: type).isShareMode
            && StoryShareComposerMode(typeString: shareVC.currentType).isShareMode
            && (activeStoryHash == nil || shareVC.activeStoryId == nil || shareVC.activeStoryId == activeStoryHash)
        let incomingQuote = (quotedText ?? "").trimmingCharacters(in: .whitespacesAndNewlines)

        if sameStoryAndShareMode && !incomingQuote.isEmpty {
            // Preserve the user's in-progress comment draft when quoting a passage while already open.
            shareVC.setCommentType(type)
            shareVC.quotedText = incomingQuote
            shareVC.refreshHighlightsUI()
            updateLayout(for: shareVC, animated: true)
            return
        }

        shareVC.setCommentType(type)
        shareVC.setSiteInfo(type, setUserId: userId, setUsername: username, setReplyId: replyId)
        if !incomingQuote.isEmpty && StoryShareComposerMode(typeString: type).isShareMode {
            shareVC.quotedText = incomingQuote
        }
        shareVC.refreshHighlightsUI()

        if appDelegate.isPhone {
            dismissFloatingOverlay(animated: false)
            presentPhoneSheet(appDelegate: appDelegate, shareVC: shareVC)
        } else {
            presentFloatingOverlay(appDelegate: appDelegate, shareVC: shareVC)
        }
    }

    // MARK: - iPhone Undimmed Native Sheet

    private func presentPhoneSheet(appDelegate: NewsBlurAppDelegate, shareVC: ShareViewController) {
        if appDelegate.shareNavigationController == nil {
            let shareNav = UINavigationController(rootViewController: shareVC)
            appDelegate.shareNavigationController = shareNav
        }
        guard let shareNav = appDelegate.shareNavigationController else { return }
        if shareNav.viewControllers.first !== shareVC {
            shareNav.setViewControllers([shareVC], animated: false)
        }

        shareNav.isNavigationBarHidden = true
        shareNav.modalPresentationStyle = .pageSheet

        let alreadyPresented = shareNav.presentingViewController != nil
        configurePhoneSheet(shareNav.sheetPresentationController, shareVC: shareVC, resetToCompact: !alreadyPresented)

        if alreadyPresented {
            updateLayout(for: shareVC, animated: true)
            return
        }

        shareVC.isExpanded = false
        shareVC.view.backgroundColor = WindowLightSheetPalette.uiBackground
        guard let presenter = appDelegate.feedsNavigationController else { return }
        presenter.present(shareNav, animated: true)
    }

    func configurePhoneSheet(
        _ sheet: UISheetPresentationController?,
        shareVC: ShareViewController?,
        resetToCompact: Bool
    ) {
        guard let sheet else { return }
        sheet.delegate = self
        sheet.prefersGrabberVisible = true
        sheet.prefersScrollingExpandsWhenScrolledToEdge = false
        sheet.preferredCornerRadius = nil

        if #available(iOS 16.0, *) {
            let compactDetent = UISheetPresentationController.Detent.custom(identifier: Self.compactDetentIdentifier) {
                [weak shareVC] context in
                let hasQuote = shareVC?.hasVisibleQuoteCard ?? false
                let height = Self.compactHeight(hasQuote: hasQuote)
                return min(height, context.maximumDetentValue)
            }
            sheet.detents = [compactDetent, .medium()]
            sheet.largestUndimmedDetentIdentifier = .medium
            if resetToCompact {
                sheet.selectedDetentIdentifier = Self.compactDetentIdentifier
            }
        } else {
            sheet.detents = [.medium(), .large()]
            sheet.largestUndimmedDetentIdentifier = .medium
            if resetToCompact {
                sheet.selectedDetentIdentifier = .medium
            }
        }
    }

    // MARK: - iPad & macOS Catalyst Undimmed Floating Corner Slide-Over

    private func presentFloatingOverlay(appDelegate: NewsBlurAppDelegate, shareVC: ShareViewController) {
        // Dismiss any modal share sheet if previously presented in compact mode.
        if let shareNav = appDelegate.shareNavigationController, shareNav.presentingViewController != nil {
            shareNav.dismiss(animated: false, completion: nil)
        }
        if shareVC.presentingViewController != nil && shareVC.modalPresentationStyle == .popover {
            shareVC.dismiss(animated: false, completion: nil)
        }

        guard let hostVC = resolveFloatingHostController(appDelegate: appDelegate),
              let hostView = hostVC.view else {
            // Fallback to native sheet if no host container exists yet (e.g. isolated unit test).
            presentPhoneSheet(appDelegate: appDelegate, shareVC: shareVC)
            return
        }

        if let existingCard = floatingCardView,
           existingCard.superview === hostView,
           floatingShareController === shareVC {
            existingCard.applyTheme()
            hostView.bringSubviewToFront(existingCard)
            updateLayout(for: shareVC, animated: true)
            shareVC.commentField?.becomeFirstResponder()
            return
        }

        dismissFloatingOverlay(animated: false)

        // Detach shareVC from any prior parent (e.g. shareNavigationController) before embedding.
        if let existingParent = shareVC.parent {
            shareVC.willMove(toParent: nil)
            shareVC.view.removeFromSuperview()
            shareVC.removeFromParent()
            if let nav = existingParent as? UINavigationController, nav.viewControllers.contains(shareVC) {
                nav.setViewControllers([], animated: false)
            }
        }

        shareVC.isExpanded = false
        let card = StoryShareFloatingCardView(frame: .zero)
        hostView.addSubview(card)

        hostVC.addChild(shareVC)
        shareVC.view.translatesAutoresizingMaskIntoConstraints = false
        card.clipContainer.addSubview(shareVC.view)
        NSLayoutConstraint.activate([
            shareVC.view.topAnchor.constraint(equalTo: card.clipContainer.topAnchor),
            shareVC.view.leadingAnchor.constraint(equalTo: card.clipContainer.leadingAnchor),
            shareVC.view.trailingAnchor.constraint(equalTo: card.clipContainer.trailingAnchor),
            shareVC.view.bottomAnchor.constraint(equalTo: card.clipContainer.bottomAnchor),
        ])
        shareVC.didMove(toParent: hostVC)

        let targetHeight = Self.compactHeight(hasQuote: shareVC.hasVisibleQuoteCard)
        let widthConstraint = card.widthAnchor.constraint(equalToConstant: StoryShareFloatingCardView.cardWidth)
        widthConstraint.priority = .defaultHigh
        let heightConstraint = card.heightAnchor.constraint(equalToConstant: targetHeight)
        heightConstraint.priority = .defaultHigh
        let initialBottom = -(max(floatingKeyboardOverlap, hostView.safeAreaInsets.bottom) + StoryShareFloatingCardView.cardMargin)
        let bottomConstraint = card.bottomAnchor.constraint(equalTo: hostView.bottomAnchor, constant: initialBottom)

        NSLayoutConstraint.activate([
            card.trailingAnchor.constraint(
                equalTo: hostView.safeAreaLayoutGuide.trailingAnchor,
                constant: -StoryShareFloatingCardView.cardMargin
            ),
            card.leadingAnchor.constraint(
                greaterThanOrEqualTo: hostView.safeAreaLayoutGuide.leadingAnchor,
                constant: StoryShareFloatingCardView.cardMargin
            ),
            card.topAnchor.constraint(
                greaterThanOrEqualTo: hostView.safeAreaLayoutGuide.topAnchor,
                constant: StoryShareFloatingCardView.cardMargin
            ),
            widthConstraint,
            heightConstraint,
            bottomConstraint,
        ])

        floatingHostController = hostVC
        floatingShareController = shareVC
        floatingCardView = card
        floatingHeightConstraint = heightConstraint
        floatingBottomConstraint = bottomConstraint
        startObservingFloatingKeyboard()

        hostView.bringSubviewToFront(card)
        hostView.layoutIfNeeded()
        shareVC.applyFloatingPresentationLayout()

        if UIAccessibility.isReduceMotionEnabled || !UIView.areAnimationsEnabled {
            card.alpha = 1
            card.transform = .identity
        } else {
            card.alpha = 0
            card.transform = CGAffineTransform(translationX: 0, y: 20).scaledBy(x: 0.97, y: 0.97)
            UIView.animate(
                withDuration: 0.28,
                delay: 0,
                usingSpringWithDamping: 0.86,
                initialSpringVelocity: 0.2,
                options: [.beginFromCurrentState, .allowUserInteraction],
                animations: {
                    card.alpha = 1
                    card.transform = .identity
                }
            )
        }

        shareVC.commentField?.becomeFirstResponder()
    }

    func dismissFloatingOverlay(animated: Bool) {
        stopObservingFloatingKeyboard()
        floatingKeyboardOverlap = 0

        guard let card = floatingCardView else {
            floatingHostController = nil
            floatingShareController = nil
            floatingHeightConstraint = nil
            floatingBottomConstraint = nil
            return
        }

        let shareVC = floatingShareController
        floatingCardView = nil
        floatingHostController = nil
        floatingShareController = nil
        floatingHeightConstraint = nil
        floatingBottomConstraint = nil

        shareVC?.commentField?.resignFirstResponder()

        let tearDown = {
            if let shareVC, shareVC.parent != nil {
                shareVC.willMove(toParent: nil)
                shareVC.view.removeFromSuperview()
                shareVC.view.translatesAutoresizingMaskIntoConstraints = true
                shareVC.removeFromParent()
            }
            card.removeFromSuperview()
        }

        if !animated || UIAccessibility.isReduceMotionEnabled || !UIView.areAnimationsEnabled {
            tearDown()
            return
        }

        UIView.animate(
            withDuration: 0.18,
            delay: 0,
            options: [.curveEaseIn, .beginFromCurrentState],
            animations: {
                card.alpha = 0
                card.transform = CGAffineTransform(translationX: 0, y: 14).scaledBy(x: 0.98, y: 0.98)
            },
            completion: { _ in
                tearDown()
            }
        )
    }

    // MARK: - Detent & Height Synchronization

    func setExpanded(_ expanded: Bool, for shareVC: ShareViewController, animated: Bool) {
        shareVC.isExpanded = expanded

        if isFloatingOverlayVisible(for: shareVC), let hostView = floatingHostController?.view {
            let targetHeight = expanded
                ? Self.expandedHeight(hasQuote: shareVC.hasVisibleQuoteCard)
                : Self.compactHeight(hasQuote: shareVC.hasVisibleQuoteCard)
            floatingHeightConstraint?.constant = targetHeight
            let layout = { hostView.layoutIfNeeded() }
            if animated && UIView.areAnimationsEnabled && !UIAccessibility.isReduceMotionEnabled {
                UIView.animate(
                    withDuration: 0.28,
                    delay: 0,
                    usingSpringWithDamping: 0.88,
                    initialSpringVelocity: 0.2,
                    options: [.beginFromCurrentState, .allowUserInteraction],
                    animations: layout
                )
            } else {
                layout()
            }
            return
        }

        if let sheet = shareVC.navigationController?.sheetPresentationController ?? shareVC.sheetPresentationController {
            let targetIdentifier: UISheetPresentationController.Detent.Identifier
            if #available(iOS 16.0, *) {
                targetIdentifier = expanded ? .medium : Self.compactDetentIdentifier
            } else {
                targetIdentifier = expanded ? .large : .medium
            }
            let apply = {
                sheet.selectedDetentIdentifier = targetIdentifier
            }
            if animated {
                sheet.animateChanges(apply)
            } else {
                apply()
            }
        }
    }

    func updateLayout(for shareVC: ShareViewController, animated: Bool) {
        let hasQuote = shareVC.hasVisibleQuoteCard
        if isFloatingOverlayVisible(for: shareVC), let hostView = floatingHostController?.view {
            let targetHeight = shareVC.isExpanded
                ? Self.expandedHeight(hasQuote: hasQuote)
                : Self.compactHeight(hasQuote: hasQuote)
            floatingHeightConstraint?.constant = targetHeight
            if animated && UIView.areAnimationsEnabled && !UIAccessibility.isReduceMotionEnabled {
                UIView.animate(
                    withDuration: 0.24,
                    delay: 0,
                    usingSpringWithDamping: 0.88,
                    initialSpringVelocity: 0.15,
                    options: [.beginFromCurrentState, .allowUserInteraction],
                    animations: { hostView.layoutIfNeeded() }
                )
            } else {
                hostView.layoutIfNeeded()
            }
            return
        }

        if #available(iOS 16.0, *),
           let sheet = shareVC.navigationController?.sheetPresentationController ?? shareVC.sheetPresentationController {
            if animated {
                sheet.animateChanges {
                    sheet.invalidateDetents()
                }
            } else {
                sheet.invalidateDetents()
            }
        }
    }

    // MARK: - UISheetPresentationControllerDelegate

    func sheetPresentationControllerDidChangeSelectedDetentIdentifier(
        _ sheetPresentationController: UISheetPresentationController
    ) {
        let shareVC: ShareViewController?
        if let nav = sheetPresentationController.presentedViewController as? UINavigationController {
            shareVC = nav.viewControllers.first as? ShareViewController
        } else {
            shareVC = sheetPresentationController.presentedViewController as? ShareViewController
        }
        guard let shareVC else { return }

        let expanded: Bool
        if #available(iOS 16.0, *) {
            expanded = sheetPresentationController.selectedDetentIdentifier != Self.compactDetentIdentifier
        } else {
            expanded = sheetPresentationController.selectedDetentIdentifier == .large
        }
        shareVC.syncExpandedState(fromDetent: expanded)
    }

    // MARK: - Floating Keyboard Avoidance

    private func startObservingFloatingKeyboard() {
        stopObservingFloatingKeyboard()
        let center = NotificationCenter.default
        let changeObs = center.addObserver(
            forName: UIResponder.keyboardWillChangeFrameNotification,
            object: nil,
            queue: .main
        ) { [weak self] note in
            self?.handleFloatingKeyboardNotification(note, hiding: false)
        }
        let hideObs = center.addObserver(
            forName: UIResponder.keyboardWillHideNotification,
            object: nil,
            queue: .main
        ) { [weak self] note in
            self?.handleFloatingKeyboardNotification(note, hiding: true)
        }
        keyboardObservers = [changeObs, hideObs]
    }

    private func stopObservingFloatingKeyboard() {
        keyboardObservers.forEach { NotificationCenter.default.removeObserver($0) }
        keyboardObservers.removeAll()
    }

    private func handleFloatingKeyboardNotification(_ notification: Notification, hiding: Bool) {
        guard let hostView = floatingHostController?.view,
              let bottomConstraint = floatingBottomConstraint else { return }

        let overlap: CGFloat
        if hiding {
            overlap = 0
        } else if let endFrame = notification.userInfo?[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect {
            let converted = hostView.convert(endFrame, from: nil)
            overlap = max(0, hostView.bounds.maxY - converted.minY)
        } else {
            overlap = 0
        }

        floatingKeyboardOverlap = overlap
        let bottomOffset = max(overlap, hostView.safeAreaInsets.bottom) + StoryShareFloatingCardView.cardMargin
        bottomConstraint.constant = -bottomOffset

        let duration = (notification.userInfo?[UIResponder.keyboardAnimationDurationUserInfoKey] as? Double) ?? 0.22
        if duration > 0 && UIView.areAnimationsEnabled {
            UIView.animate(withDuration: duration, delay: 0, options: [.beginFromCurrentState, .curveEaseOut]) {
                hostView.layoutIfNeeded()
            }
        } else {
            hostView.layoutIfNeeded()
        }
    }

    private func resolveFloatingHostController(appDelegate: NewsBlurAppDelegate) -> UIViewController? {
        let candidates: [UIViewController?] = [
            appDelegate.splitViewController,
            appDelegate.detailViewController,
            appDelegate.storyPagesViewController,
            appDelegate.feedsNavigationController,
            appDelegate.window?.rootViewController,
        ]
        for candidate in candidates {
            if let vc = candidate, vc.isViewLoaded, vc.view.window != nil {
                return vc
            }
        }
        return candidates.compactMap { $0 }.first
    }
}
