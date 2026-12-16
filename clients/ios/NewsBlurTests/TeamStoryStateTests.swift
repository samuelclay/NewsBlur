//
//  TeamStoryStateTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamStoryStateTests.swift verifies the Reading together (Step 17) rules: story row summaries, due states,
/// must-read acknowledgement counts, @mention parsing/extraction/autocomplete, comment merging, folder presence
/// (including personal-folder suppression and 5-minute fade), while-away empty state, realtime message parsing,
/// and the must-read Activity log sentences.
final class TeamStoryStateTests: XCTestCase {
    private let members = [
        TeamMember(userId: 1, username: "maya"),
        TeamMember(userId: 2, username: "devon"),
        TeamMember(userId: 3, username: "alex"),
    ]

    func test_rowSummaryOrdersWordsAndAppendsCounts() {
        let state = TeamStoryState(
            claimedBy: 2,
            assignee: 1,
            assignedBy: 2,
            due: "2026-12-16",
            status: "in_review",
            mustRead: TeamMustRead(by: 2, at: 1000, acks: [TeamMustRead.Ack(userId: 2, at: 1000)], audience: 3),
            reactions: ["👍": [1, 2], "🔥": [3]],
            comments: 2,
            commentThread: [
                TeamStoryComment(id: "c1", userId: 2, text: "Check @maya", mentions: [1], createdAt: 100),
            ]
        )

        let summary = TeamStoryRules.rowSummary(for: state, members: members, viewerId: 1, todayYMD: "2026-12-16")
        XCTAssertNotNil(summary)
        XCTAssertEqual(summary?.words.map(\.text), ["Must read", "devon has this", "You, due today", "In review"])
        XCTAssertEqual(summary?.words.first?.tone, .must)
        XCTAssertEqual(summary?.counts.count, 3)
        XCTAssertEqual(summary?.counts[0].emoji, "👍")
        XCTAssertEqual(summary?.counts[0].count, 2)
        XCTAssertTrue(summary?.counts[2].isComments == true)
        XCTAssertTrue(summary?.counts[2].mentioned == true)
        XCTAssertEqual(summary?.counts[2].count, 2)
    }

    func test_dueStateDetectsOverdueTodayTomorrowLaterAndDone() {
        XCTAssertEqual(TeamStoryRules.dueState(due: "2026-12-15", assignDoneAt: nil, todayYMD: "2026-12-16"), .overdue)
        XCTAssertEqual(TeamStoryRules.dueState(due: "2026-12-16", assignDoneAt: nil, todayYMD: "2026-12-16"), .today)
        XCTAssertEqual(TeamStoryRules.dueState(due: "2026-12-17", assignDoneAt: nil, todayYMD: "2026-12-16"), .tomorrow)
        XCTAssertEqual(TeamStoryRules.dueState(due: "2026-12-20", assignDoneAt: nil, todayYMD: "2026-12-16"), .later)
        XCTAssertEqual(TeamStoryRules.dueState(due: "2026-12-15", assignDoneAt: 1700000000, todayYMD: "2026-12-16"), .done)
    }

    func test_mustReadInfoCountsAcksAndWaitingViewers() {
        let state = TeamStoryState(
            mustRead: TeamMustRead(
                by: 1,
                at: 100,
                acks: [TeamMustRead.Ack(userId: 1, at: 100)],
                audience: 3
            )
        )
        let info = TeamStoryRules.mustReadInfo(state, members: members, viewerId: 2, siteViewerIds: [1, 2, 3])
        XCTAssertNotNil(info)
        XCTAssertEqual(info?.acked, false)
        XCTAssertEqual(info?.count, 1)
        XCTAssertEqual(info?.total, 3)
        XCTAssertEqual(info?.countWords, "1 of 3 got it")
        XCTAssertEqual(info?.waitingIds, [2, 3])
    }

    func test_parseAndExtractMentionsAndActiveAutocompleteQuery() {
        let segs = TeamStoryRules.parseMentions(in: "Ping @maya, @unknown and @devon!", members: members, viewerId: 1)
        let activeMentions = segs.filter { $0.isMention && $0.isActive }
        XCTAssertEqual(activeMentions.map(\.text), ["@maya", "@devon"])
        XCTAssertEqual(activeMentions.first?.isYou, true)
        XCTAssertEqual(TeamStoryRules.extractMentionIds(from: "Hi @maya and @devon and @maya", offeredMembers: members, viewerId: 2), [1, 2])

        let query = TeamStoryRules.activeMentionQuery(in: "Looking at this @ma")
        XCTAssertEqual(query?.query, "ma")
        XCTAssertEqual(query?.start, 16)
        XCTAssertNil(TeamStoryRules.activeMentionQuery(in: "email@example.com"))
    }

