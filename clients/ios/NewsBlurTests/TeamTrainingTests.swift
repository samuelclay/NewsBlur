import XCTest

@testable import NewsBlur

/// TeamTrainingTests.swift checks what the trainer and the rule editor's Focus card say about a team's training
/// (TeamTraining.swift): the team line and the "All sites" caption only on a team site, asking a site's training only
/// there and once an opening, the Focus line and marks only from a Focus rule and only on liked rules not saved for all
/// sites, who set a rule only when the answer names someone, the liked rules' sentence under "Only Focus stories", and
/// the link to a site's trainer. The rules are the web's (media/js/newsblur/common/team_training.js, tested in
/// node/tests/team_training.test.js); answers have the shapes of the notifications client contract, sections 8 and 11.
@MainActor final class Test_TeamTraining: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        TeamFeedList.shared.update(fromFeedList: Self.teamFeedList)
    }

    override func tearDown() {
        TeamFeedList.shared.update(fromFeedList: nil)
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    /// priya (24) on Harbor Dispatch, which shares site 85; site 260 is her own.
    static let teamFeedList: [AnyHashable: Any] = [
        "user_id": 24,
        "team_folders": [
            "Harbor Dispatch": ["id": 1, "path": ["Harbor Dispatch"], "root": true, "team_id": 1, "team_name": "Harbor Dispatch"],
            "Harbor Dispatch - Courts": ["id": 3, "path": ["Harbor Dispatch", "Courts"]],
        ],
        "team_sites": ["85": "shared"], "team_site_modes": ["85": "shared"],
    ]

    static let focusAnswer: [String: Any] = [
        "code": 0, "team": true,
        "payload": ["titles": ["ferry": -1, "levy": 1]],
        "focus_rule": ["rule_id": 1, "place": ["kind": "folder", "folder_id": 3, "folder_path": ["Courts"]], "title": "Courts"],
    ]

    @MainActor private final class Requests: TeamRequesting {
        var sent: [(path: String, done: (Any?) -> Void)] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append((path, done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append((path, done))
        }

        func post(_ path: String, _ parameters: [String: String], lists: [String: [String]], done: @escaping (Any?) -> Void) {
            sent.append((path, done))
        }

        func upload(_ path: String, _ parameters: [String: String], file: TeamUploadFile, done: @escaping (Any?) -> Void) {
            sent.append((path, done))
        }

        func post(_ path: String, _ parameters: [String: String], status done: @escaping (Any?, Int?) -> Void) {
            sent.append((path, { done($0, nil) }))
        }
    }

    private func estimate(liked: [[String: Any]]?, count: Int? = nil, likedSites: [String] = [],
                          limits: [[String: Any]] = []) -> TeamNotifyEstimate {
        var answer: [String: Any] = [
            "code": 1, "per_day": 2.0, "stories": 60, "days": 30, "approximate": false, "limited_by": limits,
            "site_count": 14, "sites": [],
            "liked_sites": likedSites.enumerated().map { ["feed_id": 100 + $0.offset, "feed_title": $0.element, "stories": 30, "per_day": 1.0] },
            "liked_site_count": likedSites.count,
        ]
        if let liked {
            answer["liked"] = liked
            answer["liked_rule_count"] = count ?? liked.count
        }
        return TeamNotifyEstimate(json: answer)!
    }

    private func rule(_ kind: String, _ value: String, regex: Bool = false) -> [String: Any] {
        ["kind": kind, "value": value, "is_regex": regex]
    }

    func test_a_team_sites_trainer_says_its_training_is_the_teams_and_no_other_site_does() {
        let team = TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court", answer: nil)
        XCTAssertEqual(team?.teamLine, "Training on Bayport Court is your team's. Anyone on Harbor Dispatch can change it, and it decides Focus and hidden stories for everyone.")
        XCTAssertEqual(team?.allSitesCaption, "Your own sites, not the team's")
        XCTAssertEqual(team?.aiLine, "Natural language classifiers here are the team's and spend the team's credits.")
        XCTAssertNil(team?.focusLine, "no Focus line before the answer comes")
        XCTAssertNil(TeamTrainerTeam(feedId: "260", siteTitle: "Reading", answer: nil), "a private site's trainer is unchanged")
        XCTAssertNil(TeamTrainerTeam(feedId: nil, siteTitle: "", answer: nil))
        XCTAssertEqual(TeamTraining.teamLine(site: "Bayport Court", team: ""),
                       "Training on Bayport Court is your team's. Anyone on the team can change it, and it decides Focus and hidden stories for everyone.")

        TeamFeedList.shared.update(fromFeedList: ["user_id": 30])
        XCTAssertNil(TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court", answer: nil), "an account on no team sees nothing new")
    }

    func test_all_sites_is_captioned_on_a_team_site_and_only_under_all_sites() {
        let caption = TeamTraining.allSitesCaption(teamSite: true)
        let global = ScopeToggleView.tooltip(for: .global, classifierType: "Title", globalCaption: caption)
        XCTAssertEqual(global.text, ClassifierScope.global.label(for: "Title"))
        XCTAssertEqual(global.caption, "Your own sites, not the team's")
        XCTAssertNil(ScopeToggleView.tooltip(for: .folder, classifierType: "Title", globalCaption: caption).caption)
        XCTAssertNil(ScopeToggleView.tooltip(for: .feed, classifierType: "Title", globalCaption: caption).caption)
        XCTAssertNil(ScopeToggleView.tooltip(for: .global, classifierType: "Title",
                                             globalCaption: TeamTraining.allSitesCaption(teamSite: false)).caption)
    }

    func test_the_trainer_asks_a_sites_training_only_on_a_team_site_and_once_an_opening() {
        let requests = Requests()
        let model = TeamTrainingModel(requests: { requests })

        TeamFeedList.shared.update(fromFeedList: ["user_id": 30])
        model.prepare(feedId: "85")
        XCTAssertTrue(requests.sent.isEmpty, "an account on no team asks nothing")

        TeamFeedList.shared.update(fromFeedList: Self.teamFeedList)
        model.prepare(feedId: "260")
        model.prepare(feedId: nil)
        XCTAssertTrue(requests.sent.isEmpty, "a private site asks nothing")

        model.prepare(feedId: "85")
        model.prepare(feedId: "85")
        model.prepare(feedId: "85")
        XCTAssertEqual(requests.sent.map(\.path), ["/classifier/85"], "reloads in one opening ask once")
        requests.sent[0].done(Self.focusAnswer)
        XCTAssertEqual(model.answer?.focusRule?.title, "Courts")

        model.endOpening()
        model.prepare(feedId: "85")
        XCTAssertEqual(requests.sent.map(\.path), ["/classifier/85", "/classifier/85"], "the next opening asks again")
        model.endOpening()
        requests.sent[1].done(["code": 0])
        XCTAssertEqual(model.answer?.focusRule?.title, "Courts", "an answer for an opening that ended is dropped")

        model.prepare(feedId: "85")
        requests.sent[2].done(nil)
        XCTAssertNil(model.answer?.focusRule, "no answer shows nothing")
    }

    func test_the_focus_line_and_mark_come_only_from_a_focus_rule_and_the_mark_only_on_a_liked_rule_not_saved_for_all_sites() {
        let team = TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court", answer: TeamTrainingAnswer(feedId: "85", json: Self.focusAnswer))
        XCTAssertEqual(team?.focusLine, "Liked training here sends the team's notifications: Courts sends Focus stories.")
        XCTAssertEqual(team?.focusMark(score: 1, scope: .feed), "Sends notifications for Courts")
        XCTAssertEqual(team?.focusMark(score: 1, scope: .folder), "Sends notifications for Courts")
        XCTAssertNil(team?.focusMark(score: 1, scope: .global), "a rule saved for all sites is the person's own")
        XCTAssertNil(team?.focusMark(score: -1, scope: .feed), "a disliked rule")
        XCTAssertNil(team?.focusMark(score: -2, scope: .feed), "a hidden rule")
        XCTAssertNil(team?.focusMark(score: 0, scope: .feed), "a story's untrained author or tag")

        let everyRule = TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court",
                                        answer: TeamTrainingAnswer(feedId: "85", json: ["code": 0, "payload": ["titles": ["levy": 1]]]))
        XCTAssertNil(everyRule?.focusLine, "an answer without focus_rule, or from an older server")
        XCTAssertNil(everyRule?.focusMark(score: 1, scope: .feed))

        let otherSite = TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court", answer: TeamTrainingAnswer(feedId: "86", json: Self.focusAnswer))
        XCTAssertNil(otherSite?.focusLine, "an answer asked for another site")
    }

    func test_a_rule_says_who_set_it_only_when_the_answer_names_someone() {
        let answer = TeamTrainingAnswer(feedId: "85", json: [
            "code": 0,
            "trained_by": ["titles": ["ferry": ["user_id": 9, "username": "tomas"], "levy": ["user_id": 24, "username": "priya"],
                                      "gone": ["user_id": NSNull(), "username": NSNull()], "blank": ["user_id": 5, "username": ""]],
                           "title_regex": ["^Harbor": ["user_id": 3, "username": "maya"]],
                           "feeds": ["85": ["user_id": 7, "username": "rosa"]]],
        ])
        let team = TeamTrainerTeam(feedId: "85", siteTitle: "Bayport Court", answer: answer)
        XCTAssertEqual(team?.setBy(TeamTraining.payloadKey("title"), "ferry"), "Set by tomas")
        XCTAssertEqual(team?.setBy(TeamTraining.payloadKey("title_regex"), "^Harbor"), "Set by maya")
        XCTAssertEqual(team?.setBy("feeds", "85"), "Set by rosa")
        XCTAssertEqual(team?.setBy("titles", "levy"), "Set by you")
        XCTAssertNil(team?.setBy("titles", "gone"), "never \"null\"")
        XCTAssertNil(team?.setBy("titles", "blank"))
        XCTAssertNil(team?.setBy("titles", "harbor"), "a rule the answer doesn't name")
        XCTAssertNil(team?.setBy(TeamTraining.payloadKey("author"), "ferry"), "names are kept by kind")
    }

    func test_the_focus_card_names_five_liked_rules_in_one_sentence_counts_the_rest_and_comes_before_the_limits() {
        let six = [rule("prompt", "zoning decisions"), rule("tag", "zoning"), rule("author", "Ana Ruiz"),
                   rule("title", "port expansion"), rule("title", "^Budget", regex: true), rule("url", "harbor")]
        let frequency: [String: Any] = ["limit": "frequency", "value": "hour_1"]
        let lines = TeamNotifyRules.estimateSentences(estimate(liked: six, count: 8, limits: [frequency]), trigger: "focus")
        let named = "the natural language classifier “zoning decisions”, the tag zoning, the author Ana Ruiz, “port expansion” in the title, and the title pattern “^Budget”"
        XCTAssertEqual(lines.dropFirst().first, "Liked here: \(named), and 3 more.")
        XCTAssertEqual(lines.last, TeamNotifyRules.limitSentence(TeamNotifyEstimate.Limit(limit: "frequency", value: "hour_1")),
                       "the liked rules come before the limits")

        let oneMore = TeamNotifyRules.estimateSentences(estimate(liked: six, count: 6), trigger: "focus")
        XCTAssertEqual(oneMore.last, "Liked here: \(named), and one more.")

        let all = TeamNotifyRules.estimateSentences(estimate(liked: [rule("tag", "zoning"), rule("author", "Ana Ruiz")]), trigger: "focus")
        XCTAssertEqual(all.last, "Liked here: the tag zoning and the author Ana Ruiz.")
    }

    func test_every_kind_of_liked_rule_has_its_own_words() {
        let words: [(String, Bool, String)] = [
            ("title", false, "“port expansion” in the title"),
            ("author", false, "the author port expansion"),
            ("tag", false, "the tag port expansion"),
            ("text", false, "“port expansion” in the text"),
            ("url", false, "“port expansion” in the address"),
            ("prompt", false, "the natural language classifier “port expansion”"),
            ("image_prompt", false, "the natural language image classifier “port expansion”"),
            ("title", true, "the title pattern “port expansion”"),
            ("author", true, "the author pattern “port expansion”"),
            ("text", true, "the text pattern “port expansion”"),
            ("url", true, "the address pattern “port expansion”"),
        ]
        for (kind, regex, phrase) in words {
            XCTAssertEqual(TeamLikedRule(json: rule(kind, "port expansion", regex: regex)).flatMap(TeamTraining.likedPhrase), phrase)
        }
        XCTAssertNil(TeamLikedRule(json: rule("feed", "port expansion")).flatMap(TeamTraining.likedPhrase), "a kind this app doesn't know")
    }

    func test_nothing_liked_says_so_and_a_site_liked_as_a_whole_is_not_nothing() {
        let nothing = TeamNotifyRules.estimateSentences(estimate(liked: []), trigger: "focus")
        XCTAssertEqual(nothing.last, "The team's training likes nothing here yet, so this rule sends nothing until someone trains it.")

        let wholeSite = TeamNotifyRules.estimateSentences(estimate(liked: [], likedSites: ["Bayport Court"]), trigger: "focus")
        XCTAssertEqual(wholeSite.last, "Every story from Bayport Court is in Focus, since the team likes the whole site.")
    }

    func test_an_older_servers_answer_and_an_every_rules_answer_read_as_before_with_no_link() {
        let site = TeamRulePlace(folderId: 3, feedId: 85, title: "Bayport Court")
        let older = estimate(liked: nil)
        let before = TeamNotifyRules.estimateSentences(older, trigger: "focus")
        XCTAssertEqual(before.count, 1, "the number a day alone, as before")
        XCTAssertFalse(before.contains { $0.contains("Liked here") || $0.contains("likes nothing") })
        XCTAssertNil(TeamTraining.trainingLink(place: site, shownTrigger: "focus",
                                               estimate: TeamRuleEditorModel.Estimate(key: "focus:immediately", trigger: "focus", answer: older)))

        let every = TeamNotifyRules.estimateSentences(estimate(liked: [rule("tag", "zoning")]), trigger: "every")
        XCTAssertEqual(every, before, "\"Every new story\" says nothing of liked rules")
    }

    func test_the_link_opens_the_rules_site_trainer_and_shows_on_no_folders_rule() {
        let focus = TeamRuleEditorModel.Estimate(key: "focus:immediately", trigger: "focus", answer: estimate(liked: []))
        let site = TeamRulePlace(folderId: 3, feedId: 85, title: "Bayport Court")
        let folder = TeamRulePlace(folderId: 3, feedId: nil, title: "Courts")
        XCTAssertEqual(TeamTraining.trainingLink(place: site, shownTrigger: "focus", estimate: focus), 85)
        XCTAssertNil(TeamTraining.trainingLink(place: folder, shownTrigger: "focus", estimate: focus), "the app has no trainer for a folder")
        XCTAssertNil(TeamTraining.trainingLink(place: site, shownTrigger: "every", estimate: focus), "only under \"Only Focus stories\"")
    }
}
