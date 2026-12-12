//
//  ReorganizeViewController.swift
//  NewsBlur
//
//  Created by Claude on 2026-12-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// ReorganizeViewController.swift is Organize Sites: one screen with a "Reorganize with AI | Manually
/// Organize" switch in its title, opened by NewsBlurAppDelegate.m showOrganizeSites. Reorganize with AI is
/// ReorganizeView.swift; Manually Organize is the FeedChooserViewController.m organize mode the app had
/// before, handed in by the app delegate and shown as the other tab with its own bar buttons.
@objc(ReorganizeViewController)
final class ReorganizeViewController: BaseViewController {
    /// FeedChooserViewController.m in its organize operation.
    @objc var manualViewController: UIViewController?
    @objc var startsOnManual = false

    /// The server, or in a simulator build the team's fixtures (ReorganizeTeamFixtures.swift).
    private let viewModel = ReorganizeViewModel(transport: ReorganizeTeamFixtures.transport())
    private var hostingController: UIHostingController<ReorganizeRootView>?
    private var tabControl: UISegmentedControl?
    private var showingAI = true
    private var startedAI = false
    /// Waits for the feed list load an apply or undo starts (FeedsObjCViewController.m posts
    /// FinishedLoadingFeedsNotification when it ends).
    private var foldersLoadedObserver: NSObjectProtocol?

    override func viewDidLoad() {
        super.viewDidLoad()
        if appDelegate == nil { appDelegate = NewsBlurAppDelegate.shared() }
        view.backgroundColor = UIColor(ReorganizeColors.canvas)

        viewModel.onFoldersChanged = { [weak self] in
            self?.redrawWhenFoldersLoad()
            self?.appDelegate?.reloadFeedsView(false)
        }

        let control = UISegmentedControl(items: [ReorganizeWords.tabTitle(ai: true), ReorganizeWords.tabTitle(ai: false)])
        control.addTarget(self, action: #selector(tabChanged(_:)), for: .valueChanged)
        control.selectedSegmentIndex = startsOnManual ? 1 : 0
        navigationItem.titleView = control
        tabControl = control

        show(ai: !startsOnManual)
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        sizeTabSegments()
    }

    // MARK: The switch

    /// Title sizes to try, largest first: where a language's titles are too long to leave
    /// tabMinimumPadding beside Done on a phone, the switch takes the next smaller size.
    private static let tabFontSizes: [CGFloat] = [13, 12, 11]
    /// Room on each side of a tab's title, so the selected pill doesn't hug its words, as the feed
    /// list's All / Unread / Focus / Saved bar leaves around its own.
    private static let tabTitlePadding: CGFloat = 14
    /// Less room than this looks cramped, so the switch tries a smaller size, and past the smallest
    /// UIKit sizes the segments itself, as it did before.
    private static let tabMinimumPadding: CGFloat = 8
    /// What the navigation bar keeps beside the switch: its margins and Done.
    private static let tabBarReserved: CGFloat = 100
    /// The navigation bar width the segments were last sized for.
    private var tabSizedForWidth: CGFloat = 0

    private static func tabFont(size: CGFloat, selected: Bool) -> UIFont {
        UIFont.systemFont(ofSize: size, weight: selected ? .semibold : .medium)
    }

    /// Sizes each segment to its title plus up to tabTitlePadding a side, in the largest of
    /// tabFontSizes that leaves tabMinimumPadding beside Done. Only titles too long for the smallest
    /// size (Russian and Ukrainian on a phone) go back to UIKit, which shortens them to fit.
    private func sizeTabSegments() {
        guard let control = tabControl, let barWidth = navigationController?.navigationBar.bounds.width,
              barWidth > 0, barWidth != tabSizedForWidth else { return }
        tabSizedForWidth = barWidth
        let titles = (0..<control.numberOfSegments).map { control.titleForSegment(at: $0) ?? "" }
        var size: CGFloat = 0
        var titleWidths: [CGFloat] = []
        var padding: CGFloat = 0
        for candidate in Self.tabFontSizes {
            // Measured in the selected font, the wider one, so a title fits whichever segment is selected.
            let font = Self.tabFont(size: candidate, selected: true)
            size = candidate
            titleWidths = titles.map { ceil(($0 as NSString).size(withAttributes: [.font: font]).width) }
            let spare = barWidth - Self.tabBarReserved - titleWidths.reduce(0, +)
            padding = min(Self.tabTitlePadding, floor(spare / CGFloat(2 * titles.count)))
            if padding >= Self.tabMinimumPadding { break }
        }
        setTabFontSize(size, on: control)
        let padded = padding >= Self.tabMinimumPadding
        control.apportionsSegmentWidthsByContent = !padded
        for (index, titleWidth) in titleWidths.enumerated() {
            // A width of 0 hands the segment back to UIKit.
            control.setWidth(padded ? titleWidth + 2 * padding : 0, forSegmentAt: index)
        }
        control.sizeToFit()
    }

    /// Sets the titles' font, keeping the colors ThemeManager.updateSegmentedControl gives them.
    private func setTabFontSize(_ size: CGFloat, on control: UISegmentedControl) {
        for (state, selected) in [(UIControl.State.normal, false), (UIControl.State.selected, true)] {
            var attributes = control.titleTextAttributes(for: state) ?? [:]
            attributes[.font] = Self.tabFont(size: size, selected: selected)
            control.setTitleTextAttributes(attributes, for: state)
        }
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        ThemeManager.shared.update(navigationController)
        themeToolbar()
    }

    /// The Manually Organize toolbar, in the navigation bar's colors (ThemeManager.m themes only the bar).
    private func themeToolbar() {
        guard let navigationController else { return }
        navigationController.toolbar.barTintColor = navigationController.navigationBar.barTintColor
        navigationController.toolbar.tintColor = navigationController.navigationBar.tintColor
    }

    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        if isBeingDismissed || navigationController?.isBeingDismissed == true {
            viewModel.close()
        }
    }

