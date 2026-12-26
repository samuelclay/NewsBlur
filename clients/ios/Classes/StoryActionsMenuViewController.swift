//
//  StoryActionsMenuViewController.swift
//  NewsBlur
//
//  Custom themed popover menu for story actions (Listen, Up Next, Save, Share,
//  Train, Ask AI, Email, Mark Read/Unread, enabled sharing services, and Send to…)
//  plus StoryActionsToolbarButton, which replaces the standalone Listen icon in
//  the iPhone StoryToolbar, iPad navigation bar, and iPhone Duo vertical side rail.
//

import UIKit

// MARK: - Pure Menu & Toolbar Models

/// Playback state of the currently visible story in ListenPlayer, used by both
/// StoryActionsToolbarButton and StoryActionsMenuViewController.
enum StoryActionsListenState: Equatable {
    case idle
    case playing
    case paused
}

/// Resolved icon, title, and tint state for the Story Actions chrome button across
/// iPhone, iPad, and iPhone Duo.
struct StoryActionsToolbarButtonState: Equatable {
    let symbol: String
    let title: String
    let accessibilityValue: String?
    let isListeningActive: Bool
}

/// StoryActionsMenuViewController.swift: pure value model describing every section
/// of the Story Actions popover so layout and preference filtering stay unit-testable.
struct StoryActionsMenuModel: Equatable {
    enum CoreActionKind: String, Equatable {
        case save
        case share
        case train
        case askAI
        case email
        case markRead
    }

    struct ListenRow: Equatable {
        let state: StoryActionsListenState
        let title: String
        let badgeText: String?
        let showsQueueButton: Bool
        let isQueued: Bool
        let queueTitle: String
    }

    struct CoreAction: Equatable {
        let kind: CoreActionKind
        let title: String
        let isActive: Bool
        let preferenceKey: String?
    }

    struct ShareItem: Equatable {
        /// `nil` represents the native iOS "Send to…" share sheet; non-nil is a `StorySharingService.key`.
        let serviceKey: String?
        let title: String
        let preferenceKey: String?
    }

    let listenRow: ListenRow?
    let coreActions: [CoreAction]
    let shareItems: [ShareItem]

    static func build(
        isSaved: Bool,
        isShared: Bool,
        canMarkRead: Bool,
        isUnread: Bool,
        listenState: StoryActionsListenState,
        offersQueue: Bool,
        isQueued: Bool,
        isArchiveTier: Bool,
        previewSeconds: Double,
        isActionEnabled: (String) -> Bool
    ) -> StoryActionsMenuModel {
        let listenRow: ListenRow?
        if isActionEnabled("show_sideoption_listen") {
            let title: String
            let badgeText: String?
            switch listenState {
            case .playing:
                title = NBLocalization.text("Pause Listening")
                badgeText = NBLocalization.text("Playing")
            case .paused:
                title = NBLocalization.text("Resume Listening")
                badgeText = NBLocalization.text("Paused")
            case .idle:
                title = NBLocalization.text("Listen")
                badgeText = isArchiveTier
                    ? nil
                    : String(format: NBLocalization.text("%@s preview"), ListenPreferences.numberString(previewSeconds))
            }
            listenRow = ListenRow(
                state: listenState,
                title: title,
                badgeText: badgeText,
                showsQueueButton: offersQueue,
                isQueued: isQueued,
                queueTitle: isQueued ? NBLocalization.text("Queued") : NBLocalization.text("Up Next")
            )
        } else {
            listenRow = nil
        }

        var coreActions: [CoreAction] = []
        if isActionEnabled("show_sideoption_save") {
            coreActions.append(CoreAction(
                kind: .save,
                title: isSaved ? NBLocalization.text("Saved") : NBLocalization.text("Save"),
                isActive: isSaved,
                preferenceKey: "show_sideoption_save"
            ))
        }
        if isActionEnabled("show_sideoption_share") {
            coreActions.append(CoreAction(
                kind: .share,
                title: isShared ? NBLocalization.text("Shared") : NBLocalization.text("Share"),
                isActive: isShared,
                preferenceKey: "show_sideoption_share"
            ))
        }
        if isActionEnabled("show_sideoption_train") {
            coreActions.append(CoreAction(
                kind: .train,
                title: NBLocalization.text("Train"),
                isActive: false,
                preferenceKey: "show_sideoption_train"
            ))
        }
        if isActionEnabled("show_ask_ai") {
            coreActions.append(CoreAction(
                kind: .askAI,
                title: NBLocalization.text("Ask AI"),
                isActive: false,
                preferenceKey: "show_ask_ai"
            ))
        }
        if isActionEnabled("show_sideoption_email") {
            coreActions.append(CoreAction(
                kind: .email,
                title: NBLocalization.text("Email"),
                isActive: false,
                preferenceKey: "show_sideoption_email"
            ))
        }
        if canMarkRead {
            coreActions.append(CoreAction(
                kind: .markRead,
                title: isUnread ? NBLocalization.text("Mark Read") : NBLocalization.text("Mark Unread"),
                isActive: isUnread,
                preferenceKey: nil
            ))
        }

        var shareItems: [ShareItem] = [
            ShareItem(serviceKey: nil, title: NBLocalization.text("Send to…"), preferenceKey: nil),
        ]
        for service in StoryActions.services where isActionEnabled(service.preferenceKey) {
            shareItems.append(ShareItem(
                serviceKey: service.key,
                title: service.title,
                preferenceKey: service.preferenceKey
            ))
        }

        return StoryActionsMenuModel(
            listenRow: listenRow,
            coreActions: coreActions,
            shareItems: shareItems
        )
    }

    static func live(for story: [AnyHashable: Any]?, canMarkRead: Bool, isUnread: Bool) -> StoryActionsMenuModel {
        let hash = story?["story_hash"] as? String
        let player = ListenPlayer.shared
        let listenState: StoryActionsListenState
        if player.isLoaded(storyHash: hash) {
            listenState = player.wantsToPlay ? .playing : .paused
        } else {
            listenState = .idle
        }
        let appDelegate = NewsBlurAppDelegate.shared()
        let isArchiveTier = (appDelegate?.isPremiumArchive ?? false) || (appDelegate?.isPremiumPro ?? false)
        let previewSeconds = player.usage?.previewSeconds ?? ListenUsage.defaultPreviewSeconds
        return build(
            isSaved: (story?["starred"] as? Bool) ?? ((story?["starred"] as? NSNumber)?.boolValue ?? false),
            isShared: (story?["shared"] as? Bool) ?? ((story?["shared"] as? NSNumber)?.boolValue ?? false),
            canMarkRead: canMarkRead,
            isUnread: isUnread,
            listenState: listenState,
            offersQueue: ListenStoryBridge.offersQueue(forStory: story),
            isQueued: ListenStoryBridge.isQueued(story),
            isArchiveTier: isArchiveTier,
            previewSeconds: previewSeconds,
            isActionEnabled: { ListenPreferences.isActionOn($0) }
        )
    }
}

