import UIKit

/// How often a site's notifications come (notification_frequency, apps/notifications/views.py): every story as it
/// comes, or the first story of a quiet window at once and the rest as one summary when the window ends.
enum NotificationFrequency: String, CaseIterable {
    case immediately
    case min15 = "min_15"
    case hour1 = "hour_1"
    case hour6 = "hour_6"
    case hour12 = "hour_12"
    case hour24 = "hour_24"

    var title: String {
        switch self {
        case .immediately: return NBLocalization.text("Immediately")
        case .min15: return NBLocalization.text("Every 15 minutes")
        case .hour1: return NBLocalization.text("Every hour")
        case .hour6: return NBLocalization.text("Every 6 hours")
        case .hour12: return NBLocalization.text("Every 12 hours")
        case .hour24: return NBLocalization.text("Every day")
        }
    }

    /// The sentence under How often for this frequency, none for Immediately.
    var sentence: String? {
        switch self {
        case .immediately: return nil
        case .min15: return NBLocalization.text("The first new story arrives at once, then one summary every 15 minutes.")
        case .hour1: return NBLocalization.text("The first new story arrives at once, then one summary an hour.")
        case .hour6: return NBLocalization.text("The first new story arrives at once, then one summary every 6 hours.")
        case .hour12: return NBLocalization.text("The first new story arrives at once, then one summary every 12 hours.")
        case .hour24: return NBLocalization.text("The first new story arrives at once, then one summary a day.")
        }
    }

    /// Personal site notifications offer five frequencies; `.min15` is reserved for team rules (TeamRuleEditorView.swift).
    static let personalCases: [NotificationFrequency] = [.immediately, .hour1, .hour6, .hour12, .hour24]

    /// The site's frequency as the feed list gave it: Immediately when it gave none, or one this app doesn't know.
    static func of(_ feed: [AnyHashable: Any]?) -> NotificationFrequency {
        (feed?["notification_frequency"] as? String).flatMap(NotificationFrequency.init(rawValue:)) ?? .immediately
    }

    /// How often is offered while at least one of the site's channels is on: with none, the server keeps no setting.
    static func offered(_ feed: [AnyHashable: Any]?) -> Bool {
        !((feed?["notification_types"] as? [Any]) ?? []).isEmpty
    }
}

/// NotificationFrequency.swift: the How often row under a site's notification channels in NotificationFeedCell.m, a
/// menu of the five frequencies with the chosen one's sentence under it. It shows only while a channel is on, reads
/// the site's frequency from the feed list, and tells the cell only of a frequency the reader chose.
@objc final class NotificationFrequencyControl: UIView {
    /// Where the row sits in NotificationFeedCell.m, under the channel buttons that end at 104.
    @objc static let top: CGFloat = 112
    @objc static let leading: CGFloat = 36
    static let trailing: CGFloat = 16
    /// A row with no channel on, as NotificationsViewController.m always drew it.
    static let rowHeightWithoutFrequency: CGFloat = 118
    static let bottomPadding: CGFloat = 14
    static let menuHeight: CGFloat = 28
    static let sentenceGap: CGFloat = 6
    static let sentenceFont = UIFont.systemFont(ofSize: 13)

    /// Hears a frequency the reader chose, never the one already shown.
    @objc var chosen: ((String) -> Void)?
    @objc private(set) var frequency = NotificationFrequency.immediately.rawValue

    private let label = UILabel()
    private let menuButton = UIButton(type: .system)
    private let sentenceLabel = UILabel()

    override init(frame: CGRect) {
        super.init(frame: frame)
        label.text = NBLocalization.text("How often")
        label.font = UIFont.systemFont(ofSize: 14)
        menuButton.showsMenuAsPrimaryAction = true
        menuButton.accessibilityLabel = NBLocalization.text("How often")
        sentenceLabel.font = Self.sentenceFont
        sentenceLabel.numberOfLines = 0
        [label, menuButton, sentenceLabel].forEach(addSubview)
    }

    required init?(coder: NSCoder) {
        fatalError("NotificationFrequencyControl is made in code")
    }

    /// Shows the site's setting as the feed list has it.
    @objc(showFeed:) func show(feed: [AnyHashable: Any]?) {
        isHidden = !NotificationFrequency.offered(feed)
        frequency = NotificationFrequency.of(feed).rawValue
        refresh()
    }

    /// The reader picked a frequency from the menu: a new one shows and goes to the cell, the same one does nothing.
    @objc func choose(_ value: String) {
        guard let picked = NotificationFrequency(rawValue: value),
              NotificationFrequency.personalCases.contains(picked),
              picked.rawValue != frequency else { return }
        frequency = picked.rawValue
        refresh()
        chosen?(picked.rawValue)
    }

    /// The row's height in NotificationFeedCell.m for a site at a table width: taller while How often shows.
    @objc(rowHeightForFeed:width:) static func rowHeight(feed: [AnyHashable: Any]?, width: CGFloat) -> CGFloat {
        guard NotificationFrequency.offered(feed) else { return rowHeightWithoutFrequency }
        return top + height(for: NotificationFrequency.of(feed), width: width - leading - trailing) + bottomPadding
    }