    deinit {
        if let foldersLoadedObserver { NotificationCenter.default.removeObserver(foldersLoadedObserver) }
    }

    /// Set up's folders show the reader's own icons (ReorganizeIcons.setupFolderIcon in
    /// ReorganizeTheme.swift), which change only once the feed list has loaded again after an apply or
    /// undo, so it is drawn again then, as the web's finish_folder_change does.
    private func redrawWhenFoldersLoad() {
        guard foldersLoadedObserver == nil else { return }
        foldersLoadedObserver = NotificationCenter.default.addObserver(
            forName: Notification.Name("FinishedLoadingFeedsNotification"), object: nil, queue: .main
        ) { [weak self] _ in
            guard let self else { return }
            if let observer = self.foldersLoadedObserver { NotificationCenter.default.removeObserver(observer) }
            self.foldersLoadedObserver = nil
            self.viewModel.readerFoldersLoaded()
        }
    }

    @objc private func tabChanged(_ control: UISegmentedControl) {
        show(ai: control.selectedSegmentIndex == 0)
    }

    private func show(ai: Bool) {
        showingAI = ai
        let current = ai ? aiController() : manualViewController
        for child in children where child !== current {
            child.willMove(toParent: nil)
            child.view.removeFromSuperview()
            child.removeFromParent()
        }
        if let current, current.parent !== self {
            addChild(current)
            current.view.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(current.view)
            NSLayoutConstraint.activate([
                current.view.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
                current.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
                current.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
                current.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            ])
            current.didMove(toParent: self)
        }
        // The switch and Done stay in the navigation bar on both tabs. FeedChooserViewController.m's
        // own Done only dismisses in its organize operation, so this Done stands in for it.
        navigationItem.leftBarButtonItems = nil
        navigationItem.rightBarButtonItems = [UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(close))]
        if ai {
            setToolbarItems(nil, animated: false)
            navigationController?.setToolbarHidden(true, animated: false)
            if !startedAI {
                startedAI = true
                viewModel.start()
            }
        } else if let manual = manualViewController {
            // FeedChooserViewController.m's Move, Delete and sort items go in a toolbar, since a phone's
            // navigation bar has no room for them beside the switch. It keeps enabling Move and Delete
            // as rows are picked, so the same items show here.
            let flexible = { UIBarButtonItem(barButtonSystemItem: .flexibleSpace, target: nil, action: nil) }
            var items: [UIBarButtonItem] = []
            for item in manual.navigationItem.leftBarButtonItems ?? [] {
                items.append(item)
                items.append(flexible())
            }
            let doneAction = #selector(close)
            let options = (manual.navigationItem.rightBarButtonItems ?? []).filter { $0.action != doneAction && $0.action != Selector(("done")) }
            items.append(contentsOf: options)
            setToolbarItems(items, animated: false)
            navigationController?.setToolbarHidden(items.isEmpty, animated: false)
        }
    }

    private func aiController() -> UIViewController {
        if let hostingController { return hostingController }
        let root = ReorganizeRootView(
            viewModel: viewModel,
            onShowLocks: { [weak self] in self?.showLocks() },
            onUpgrade: { [weak self] in self?.upgrade() },
            onDone: { [weak self] in self?.close() }
        )
        let host = UIHostingController(rootView: root)
        host.view.backgroundColor = .clear
        hostingController = host
        return host
    }

    private func showLocks() {
        let screen = UIHostingController(rootView: ReorganizeLocksScreen(viewModel: viewModel))
        screen.title = NBLocalization.text("Locked folders")
        navigationController?.pushViewController(screen, animated: true)
    }

    private func upgrade() {
        // NewsBlurAppDelegate.m showPremiumDialogScrollTo dismisses this sheet before presenting Premium.
        appDelegate?.showPremiumDialogForArchive()
    }

    @objc private func close() {
        viewModel.close()
        dismiss(animated: true)
    }

    override func updateTheme() {
        super.updateTheme()
        guard isViewLoaded else { return }
        view.backgroundColor = UIColor(ReorganizeColors.canvas)
        ThemeManager.shared.update(navigationController)
        themeToolbar()
    }
}

