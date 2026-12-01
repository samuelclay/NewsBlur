//
//  TeamMarkRead.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit

/// TeamMarkRead.swift: a bulk mark as read that reaches teammates asks first, saying how many it reaches and that it
/// can be undone for 7 days (TeamReadStatus.swift markQuestion), whatever the app's own confirmation preference says,
/// since it marks their stories too. After it the notice offers Undo, which posts /team/undo_mark_read
/// (apps/team/views.py undo_mark_read). Sites read on their own (read receipts and personal folders) are in no
/// team_site_readers list, so a mark of them asks nothing and is the person's own. On no team nothing asks and nothing
/// changes in what the app sends.
@MainActor @objcMembers final class TeamMarkRead: NSObject {
    private static var appDelegate: NewsBlurAppDelegate? { NewsBlurAppDelegate.shared }

    /// Scopes for showNotice, as the marks know them.
    static let scopeAll = 0
    static let scopeSome = 1
    static let scopeEverything = 2

    /// The sites a mark covers, as feed ids: "everything", "infrequent" and "dashboard" stand for every site in the
    /// feed list, which is what the server marks for them.
    static func feedIds(_ ids: [Any]) -> [String] {
        let keys = ids.compactMap(TeamReadStatus.feedKey)
        guard keys.contains(where: { ["everything", "infrequent", "dashboard"].contains($0) }) else { return keys }
        return (appDelegate?.allFeedIds() ?? []).compactMap(TeamReadStatus.feedKey)
    }

    /// What names the marked sites in the question and the notice: a site's title, a folder's name when the sites
    /// are exactly one of its folders, All Site Stories for everything, or nil.
    @objc(titleForFeedIds:) static func title(forFeedIds ids: [Any]) -> String? {
        guard TeamFeedList.shared.isOnTeam else { return nil }
        let keys = ids.compactMap(TeamReadStatus.feedKey)
        if keys.contains(where: { ["everything", "dashboard"].contains($0) }) { return NBLocalization.text("All Site Stories") }
        if keys == ["infrequent"] { return NBLocalization.text("Infrequent Site Stories") }
        guard let appDelegate else { return nil }
        if keys.count == 1, let feed = appDelegate.dictFeeds?[keys[0]] as? [AnyHashable: Any] {
            return feed["feed_title"] as? String
        }
        let wanted = Set(keys)
        let folders = appDelegate.dictFoldersArray as? [String] ?? []
        let active = appDelegate.storiesCollection?.activeFolder
        let candidates = (active.map { [$0] } ?? []) + folders
        for name in candidates {
            let ids = (appDelegate.dictFolders?[name] as? [Any] ?? []).compactMap(TeamReadStatus.feedKey)
            if !ids.isEmpty, Set(ids) == wanted {
                return name.components(separatedBy: TeamFeedList.nativeSeparator).last
            }
        }
        return nil
    }

    /// The question a mark of these sites asks first, or nil when it asks nothing new. A mark of some of their
    /// stories (by days, newer or older) asks about "these stories".
    static func question(feedIds ids: [Any], wholeSites: Bool) -> TeamMarkQuestion? {
        let team = TeamFeedList.shared
        guard team.isOnTeam else { return nil }
        return TeamReadStatus.markQuestion(feedIds: feedIds(ids), siteReaders: team.siteReaders, viewerId: team.viewerId,
                                           title: wholeSites ? title(forFeedIds: ids) : nil)
    }

    /// Whether a mark of these sites would ask first, so a caller that moves on after marking can wait for the answer.
    @objc(needsQuestionForFeedIds:wholeSites:) static func needsQuestion(feedIds ids: [Any], wholeSites: Bool) -> Bool {
        question(feedIds: ids, wholeSites: wholeSites) != nil
    }