// MARK: - Story Actions Toolbar Button Coordinator

/// StoryActionsMenuViewController.swift keeps the Story Actions button in the story
/// reader's chrome in sync with ListenPlayer and the active NewsBlur theme across the
/// iPhone StoryToolbar, iPad navigation bar, and iPhone Duo vertical side rail.
/// At rest it shows `square.grid.2x2`; while Listen is loaded for the current story it
/// swaps to a green `waveform` (playing) or `pause.circle` (paused). Tapping always opens
/// the custom Story Actions popover menu.
@objcMembers final class StoryActionsToolbarButton: NSObject {
    static let idleSymbol = "square.grid.2x2"
    static let playingSymbol = "waveform"
    static let pausedSymbol = "pause.circle"

    private static let buttonSymbolConfiguration = UIImage.SymbolConfiguration(pointSize: 15.5, weight: .medium)

    private let story: () -> [AnyHashable: Any]?
    private var barItems: [UIBarButtonItem] = []
    private var appliedItemSymbols: [ObjectIdentifier: String] = [:]
    private var buttons: [UIButton] = []
    private var observers: [NSObjectProtocol] = []

    /// Pure state resolution for unit tests and live rendering.
    static func state(
        forStoryHash storyHash: String?,
        loadedStoryHash: String?,
        wantsToPlay: Bool
    ) -> StoryActionsToolbarButtonState {
        let title = NBLocalization.text("Story actions")
        guard let storyHash, !storyHash.isEmpty, storyHash == loadedStoryHash else {
            return StoryActionsToolbarButtonState(
                symbol: idleSymbol,
                title: title,
                accessibilityValue: nil,
                isListeningActive: false
            )
        }
        if wantsToPlay {
            return StoryActionsToolbarButtonState(
                symbol: playingSymbol,
                title: title,
                accessibilityValue: NBLocalization.text("Listening"),
                isListeningActive: true
            )
        }
        return StoryActionsToolbarButtonState(
            symbol: pausedSymbol,
            title: title,
            accessibilityValue: NBLocalization.text("Paused"),
            isListeningActive: true
        )
    }

    init(story: @escaping () -> [AnyHashable: Any]?) {
        self.story = story
        super.init()
        let center = NotificationCenter.default
        observers = [
            center.addObserver(forName: ListenPlayer.stateDidChange, object: nil, queue: .main) { [weak self] _ in
                self?.update()
            },
            center.addObserver(forName: ListenPreferences.didChange, object: nil, queue: .main) { [weak self] _ in
                self?.update()
            },
            center.addObserver(forName: ListenThemeObserver.didChange, object: nil, queue: .main) { [weak self] _ in
                self?.update()
            },
        ]
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    func makeBarItem(target: Any?, action: Selector, identifier: String) -> UIBarButtonItem {
        let image = UIImage(systemName: Self.idleSymbol, withConfiguration: Self.buttonSymbolConfiguration)
        let item = UIBarButtonItem(image: image, style: .plain, target: target, action: action)
        item.title = NBLocalization.text("Story actions")
        item.accessibilityLabel = NBLocalization.text("Story actions")
        item.accessibilityIdentifier = identifier
        attach(barItem: item)
        return item
    }

    @objc(attachBarItem:)
    func attach(barItem: UIBarButtonItem) {
        barItems.append(barItem)
        update()
    }

    @objc(attachButton:)
    func attach(button: UIButton) {
        buttons.append(button)
        update()
    }

    func update() {
        let state = currentState
        let image = UIImage(systemName: state.symbol, withConfiguration: Self.buttonSymbolConfiguration)
        let tint = state.isListeningActive ? Self.activeTint : Self.idleTint
        // StoryActionsMenuViewController.swift guards unchanged bar item properties so repeated layout/tint
        // passes do not dirty UIKit's vertical sidebar container during navigation transitions.
        for item in barItems {
            let key = ObjectIdentifier(item)
            if appliedItemSymbols[key] != state.symbol || item.image == nil {
                appliedItemSymbols[key] = state.symbol
                item.image = image
            }
            if item.title != state.title { item.title = state.title }
            if item.accessibilityLabel != state.title { item.accessibilityLabel = state.title }
            if item.accessibilityValue != state.accessibilityValue { item.accessibilityValue = state.accessibilityValue }
            if !(item.tintColor == tint || item.tintColor?.isEqual(tint) == true) { item.tintColor = tint }
            if item.isHidden { item.isHidden = false }
        }
        for button in buttons {
            button.setImage(image, for: .normal)
            button.accessibilityLabel = state.title
            button.accessibilityValue = state.accessibilityValue
            button.tintColor = tint
            button.isHidden = false
        }
    }

    private var currentState: StoryActionsToolbarButtonState {
        let player = ListenPlayer.shared
        let storyHash = story()?["story_hash"] as? String
        let loadedHash = player.isLoaded(storyHash: storyHash) ? storyHash : nil
        return Self.state(
            forStoryHash: storyHash,
            loadedStoryHash: loadedHash,
            wantsToPlay: player.wantsToPlay
        )
    }

    private static var idleTint: UIColor {
        ListenColors.uiColor(light: 0x8F918B, sepia: 0x8B7B6B, medium: 0xAEAFAF, dark: 0xAEAFAF)
    }

    private static var activeTint: UIColor {
        ListenColors.uiColor(light: 0x709E5D, sepia: 0x6E865F, medium: 0x8BBF74, dark: 0x8BBF74)
    }
}

// MARK: - Theme Palette

private struct StoryActionsMenuPalette {
    let isDark: Bool
    let background: UIColor
    let tileFill: UIColor
    let tilePressedFill: UIColor
    let tileBorder: UIColor
    let separator: UIColor
    let textPrimary: UIColor
    let textSecondary: UIColor
    let listenAccent: UIColor
    let listenActiveFill: UIColor
    let listenBadgeFill: UIColor
    let saveAccent: UIColor
    let saveActiveFill: UIColor
    let shareAccent: UIColor
    let shareActiveFill: UIColor
    let trainAccent: UIColor
    let askAIAccent: UIColor
    let emailAccent: UIColor
    let unreadAccent: UIColor
    let unreadActiveFill: UIColor