/// ReorganizeViewController.swift's hosted root, which measures its width to pick the layout.
struct ReorganizeRootView: View {
    @ObservedObject var viewModel: ReorganizeViewModel
    let onShowLocks: () -> Void
    let onUpgrade: () -> Void
    let onDone: () -> Void

    var body: some View {
        GeometryReader { geometry in
            ReorganizeView(viewModel: viewModel,
                           regular: ReorganizeLayout.isRegular(width: geometry.size.width,
                                                               isPhone: UIDevice.current.userInterfaceIdiom == .phone),
                           onShowLocks: onShowLocks, onUpgrade: onUpgrade, onDone: onDone)
        }
    }
}

/// Which layout a sheet gets: side by side once it is as wide as an iPad's, stacked on a phone (even held
/// sideways, where the sheet is wide but too short for a sidebar) and in a narrow iPad or Mac window.
enum ReorganizeLayout {
    static let regularMinimumWidth: CGFloat = 700

    static func isRegular(width: CGFloat, isPhone: Bool) -> Bool {
        !isPhone && width >= regularMinimumWidth
    }
}

// MARK: - Growth prompt

/// ReorganizeViewController.swift's invitation into Reorganize with AI, shown at most once a launch after
/// the feed list loads with organize_prompt_due (apps/reader/views.py load_feeds), as the web's
/// reader_growth_prompts.js show_organize_prompt does. The server decides when it is due.
@MainActor @objc(ReorganizePrompt)
final class ReorganizePrompt: NSObject {
    private static var shownThisLaunch = false

    /// Called by FeedsObjCViewController.m with each feed list loaded from the network.
    @objc static func considerShowing(results: [AnyHashable: Any]?, appDelegate: NewsBlurAppDelegate?) {
        guard !shownThisLaunch, let results, let appDelegate,
              (results["organize_prompt_due"] as? NSNumber)?.boolValue == true else { return }
        let siteCount = siteCount(in: results)
        // Shown once the feed list has settled, and only when nothing else is in front of it.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            guard !shownThisLaunch, let presenter = appDelegate.splitViewController,
                  presenter.presentedViewController == nil else { return }
            shownThisLaunch = true
            present(from: presenter, siteCount: siteCount, appDelegate: appDelegate)
        }
    }

    /// Every site the reader follows, muted ones included, as the web's get_feed_count counts them
    /// (reader_growth_prompts.js), since a proposal covers muted sites too. The flat feed list keeps
    /// muted sites apart in "inactive_feeds" (FeedsObjCViewController.m asks for include_inactive), whose
    /// stand-in without that flag is a string rather than a site. Only whether the prompt is due leaves
    /// muted sites out, and organize_prompt_due already says that.
    nonisolated static func siteCount(in results: [AnyHashable: Any]) -> Int {
        var siteIds = Set<String>()
        for key in ["feeds", "inactive_feeds"] {
            guard let feeds = results[key] as? [AnyHashable: Any] else { continue }
            for (feedId, feed) in feeds where feed is [AnyHashable: Any] {
                siteIds.insert("\(feedId)")
            }
        }
        return siteIds.count
    }

    private static func present(from presenter: UIViewController, siteCount: Int, appDelegate: NewsBlurAppDelegate) {
        var chose = false
        let controller = ReorganizePromptController(siteCount: siteCount)
        controller.onSee = { [weak controller] in
            chose = true
            ReorganizeViewModel.recordPromptEvent("clicked")
            controller?.dismiss(animated: true) {
                appDelegate.showOrganizeSites()
            }
        }
        controller.onLater = { [weak controller] in
            chose = true
            ReorganizeViewModel.recordPromptEvent("dismissed")
            controller?.dismiss(animated: true)
        }
        controller.onSwipedAway = {
            if !chose { ReorganizeViewModel.recordPromptEvent("dismissed") }
        }
        presenter.present(controller, animated: true)
        ReorganizeViewModel.recordPromptEvent("shown")
    }
}

