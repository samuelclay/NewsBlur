//
//  TeamTraining.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// TeamTraining.swift: what the trainer (TrainerView.swift) and the rule editor's Focus card (TeamRuleEditor.swift
/// estimateSentences, TeamRuleEditorView.swift) say about a team's training, the web's
/// media/js/newsblur/common/team_training.js in Swift. Training on a team site or a team folder is the team's: anyone on
/// the team changes it, it is kept on the owner's account and it decides Focus and hidden stories for every teammate.
/// The trainer knows a team site from the feed list (TeamFeedList.swift isTeamSite) and asks GET /classifier/<feed_id>
/// once an opening, only on a team site, for who set each rule (trained_by) and the Focus rule the site's liked training
/// sends (focus_rule), as section 11 of the notifications client contract gives them. An account on no team has no team
/// site, so it asks nothing and sees nothing new.

/// A person who set a team rule, as the contract writes one: {"user_id", "username"}. A person without a name is none.
struct TeamTrainer: Equatable {
    let userId: Int?
    let username: String

    init?(json: Any?) {
        guard let person = json as? [String: Any], let username = person["username"] as? String, !username.isEmpty else {
            return nil
        }
        userId = TeamReadStatus.intValue(person["user_id"])
        self.username = username
    }
}

/// The team notification rule whose Focus stories a team site's training decides (focus_rule), by the title the
/// reader's feed list gives its place.
struct TeamFocusRule: Equatable {
    let ruleId: Int?
    let title: String

    init?(json: Any?) {
        guard let rule = json as? [String: Any], let title = rule["title"] as? String, !title.isEmpty else { return nil }
        ruleId = TeamReadStatus.intValue(rule["rule_id"])
        self.title = title
    }
}

/// GET /classifier/<feed_id> on a team site. Every key may be missing (an older server, a rule set before names were
/// kept, a site whose nearest rule isn't a Focus rule), and a missing key shows nothing.
struct TeamTrainingAnswer: Equatable {
    let feedId: String
    let focusRule: TeamFocusRule?
    /// Who set each rule, by the classifiers payload's key ("titles", "title_regex", "authors", ..., "feeds", and later
    /// "prompts" and "image_prompts") and then by the rule's value, as the payload keys its scores.
    let trainedBy: [String: [String: TeamTrainer]]

    init(feedId: String, json: Any?) {
        let answer = json as? [String: Any] ?? [:]
        self.feedId = feedId
        focusRule = TeamFocusRule(json: answer["focus_rule"])
        var trainedBy: [String: [String: TeamTrainer]] = [:]
        for (key, rules) in answer["trained_by"] as? [String: Any] ?? [:] {
            var people: [String: TeamTrainer] = [:]
            for (value, person) in rules as? [String: Any] ?? [:] {
                people[value] = TeamTrainer(json: person)
            }
            trainedBy[key] = people
        }
        self.trainedBy = trainedBy
    }

    func trainer(_ key: String, _ value: String) -> TeamTrainer? {
        trainedBy[key]?[value]
    }
}

/// One of the team's liked rules the estimate names under "Only Focus stories" (GET /team/notifications/estimate's
/// liked): its kind, its words, and whether it is a pattern.
struct TeamLikedRule: Equatable {
    let kind: String
    let value: String
    let isRegex: Bool

    init?(json: Any?) {
        guard let rule = json as? [String: Any], let kind = rule["kind"] as? String,
              let value = rule["value"] as? String, !value.isEmpty else { return nil }
        self.kind = kind
        self.value = value
        isRegex = (rule["is_regex"] as? NSNumber)?.boolValue == true
    }
}

enum TeamTraining {
    /// The estimate names at most this many liked rules (apps/team/notify_estimate.py LIKED_NAMED).
    static let likedNamed = 5

    // MARK: The trainer

    /// The line under a team site's trainer question, which the owner reads too: their training there is the team's.
    static func teamLine(site: String, team: String) -> String {
        if team.isEmpty {
            return String(format: NBLocalization.text("Training on %@ is your team's. Anyone on the team can change it, and it decides Focus and hidden stories for everyone."), site)
        }
        return String(format: NBLocalization.text("Training on %1$@ is your team's. Anyone on %2$@ can change it, and it decides Focus and hidden stories for everyone."),
                      site, team)
    }