    static func current() -> StoryActionsMenuPalette {
        let theme = ThemeManager.shared?.effectiveTheme
        if theme == ThemeStyleDark {
            return StoryActionsMenuPalette(
                isDark: true,
                background: color(0x1B1B1D),
                tileFill: color(0x28282B),
                tilePressedFill: color(0x36363A),
                tileBorder: UIColor.white.withAlphaComponent(0.10),
                separator: color(0x2E2E32),
                textPrimary: color(0xF2F2F4),
                textSecondary: color(0x9A9AA0),
                listenAccent: color(0x88C770),
                listenActiveFill: color(0x21351D),
                listenBadgeFill: color(0x344B2E),
                saveAccent: color(0xEBB253),
                saveActiveFill: color(0x342814),
                shareAccent: color(0x82BE72),
                shareActiveFill: color(0x1F321B),
                trainAccent: color(0x78B2F2),
                askAIAccent: color(0x8FC977),
                emailAccent: color(0xB4B6BE),
                unreadAccent: color(0xE6AC4E),
                unreadActiveFill: color(0x332917)
            )
        }
        if theme == ThemeStyleMedium {
            return StoryActionsMenuPalette(
                isDark: true,
                background: color(0x303030),
                tileFill: color(0x3E3E3E),
                tilePressedFill: color(0x4C4C4C),
                tileBorder: UIColor.white.withAlphaComponent(0.09),
                separator: color(0x484848),
                textPrimary: color(0xEFEFEF),
                textSecondary: color(0xB0B0B0),
                listenAccent: color(0x83BE6C),
                listenActiveFill: color(0x354830),
                listenBadgeFill: color(0x44593E),
                saveAccent: color(0xE3A94B),
                saveActiveFill: color(0x4A3C26),
                shareAccent: color(0x7DB86D),
                shareActiveFill: color(0x33462F),
                trainAccent: color(0x73ACEC),
                askAIAccent: color(0x8BC273),
                emailAccent: color(0xC2C2C2),
                unreadAccent: color(0xDFA547),
                unreadActiveFill: color(0x473B26)
            )
        }
        if theme == ThemeStyleSepia {
            return StoryActionsMenuPalette(
                isDark: false,
                background: color(0xF3E7D5),
                tileFill: color(0xFBF4E9),
                tilePressedFill: color(0xE7D7C0),
                tileBorder: color(0x8B7355).withAlphaComponent(0.16),
                separator: color(0xDFCEB6),
                textPrimary: color(0x3D2E20),
                textSecondary: color(0x7E6C58),
                listenAccent: color(0x5A7C4A),
                listenActiveFill: color(0xE5EAD7),
                listenBadgeFill: color(0xD8DFC7),
                saveAccent: color(0xB5741A),
                saveActiveFill: color(0xF5E5C8),
                shareAccent: color(0x557746),
                shareActiveFill: color(0xE6E9D7),
                trainAccent: color(0x4674AC),
                askAIAccent: color(0x5F824C),
                emailAccent: color(0x756452),
                unreadAccent: color(0xB67B24),
                unreadActiveFill: color(0xF4E4C8)
            )
        }
        return StoryActionsMenuPalette(
            isDark: false,
            background: color(0xF4F5F2),
            tileFill: color(0xFFFFFF),
            tilePressedFill: color(0xE9ECE6),
            tileBorder: UIColor.black.withAlphaComponent(0.07),
            separator: color(0xDFE2DC),
            textPrimary: color(0x232521),
            textSecondary: color(0x70726B),
            listenAccent: color(0x588D48),
            listenActiveFill: color(0xE8F3E3),
            listenBadgeFill: color(0xD8E8D1),
            saveAccent: color(0xC68421),
            saveActiveFill: color(0xFCF1DD),
            shareAccent: color(0x528246),
            shareActiveFill: color(0xE9F2E6),
            trainAccent: color(0x4A82C4),
            askAIAccent: color(0x618E4E),
            emailAccent: color(0x6B6E68),
            unreadAccent: color(0xC88A2E),
            unreadActiveFill: color(0xFBF0DC)
        )
    }

    private static func color(_ hex: UInt32) -> UIColor {
        UIColor(
            red: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )
    }
}

// MARK: - Tactile Action Control

private final class StoryActionsTileButton: UIControl {
    var normalFill: UIColor = .clear { didSet { updateVisualState(animated: false) } }
    var pressedFill: UIColor = .clear
    var borderColor: UIColor = .clear { didSet { layer.borderColor = borderColor.cgColor } }
    var onTap: (() -> Void)?

    override init(frame: CGRect) {
        super.init(frame: frame)
        // StoryActionsMenuViewController.swift exposes each tactile tile as a single button element
        // for VoiceOver and XCUITest; its inner stack, icon, and labels are non-interactive decoration.
        isAccessibilityElement = true
        accessibilityTraits = .button
        layer.cornerCurve = .continuous
        layer.borderWidth = 1.0 / UIScreen.main.scale
        addTarget(self, action: #selector(handleTouchUpInside), for: .touchUpInside)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override var isHighlighted: Bool {
        didSet { updateVisualState(animated: true) }
    }

    private func updateVisualState(animated: Bool) {
        let apply = {
            self.backgroundColor = self.isHighlighted ? self.pressedFill : self.normalFill
            self.transform = self.isHighlighted ? CGAffineTransform(scaleX: 0.975, y: 0.975) : .identity
        }
        if animated {
            UIView.animate(withDuration: 0.12, delay: 0, options: [.beginFromCurrentState, .curveEaseOut], animations: apply)
        } else {
            apply()
        }
    }

    @objc private func handleTouchUpInside() {
        onTap?()
    }
}

// MARK: - Wrapping Pill Flow View (Zero Ellipses)

private final class StoryActionsFlowContainerView: UIView {
    var horizontalSpacing: CGFloat = 6
    var verticalSpacing: CGFloat = 6
    private(set) var arrangedItems: [UIView] = []

    func setItems(_ items: [UIView]) {
        arrangedItems.forEach { $0.removeFromSuperview() }
        arrangedItems = items
        for item in items {
            addSubview(item)
        }
        invalidateIntrinsicContentSize()
        setNeedsLayout()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        let width = bounds.width
        guard width > 0 else { return }
        _ = layoutItems(inWidth: width, applyFrames: true)
    }