    func test_mergeCommentReplacesExistingAndSortsChronologically() {
        let c1 = TeamStoryComment(id: "c1", userId: 1, text: "First", createdAt: 100)
        let c2 = TeamStoryComment(id: "c2", userId: 2, text: "Second", createdAt: 200)
        let edited = TeamStoryComment(id: "c1", userId: 1, text: "First edited", createdAt: 100, editedAt: 250)

        let combined = TeamStoryRules.mergeComment(c1, into: [c2])
        XCTAssertEqual(combined.map(\.id), ["c1", "c2"])
        let replaced = TeamStoryRules.mergeComment(edited, into: combined)
        XCTAssertEqual(replaced.count, 2)
        XCTAssertEqual(replaced[0].text, "First edited")
    }

    func test_presenceRespectsFadeWindowViewerAndPersonalFolders() {
        let now = 1000
        let presence: [Int: TeamPresenceEntry] = [
            1: TeamPresenceEntry(place: "folder:42", since: now - 10),
            2: TeamPresenceEntry(place: "folder:42", since: now - 60),
            3: TeamPresenceEntry(place: "folder:42", since: now - 400),
        ]
        XCTAssertEqual(TeamStoryRules.presenceForFolder(folderId: 42, presence: presence, viewerId: 1, now: now, readMode: "shared"), [2])
        XCTAssertEqual(TeamStoryRules.presenceForFolder(folderId: 42, presence: presence, viewerId: 1, now: now, readMode: "personal"), [])
        XCTAssertEqual(TeamStoryRules.presenceLineText(userIds: [2], members: members), "devon is reading this folder now.")
    }

    func test_realtimeParsersHandleAllSixReadingTogetherMessages() {
        let storyMsg = TeamStoryRules.parseStoryMessage("team:story:123:abc:{\"claimed_by\":2,\"comments\":1}")
        XCTAssertEqual(storyMsg?.storyHash, "123:abc")
        XCTAssertEqual(TeamReadStatus.intValue(storyMsg?.payload["claimed_by"]), 2)

        let commentMsg = TeamStoryRules.parseCommentMessage("team:comment:123:abc:{\"id\":\"c9\",\"user_id\":2,\"text\":\"Nice\",\"created_at\":500}")
        XCTAssertEqual(commentMsg?.storyHash, "123:abc")
        XCTAssertEqual(commentMsg?.comment.id, "c9")

        let noticeMsg = TeamStoryRules.parseNoticeMessage("team:notice:{\"kind\":\"mention\",\"story_hash\":\"123:abc\"}")
        XCTAssertEqual(noticeMsg?["kind"] as? String, "mention")

        let presenceMsg = TeamStoryRules.parsePresenceMessage("team:presence:2:folder:9:1700000500")
        XCTAssertEqual(presenceMsg?.userId, 2)
        XCTAssertEqual(presenceMsg?.place, "folder:9")
        XCTAssertEqual(presenceMsg?.at, 1700000500)

        let awaySome = TeamStoryRules.parseAwayMessage("team:away:1700000100")
        XCTAssertTrue(awaySome.valid)
        XCTAssertEqual(awaySome.since, 1700000100)

        let awayNone = TeamStoryRules.parseAwayMessage("team:away:none")
        XCTAssertTrue(awayNone.valid)
        XCTAssertNil(awayNone.since)
    }

    func test_activityLogReadsMustReadSentences() {
        let flagged = TeamActivityEntry(json: [
            "id": 1,
            "action": "story_must_read",
            "actor": "maya",
            "details": ["story_title": "Budget vote"],
        ])!
        XCTAssertEqual(TeamActivityLog.sentence(flagged, members: [], viewerRole: "owner").text,
                       "maya marked Budget vote as must read")

        let cleared = TeamActivityEntry(json: [
            "id": 2,
            "action": "story_must_read_cleared",
            "actor": "maya",
            "details": ["story_title": "Budget vote"],
        ])!
        XCTAssertEqual(TeamActivityLog.sentence(cleared, members: [], viewerRole: "owner").text,
                       "maya cleared the must read flag on Budget vote")
    }
}