    /// Asks before a mark that reaches teammates and calls confirmed once they agree. Returns false, asking nothing,
    /// when the mark reaches nobody else, and the caller marks as it always has.
    @objc(askBeforeMarkingFeedIds:wholeSites:confirmed:)
    static func ask(feedIds ids: [Any], wholeSites: Bool, confirmed: @escaping () -> Void) -> Bool {
        guard let question = question(feedIds: ids, wholeSites: wholeSites) else { return false }
        let alert = UIAlertController(title: nil, message: question.text, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: NBLocalization.text("Mark as read"), style: .default) { _ in confirmed() })
        alert.view.accessibilityIdentifier = "team-mark-read-question"
        guard let presenter = topPresenter() else { return false }
        presenter.present(alert, animated: true)
        return true
    }

    /// The controller an alert can be presented from: whatever is presented on top of the split view.
    static func topPresenter() -> UIViewController? {
        var controller: UIViewController? = appDelegate?.splitViewController
        while let presented = controller?.presentedViewController, !presented.isBeingDismissed {
            controller = presented
        }
        return controller
    }

    /// After a bulk mark's answer: the notice with Undo, when the server kept an undo record and the mark reached
    /// another teammate. Anything else shows nothing.
    @objc(showNoticeAfterMark:scope:title:)
    static func showNotice(afterMark response: Any?, scope: Int, title: String?) {
        let context = TeamMarkContext(scope: scope == scopeEverything ? .everything : scope == scopeSome ? .some : .all,
                                      title: title, reach: 0)
        guard TeamFeedList.shared.isOnTeam,
              let notice = TeamReadStatus.markNotice(response as? [String: Any], context: context) else { return }
        TeamMarkNoticeView.show(notice)
    }

    /// Undo from the notice: the server puts the marked stories back, then the counts and the open list are read again.
    static func undo(_ notice: TeamMarkNotice, from view: TeamMarkNoticeView) {
        guard let appDelegate, let host = appDelegate.url, let teamId = TeamFeedList.shared.root?.teamId else { return }
        let account = appDelegate.activeUsername
        view.showUndoing()
        appDelegate.post("\(host)/team/undo_mark_read", parameters: ["team_id": teamId, "undo_id": notice.undoId], success: { _, response in
            MainActor.assumeIsolated {
                guard appDelegate.activeUsername == account else { return }
                let answer = response as? [String: Any]
                let result = TeamReadStatus.undoResult(answer)
                view.show(result: result)
                guard result.ok else { return }
                let restored = Set((answer?["restored_feed_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.feedKey))
                appDelegate.feedsViewController?.refreshFeedList()
                if let collection = appDelegate.storiesCollection,
                   let openFeeds = RealtimeUpdates.feedIds(of: collection, appDelegate: appDelegate),
                   !openFeeds.isDisjoint(with: restored) {
                    appDelegate.feedDetailViewController?.reloadStories()
                }
            }
        }, failure: { _, _ in
            MainActor.assumeIsolated {
                view.show(result: TeamReadStatus.undoResult(nil))
            }
        })
    }
}

/// TeamMarkRead.swift: the notice after a bulk mark that reached teammates, along the bottom of the window above the
/// toolbars. It stays until it is closed or a newer mark replaces it, since Undo works for 7 days and a notice that
/// went away on its own could take Undo away before anyone saw it. Once Undo has answered, it goes after 8 seconds.
final class TeamMarkNoticeView: UIView {
    private static weak var current: TeamMarkNoticeView?

    private let notice: TeamMarkNotice
    private let textLabel = UILabel()
    private let laterLabel = UILabel()
    private let undoButton = UIButton(type: .system)
    private var result: TeamUndoResult?

    static func show(_ notice: TeamMarkNotice) {
        current?.removeFromSuperview()
        guard let window = NewsBlurAppDelegate.shared?.splitViewController?.view.window else { return }
        let view = TeamMarkNoticeView(notice: notice)
        view.translatesAutoresizingMaskIntoConstraints = false
        window.addSubview(view)
        NSLayoutConstraint.activate([
            view.leadingAnchor.constraint(greaterThanOrEqualTo: window.safeAreaLayoutGuide.leadingAnchor, constant: 12),
            view.trailingAnchor.constraint(lessThanOrEqualTo: window.safeAreaLayoutGuide.trailingAnchor, constant: -12),
            view.centerXAnchor.constraint(equalTo: window.centerXAnchor),
            view.widthAnchor.constraint(lessThanOrEqualToConstant: 520),
            view.bottomAnchor.constraint(equalTo: window.safeAreaLayoutGuide.bottomAnchor, constant: -76),
        ])
        let fill = view.widthAnchor.constraint(equalTo: window.widthAnchor, constant: -24)
        fill.priority = .defaultHigh
        fill.isActive = true
        current = view
        UIAccessibility.post(notification: .announcement, argument: notice.text)
    }

    init(notice: TeamMarkNotice) {
        self.notice = notice
        super.init(frame: .zero)
        accessibilityIdentifier = "team-mark-notice"
        backgroundColor = ThemeManager.shared.color(fromLightRGB: 0xFFFFFF, sepiaRGB: 0xFAF5ED, mediumRGB: 0x3A3A3C, darkRGB: 0x2C2C2E)
        layer.cornerRadius = 12
        layer.borderWidth = 1
        layer.borderColor = TeamFeedListLook.accent.withAlphaComponent(0.35).cgColor
        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOpacity = 0.18
        layer.shadowRadius = 10
        layer.shadowOffset = CGSize(width: 0, height: 3)

        let icon = UIImageView(image: UIImage(systemName: "checkmark.circle.fill"))
        icon.tintColor = TeamFeedListLook.accentText
        icon.setContentHuggingPriority(.required, for: .horizontal)
        icon.isAccessibilityElement = false

        textLabel.numberOfLines = 0
        textLabel.adjustsFontForContentSizeCategory = true
        textLabel.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 14, style: .subheadline)
        textLabel.textColor = ThemeManager.shared.color(fromLightRGB: 0x333333, sepiaRGB: 0x3C3226, mediumRGB: 0xF0F0F0, darkRGB: 0xF0F0F0)
        textLabel.text = notice.text

        laterLabel.numberOfLines = 0
        laterLabel.adjustsFontForContentSizeCategory = true
        laterLabel.font = TeamBannerView.font(name: "WhitneySSm-Book", size: 12, style: .caption1)
        laterLabel.textColor = TeamBannerView.detailColor
        laterLabel.text = notice.later

        undoButton.setTitle(NBLocalization.text("Undo"), for: .normal)
        undoButton.titleLabel?.font = TeamBannerView.font(name: "WhitneySSm-Medium", size: 14, style: .subheadline)
        undoButton.titleLabel?.adjustsFontForContentSizeCategory = true
        undoButton.tintColor = TeamFeedListLook.accentText
        undoButton.setContentHuggingPriority(.required, for: .horizontal)
        undoButton.setContentCompressionResistancePriority(.required, for: .horizontal)
        undoButton.accessibilityIdentifier = "team-mark-notice-undo"
        undoButton.addTarget(self, action: #selector(undoTapped), for: .touchUpInside)

        let close = UIButton(type: .system)
        close.setImage(UIImage(systemName: "xmark", withConfiguration: UIImage.SymbolConfiguration(pointSize: 12, weight: .semibold)), for: .normal)
        close.tintColor = TeamBannerView.detailColor
        close.accessibilityLabel = NBLocalization.text("Close")
        close.setContentHuggingPriority(.required, for: .horizontal)
        close.addTarget(self, action: #selector(closeTapped), for: .touchUpInside)

        let texts = UIStackView(arrangedSubviews: [textLabel, laterLabel])
        texts.axis = .vertical
        texts.spacing = 3
        let row = UIStackView(arrangedSubviews: [icon, texts, undoButton, close])
        row.axis = .horizontal
        row.alignment = .center
        row.spacing = 10
        row.translatesAutoresizingMaskIntoConstraints = false
        addSubview(row)
        NSLayoutConstraint.activate([
            row.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 14),
            row.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -10),
            row.topAnchor.constraint(equalTo: topAnchor, constant: 10),
            row.bottomAnchor.constraint(equalTo: bottomAnchor, constant: -10),
            close.widthAnchor.constraint(equalToConstant: 28),
            close.heightAnchor.constraint(equalToConstant: 28),
        ])
    }

    required init?(coder: NSCoder) {
        fatalError("TeamMarkNoticeView is made in code")
    }

    @objc private func undoTapped() {
        if result?.retry == true { result = nil }
        guard result == nil else { return }
        TeamMarkRead.undo(notice, from: self)
    }

    @objc private func closeTapped() {
        removeFromSuperview()
    }

    func showUndoing() {
        undoButton.isEnabled = false
        undoButton.setTitle(NBLocalization.text("Undoing..."), for: .normal)
    }

    func show(result: TeamUndoResult) {
        self.result = result
        textLabel.text = result.text
        laterLabel.isHidden = true
        undoButton.isEnabled = result.retry
        undoButton.isHidden = !result.retry
        undoButton.setTitle(NBLocalization.text("Try again"), for: .normal)
        UIAccessibility.post(notification: .announcement, argument: result.text)
        if result.ok {
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in
                self?.removeFromSuperview()
            }
        }
    }
}