    override var intrinsicContentSize: CGSize {
        let width = bounds.width > 0 ? bounds.width : 288
        let height = layoutItems(inWidth: width, applyFrames: false)
        return CGSize(width: width, height: height)
    }

    func requiredHeight(forWidth width: CGFloat) -> CGFloat {
        layoutItems(inWidth: width, applyFrames: false)
    }

    private func layoutItems(inWidth maxWidth: CGFloat, applyFrames: Bool) -> CGFloat {
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        for view in arrangedItems {
            let fitting = view.systemLayoutSizeFitting(UIView.layoutFittingCompressedSize)
            let itemWidth = min(ceil(fitting.width), maxWidth)
            let itemHeight = ceil(fitting.height)
            if x > 0 && x + itemWidth > maxWidth + 0.5 {
                x = 0
                y += rowHeight + verticalSpacing
                rowHeight = 0
            }
            if applyFrames {
                view.frame = CGRect(x: x, y: y, width: itemWidth, height: itemHeight)
            }
            x += itemWidth + horizontalSpacing
            rowHeight = max(rowHeight, itemHeight)
        }
        return arrangedItems.isEmpty ? 0 : y + rowHeight
    }
}

// MARK: - Story Actions Popover View Controller

/// Custom themed Story Actions popover anchored directly to the `square.grid.2x2`
/// header / side-header button on iPhone, iPad, and iPhone Duo.
@objcMembers
final class StoryActionsMenuViewController: UIViewController {
    private static let defaultPopoverWidth: CGFloat = 312
    private static let contentPadding: CGFloat = 12

    private weak var storyPagesViewController: StoryPagesObjCViewController?
    private weak var anchorBarButtonItem: UIBarButtonItem?
    private weak var anchorSourceView: UIView?

    private let scrollView = UIScrollView()
    private let stackView = UIStackView()
    private var shareFlowView: StoryActionsFlowContainerView?
    private var shareFlowHeightConstraint: NSLayoutConstraint?
    private var observers: [NSObjectProtocol] = []
    private var palette = StoryActionsMenuPalette.current()