    /// "All sites" saves the person's own rule, which scores none of the team's sites (the server keeps it that way),
    /// so on a team site its caption says whose sites it reaches. Nothing on any other site.
    static func allSitesCaption(teamSite: Bool) -> String? {
        teamSite ? NBLocalization.text("Your own sites, not the team's") : nil
    }

    /// The natural language classifiers' card on a team site: whose classifiers they are and whose credits they spend.
    static var aiLine: String {
        NBLocalization.text("Natural language classifiers here are the team's and spend the team's credits.")
    }

    /// Who set a team rule, when the answer names someone: "Set by you" for the reader's own.
    static func setBy(_ trainer: TeamTrainer?, viewerId: Int?) -> String? {
        guard let trainer else { return nil }
        if let viewerId, trainer.userId == viewerId { return NBLocalization.text("Set by you") }
        return String(format: NBLocalization.text("Set by %@"), trainer.username)
    }

    /// The line under the team line while the site's nearest team rule is a Focus rule.
    static func focusLine(_ rule: TeamFocusRule?) -> String? {
        guard let rule else { return nil }
        return String(format: NBLocalization.text("Liked training here sends the team's notifications: %@ sends Focus stories."), rule.title)
    }

    /// The words of the bell mark beside a liked rule whose stories send the Focus rule's notifications, for VoiceOver
    /// and the Mac's hover.
    static func focusMark(_ rule: TeamFocusRule?) -> String? {
        guard let rule else { return nil }
        return String(format: NBLocalization.text("Sends notifications for %@"), rule.title)
    }

    /// Only a liked rule puts stories in Focus, so only a liked one carries the mark; never one saved for all sites,
    /// which is the person's own and scores no team site.
    static func marksRule(score: Int, scope: ClassifierScope) -> Bool {
        score > 0 && scope != .global
    }

    /// The classifiers payload's key for one of TrainerView.swift's classifier types ("title" is "titles", a pattern's
    /// type is its key), which is also how trained_by is keyed.
    static func payloadKey(_ classifierType: String) -> String {
        classifierType.hasSuffix("_regex") ? classifierType : classifierType + "s"
    }

    // MARK: The Focus card

    /// One liked rule of the estimate, worded by its kind; nil for a kind this app doesn't know.
    static func likedPhrase(_ rule: TeamLikedRule) -> String? {
        let format: String?
        if rule.isRegex {
            switch rule.kind {
            case "title": format = NBLocalization.text("the title pattern “%@”")
            case "author": format = NBLocalization.text("the author pattern “%@”")
            case "text": format = NBLocalization.text("the text pattern “%@”")
            case "url": format = NBLocalization.text("the address pattern “%@”")
            default: format = nil
            }
        } else {
            switch rule.kind {
            case "title": format = NBLocalization.text("“%@” in the title")
            case "author": format = NBLocalization.text("the author %@")
            case "tag": format = NBLocalization.text("the tag %@")
            case "text": format = NBLocalization.text("“%@” in the text")
            case "url": format = NBLocalization.text("“%@” in the address")
            case "prompt": format = NBLocalization.text("the natural language classifier “%@”")
            case "image_prompt": format = NBLocalization.text("the natural language image classifier “%@”")
            default: format = nil
            }
        }
        return format.map { String(format: $0, rule.value) }
    }

    /// What the team's training likes where an "Only Focus stories" rule is made, said before the estimate's limits.
    /// An "every" answer, and an answer from a server that sends no liked, say nothing here.
    static func likedSentences(_ answer: TeamNotifyEstimate, trigger: String) -> [String] {
        guard trigger == "focus", let liked = answer.likedRules else { return [] }
        let phrases = liked.prefix(likedNamed).compactMap(likedPhrase)
        if phrases.isEmpty {
            guard answer.liked.isEmpty else { return [] }
            return [NBLocalization.text("The team's training likes nothing here yet, so this rule sends nothing until someone trains it.")]
        }
        let names = TeamReadStatus.listNames(phrases)
        let more = max(answer.likedRuleCount, liked.count) - phrases.count
        if more > 0 {
            return [TeamNotifyRules.counted("Liked here: %2$@, and %1$@ more.", [NSNumber(value: more), names])]
        }
        return [String(format: NBLocalization.text("Liked here: %@."), names)]
    }

