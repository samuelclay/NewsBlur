//
//  RelevanceLearnedTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// RelevanceLearnedTests.swift: "Why it's here" (RelevanceWhy.swift), "What relevance has learned" with its Interests
/// tab (RelevanceLearned.swift, RelevanceLearnedModel.swift), and Sort again on a list in relevance order
/// (RelevanceOrder.swift). Every request goes to a double; nothing reaches a server.
@MainActor final class Test_RelevanceLearned: XCTestCase {
    private typealias Rules = RelevanceLearnedRules
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: String]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, done: done))
        }

        func posts(_ path: String) -> [Sent] { sent.filter { $0.method == "POST" && $0.path == path } }
        func gets(_ path: String) -> [Sent] { sent.filter { $0.method == "GET" && $0.path == path } }
    }

    private let maya = 20
    private let priya = 25
    private let devon = 24

    // MARK: - Fixtures

    private func interest(_ id: String, label: String = "Harbor cranes", description: String = "Port cranes.",
                          direction: Int = 1, strength: Int = 2, source: String = "learned", paused: Bool = false,
                          removed: Bool = false, counts: Bool = true, addedBy: Int? = nil, addedByName: String? = nil,
                          editedBy: Int? = nil, editedByName: String? = nil, evidence: [[String: Any]] = []) -> [String: Any] {
        ["id": id, "label": label, "description": description, "direction": direction, "strength": strength,
         "source": source, "set_by_hand": source == "added", "paused": paused, "removed": removed, "counts": counts,
         "added_by": addedBy as Any? ?? NSNull(), "added_by_username": addedByName as Any? ?? NSNull(),
         "edited_by": editedBy as Any? ?? NSNull(), "edited_by_username": editedByName as Any? ?? NSNull(),
         "evidence": evidence]
    }

    private func interestsAnswer(_ interests: [[String: Any]], revision: Int, scope: String = "personal",
                                 learning: [String: Any]? = nil, matching: [String: Any]? = nil) -> [String: Any] {
        ["code": 1, "scope": scope, "revision": revision, "interests": interests,
         "learning": learning ?? ["available": true, "learned_date": NSNull(), "presses_since": 0, "learns_after": 3],
         "matching": matching ?? ["resting": false, "reason": NSNull(), "until": NSNull(),
                                  "used": ["relevance_matching": 0], "available": true]]
    }

    /// A learned screen whose first asks are answered: the side's profile, and its interests with the rows given.
    private func shownModel(_ requests: Requests, interests: [[String: Any]] = [], revision: Int = 7, scope: String = "personal",
                            teamName: String? = nil, tab: String? = nil, isTeamSite: @escaping (String) -> Bool = { _ in false },
                            profile: [String: Any]? = nil) -> RelevanceLearnedModel {
        let model = RelevanceLearnedModel(requests: requests, viewerId: maya, teamName: teamName, tab: tab, scope: scope,
                                          isTeamSite: isTeamSite, titleOf: { _ in "Harbor News" })
        model.show()
        for sent in requests.sent where sent.method == "GET" {
            switch sent.path {
            case "/relevance/profile":
                sent.done(profile ?? ["code": 1, "exists": true, "learned": false, "scope": sent.parameters["scope"] ?? ""])
            case "/relevance/interests":
                sent.done(interestsAnswer(interests, revision: revision, scope: sent.parameters["scope"] ?? ""))
            default:
                break
            }
        }
        return model
    }

    // MARK: - Why it's here

    /// Rule: Why writes one line per reason in the server's order and leaves out a kind it doesn't know. The first
    /// interest the reader can see links to the Interests tab of the side that ranked the story, and no other line does;
    /// a team interest on a folder the reader doesn't see names no label. A story on a team site says it was ranked by
    /// the team's taste and links to the team's side.
    func test_whysLinesKeepTheServersOrder_andOnlyTheFirstInterestTheReaderSeesLinksToTheInterests() {
        let answer: [String: Any] = [
            "code": 1, "tier": 1, "ranked_by": ["scope": "team", "team_name": "Harbor Dispatch"],
            "reasons": [
                ["kind": "interest", "label": NSNull(), "direction": 1],
                ["kind": "a_kind_from_a_newer_server"],
                ["kind": "interest", "label": "Harbor cranes", "direction": 1, "description": "Port cranes and automation."],
                ["kind": "interest", "label": "Crypto prices", "direction": -1],
                ["kind": "interests_unasked"]
            ]
        ]
        let explained = RelevanceWhyRules.explained(answer, viewerId: maya, titleOf: { _ in nil })
        XCTAssertEqual(explained.lines.map(\.kind), ["interest", "interest", "interest", "interests_unasked"],
                       "A kind not known here is left out and the rest keep the server's order")
        XCTAssertEqual(explained.lines[0].sentence.text, "It matches an interest the team learned on a folder.")
        XCTAssertTrue(explained.lines[0].hidden)
        XCTAssertNil(explained.lines[0].interestsScope, "A hidden interest can't be edited from here")
        XCTAssertEqual(explained.lines[1].sentence.text, "It matches the team's interest in Harbor cranes.")
        XCTAssertEqual(explained.lines[1].interestsScope, "team")
        XCTAssertEqual(explained.lines[1].interestsTitle, "Edit the team's interests")
        XCTAssertNil(explained.lines[2].interestsScope, "Only the first interest links")
        XCTAssertEqual(explained.lines[2].sentence.text, "It matches Crypto prices, which the team wants less of.")
        XCTAssertEqual(explained.lines[3].sentence.text,
                       "AI matching hasn't checked this story against the team's interests yet, so it may still move.")
        XCTAssertEqual(explained.tasteText, "Ranked by your team's taste")
        XCTAssertEqual(explained.teamName, "Harbor Dispatch")
        XCTAssertEqual(explained.learnedScope, "team")

        let own: [String: Any] = ["code": 1, "tier": 0, "ranked_by": ["scope": "personal"],
                                  "reasons": [["kind": "nothing", "cause": "no_interest_match"]]]
        let ownExplained = RelevanceWhyRules.explained(own, viewerId: maya, titleOf: { _ in nil })
        XCTAssertEqual(ownExplained.lines.map(\.sentence.text),
                       ["It matches none of your interests, and nothing else is strong enough to move it."])
        XCTAssertEqual(ownExplained.tasteText, "Ranked by your taste")
        XCTAssertEqual(ownExplained.learnedScope, "personal")
    }

    /// Rule: Why and the learned screen are for an account with relevance, on lists that take it. The team's side opens
    /// only for someone on a team; anyone else is on their own side and is never asked about a team.
    func test_whyAndTheLearnedScreenAreOfferedOnlyWithThePlan_andTheTeamsSideOnlyOnATeam() {
        XCTAssertFalse(RelevanceWhyRules.offersWhy(hasPlan: false, listTakesRelevance: true, storyHash: "134:aaa"),
                       "Premium alone gets no Why")
        XCTAssertFalse(RelevanceWhyRules.offersWhy(hasPlan: true, listTakesRelevance: false, storyHash: "134:aaa"),
                       "Saved stories, blurblogs and the rest don't take relevance")
        XCTAssertTrue(RelevanceWhyRules.offersWhy(hasPlan: true, listTakesRelevance: true, storyHash: "134:aaa"))

        let requests = Requests()
        let model = RelevanceLearnedModel(requests: requests, viewerId: maya, teamName: nil, tab: "votes", scope: "team",
                                          isTeamSite: { _ in false }, titleOf: { _ in nil })
        XCTAssertFalse(model.onTeam, "No switch is drawn")
        XCTAssertEqual(model.scope, "personal")
        model.choose(scope: "team")
        model.show()
        XCTAssertEqual(model.scope, "personal")
        XCTAssertFalse(requests.sent.isEmpty)
        XCTAssertTrue(requests.sent.allSatisfy { $0.parameters["scope"] == "personal" })

        let teamModel = RelevanceLearnedModel(requests: Requests(), viewerId: maya, teamName: "Harbor Dispatch", tab: nil,
                                              scope: "team", isTeamSite: { _ in true }, titleOf: { _ in nil })
        XCTAssertEqual(teamModel.scope, "team")
        XCTAssertEqual(teamModel.tab, "interests", "The screen opens on Interests")
    }

    // MARK: - The header

    /// Rule: "Nothing to go on yet" shows only when the side learned nothing and no interest of it counts; interests that
    /// count rank stories on their own. The reset date and a rebuild show whatever the card says.
    func test_theHeaderSaysNothingToGoOnOnlyWhenNothingIsLearnedAndNoInterestCounts() {
        var profile = RelevanceLearnedProfile()
        profile.loaded = true
        profile.answer = ["exists": true, "learned": false, "reset_date": "2026-11-20T10:00:00Z", "rebuilding": true]
        let now = Date()

        var counting = RelevanceLearnedList()
        counting.loaded = true
        counting.interests = [Rules.interestRow(interest("a"))]
        let ranked = Rules.header(profile, scope: "personal", now: now, rankedByInterests: Rules.interestsRank(counting))
        XCTAssertFalse(ranked.nothing, "An interest that counts ranks stories")
        XCTAssertNil(ranked.title)

        var paused = counting
        paused.interests = [Rules.interestRow(interest("a", paused: true))]
        let pausedHeader = Rules.header(profile, scope: "personal", now: now, rankedByInterests: Rules.interestsRank(paused))
        XCTAssertTrue(pausedHeader.nothing, "A paused interest doesn't count")
        XCTAssertEqual(pausedHeader.title, "Nothing to go on yet")
        XCTAssertTrue(pausedHeader.meta.contains { $0.hasPrefix("Reset on ") }, "The reset date shows on its own")
        XCTAssertEqual(pausedHeader.statusKind, "rebuilding", "The rebuild shows on its own")

        var unavailable = counting
        unavailable.matching = Rules.matching(["available": false, "resting": false])
        XCTAssertTrue(Rules.header(profile, scope: "personal", now: now, rankedByInterests: Rules.interestsRank(unavailable)).nothing,
                      "Without AI matching no interest ranks")

        profile.answer = ["exists": true, "learned": true, "totals": ["stories_read": 41, "saves_and_shares": 1, "presses": 6, "people": 5]]
        let learned = Rules.header(profile, scope: "team", now: now, rankedByInterests: false)
        XCTAssertFalse(learned.nothing)
        XCTAssertEqual(learned.title, "Learned from 41 stories the team read, 1 save or share, and 6 presses.")
        XCTAssertEqual(learned.people, "Totals for all 5 of you, on team folders only. Nobody's private reading is counted.")
    }

    // MARK: - Interests

    /// Rule: a removed interest offers only Restore; a paused one Resume; one without a description says it doesn't
    /// count. On the team's side each press behind a learned interest says who made it, and a press the other way is
    /// marked against the interest.
    func test_anInterestsRowShowsAndOffersByItsState_withItsStoriesAndWhoPressedThem() {
        let removed = Rules.interestView(Rules.interestRow(interest("a", removed: true)), viewerId: maya, scope: "personal")
        XCTAssertEqual(removed.offers, ["restore"])
        XCTAssertEqual(removed.status, "removed")
        let paused = Rules.interestView(Rules.interestRow(interest("b", paused: true)), viewerId: maya, scope: "personal")
        XCTAssertEqual(paused.offers, ["direction", "strength", "edit", "resume", "remove"])
        XCTAssertEqual(paused.status, "paused")
        XCTAssertFalse(paused.counts)
        let silent = Rules.interestView(Rules.interestRow(interest("c", counts: false)), viewerId: maya, scope: "personal")
        XCTAssertEqual(silent.status, "not_counting")
        XCTAssertEqual(silent.note, "It doesn't count until it has a description.")
        let counting = Rules.interestView(Rules.interestRow(interest("d")), viewerId: maya, scope: "personal")
        XCTAssertNil(counting.status)
        XCTAssertTrue(counting.offers.contains("pause"))

        let evidence: [[String: Any]] = [
            ["story_hash": "134:a", "story_title": "Cranes", "value": 1, "supports": true, "user_id": maya, "username": "maya"],
            ["story_hash": "134:b", "story_title": "Berths", "value": 1, "supports": true, "user_id": priya, "username": "priya"],
            ["story_hash": "9:c", "story_title": "Vote", "value": -1, "supports": false, "user_id": 99, "username": NSNull()]
        ]
        let team = Rules.interestView(Rules.interestRow(interest("e", evidence: evidence)), viewerId: maya, scope: "team")
        XCTAssertEqual(team.evidence.map(\.said), ["You said More like this", "priya said More like this",
                                                   "A former teammate said Less like this"])
        XCTAssertEqual(team.evidence.map(\.against), [false, false, true])
    }

    /// Rule: an interest says who added it, or that it was learned from the side's presses, and who changed it last
    /// when that isn't whoever added it. The viewer is "you".
    func test_eachInterestSaysWhoAddedOrChangedIt() {
        func who(_ fields: [String: Any], scope: String = "team") -> [String] {
            Rules.interestWho(Rules.interestRow(fields), viewerId: maya, scope: scope)
        }
        XCTAssertEqual(who(interest("a", source: "added", addedBy: priya, addedByName: "priya")), ["Added by priya"])
        XCTAssertEqual(who(interest("b", source: "added", addedBy: maya, addedByName: "maya", editedBy: devon, editedByName: "devon")),
                       ["Added by you", "Changed by devon"])
        XCTAssertEqual(who(interest("c", source: "added", addedBy: priya, addedByName: "priya", editedBy: priya, editedByName: "priya")),
                       ["Added by priya"], "Whoever added it changing it again isn't said twice")
        XCTAssertEqual(who(interest("d", editedBy: maya, editedByName: "maya")),
                       ["Learned from the team's presses", "Changed by you"])
        XCTAssertEqual(who(interest("e"), scope: "personal"), ["Learned from your presses"])
        XCTAssertEqual(who(interest("f", source: "added", addedBy: 77)), ["Added by a former teammate"])
    }

    /// Rule: each change to an interest is one request naming the side and the revision the list was read with, and
    /// only what changes. While one waits for its answer no other is sent; the next names the answer's revision.
    func test_eachEditSendsOneRequestWithTheRevision_andOnlyOneWaitsAtATime() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a"), interest("b", label: "Ferries", description: "Ferry news.")],
                               revision: 7, scope: "team", teamName: "Harbor Dispatch", isTeamSite: { _ in true })
        model.editInterest("a", direction: -1)
        let first = try XCTUnwrap(requests.posts("/relevance/interest").last)
        XCTAssertEqual(first.parameters, ["scope": "team", "revision": "7", "action": "edit", "interest_id": "a", "direction": "-1"])
        XCTAssertEqual(model.list(Rules.interestsList).interests.first.map { Rules.interestShown($0, pending: model.interestState().pending).direction },
                       -1, "The change shows at once")

        model.changeInterest("b", action: "pause")
        model.updateAdd(text: "city council")
        model.add()
        XCTAssertEqual(requests.posts("/relevance/interest").count, 1, "One edit in flight per side")

        first.done(interestsAnswer([interest("a", direction: -1), interest("b", label: "Ferries", description: "Ferry news.")],
                                   revision: 8, scope: "team"))
        model.changeInterest("b", action: "pause")
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "team", "revision": "8", "action": "pause", "interest_id": "b"])
        requests.posts("/relevance/interest").last?.done(interestsAnswer([interest("a"), interest("b", paused: true)], revision: 9, scope: "team"))

        model.editInterest("a", strength: 3)
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "team", "revision": "9", "action": "edit", "interest_id": "a", "strength": "3"])
        requests.posts("/relevance/interest").last?.done(interestsAnswer([interest("a", strength: 3)], revision: 10, scope: "team"))

        model.updateAdd(text: "  city   council votes ", direction: -1, strength: 1)
        model.add()
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "team", "revision": "10", "action": "add", "text": "city council votes", "direction": "-1", "strength": "1"])
        requests.posts("/relevance/interest").last?.done(interestsAnswer([interest("a", strength: 3)], revision: 11, scope: "team"))

        model.openEditor("a")
        model.updateEditor("a", label: String(repeating: "L", count: 70))
        model.saveEditor("a")
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "team", "revision": "11", "action": "edit", "interest_id": "a",
                        "label": String(repeating: "L", count: Rules.labelChars)],
                       "Only the label changed, cut to 60 characters")
    }

    /// Rule: when the interests changed while the person was editing, the refusal's interests replace the list, the
    /// draft stays, and Save again sends the draft with the new revision.
    func test_interestsChangedRedrawsTheListKeepsTheDraft_andSaveAgainSendsItWithTheNewRevision() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a")], revision: 7)
        model.openEditor("a")
        model.updateEditor("a", description: "Cranes that load ships.")
        model.saveEditor("a")
        let refused = try XCTUnwrap(requests.posts("/relevance/interest").last)
        XCTAssertEqual(refused.parameters["description"], "Cranes that load ships.")
        XCTAssertEqual(refused.parameters["revision"], "7")
        refused.done(["code": -1, "reason": "interests_changed", "message": "These interests changed while you were editing.",
                      "revision": 9, "interests": [interest("a"), interest("z", label: "Ferries")]])

        XCTAssertEqual(model.list(Rules.interestsList).interests.map(\.id), ["a", "z"], "The list is drawn from the refusal")
        XCTAssertEqual(model.list(Rules.interestsList).revision, 9)
        XCTAssertEqual(model.interestState().editing["a"]?.description, "Cranes that load ships.", "The draft stays")
        let note = try XCTUnwrap(model.notes[RelevanceLearnedModel.noteKey("personal", interest: "a")])
        XCTAssertTrue(note.failed)
        XCTAssertEqual(note.text, "These interests changed while you were editing.")
        XCTAssertEqual(note.actionTitle, "Save again")
        XCTAssertTrue(requests.gets("/relevance/interests").count == 1, "Nothing is asked again")

        note.action?()
        let again = try XCTUnwrap(requests.posts("/relevance/interest").last)
        XCTAssertEqual(again.parameters, ["scope": "personal", "revision": "9", "action": "edit", "interest_id": "a",
                                          "description": "Cranes that load ships."])
    }

    /// Rule: Save sends only the fields the reader changed since the editor opened. When the list takes the interests
    /// as they are now, a field the reader left alone follows a teammate's change, so Save again never puts back the
    /// description the editor opened with; a field the reader changed keeps what was typed.
    func test_saveAgainSendsOnlyTheFieldsTheReaderChanged_andAnUntouchedFieldFollowsATeammatesChange() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a", label: "Harbor cranes", description: "Port cranes.")],
                               revision: 7, scope: "team", teamName: "Harbor Dispatch", isTeamSite: { _ in true })
        model.openEditor("a")
        model.updateEditor("a", label: "Harbor cranes and berths")
        model.saveEditor("a")
        let refused = try XCTUnwrap(requests.posts("/relevance/interest").last)
        XCTAssertEqual(refused.parameters, ["scope": "team", "revision": "7", "action": "edit", "interest_id": "a",
                                            "label": "Harbor cranes and berths"])
        refused.done(["code": -1, "reason": "interests_changed", "message": "These interests changed while you were editing.",
                      "revision": 9, "interests": [interest("a", label: "Harbor cranes", description: "Cranes and berths at the port.",
                                                            editedBy: priya, editedByName: "priya")]])

        let draft = try XCTUnwrap(model.interestState().editing["a"])
        XCTAssertEqual(draft.label, "Harbor cranes and berths", "What the reader typed stays")
        XCTAssertEqual(draft.description, "Cranes and berths at the port.", "The field the reader left alone shows the teammate's change")

        try XCTUnwrap(model.notes[RelevanceLearnedModel.noteKey("team", interest: "a")]?.action)()
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "team", "revision": "9", "action": "edit", "interest_id": "a", "label": "Harbor cranes and berths"],
                       "Save again carries no description")
    }

    /// Rule: Try again on a failed More or Less or strength sends that change again with the revision the list holds
    /// now, even while the text editor of the same interest is open; the editor keeps what is typed in it.
    func test_tryAgainOnAFailedDirectionOrStrengthSendsThatChange_notTheOpenEditor() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a", label: "Harbor cranes")], revision: 7)
        model.openEditor("a")
        model.updateEditor("a", label: "Harbor cr")
        model.editInterest("a", direction: -1)
        try XCTUnwrap(requests.posts("/relevance/interest").last).done(nil)
        let failed = try XCTUnwrap(model.notes[RelevanceLearnedModel.noteKey("personal", interest: "a")])
        XCTAssertEqual(failed.actionTitle, "Try again")

        failed.action?()
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "personal", "revision": "7", "action": "edit", "interest_id": "a", "direction": "-1"])
        requests.posts("/relevance/interest").last?.done(interestsAnswer([interest("a", label: "Harbor cranes", direction: -1)], revision: 8))
        XCTAssertEqual(model.interestState().editing["a"]?.label, "Harbor cr", "The editor keeps what is typed")

        model.editInterest("a", strength: 3)
        try XCTUnwrap(requests.posts("/relevance/interest").last).done(nil)
        model.notes[RelevanceLearnedModel.noteKey("personal", interest: "a")]?.action?()
        XCTAssertEqual(requests.posts("/relevance/interest").last?.parameters,
                       ["scope": "personal", "revision": "8", "action": "edit", "interest_id": "a", "strength": "3"])
        XCTAssertEqual(requests.posts("/relevance/interest").count, 4)
    }

    /// Rule: an interest that is gone asks for the list again; any other refusal says the server's own words and is not
    /// offered again.
    func test_notFoundReloadsTheInterests_andAnyOtherRefusalSaysTheServersWords() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a"), interest("b")])
        model.changeInterest("a", action: "remove")
        requests.posts("/relevance/interest").last?.done(["code": -1, "reason": "not_found", "message": "That interest is gone."])
        XCTAssertEqual(requests.gets("/relevance/interests").count, 2, "The list is asked again")
        requests.gets("/relevance/interests").last?.done(interestsAnswer([interest("b")], revision: 8))

        model.updateAdd(text: "harbor dredging")
        model.add()
        requests.posts("/relevance/interest").last?.done(["code": -1, "reason": "too_many", "message": "Remove one to add another."])
        let note = try XCTUnwrap(model.notes[RelevanceLearnedModel.noteKey("personal", interest: nil)])
        XCTAssertEqual(note.text, "Remove one to add another.")
        XCTAssertNil(note.actionTitle)
        XCTAssertEqual(requests.gets("/relevance/interests").count, 2)
        XCTAssertEqual(model.interestState().addText, "harbor dredging", "What was typed stays")
    }

    /// Rule: an added interest says when its description is the neutral rewrite of what was typed, so the person knows
    /// to check it; one kept as typed just says it was added.
    func test_anAddedInterestSaysWhenItsDescriptionWasRewritten() throws {
        let requests = Requests()
        let model = shownModel(requests, interests: [interest("a")])
        model.updateAdd(text: "cranes!!! at the port")
        model.add()
        requests.posts("/relevance/interest").last?.done(interestsAnswer(
            [interest("a"), interest("n", label: "Port cranes", description: "Cranes at the port.", source: "added",
                                     addedBy: maya, addedByName: "maya")], revision: 8))
        XCTAssertEqual(model.notes[RelevanceLearnedModel.noteKey("personal", interest: "n")]?.text,
                       "Added. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.")
        XCTAssertEqual(model.interestState().addText, "")

        model.updateAdd(text: "Ferry schedules.")
        model.add()
        requests.posts("/relevance/interest").last?.done(interestsAnswer(
            [interest("a"), interest("n", source: "added", addedBy: maya),
             interest("m", label: "Ferries", description: "Ferry schedules.", source: "added", addedBy: maya)], revision: 9))
        XCTAssertEqual(model.notes[RelevanceLearnedModel.noteKey("personal", interest: "m")]?.text, "Added.")
    }

    /// Rule: with no interest listed the tab says where learning stands: not learning from presses, about to learn,
    /// or how many presses it learns after and how many were made.
    func test_theEmptyInterestsSayWhereLearningStands() {
        XCTAssertEqual(Rules.interestsEmpty(Rules.learning(["available": false]), scope: "personal"),
                       "No interests yet. Relevance isn't learning interests from presses right now, but you can add one in your own words.")
        XCTAssertEqual(Rules.interestsEmpty(Rules.learning(["available": true, "presses_since": 3, "learns_after": 3]), scope: "team"),
                       "No interests yet. Relevance learns the team's from its latest presses within a day.")
        XCTAssertEqual(Rules.interestsEmpty(Rules.learning(["available": true, "presses_since": 1, "learns_after": 3,
                                                            "learned_date": "2026-11-30T10:00:00Z"]), scope: "personal"),
                       "No interests yet. After 3 presses of More like this or Less like this, relevance learns what your presses have in common. You've made 1 since it last learned.")
        XCTAssertEqual(Rules.interestsEmpty(Rules.learning(["available": true, "presses_since": 0, "learns_after": 1]), scope: "team"),
                       "No interests yet. After 1 press of More like this or Less like this on team stories, relevance learns what the team's presses have in common.")
    }

    /// Rule: the resting line shows only when AI matching rests on the month's credits on a server that has it, says
    /// until when and that stories are still ranked from the side's own reading and training, and never that learning
    /// stops, since learning spends no credits; the credits used show unless the plan has no credits or the server has
    /// no AI matching.
    func test_theRestingLineAndTheCreditsRowsShowOnlyForCredits() throws {
        let now = Date()
        let resting = Rules.matching(["resting": true, "reason": "credits", "until": "2027-01-01", "available": true,
                                      "used": ["relevance_matching": 12.35]])
        let date = Rules.dateLabel(try XCTUnwrap(Rules.parseDay("2027-01-01")), now: now)
        XCTAssertEqual(Rules.interestsResting(resting, scope: "personal", now: now),
                       "AI matching is paused until \(date). Stories are still ranked from your reading and training.")
        XCTAssertEqual(Rules.interestsResting(resting, scope: Rules.team, now: now),
                       "AI matching is paused until \(date). Stories are still ranked from the team's reading and training.")
        let undated = Rules.matching(["resting": true, "reason": "credits", "until": NSNull(), "available": true])
        XCTAssertEqual(Rules.interestsResting(undated, scope: "personal", now: now),
                       "AI matching is paused for the rest of the month. Stories are still ranked from your reading and training.")
        XCTAssertEqual(Rules.interestsResting(undated, scope: Rules.team, now: now),
                       "AI matching is paused for the rest of the month. Stories are still ranked from the team's reading and training.")
        XCTAssertNil(Rules.interestsResting(Rules.matching(["resting": true, "reason": "credits", "available": false]),
                                            scope: "personal", now: now), "A server without AI matching says nothing")
        XCTAssertNil(Rules.interestsResting(Rules.matching(["resting": true, "reason": "plan", "available": true]),
                                            scope: "personal", now: now), "A plan without credits says nothing")
        XCTAssertNil(Rules.interestsResting(Rules.matching(["resting": false, "reason": NSNull(), "available": true]),
                                            scope: "personal", now: now))

        let credits = try XCTUnwrap(Rules.interestsCredits(resting, onTeam: true))
        XCTAssertEqual(credits.rows.map(\.title), ["Matching stories with interests"], "Learning interests spends no credits")
        XCTAssertEqual(credits.rows.map(\.amount), ["12 credits"])
        XCTAssertNotNil(credits.note, "On a team the credits are the team's")
        XCTAssertNil(Rules.interestsCredits(resting, onTeam: false)?.note)
        XCTAssertNil(Rules.interestsCredits(Rules.matching(["resting": false, "reason": "plan", "available": true]), onTeam: false))
        XCTAssertNil(Rules.interestsCredits(Rules.matching(["resting": false, "available": false]), onTeam: false))
    }

    /// Rule: the month's matching credits read as the Credits screen reads credits, whole credits rounded and "Less
    /// than 1 credit" for a fraction under one, in one row whatever else the answer carries, and a figure the answer
    /// doesn't carry reads 0.
    func test_theMonthsMatchingCreditsReadAsTheCreditsScreenReadsThem() throws {
        func amounts(_ used: Any?) -> [String]? {
            var matching: [String: Any] = ["resting": false, "reason": NSNull(), "until": NSNull(), "available": true]
            matching["used"] = used
            return Rules.interestsCredits(Rules.matching(matching), onTeam: false)?.rows.map(\.amount)
        }
        XCTAssertEqual(amounts(["relevance_matching": 0.35]), ["Less than 1 credit"], "A fraction isn't cut to 0")
        XCTAssertEqual(amounts(["relevance_matching": 0.05]), ["Less than 1 credit"])
        XCTAssertEqual(amounts(["relevance_matching": 1]), ["1 credit"])
        XCTAssertEqual(amounts(["relevance_matching": 12.35]), ["12 credits"])
        XCTAssertEqual(amounts(["relevance_matching": 1240.5]), ["1,241 credits"])
        XCTAssertEqual(amounts(["relevance_matching": 0]), ["0 credits"])
        XCTAssertEqual(amounts(["relevance_matching": 3.35, "relevance_interests": 56]), ["3 credits"],
                       "An answer from before learning was free draws no learning row")
        for (name, used) in [("no figure", [:] as [String: Any]), ("null", ["relevance_matching": NSNull()]),
                             ("nan", ["relevance_matching": "nan"])] as [(String, Any)] {
            XCTAssertEqual(amounts(used), ["0 credits"], name)
        }
        XCTAssertEqual(amounts(nil), ["0 credits"], "No used at all")
    }

    // MARK: - Presses, contributions and reset

    /// Rule: a press made on the learned screen names its side, goes out on the one presser the story list uses, so the
    /// list's live presses wait for it, shows on the list's copy only when its side ranks the story's site, and its
    /// row offers Undo once saved. On the team's side each row says who pressed.
    func test_aPressFromTheLearnedScreenCarriesItsSide_andSharesTheStoryListsPresser() throws {
        let requests = Requests()
        let pressRequests = Requests()
        let presser = RelevancePresser(requests: pressRequests)
        var shown: [(String, Int)] = []
        presser.showPress = { hash, value, _ in shown.append((hash, value)) }
        let model = shownModel(requests, scope: "team", teamName: "Harbor Dispatch", tab: "votes", isTeamSite: { $0 == "134" })
        model.sendPress = { press, answered in presser.send(press, answered: answered) }
        try XCTUnwrap(requests.gets("/relevance/history").last).done(
            ["code": 1, "scope": "team", "next_cursor": NSNull(), "press_count": 2,
             "presses": [["story_hash": "134:aaa", "story_feed_id": 134, "story_title": "Cranes", "date": "2026-12-01T10:00:00Z",
                          "value": 1, "user_id": priya, "username": "priya"],
                         ["story_hash": "9:bbb", "story_feed_id": 9, "story_title": "Ferries", "date": "2026-11-20T10:00:00Z",
                          "value": -1, "user_id": maya, "username": "maya"]]])
        let rows = model.list(Rules.history).presses
        XCTAssertEqual(rows.map { Rules.whoPressed($0, viewerId: maya) }, ["Pressed by priya", "Pressed by you"])

        model.press("134:aaa", pressed: -1)
        let sent = try XCTUnwrap(pressRequests.posts("/relevance/feedback").last)
        XCTAssertEqual(sent.parameters, ["story_hash": "134:aaa", "value": "-1", "scope": "team"])
        XCTAssertEqual(model.list(Rules.history).presses.first?.value, -1, "The row changes at once")
        XCTAssertTrue(presser.waits("134:aaa"), "The story list's presser holds the waiting press")
        XCTAssertEqual(shown.map(\.0), ["134:aaa"], "The team's side ranks a team site, so the list's copy shows it")
        presser.heard("relevance:vote:134:aaa:1:24:devon")
        XCTAssertEqual(shown.count, 1, "A teammate's press heard live waits behind this one")

        sent.done(["code": 1, "value": -1])
        XCTAssertFalse(presser.waits("134:aaa"))
        let note = try XCTUnwrap(model.notes[RelevanceLearnedModel.pressNoteKey("team", "134:aaa")])
        XCTAssertEqual(note.actionTitle, "Undo")
        XCTAssertEqual(model.list(Rules.history).presses.first.map { Rules.whoPressed($0, viewerId: maya) }, "Pressed by you",
                       "A saved press on the team's side is the person's own")

        model.choose(scope: "personal")
        try XCTUnwrap(requests.gets("/relevance/history").last { $0.parameters["scope"] == "personal" }).done(
            ["code": 1, "scope": "personal", "next_cursor": NSNull(),
             "presses": [["story_hash": "134:ccc", "story_feed_id": 134, "value": 1, "user_id": maya, "username": "maya"]]])
        let shownBefore = shown.count
        model.clearPress("134:ccc")
        XCTAssertEqual(pressRequests.posts("/relevance/feedback").last?.parameters, ["story_hash": "134:ccc", "value": "0", "scope": "personal"])
        XCTAssertEqual(shown.count, shownBefore, "The person's own side doesn't rank a team site, so the list's copy is left alone")
        pressRequests.posts("/relevance/feedback").last?.done(nil)
        XCTAssertEqual(model.list(Rules.history).presses.first?.value, 1, "A failed press goes back")
        XCTAssertEqual(model.notes[RelevanceLearnedModel.pressNoteKey("personal", "134:ccc")]?.actionTitle, "Retry")
    }

    /// Rule: Remove on a contribution sends its story, kind and side, and Undo the same with restore; it shows at once,
    /// and a failure puts the row back with Retry. On the team's side the header is asked again for its totals.
    func test_removingAContributionSendsItsSide_andAFailurePutsItBack() throws {
        let requests = Requests()
        let model = shownModel(requests, scope: "team", teamName: "Harbor Dispatch", tab: "taught")
        try XCTUnwrap(requests.gets("/relevance/contributions").last).done(
            ["code": 1, "scope": "team", "next_cursor": NSNull(), "team_totals": ["read": 9],
             "contributions": [["story_hash": "134:aaa", "story_feed_id": 134, "kind": "read", "seconds": 95, "excluded": false]]])
        let row = try XCTUnwrap(model.list(Rules.contributions).contributions.first)
        XCTAssertEqual(Rules.contributionLabel(row), "Read for 2 minutes")

        model.removeContribution(row, restore: false)
        let removal = try XCTUnwrap(requests.posts("/relevance/remove_contribution").last)
        XCTAssertEqual(removal.parameters, ["story_hash": "134:aaa", "kind": "read", "scope": "team"])
        XCTAssertEqual(model.list(Rules.contributions).contributions.first?.excluded, true)
        removal.done(nil)
        XCTAssertEqual(model.list(Rules.contributions).contributions.first?.excluded, false, "A failure puts it back")
        XCTAssertEqual(model.notes[RelevanceLearnedModel.contributionNoteKey("team", row.key)]?.actionTitle, "Retry")

        let profiles = requests.gets("/relevance/profile").count
        model.removeContribution(row, restore: false)
        requests.posts("/relevance/remove_contribution").last?.done(["code": 1, "team_totals": ["read": 8]])
        XCTAssertEqual(model.list(Rules.contributions).teamTotals?["read"], 8)
        XCTAssertEqual(requests.gets("/relevance/profile").count, profiles + 1, "The team's header follows the totals")

        model.removeContribution(model.list(Rules.contributions).contributions[0], restore: true)
        XCTAssertEqual(requests.posts("/relevance/remove_contribution").last?.parameters,
                       ["story_hash": "134:aaa", "kind": "read", "scope": "team", "restore": "1"])
    }

    /// Rule: one request per contribution at a time. The row shows the reader's latest choice at once; that choice is
    /// sent after the answer, only when it differs from what the server then holds. A page that arrives while a request
    /// waits draws the row as the reader left it.
    func test_removeAndUndoOnAContributionGoOneAtATime_andAPageWhileOneWaitsKeepsTheReadersChoice() throws {
        let requests = Requests()
        let model = shownModel(requests, scope: "team", teamName: "Harbor Dispatch", tab: "taught")
        func page(excluded: Bool) -> [String: Any] {
            ["code": 1, "scope": "team", "next_cursor": NSNull(), "team_totals": ["read": 9],
             "contributions": [["story_hash": "134:aaa", "story_feed_id": 134, "kind": "read", "seconds": 95, "excluded": excluded]]]
        }
        try XCTUnwrap(requests.gets("/relevance/contributions").last).done(page(excluded: false))
        func row() throws -> RelevanceContributionRow { try XCTUnwrap(model.list(Rules.contributions).contributions.first) }
        func removals() -> [Requests.Sent] { requests.posts("/relevance/remove_contribution") }

        model.removeContribution(try row(), restore: false)
        model.removeContribution(try row(), restore: true)
        XCTAssertEqual(removals().count, 1, "Undo waits for the removal's answer")
        XCTAssertEqual(try row().excluded, false, "The row shows the latest choice at once")

        model.load(Rules.contributions, more: false, scope: "team")
        try XCTUnwrap(requests.gets("/relevance/contributions").last).done(page(excluded: true))
        XCTAssertEqual(try row().excluded, false, "A page that arrives while it waits keeps the reader's choice")

        removals()[0].done(["code": 1, "team_totals": ["read": 8]])
        XCTAssertEqual(removals().count, 2)
        XCTAssertEqual(removals()[1].parameters, ["story_hash": "134:aaa", "kind": "read", "scope": "team", "restore": "1"],
                       "Undo goes after the removal's answer")
        removals()[1].done(["code": 1, "team_totals": ["read": 9]])
        XCTAssertEqual(removals().count, 2)

        model.removeContribution(try row(), restore: false)
        model.removeContribution(try row(), restore: true)
        model.removeContribution(try row(), restore: false)
        removals()[2].done(["code": 1])
        XCTAssertEqual(removals().count, 3, "The latest choice is what the server holds, so nothing more is sent")
        XCTAssertEqual(try row().excluded, true)

        model.removeContribution(try row(), restore: true)
        model.removeContribution(try row(), restore: false)
        removals()[3].done(nil)
        XCTAssertEqual(try row().excluded, true, "A failed Undo leaves the row as the server holds it, which the reader chose again")
        XCTAssertNil(model.notes[RelevanceLearnedModel.contributionNoteKey("team", try row().key)])
        XCTAssertEqual(removals().count, 4)
    }

    /// Rule (round 70, the same on the web and Android): a page of What you taught and a Remove that cross. While the
    /// request waits, a page keeps the reader's choice. A page asked before the answer and arriving after it is older
    /// than the write: the row shows what the server confirmed, and the team's totals what the answer brought. A page
    /// asked after the answer is newer and wins. A failed request with no answer before it leaves nothing to keep, so
    /// the next page wins even if it was asked before the failure.
    func test_aPageAskedBeforeAContributionsAnswerShowsWhatItConfirmed_andOneAskedAfterWins() throws {
        let requests = Requests()
        let model = shownModel(requests, scope: "team", teamName: "Harbor Dispatch", tab: "taught")
        func page(excluded: Bool, read: Int) -> [String: Any] {
            ["code": 1, "scope": "team", "next_cursor": NSNull(), "team_totals": ["read": read],
             "contributions": [["story_hash": "134:aaa", "story_feed_id": 134, "kind": "read", "seconds": 95, "excluded": excluded]]]
        }
        func pageAsked() throws -> Requests.Sent {
            model.load(Rules.contributions, more: false, scope: "team")
            return try XCTUnwrap(requests.gets("/relevance/contributions").last)
        }
        func row() throws -> RelevanceContributionRow { try XCTUnwrap(model.list(Rules.contributions).contributions.first) }
        func removal() throws -> Requests.Sent { try XCTUnwrap(requests.posts("/relevance/remove_contribution").last) }
        try XCTUnwrap(requests.gets("/relevance/contributions").last).done(page(excluded: false, read: 9))

        model.removeContribution(try row(), restore: false)
        try pageAsked().done(page(excluded: false, read: 9))
        XCTAssertEqual(try row().excluded, true, "A page while the removal waits keeps the reader's choice")

        let older = try pageAsked()
        try removal().done(["code": 1, "team_totals": ["read": 8]])
        older.done(page(excluded: false, read: 9))
        XCTAssertEqual(try row().excluded, true, "A page asked before the answer shows what the server confirmed")
        XCTAssertEqual(model.list(Rules.contributions).teamTotals?["read"], 8, "and the totals the answer brought")

        try pageAsked().done(page(excluded: false, read: 9))
        XCTAssertEqual(try row().excluded, false, "A page asked after the answer is newer: undone on another device")
        XCTAssertEqual(model.list(Rules.contributions).teamTotals?["read"], 9)

        model.removeContribution(try row(), restore: false)
        let during = try pageAsked()
        try removal().done(nil)
        XCTAssertEqual(try row().excluded, false, "The failure puts the row back")
        during.done(page(excluded: true, read: 8))
        XCTAssertEqual(try row().excluded, true, "With no answer to keep, any page is at least as new and wins")
    }

    /// Rule: the same crossing for a press from More and less. The shared presser only knows which presses wait, so the
    /// screen keeps the rest: while a press waits a page keeps the reader's choice; a page asked before the press's
    /// answer and arriving after it shows what the server confirmed, and the person's own count keeps the press; a page
    /// asked after the answer wins.
    func test_aPageOfPressesAskedBeforeAPresssAnswerShowsWhatItConfirmed_andOneAskedAfterWins() throws {
        let requests = Requests()
        let pressRequests = Requests()
        let presser = RelevancePresser(requests: pressRequests)
        let model = shownModel(requests, tab: "votes")
        model.sendPress = { press, answered in presser.send(press, answered: answered) }
        model.pressWaits = { presser.waits($0) }
        func page(value: Int, own: Int) -> [String: Any] {
            ["code": 1, "scope": "personal", "next_cursor": NSNull(), "own_press_count": own,
             "presses": [["story_hash": "9:bbb", "story_feed_id": 9, "story_title": "Ferries", "date": "2026-11-20T10:00:00Z",
                          "value": value, "user_id": maya, "username": "maya"]]]
        }
        func pageAsked() throws -> Requests.Sent {
            model.load(Rules.history, more: false, scope: "personal")
            return try XCTUnwrap(requests.gets("/relevance/history").last)
        }
        func value() -> Int? { model.list(Rules.history).presses.first?.value }
        func count() -> Int { Rules.taughtPresses(model.list(Rules.history), viewerId: maya, scope: "personal").count }
        try XCTUnwrap(requests.gets("/relevance/history").last).done(page(value: 1, own: 1))

        model.clearPress("9:bbb")
        try pageAsked().done(page(value: 1, own: 1))
        XCTAssertEqual(value(), 0, "A page while the press waits keeps the reader's choice")

        let older = try pageAsked()
        try XCTUnwrap(pressRequests.posts("/relevance/feedback").last).done(["code": 1, "value": 0])
        older.done(page(value: 1, own: 1))
        XCTAssertEqual(value(), 0, "A page asked before the answer shows what the server confirmed")
        XCTAssertEqual(count(), 0, "and the person's own count keeps the press")

        try pageAsked().done(page(value: 1, own: 1))
        XCTAssertEqual(value(), 1, "A page asked after the answer is newer: pressed again on another device")
        XCTAssertEqual(count(), 1)
    }

    /// Rule: on the team's side More and less and the person's own presses are asked apart, and each list keeps its own
    /// record of a saved press. A newer page of one list leaves the other's record alone, so an older page of the other
    /// list, asked before the answer and arriving last, still shows the press the server confirmed, either way round.
    func test_eachPressListKeepsItsOwnRecord_soANewerPageOfOneLeavesAnOlderPageOfTheOtherShowingThePress() throws {
        let requests = Requests()
        let pressRequests = Requests()
        let presser = RelevancePresser(requests: pressRequests)
        let model = shownModel(requests, scope: "team", teamName: "Harbor Dispatch", tab: "votes")
        model.sendPress = { press, answered in presser.send(press, answered: answered) }
        model.pressWaits = { presser.waits($0) }
        func page(_ value: Int) -> [String: Any] {
            ["code": 1, "scope": "team", "next_cursor": NSNull(), "own_press_count": 1,
             "presses": [["story_hash": "9:bbb", "story_feed_id": 9, "story_title": "Ferries", "date": "2026-11-20T10:00:00Z",
                          "value": value, "user_id": maya, "username": "maya"]]]
        }
        func asked(_ kind: String) throws -> Requests.Sent {
            model.load(kind, more: false, scope: "team")
            return try XCTUnwrap(requests.gets("/relevance/history").last)
        }
        func value(_ kind: String) -> Int? { model.list(kind, "team").presses.first?.value }
        func saved(_ value: Int) throws { try XCTUnwrap(pressRequests.posts("/relevance/feedback").last).done(["code": 1, "value": value]) }
        try XCTUnwrap(requests.gets("/relevance/history").last).done(page(-1))
        model.choose(tab: "taught")
        try XCTUnwrap(requests.gets("/relevance/history").last { $0.parameters["mine"] == "1" }).done(page(-1))

        let olderHistory = try asked(Rules.history)
        model.press("9:bbb", pressed: 1)
        try saved(1)
        try asked(Rules.mine).done(page(1))
        olderHistory.done(page(-1))
        XCTAssertEqual(value(Rules.history), 1, "More and less, asked before the answer, shows the press the server confirmed")
        XCTAssertEqual(value(Rules.mine), 1)

        let olderMine = try asked(Rules.mine)
        model.press("9:bbb", pressed: -1)
        try saved(-1)
        try asked(Rules.history).done(page(-1))
        olderMine.done(page(1))
        XCTAssertEqual(value(Rules.mine), -1, "The person's own presses, asked before the answer, show the press the server confirmed")
        XCTAssertEqual(value(Rules.history), -1)
    }

    /// Rule: an answer asked before a reset never lands after it. The header and the interests asked before Reset are
    /// dropped when they come late, and the ones asked after it land.
    func test_answersAskedBeforeAResetDoNotLandAfterIt() throws {
        let requests = Requests()
        let model = RelevanceLearnedModel(requests: requests, viewerId: maya, teamName: nil, tab: nil, scope: "personal",
                                          isTeamSite: { _ in false }, titleOf: { _ in nil })
        model.show()
        let oldProfile = try XCTUnwrap(requests.gets("/relevance/profile").last)
        let oldInterests = try XCTUnwrap(requests.gets("/relevance/interests").last)

        model.askReset()
        model.typeReset("reset")
        model.confirmReset()
        try XCTUnwrap(requests.posts("/relevance/reset").last).done(["code": 1])
        XCTAssertEqual(requests.gets("/relevance/interests").count, 2)

        oldProfile.done(["code": 1, "exists": true, "learned": true, "presses": 6, "scope": "personal"])
        oldInterests.done(interestsAnswer([interest("old")], revision: 3))
        XCTAssertFalse(model.profile().loaded, "The header from before the reset doesn't land")
        XCTAssertFalse(model.list(Rules.interestsList).loaded, "The interests from before the reset don't land")

        requests.gets("/relevance/profile").last?.done(["code": 1, "exists": true, "learned": false, "scope": "personal"])
        requests.gets("/relevance/interests").last?.done(interestsAnswer([interest("new")], revision: 4))
        XCTAssertTrue(model.profile().loaded)
        XCTAssertEqual(model.list(Rules.interestsList).interests.map(\.id), ["new"])
    }

    /// Rule: Reset sends the side and the typed word, only when the word is "reset" in any case and spacing, once
    /// while it waits; once done every list of the side and its header are asked again.
    func test_resetSendsTheSideAndTheWord_onlyWhenTheWordMatches() throws {
        let requests = Requests()
        let model = shownModel(requests)
        model.askReset()
        model.typeReset("rest")
        model.confirmReset()
        XCTAssertTrue(requests.posts("/relevance/reset").isEmpty, "A mistyped word sends nothing")
        XCTAssertEqual(model.resetState().error, "Type \"reset\" to reset relevance.")

        model.typeReset(" Reset ")
        model.confirmReset()
        model.confirmReset()
        XCTAssertEqual(requests.posts("/relevance/reset").count, 1, "Sent once while it waits")
        XCTAssertEqual(requests.posts("/relevance/reset").last?.parameters, ["scope": "personal", "confirm": "Reset"])

        let asked = requests.gets("/relevance/interests").count
        requests.posts("/relevance/reset").last?.done(["code": 1])
        XCTAssertEqual(model.resetState().done, "Your relevance was reset. It learns again from what you do from now on.")
        XCTAssertEqual(requests.gets("/relevance/interests").count, asked + 1)
        XCTAssertEqual(requests.gets("/relevance/profile").count, 2)

        model.askReset()
        model.cancelReset()
        XCTAssertFalse(model.resetState().asking)
        XCTAssertEqual(requests.posts("/relevance/reset").count, 1, "Cancel sends nothing")
    }

    // MARK: - Ranking in the background

    /// Rule: while the server still ranks some of a list's stories the list says so; when relevance:ranked names the
    /// open list's snapshot, and only then, it offers Sort again, which opens the list afresh. The list never reorders
    /// on its own.
    func test_sortAgainIsOfferedForTheOpenListsSnapshotOnly() throws {
        XCTAssertEqual(RealtimeUserMessage("relevance:ranked:5f1c2a9e3b"), .relevanceRanked(message: "relevance:ranked:5f1c2a9e3b"))

        let list = RelevanceList()
        var said: [(text: String, action: (title: String, action: () -> Void)?)] = []
        var sorted = 0
        list.notify = { text, action in said.append((text, action)) }
        list.sortAgain = { sorted += 1 }
        let answer: [String: Any] = ["code": 1, "order": "relevance", "relevance_snapshot": "5f1c2a9e3b",
                                     "relevance_counts": ["0": 12], "relevance_cursor": NSNull(), "relevance_ranking": 4,
                                     "relevance_unranked": 0, "stories": []]
        XCTAssertTrue(list.takeAnswer(answer, key: "folder:News:order", page: 1))
        XCTAssertEqual(said.map(\.text), ["Ranking 4 more stories. They'll sort when you open this again."])
        XCTAssertNil(said.last?.action)

        list.heardRanked("relevance:ranked:0a0a0a0a0a")
        XCTAssertEqual(said.count, 1, "Another list's snapshot is not this list's")
        list.heardRanked("relevance:ranked:5f1c2a9e3b")
        XCTAssertEqual(said.last?.text, "4 more stories are ranked.")
        XCTAssertEqual(said.last?.action?.title, "Sort again")
        XCTAssertEqual(sorted, 0, "The list doesn't reorder on its own")
        said.last?.action?.action()
        XCTAssertEqual(sorted, 1)

        let newest = RelevanceList()
        newest.notify = { text, action in said.append((text, action)) }
        XCTAssertFalse(newest.takeAnswer(["code": 1, "order": "newest", "stories": []], key: "folder:News:order", page: 1))
        newest.heardRanked("relevance:ranked:5f1c2a9e3b")
        XCTAssertEqual(said.count, 2, "A list not in relevance order has nothing to sort")
    }
}