    @objc(initWithStoryPagesViewController:barButtonItem:sourceView:)
    init(
        storyPagesViewController: StoryPagesObjCViewController,
        barButtonItem: UIBarButtonItem?,
        sourceView: UIView?
    ) {
        self.storyPagesViewController = storyPagesViewController
        self.anchorBarButtonItem = barButtonItem
        self.anchorSourceView = sourceView
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    var popoverBackgroundColor: UIColor {
        StoryActionsMenuPalette.current().background
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.accessibilityIdentifier = "story-actions-popover"

        scrollView.translatesAutoresizingMaskIntoConstraints = false
        scrollView.showsHorizontalScrollIndicator = false
        scrollView.alwaysBounceVertical = false
        view.addSubview(scrollView)

        stackView.translatesAutoresizingMaskIntoConstraints = false
        stackView.axis = .vertical
        stackView.spacing = 10
        stackView.alignment = .fill
        scrollView.addSubview(stackView)

        let guide = view.safeAreaLayoutGuide
        NSLayoutConstraint.activate([
            scrollView.topAnchor.constraint(equalTo: guide.topAnchor),
            scrollView.leadingAnchor.constraint(equalTo: guide.leadingAnchor),
            scrollView.trailingAnchor.constraint(equalTo: guide.trailingAnchor),
            scrollView.bottomAnchor.constraint(equalTo: guide.bottomAnchor),

            stackView.topAnchor.constraint(equalTo: scrollView.contentLayoutGuide.topAnchor, constant: Self.contentPadding),
            stackView.leadingAnchor.constraint(equalTo: scrollView.contentLayoutGuide.leadingAnchor, constant: Self.contentPadding),
            stackView.trailingAnchor.constraint(equalTo: scrollView.contentLayoutGuide.trailingAnchor, constant: -Self.contentPadding),
            stackView.bottomAnchor.constraint(equalTo: scrollView.contentLayoutGuide.bottomAnchor, constant: -Self.contentPadding),
            stackView.widthAnchor.constraint(equalTo: scrollView.frameLayoutGuide.widthAnchor, constant: -Self.contentPadding * 2),
        ])

        let center = NotificationCenter.default
        observers = [
            center.addObserver(forName: ListenPlayer.stateDidChange, object: nil, queue: .main) { [weak self] _ in
                self?.rebuildMenu()
            },
            center.addObserver(forName: ListenQueue.didChange, object: nil, queue: .main) { [weak self] _ in
                self?.rebuildMenu()
            },
            center.addObserver(forName: ListenPreferences.didChange, object: nil, queue: .main) { [weak self] _ in
                self?.rebuildMenu()
            },
        ]

        rebuildMenu()
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        rebuildMenu()
        popoverPresentationController?.backgroundColor = palette.background
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        updateFlowHeightAndPreferredSize()
    }

    /// Computes exact preferred popover size before presentation so the popover opens without jumping.
    func computePreferredPopoverSize(availableSize: CGSize) -> CGSize {
        loadViewIfNeeded()
        let fallbackWidth = UIScreen.main.bounds.width
        let fallbackHeight = UIScreen.main.bounds.height
        let maxW = (availableSize.width > 0 ? availableSize.width : fallbackWidth) - 28
        let maxH = (availableSize.height > 0 ? availableSize.height : fallbackHeight) - 110
        let width = min(Self.defaultPopoverWidth, max(260, maxW))
        let contentWidth = width - Self.contentPadding * 2

        if let flow = shareFlowView, let constraint = shareFlowHeightConstraint {
            constraint.constant = flow.requiredHeight(forWidth: contentWidth)
        }

        let targetSize = CGSize(width: contentWidth, height: UIView.layoutFittingCompressedSize.height)
        let stackHeight = stackView.systemLayoutSizeFitting(
            targetSize,
            withHorizontalFittingPriority: .required,
            verticalFittingPriority: .fittingSizeLevel
        ).height
        let totalHeight = ceil(stackHeight + Self.contentPadding * 2)
        return CGSize(width: width, height: min(maxH, max(120, totalHeight)))
    }

    private func updateFlowHeightAndPreferredSize() {
        let width = view.bounds.width > 0 ? view.bounds.width : Self.defaultPopoverWidth
        let contentWidth = max(120, width - Self.contentPadding * 2)
        if let flow = shareFlowView, let constraint = shareFlowHeightConstraint {
            let needed = flow.requiredHeight(forWidth: contentWidth)
            if abs(constraint.constant - needed) > 0.5 {
                constraint.constant = needed
                let size = computePreferredPopoverSize(availableSize: view.window?.bounds.size ?? .zero)
                if abs(preferredContentSize.height - size.height) > 0.5 || abs(preferredContentSize.width - size.width) > 0.5 {
                    preferredContentSize = size
                }
            }
        }
    }

    // MARK: - Active Story Resolution

    private var activeStoryController: StoryDetailViewController? {
        guard let pages = storyPagesViewController else { return nil }
        if pages.isDuoPagedReaderActive, let duoActive = pages.duoPagedReaderViewController?.activeStoryController {
            return duoActive
        }
        return pages.currentPage
    }

    private var activeStory: [AnyHashable: Any]? {
        if let story = activeStoryController?.activeStory {
            return story as? [AnyHashable: Any]
        }
        return NewsBlurAppDelegate.shared()?.activeStory as? [AnyHashable: Any]
    }

    private func syncAppDelegateActiveStory() {
        guard let appDelegate = NewsBlurAppDelegate.shared(),
              let story = activeStoryController?.activeStory as? [AnyHashable: Any] else { return }
        if (appDelegate.activeStory?["story_hash"] as? String) != (story["story_hash"] as? String) {
            appDelegate.activeStory = story
        }
    }

    // MARK: - Menu Construction

    private func rebuildMenu() {
        palette = StoryActionsMenuPalette.current()
        view.backgroundColor = palette.background
        popoverPresentationController?.backgroundColor = palette.background

        for arranged in stackView.arrangedSubviews {
            stackView.removeArrangedSubview(arranged)
            arranged.removeFromSuperview()
        }
        shareFlowView = nil
        shareFlowHeightConstraint = nil

        let appDelegate = NewsBlurAppDelegate.shared()
        let story = activeStory
        let canMarkRead = appDelegate?.storiesCollection?.canMarkStoriesRead ?? false
        let isUnread: Bool = {
            guard let story, let collection = appDelegate?.storiesCollection else { return false }
            return collection.isStoryUnread(story)
        }()

        let model = StoryActionsMenuModel.live(for: story, canMarkRead: canMarkRead, isUnread: isUnread)

        if let listenRow = model.listenRow {
            stackView.addArrangedSubview(makeListenSection(listenRow))
        }

        if !model.coreActions.isEmpty {
            stackView.addArrangedSubview(makeCoreActionsGrid(model.coreActions))
        }

        if !model.shareItems.isEmpty {
            stackView.addArrangedSubview(makeDivider())
            stackView.addArrangedSubview(makeShareSection(model.shareItems))
        }

        stackView.addArrangedSubview(makeDivider())
        stackView.addArrangedSubview(makeCustomizeFooter())

        let size = computePreferredPopoverSize(availableSize: view.window?.bounds.size ?? .zero)
        preferredContentSize = size
    }

    private func makeDivider() -> UIView {
        let line = UIView()
        line.translatesAutoresizingMaskIntoConstraints = false
        line.backgroundColor = palette.separator
        line.heightAnchor.constraint(equalToConstant: 1.0 / UIScreen.main.scale).isActive = true
        return line
    }

    private func makeListenSection(_ row: StoryActionsMenuModel.ListenRow) -> UIView {
        let container = UIStackView()
        container.axis = .horizontal
        container.spacing = 8
        container.alignment = .fill

        let isActive = row.state != .idle
        let hero = StoryActionsTileButton()
        hero.translatesAutoresizingMaskIntoConstraints = false
        hero.layer.cornerRadius = 12
        hero.normalFill = isActive ? palette.listenActiveFill : palette.tileFill
        hero.pressedFill = palette.tilePressedFill
        hero.borderColor = isActive ? palette.listenAccent.withAlphaComponent(0.35) : palette.tileBorder
        hero.accessibilityIdentifier = "story-actions-listen"
        hero.accessibilityLabel = row.title
        hero.heightAnchor.constraint(equalToConstant: 48).isActive = true

        let badgeView = UIView()
        badgeView.translatesAutoresizingMaskIntoConstraints = false
        badgeView.isUserInteractionEnabled = false
        badgeView.layer.cornerRadius = 8
        badgeView.layer.cornerCurve = .continuous
        badgeView.backgroundColor = isActive
            ? palette.listenAccent.withAlphaComponent(0.22)
            : palette.listenAccent.withAlphaComponent(palette.isDark ? 0.18 : 0.12)

        let symbolName: String
        switch row.state {
        case .idle: symbolName = "headphones"
        case .playing: symbolName = "pause.fill"
        case .paused: symbolName = "play.fill"
        }
        let iconView = UIImageView(image: UIImage(
            systemName: symbolName,
            withConfiguration: UIImage.SymbolConfiguration(pointSize: 15, weight: .semibold)
        ))
        iconView.translatesAutoresizingMaskIntoConstraints = false
        iconView.contentMode = .scaleAspectFit
        iconView.tintColor = palette.listenAccent
        badgeView.addSubview(iconView)

        let titleLabel = UILabel()
        titleLabel.translatesAutoresizingMaskIntoConstraints = false
        titleLabel.isUserInteractionEnabled = false
        titleLabel.text = row.title
        titleLabel.font = UIFont.systemFont(ofSize: 15, weight: .semibold)
        titleLabel.textColor = isActive ? palette.listenAccent : palette.textPrimary
        titleLabel.lineBreakMode = .byTruncatingTail

        let contentRow = UIStackView(arrangedSubviews: [badgeView, titleLabel])
        contentRow.translatesAutoresizingMaskIntoConstraints = false
        contentRow.isUserInteractionEnabled = false
        contentRow.axis = .horizontal
        contentRow.alignment = .center
        contentRow.spacing = 10

        if let badgeText = row.badgeText {
            let pill = UILabel()
            pill.translatesAutoresizingMaskIntoConstraints = false
            pill.text = "  \(badgeText)  "
            pill.font = UIFont.systemFont(ofSize: 11, weight: .semibold)
            pill.textColor = isActive ? palette.listenAccent : palette.textSecondary
            pill.backgroundColor = isActive ? palette.listenBadgeFill : palette.background
            pill.layer.cornerRadius = 9
            pill.layer.cornerCurve = .continuous
            pill.clipsToBounds = true
            pill.setContentCompressionResistancePriority(.required, for: .horizontal)
            pill.setContentHuggingPriority(.required, for: .horizontal)
            pill.heightAnchor.constraint(equalToConstant: 20).isActive = true
            contentRow.addArrangedSubview(pill)
        }

        hero.addSubview(contentRow)
        NSLayoutConstraint.activate([
            badgeView.widthAnchor.constraint(equalToConstant: 30),
            badgeView.heightAnchor.constraint(equalToConstant: 30),
            iconView.centerXAnchor.constraint(equalTo: badgeView.centerXAnchor),
            iconView.centerYAnchor.constraint(equalTo: badgeView.centerYAnchor),
            contentRow.leadingAnchor.constraint(equalTo: hero.leadingAnchor, constant: 10),
            contentRow.trailingAnchor.constraint(equalTo: hero.trailingAnchor, constant: -10),
            contentRow.centerYAnchor.constraint(equalTo: hero.centerYAnchor),
        ])

        hero.onTap = { [weak self] in
            self?.triggerListen()
        }
        container.addArrangedSubview(hero)

        if row.showsQueueButton {
            let queueButton = StoryActionsTileButton()
            queueButton.translatesAutoresizingMaskIntoConstraints = false
            queueButton.layer.cornerRadius = 12
            queueButton.normalFill = row.isQueued ? palette.listenActiveFill : palette.tileFill
            queueButton.pressedFill = palette.tilePressedFill
            queueButton.borderColor = row.isQueued ? palette.listenAccent.withAlphaComponent(0.35) : palette.tileBorder
            queueButton.accessibilityIdentifier = "story-actions-listen-queue"
            queueButton.accessibilityLabel = row.queueTitle
            queueButton.heightAnchor.constraint(equalToConstant: 48).isActive = true

            let queueIcon = UIImageView(image: UIImage(
                systemName: row.isQueued ? "checkmark.circle.fill" : "text.badge.plus",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .semibold)
            ))
            queueIcon.translatesAutoresizingMaskIntoConstraints = false
            queueIcon.contentMode = .scaleAspectFit
            queueIcon.tintColor = row.isQueued ? palette.listenAccent : palette.textSecondary

            let queueLabel = UILabel()
            queueLabel.translatesAutoresizingMaskIntoConstraints = false
            queueLabel.text = row.queueTitle
            queueLabel.font = UIFont.systemFont(ofSize: 12.5, weight: .semibold)
            queueLabel.textColor = row.isQueued ? palette.listenAccent : palette.textPrimary
            queueLabel.setContentCompressionResistancePriority(.required, for: .horizontal)

            let qStack = UIStackView(arrangedSubviews: [queueIcon, queueLabel])
            qStack.translatesAutoresizingMaskIntoConstraints = false
            qStack.isUserInteractionEnabled = false
            qStack.axis = .horizontal
            qStack.alignment = .center
            qStack.spacing = 5
            queueButton.addSubview(qStack)
            NSLayoutConstraint.activate([
                qStack.leadingAnchor.constraint(equalTo: queueButton.leadingAnchor, constant: 10),
                qStack.trailingAnchor.constraint(equalTo: queueButton.trailingAnchor, constant: -10),
                qStack.centerYAnchor.constraint(equalTo: queueButton.centerYAnchor),
            ])

            queueButton.setContentHuggingPriority(.required, for: .horizontal)
            queueButton.setContentCompressionResistancePriority(.required, for: .horizontal)
            queueButton.onTap = { [weak self] in
                self?.triggerListenQueue()
            }
            container.addArrangedSubview(queueButton)
        }

        return container
    }