    /// The site whose trainer "Change the team's training" opens beside an "Only Focus stories" estimate from a server
    /// that names liked rules. The app has no trainer for a folder, so a folder's rule offers no link.
    static func trainingLink(place: TeamRulePlace, shownTrigger: String?, estimate: TeamRuleEditorModel.Estimate?) -> Int? {
        guard let feedId = place.feedId, shownTrigger == "focus", estimate?.trigger == "focus",
              estimate?.answer?.likedRules != nil else { return nil }
        return feedId
    }
}

/// What a team site's trainer shows of the team, worked out without the view: the lines under its question, the
/// caption of "All sites", the natural language classifiers' line, and each rule's Focus mark and name. nil on a site
/// that is no team's, where the trainer draws what it always drew.
struct TeamTrainerTeam {
    let teamLine: String
    let focusLine: String?
    let allSitesCaption: String?
    let aiLine: String
    let answer: TeamTrainingAnswer?
    let viewerId: Int?

    @MainActor init?(feedId: String?, siteTitle: String, answer: TeamTrainingAnswer?, feedList: TeamFeedList = .shared) {
        guard let feedId, feedList.isTeamSite(feedId) else { return nil }
        // TeamTraining.swift: an answer asked for another site is never shown on this one.
        let answer = answer?.feedId == feedId ? answer : nil
        teamLine = TeamTraining.teamLine(site: siteTitle, team: feedList.teamName)
        focusLine = TeamTraining.focusLine(answer?.focusRule)
        allSitesCaption = TeamTraining.allSitesCaption(teamSite: true)
        aiLine = TeamTraining.aiLine
        self.answer = answer
        viewerId = feedList.viewerId
    }

    /// The Focus mark's words for a rule with this score and scope, or nil for no mark.
    func focusMark(score: Int, scope: ClassifierScope) -> String? {
        guard TeamTraining.marksRule(score: score, scope: scope) else { return nil }
        return TeamTraining.focusMark(answer?.focusRule)
    }

    /// "Set by ..." for the rule with this payload key and value, or nil when the answer names no one.
    func setBy(_ key: String, _ value: String) -> String? {
        TeamTraining.setBy(answer?.trainer(key, value), viewerId: viewerId)
    }
}

/// TeamTraining.swift: asks GET /classifier/<feed_id> once an opening of a team site's trainer, and keeps the answer
/// for that site. TrainerViewController.swift prepares it on every reload and ends the opening when the trainer goes
/// away. Nothing is asked on any other site, so an account on no team asks nothing. A refusal, a 404 or no answer
/// leaves nothing to show.
@MainActor final class TeamTrainingModel: ObservableObject {
    @Published private(set) var answer: TeamTrainingAnswer?
    private var asked: String?
    private var generation = 0
    private let requests: () -> TeamRequesting
    private let feedList: TeamFeedList

    init(requests: (() -> TeamRequesting)? = nil, feedList: TeamFeedList = .shared) {
        self.requests = requests ?? { TeamTrainingFixtures.requests() }
        self.feedList = feedList
    }

    func prepare(feedId: String?) {
        guard let feedId, feedList.isTeamSite(feedId), asked != feedId else { return }
        asked = feedId
        let generation = self.generation
        requests().get("/classifier/\(feedId)", [:]) { [weak self] response in
            guard let self, self.generation == generation, self.asked == feedId else { return }
            self.answer = TeamTrainingAnswer(feedId: feedId, json: response)
        }
    }

    /// The trainer went away: its next opening asks again, and an answer still on its way is dropped.
    func endOpening() {
        asked = nil
        generation += 1
    }

    /// Another account signed in: nothing of the last one's answer stays.
    func reset() {
        endOpening()
        answer = nil
    }
}

// MARK: - Drawing

/// The team's blue in the trainer: TeamFeedList.swift TeamFeedListLook's values, through the trainer's own theme lookup
/// (Color.themed), which follows the app's theme inside the trainer's sheet.
enum TeamTrainingLook {
    static var text: Color { Color.themed([0x3F6AA6, 0x345C94, 0xB5D4F0, 0xB5D4F0]) }
    static var band: Color {
        Color.themed([0x5C89C9, 0x5C89C9, 0x8FBDE8, 0x8FBDE8]).opacity(ThemeManager.shared.isDarkTheme ? 0.14 : 0.11)
    }
}