    /// The table holding a NotificationFeedCell.m row asks its height again, after How often showed, went or changed.
    @objc(refreshRowHeightAround:) static func refreshRowHeight(around cell: UIView) {
        var view = cell.superview
        while let current = view, !(current is UITableView) { view = current.superview }
        (view as? UITableView)?.performBatchUpdates(nil)
    }

    /// Where the control goes in a NotificationFeedCell.m content view of this width, left to right.
    @objc(frameForFeed:width:) static func frame(feed: [AnyHashable: Any]?, width: CGFloat) -> CGRect {
        let controlWidth = max(0, width - leading - trailing)
        return CGRect(x: leading, y: top, width: controlWidth,
                      height: height(for: NotificationFrequency.of(feed), width: controlWidth))
    }

    static func height(for frequency: NotificationFrequency, width: CGFloat) -> CGFloat {
        guard let sentence = frequency.sentence else { return menuHeight }
        return menuHeight + sentenceGap + sentenceHeight(sentence, width: width)
    }

    private static func sentenceHeight(_ sentence: String, width: CGFloat) -> CGFloat {
        let bounds = (sentence as NSString).boundingRect(with: CGSize(width: max(1, width), height: .greatestFiniteMagnitude),
                                                         options: [.usesLineFragmentOrigin, .usesFontLeading],
                                                         attributes: [.font: sentenceFont], context: nil)
        return ceil(bounds.height)
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        let rightToLeft = nbIsRightToLeft
        let width = bounds.width
        let labelWidth = min(ceil(label.sizeThatFits(CGSize(width: width, height: Self.menuHeight)).width), width / 2)
        let buttonWidth = min(ceil(menuButton.sizeThatFits(CGSize(width: width, height: Self.menuHeight)).width),
                              max(0, width - labelWidth - 8))
        let frames: [(UIView, CGRect)] = [
            (label, CGRect(x: 0, y: 0, width: labelWidth, height: Self.menuHeight)),
            (menuButton, CGRect(x: width - buttonWidth, y: 0, width: buttonWidth, height: Self.menuHeight)),
            (sentenceLabel, CGRect(x: 0, y: Self.menuHeight + Self.sentenceGap, width: width,
                                   height: max(0, bounds.height - Self.menuHeight - Self.sentenceGap))),
        ]
        for (view, frame) in frames {
            view.frame = NBLocalization.directionalRect(frame, within: bounds, rightToLeft: rightToLeft)
        }
        sentenceLabel.textAlignment = rightToLeft ? .right : .left
    }

    private func refresh() {
        let chosen = NotificationFrequency(rawValue: frequency) ?? .immediately
        // NotificationFrequency.swift draws the menu like NotificationFeedCell.m's channel buttons that are on.
        var configuration = UIButton.Configuration.plain()
        configuration.title = chosen.title
        configuration.titleTextAttributesTransformer = UIConfigurationTextAttributesTransformer { attributes in
            var attributes = attributes
            attributes.font = UIFont.systemFont(ofSize: 14)
            return attributes
        }
        configuration.image = UIImage(systemName: "chevron.up.chevron.down")
        configuration.preferredSymbolConfigurationForImage = UIImage.SymbolConfiguration(pointSize: 10, weight: .semibold)
        configuration.imagePlacement = .trailing
        configuration.imagePadding = 6
        configuration.contentInsets = NSDirectionalEdgeInsets(top: 0, leading: 10, bottom: 0, trailing: 10)
        configuration.baseForegroundColor = ThemeManager.color(fromRGB: [0x000000, 0x3C2C1C, 0xFFFFFF, 0xFFFFFF])
        configuration.background.backgroundColor = ThemeManager.color(fromRGB: [0xFFFFFF, 0xFAF5ED, 0x6F6F75, 0x6F6F75])
        configuration.background.strokeColor = ThemeManager.color(fromRGB: [0xE7E6E7, 0xD4C8B8, 0x303030, 0x303030])
        configuration.background.strokeWidth = 1.5
        configuration.background.cornerRadius = 8
        menuButton.configuration = configuration
        menuButton.menu = UIMenu(title: NBLocalization.text("How often"), children: NotificationFrequency.personalCases.map { option in
            UIAction(title: option.title, state: option == chosen ? .on : .off) { [weak self] _ in
                self?.choose(option.rawValue)
            }
        })
        sentenceLabel.text = chosen.sentence
        sentenceLabel.isHidden = chosen.sentence == nil
        label.textColor = ThemeManager.color(fromRGB: [0x707070, 0x7B6B5B, 0xAAAAAA, 0xAAAAAA])
        sentenceLabel.textColor = ThemeManager.color(fromRGB: [0x505050, 0x5C4C3C, 0xC0C0C0, 0xC0C0C0])
        setNeedsLayout()
    }
}