final class ReorganizePromptController: UIHostingController<ReorganizePromptView>, UIAdaptivePresentationControllerDelegate {
    var onSee: (() -> Void)?
    var onLater: (() -> Void)?
    var onSwipedAway: (() -> Void)?

    init(siteCount: Int) {
        super.init(rootView: ReorganizePromptView(siteCount: siteCount, onSee: {}, onLater: {}))
        rootView = ReorganizePromptView(siteCount: siteCount,
                                        onSee: { [weak self] in self?.onSee?() },
                                        onLater: { [weak self] in self?.onLater?() })
        modalPresentationStyle = .pageSheet
        if let sheet = sheetPresentationController {
            // As tall as the words and buttons, which grow with the interface language.
            sheet.detents = [.custom(identifier: .init("organize-prompt")) { [weak self] context in
                guard let self else { return context.maximumDetentValue }
                let width = self.view.bounds.width > 0 ? self.view.bounds.width : UIScreen.main.bounds.width
                return min(ReorganizePromptView.fittingHeight(siteCount: siteCount, width: width), context.maximumDetentValue)
            }]
            sheet.prefersGrabberVisible = true
            sheet.preferredCornerRadius = 16
        }
        presentationController?.delegate = self
    }

    @MainActor required dynamic init?(coder aDecoder: NSCoder) {
        fatalError("ReorganizePromptController.swift is made in code")
    }

    func presentationControllerDidDismiss(_ presentationController: UIPresentationController) {
        onSwipedAway?()
    }
}

struct ReorganizePromptView: View {
    let siteCount: Int
    let onSee: () -> Void
    let onLater: () -> Void
    @StateObject private var themeObserver = AskAIThemeObserver()

    var body: some View {
        ReorganizePromptView.content(siteCount: siteCount, onSee: onSee, onLater: onLater)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
            .background(ReorganizeColors.surface.ignoresSafeArea())
            .id(themeObserver.themeVersion)
    }

    /// The height the prompt's sheet needs at `width` (ReorganizePromptController's detent).
    static func fittingHeight(siteCount: Int, width: CGFloat) -> CGFloat {
        let measure = UIHostingController(rootView: content(siteCount: siteCount, onSee: {}, onLater: {}))
        return ceil(measure.sizeThatFits(in: CGSize(width: width, height: .greatestFiniteMagnitude)).height)
    }

    private static func content(siteCount: Int, onSee: @escaping () -> Void, onLater: @escaping () -> Void) -> some View {
        VStack(spacing: 14) {
            Image("feed-menu-organize")
                .resizable()
                .renderingMode(.template)
                .scaledToFit()
                .frame(width: 34, height: 34)
                .foregroundColor(ReorganizeColors.greenSolid)
                .padding(14)
                .background(Circle().fill(ReorganizeColors.greenWash))
                .accessibilityHidden(true)
            Text(NBLocalization.text("Let NewsBlur organize your sites"))
                .font(.system(size: 20, weight: .semibold))
                .foregroundColor(ReorganizeColors.textStrong)
                .multilineTextAlignment(.center)
            Text(ReorganizeWords.promptBody(siteCount))
                .font(.system(size: 15))
                .foregroundColor(ReorganizeColors.textMuted)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            VStack(spacing: 8) {
                ReorganizeButton(title: NBLocalization.text("See a proposal"), action: onSee)
                ReorganizeButton(title: NBLocalization.text("Maybe later"), kind: .grey, action: onLater)
            }
        }
        .padding(.horizontal, 24)
        .padding(.top, 24)
        .padding(.bottom, 12)
        .frame(maxWidth: 480)
        .frame(maxWidth: .infinity)
    }
}