/// One of the team's lines in the trainer, in the team's blue on the band the story list's team stories carry. The
/// colors are inputs, taken when the trainer draws, so a theme change draws the line again.
struct TeamTrainingLine: View {
    let text: String
    let symbol: String
    let font: Font
    var color = TeamTrainingLook.text
    var band = TeamTrainingLook.band

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: symbol)
                .font(.system(size: 11, weight: .semibold))
                .accessibilityHidden(true)
            Text(verbatim: text)
                .font(font)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
        }
        .foregroundColor(color)
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(band))
        .accessibilityElement(children: .combine)
    }
}

/// The lines under a team site's trainer question: whose training it is, with the team mark, and while the site's
/// liked training sends a Focus rule's notifications, which rule, with the bell.
struct TeamTrainingLines: View {
    let team: TeamTrainerTeam
    let font: Font
    var color = TeamTrainingLook.text
    var band = TeamTrainingLook.band

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            TeamTrainingLine(text: team.teamLine, symbol: "person.3.fill", font: font, color: color, band: band)
                .accessibilityIdentifier("trainer-team-line")
            if let focusLine = team.focusLine {
                TeamTrainingLine(text: focusLine, symbol: "bell.fill", font: font, color: color, band: band)
                    .accessibilityIdentifier("trainer-team-focus-line")
            }
        }
    }
}

/// The bell beside a liked rule whose stories send the team's Focus notifications.
struct TeamFocusMark: View {
    let label: String
    var color = TeamTrainingLook.text

    var body: some View {
        Image(systemName: "bell.fill")
            .font(.system(size: 11, weight: .semibold))
            .foregroundColor(color)
            .help(label)
            .accessibilityLabel(Text(verbatim: label))
            .accessibilityIdentifier("trainer-team-focus-mark")
    }
}

/// Press and hold on a team rule says who set it in a bubble above the rule, when the answer names someone; the Mac
/// also shows it on hover, and VoiceOver reads it as the rule's hint. A rule with no name gets nothing. Not a context
/// menu: inside the trainer's List a context menu belongs to the whole row, so every rule in a section would show the
/// first rule's name.
struct TeamTrainerNameMenu: ViewModifier {
    let text: String?

    @State private var shown = false

    @ViewBuilder func body(content: Content) -> some View {
        if let text {
            // TeamTraining.swift: a high priority long press, so once it is recognized the rule's own tap (a like or a
            // dislike) never fires on release; a short tap fails it and reaches the rule as before.
            content
                .highPriorityGesture(LongPressGesture(minimumDuration: 0.5).onEnded { _ in
                    shown = true
                    DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { shown = false }
                })
                .overlay(alignment: .topLeading) {
                    if shown {
                        Text(verbatim: text)
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(.white)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 4)
                            .background(RoundedRectangle(cornerRadius: 5).fill(Color(white: 0.15).opacity(0.9)))
                            .fixedSize()
                            .offset(y: -28)
                            .transition(.opacity)
                            .allowsHitTesting(false)
                            .accessibilityIdentifier("trainer-team-set-by")
                    }
                }
                .animation(.easeInOut(duration: 0.2), value: shown)
                .help(text)
                .accessibilityHint(Text(verbatim: text))
        } else {
            content
        }
    }
}

// MARK: - Fixtures

/// TeamTraining.swift: in a simulator build with the user default team_training_fixture set, a team site's trainer is
/// drawn from fixtures instead of the account's training: trained rules are laid on the site's classifiers, and GET
/// /classifier/<feed_id> is answered here, in the contract's shape, without leaving the app. "focus" has a Focus rule
/// ("Courts"), "no-focus" none. While it is set every like, dislike, hide and scope change in the trainer does nothing,
/// so a trainer drawn from fixtures never changes anyone's training. The app target defines no DEBUG for Swift, so the
/// simulator is what keeps the fixtures out of every device and App Store build (TeamBillingFixtures.swift).
enum TeamTrainingFixtures {
    static let key = "team_training_fixture"

    static var state: String? {
        #if targetEnvironment(simulator)
        return UserDefaults.standard.string(forKey: key)
        #else
        return nil
        #endif
    }

    /// The trainer's action, or one that does nothing while the trainer is drawn from fixtures.
    static func guarded(_ action: @escaping () -> Void) -> () -> Void {
        state == nil ? action : {}
    }