    private func makeCoreActionsGrid(_ actions: [StoryActionsMenuModel.CoreAction]) -> UIView {
        let grid = UIStackView()
        grid.axis = .vertical
        grid.spacing = 8
        grid.alignment = .fill

        var index = 0
        while index < actions.count {
            let rowStack = UIStackView()
            rowStack.axis = .horizontal
            rowStack.spacing = 8
            rowStack.distribution = .fillEqually

            let first = actions[index]
            rowStack.addArrangedSubview(makeCoreActionTile(first))

            if index + 1 < actions.count {
                let second = actions[index + 1]
                rowStack.addArrangedSubview(makeCoreActionTile(second))
            }
            grid.addArrangedSubview(rowStack)
            index += 2
        }
        return grid
    }

    private func makeCoreActionTile(_ action: StoryActionsMenuModel.CoreAction) -> UIView {
        let tile = StoryActionsTileButton()
        tile.translatesAutoresizingMaskIntoConstraints = false
        tile.layer.cornerRadius = 10
        tile.accessibilityIdentifier = "story-actions-\(action.kind.rawValue)"
        tile.accessibilityLabel = action.title
        tile.heightAnchor.constraint(equalToConstant: 42).isActive = true

        let accent: UIColor
        let activeFill: UIColor
        let iconImage: UIImage?
        let isTemplate = true

        switch action.kind {
        case .save:
            accent = palette.saveAccent
            activeFill = palette.saveActiveFill
            iconImage = UIImage(
                systemName: action.isActive ? "bookmark.fill" : "bookmark",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .semibold)
            )
        case .share:
            accent = palette.shareAccent
            activeFill = palette.shareActiveFill
            iconImage = Utilities.templateImageNamed("share", sized: 16)
                ?? UIImage(systemName: "arrowshape.turn.up.right", withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .semibold))
        case .train:
            accent = palette.trainAccent
            activeFill = palette.tileFill
            iconImage = Utilities.templateImageNamed("dialog-trainer", sized: 16)
                ?? UIImage(systemName: "hand.thumbsup", withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .semibold))
        case .askAI:
            accent = palette.askAIAccent
            activeFill = palette.tileFill
            iconImage = UIImage(
                systemName: "sparkles",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14.5, weight: .semibold)
            )
        case .email:
            accent = palette.emailAccent
            activeFill = palette.tileFill
            iconImage = UIImage(
                systemName: "envelope",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .medium)
            )
        case .markRead:
            accent = palette.unreadAccent
            activeFill = palette.unreadActiveFill
            iconImage = UIImage(
                systemName: action.isActive ? "circle.fill" : "circle",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 11, weight: .semibold)
            )
        }

        tile.normalFill = action.isActive ? activeFill : palette.tileFill
        tile.pressedFill = palette.tilePressedFill
        tile.borderColor = action.isActive ? accent.withAlphaComponent(0.36) : palette.tileBorder

        let iconView = UIImageView(image: isTemplate ? iconImage?.withRenderingMode(.alwaysTemplate) : iconImage)
        iconView.translatesAutoresizingMaskIntoConstraints = false
        iconView.contentMode = .scaleAspectFit
        iconView.tintColor = accent
        NSLayoutConstraint.activate([
            iconView.widthAnchor.constraint(equalToConstant: 17),
            iconView.heightAnchor.constraint(equalToConstant: 17),
        ])

        let label = UILabel()
        label.translatesAutoresizingMaskIntoConstraints = false
        label.text = action.title
        label.font = UIFont.systemFont(ofSize: 13.5, weight: action.isActive ? .semibold : .medium)
        label.textColor = action.isActive ? accent : palette.textPrimary
        label.lineBreakMode = .byTruncatingTail
        label.adjustsFontSizeToFitWidth = true
        label.minimumScaleFactor = 0.85

        let row = UIStackView(arrangedSubviews: [iconView, label])
        row.translatesAutoresizingMaskIntoConstraints = false
        row.isUserInteractionEnabled = false
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 7
        tile.addSubview(row)

        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: tile.leadingAnchor, constant: 11),
            row.trailingAnchor.constraint(lessThanOrEqualTo: tile.trailingAnchor, constant: -10),
            row.centerYAnchor.constraint(equalTo: tile.centerYAnchor),
        ])

        tile.onTap = { [weak self] in
            self?.triggerCoreAction(action.kind)
        }
        return tile
    }

    private func makeShareSection(_ items: [StoryActionsMenuModel.ShareItem]) -> UIView {
        // When only native "Send to…" is enabled, draw a sleek full-width secondary action row.
        if items.count == 1, let single = items.first {
            let row = StoryActionsTileButton()
            row.translatesAutoresizingMaskIntoConstraints = false
            row.layer.cornerRadius = 10
            row.normalFill = palette.tileFill
            row.pressedFill = palette.tilePressedFill
            row.borderColor = palette.tileBorder
            row.accessibilityIdentifier = "story-actions-send-to"
            row.accessibilityLabel = single.title
            row.heightAnchor.constraint(equalToConstant: 40).isActive = true

            let icon = UIImageView(image: UIImage(
                systemName: "square.and.arrow.up",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 14, weight: .medium)
            ))
            icon.translatesAutoresizingMaskIntoConstraints = false
            icon.contentMode = .scaleAspectFit
            icon.tintColor = palette.textSecondary

            let label = UILabel()
            label.translatesAutoresizingMaskIntoConstraints = false
            label.text = single.title
            label.font = UIFont.systemFont(ofSize: 13.5, weight: .medium)
            label.textColor = palette.textPrimary

            let chevron = UIImageView(image: UIImage(
                systemName: "chevron.right",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 11, weight: .semibold)
            ))
            chevron.translatesAutoresizingMaskIntoConstraints = false
            chevron.tintColor = palette.textSecondary.withAlphaComponent(0.7)

            let inner = UIStackView(arrangedSubviews: [icon, label, UIView(), chevron])
            inner.translatesAutoresizingMaskIntoConstraints = false
            inner.isUserInteractionEnabled = false
            inner.axis = .horizontal
            inner.alignment = .center
            inner.spacing = 8
            row.addSubview(inner)
            NSLayoutConstraint.activate([
                icon.widthAnchor.constraint(equalToConstant: 17),
                icon.heightAnchor.constraint(equalToConstant: 17),
                inner.leadingAnchor.constraint(equalTo: row.leadingAnchor, constant: 11),
                inner.trailingAnchor.constraint(equalTo: row.trailingAnchor, constant: -11),
                inner.centerYAnchor.constraint(equalTo: row.centerYAnchor),
            ])
            row.onTap = { [weak self] in
                self?.triggerShareItem(single)
            }
            return row
        }

        let section = UIStackView()
        section.axis = .vertical
        section.spacing = 6

        let header = UILabel()
        header.text = NBLocalization.text("Share & Send").uppercased()
        header.font = UIFont.systemFont(ofSize: 10.5, weight: .bold)
        header.textColor = palette.textSecondary
        section.addArrangedSubview(header)

        let flow = StoryActionsFlowContainerView()
        flow.translatesAutoresizingMaskIntoConstraints = false
        let pills = items.map { makeSharePill($0) }
        flow.setItems(pills)
        let heightConstraint = flow.heightAnchor.constraint(equalToConstant: 34)
        heightConstraint.isActive = true
        shareFlowView = flow
        shareFlowHeightConstraint = heightConstraint
        section.addArrangedSubview(flow)
        return section
    }

    private func makeSharePill(_ item: StoryActionsMenuModel.ShareItem) -> UIView {
        let pill = StoryActionsTileButton()
        pill.translatesAutoresizingMaskIntoConstraints = false
        pill.layer.cornerRadius = 8
        pill.normalFill = palette.tileFill
        pill.pressedFill = palette.tilePressedFill
        pill.borderColor = palette.tileBorder
        pill.accessibilityIdentifier = item.serviceKey.map { "story-actions-service-\($0)" } ?? "story-actions-send-to"
        pill.accessibilityLabel = item.title
        pill.heightAnchor.constraint(equalToConstant: 34).isActive = true

        let iconView = UIImageView()
        iconView.translatesAutoresizingMaskIntoConstraints = false
        iconView.contentMode = .scaleAspectFit
        if #available(iOS 16.0, *),
           let prefKey = item.preferenceKey,
           let chipImage = ReaderAppearanceIcon.image(forOption: prefKey) {
            iconView.image = chipImage.isTemplate
                ? chipImage.image.withRenderingMode(.alwaysTemplate)
                : chipImage.image.withRenderingMode(.alwaysOriginal)
            iconView.tintColor = palette.textPrimary
            if !chipImage.isTemplate {
                iconView.layer.cornerRadius = 3
                iconView.clipsToBounds = true
            }
        } else {
            iconView.image = UIImage(
                systemName: "square.and.arrow.up",
                withConfiguration: UIImage.SymbolConfiguration(pointSize: 12.5, weight: .medium)
            )
            iconView.tintColor = palette.textSecondary
        }

        let label = UILabel()
        label.translatesAutoresizingMaskIntoConstraints = false
        label.text = item.title
        label.font = UIFont.systemFont(ofSize: 12.5, weight: .medium)
        label.textColor = palette.textPrimary
        label.setContentCompressionResistancePriority(.required, for: .horizontal)

        let row = UIStackView(arrangedSubviews: [iconView, label])
        row.translatesAutoresizingMaskIntoConstraints = false
        row.isUserInteractionEnabled = false
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 6
        pill.addSubview(row)

        NSLayoutConstraint.activate([
            iconView.widthAnchor.constraint(equalToConstant: 15),
            iconView.heightAnchor.constraint(equalToConstant: 15),
            row.leadingAnchor.constraint(equalTo: pill.leadingAnchor, constant: 9),
            row.trailingAnchor.constraint(equalTo: pill.trailingAnchor, constant: -10),
            row.centerYAnchor.constraint(equalTo: pill.centerYAnchor),
        ])

        pill.onTap = { [weak self] in
            self?.triggerShareItem(item)
        }
        return pill
    }

    private func makeCustomizeFooter() -> UIView {
        let button = StoryActionsTileButton()
        button.translatesAutoresizingMaskIntoConstraints = false
        button.layer.cornerRadius = 8
        button.normalFill = .clear
        button.pressedFill = palette.tilePressedFill
        button.borderColor = .clear
        button.accessibilityIdentifier = "story-actions-customize"
        button.accessibilityLabel = NBLocalization.text("Customize actions…")
        button.heightAnchor.constraint(equalToConstant: 32).isActive = true

        let icon = UIImageView(image: UIImage(
            systemName: "slider.horizontal.3",
            withConfiguration: UIImage.SymbolConfiguration(pointSize: 13, weight: .medium)
        ))
        icon.translatesAutoresizingMaskIntoConstraints = false
        icon.tintColor = palette.textSecondary

        let label = UILabel()
        label.translatesAutoresizingMaskIntoConstraints = false
        label.text = NBLocalization.text("Customize actions…")
        label.font = UIFont.systemFont(ofSize: 12.5, weight: .medium)
        label.textColor = palette.textSecondary

        let chevron = UIImageView(image: UIImage(
            systemName: "chevron.right",
            withConfiguration: UIImage.SymbolConfiguration(pointSize: 10.5, weight: .semibold)
        ))
        chevron.translatesAutoresizingMaskIntoConstraints = false
        chevron.tintColor = palette.textSecondary.withAlphaComponent(0.75)

        let row = UIStackView(arrangedSubviews: [icon, label, UIView(), chevron])
        row.translatesAutoresizingMaskIntoConstraints = false
        row.isUserInteractionEnabled = false
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 7
        button.addSubview(row)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: button.leadingAnchor, constant: 6),
            row.trailingAnchor.constraint(equalTo: button.trailingAnchor, constant: -6),
            row.centerYAnchor.constraint(equalTo: button.centerYAnchor),
        ])

        button.onTap = { [weak self] in
            self?.openCustomizeActions()
        }
        return button
    }

    // MARK: - Action Execution

    private func selectionHaptic() {
        let generator = UISelectionFeedbackGenerator()
        generator.selectionChanged()
    }

    private func dismissAndPerform(_ block: @escaping () -> Void) {
        dismiss(animated: true, completion: block)
    }

    private func triggerListen() {
        selectionHaptic()
        let story = activeStory
        dismissAndPerform {
            ListenStoryBridge.toggleListen(forStory: story)
        }
    }

    private func triggerListenQueue() {
        selectionHaptic()
        ListenStoryBridge.toggleQueue(forStory: activeStory)
        rebuildMenu()
    }

    private func triggerCoreAction(_ kind: StoryActionsMenuModel.CoreActionKind) {
        guard let appDelegate = NewsBlurAppDelegate.shared(),
              let pages = storyPagesViewController else { return }
        syncAppDelegateActiveStory()
        let story = activeStory
        let activePage = activeStoryController
        let anchor: Any? = anchorBarButtonItem ?? anchorSourceView ?? pages.settingsPresentationBarButton

        switch kind {
        case .save:
            selectionHaptic()
            if let story {
                appDelegate.storiesCollection.toggleStorySaved(story)
            } else {
                appDelegate.storiesCollection.toggleStorySaved()
            }
            appDelegate.feedDetailViewController.reloadWithSizing()
            pages.refreshHeaders()
            dismiss(animated: true)

        case .markRead:
            selectionHaptic()
            if let story {
                appDelegate.storiesCollection.toggleStoryUnread(story)
            } else {
                appDelegate.storiesCollection.toggleStoryUnread()
            }
            if let hash = story?["story_hash"] as? String,
               !appDelegate.feedDetailViewController.refreshVisibleReadState(forStoryHash: hash) {
                appDelegate.feedDetailViewController.reloadWithSizing()
            }
            pages.refreshHeaders()
            dismiss(animated: true)

        case .share:
            dismissAndPerform {
                pages.openShareDialog()
            }

        case .train:
            dismissAndPerform {
                appDelegate.openTrainStory(anchor)
            }

        case .askAI:
            dismissAndPerform {
                appDelegate.openAskAIDialog(story)
            }

        case .email:
            dismissAndPerform {
                guard let webView = activePage?.webView ?? pages.view else { return }
                let rect = CGRect(x: webView.bounds.midX, y: webView.bounds.midY, width: 1, height: 1)
                StoryActions.email(story: story, from: pages, webView: webView, sourceRect: rect)
            }
        }
    }

    private func triggerShareItem(_ item: StoryActionsMenuModel.ShareItem) {
        guard let pages = storyPagesViewController else { return }
        syncAppDelegateActiveStory()
        let story = activeStory
        let activePage = activeStoryController
        let anchor: Any? = anchorBarButtonItem ?? anchorSourceView ?? pages.settingsPresentationBarButton

        guard let serviceKey = item.serviceKey else {
            dismissAndPerform {
                pages.openSendToDialog(anchor)
            }
            return
        }

        if serviceKey == "copyurl" || serviceKey == "copytext" {
            selectionHaptic()
        }

        dismissAndPerform {
            let hostView: UIView
            if serviceKey == "print", let webView = activePage?.webView {
                hostView = webView
            } else {
                hostView = pages.view ?? activePage?.webView ?? UIView()
            }
            let sourceRect = CGRect(x: hostView.bounds.midX, y: hostView.bounds.midY, width: 1, height: 1)
            StoryActions.send(story: story, to: serviceKey, webView: hostView, sourceRect: sourceRect)
        }
    }

    private func openCustomizeActions() {
        guard let pages = storyPagesViewController else { return }
        dismissAndPerform {
            pages.openStoryStyleFromActionsMenu()
        }
    }
}