    @MainActor static func requests() -> TeamRequesting {
        #if targetEnvironment(simulator)
        if let state { return TeamTrainingFixtureRequests(state: state) }
        #endif
        return AppTeamRequests()
    }

    /// Lays the fixture's rules on a team site's classifiers, which the trainer reads (Feed.swift classifiers).
    @MainActor static func layClassifiers(feedId: String?, on app: NewsBlurAppDelegate) {
        #if targetEnvironment(simulator)
        guard state != nil, let feedId, TeamFeedList.shared.isTeamSite(feedId),
              let collection = app.storiesCollection else { return }
        var classifiers = collection.activeClassifiers?[feedId] as? [AnyHashable: Any] ?? [:]
        for (key, value) in TeamTrainingFixtureRequests.classifiers(folderName: ClassifierFolderPath.serverPath(forFeed: feedId, appDelegate: app)) {
            classifiers[key] = value
        }
        if collection.activeClassifiers == nil { collection.activeClassifiers = NSMutableDictionary() }
        collection.activeClassifiers[feedId] = classifiers
        #endif
    }
}

#if targetEnvironment(simulator)
/// TeamTraining.swift's fixture answers: GET /classifier/<feed_id> in the contract's shape after a moment, as a real
/// answer arrives after the trainer has opened; every other request gets no answer and nothing is sent.
@MainActor final class TeamTrainingFixtureRequests: TeamRequesting {
    let state: String

    init(state: String) {
        self.state = state
    }

    /// Liked and disliked rules of most kinds: liked for the site, for its folder and for all sites, a liked pattern,
    /// a liked natural language classifier, disliked and hidden ones, and the whole site neither.
    static func classifiers(folderName: String) -> [String: Any] {
        ["titles": ["harbor levy": 1, "appeals court": 1, "parking": -1],
         "titles_scope": ["appeals court": ["scope": "folder", "folder_name": folderName]],
         "title_regex": ["^Budget": 1],
         "authors": ["Ana Ruiz": 1, "Wire Desk": -1],
         "tags": ["zoning": 1, "sponsored": -2],
         "tags_scope": ["zoning": ["scope": "global"]],
         "texts": ["ferry schedule": 1],
         "prompts": ["zoning decisions": 1]]
    }

    func answer(feedId: String) -> [String: Any] {
        let viewer = TeamFeedList.shared.viewerId ?? 0
        func person(_ offset: Int, _ username: String) -> [String: Any] { ["user_id": viewer + offset, "username": username] }
        var answer: [String: Any] = [
            "code": 0, "team": true,
            "payload": Self.classifiers(folderName: ""),
            "trained_by": ["titles": ["harbor levy": person(901, "maya"), "appeals court": person(902, "devon"),
                                      "parking": ["user_id": viewer, "username": NewsBlurAppDelegate.shared?.activeUsername ?? "you"]],
                           "title_regex": ["^Budget": person(903, "noor")],
                           "tags": ["zoning": person(901, "maya"), "sponsored": person(904, "jordan")]],
        ]
        if state == "focus" {
            answer["focus_rule"] = ["rule_id": 1, "place": ["kind": "folder", "folder_id": 0, "folder_path": ["Courts"]],
                                    "title": "Courts"]
        }
        return answer
    }

    func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
        guard path.hasPrefix("/classifier/") else { return done(nil) }
        let feedId = String(path.dropFirst("/classifier/".count))
        let answer = answer(feedId: feedId)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { done(answer) }
    }

    func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) { done(nil) }

    func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
        done(nil)
    }

    func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
        done(nil)
    }

    func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
        done(nil, nil)
    }
}
#endif

/// TeamTraining.swift: "Change the team's training" under a site's "Only Focus stories" closes the team dialog and opens
/// that site's trainer, as the feed list's Train does (FeedsObjCViewController.m).
enum TeamTrainingLink {
    @MainActor static func openSiteTrainer(_ feedId: Int) {
        TeamDialogPresenter.close {
            guard let app = NewsBlurAppDelegate.shared, let feed = app.getFeed(String(feedId)) else { return }
            app.storiesCollection.activeFeed = feed
            app.openTrainSite(withFeedLoaded: false, from: TeamMarkRead.topPresenter()?.view)
        }
    }
}
