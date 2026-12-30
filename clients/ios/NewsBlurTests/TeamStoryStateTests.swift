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

    // MARK: - S10 Quiet Stream (Action line, flat Must Read bar, 0-comment collapse vs inline stream)

    @MainActor func test_s10QuietStreamCollapsesZeroCommentsToSingleLine_andRendersInlineCommentsWhenPresent() {
        let baseStory: [AnyHashable: Any] = [
            "story_hash": "84:abc",
            "story_feed_id": 84,
            "team_reads": [[1, 900]],
        ]

        // 0 comments: collapses entire comment section into a single quiet trigger line.
        let collapsedHTML = TeamStoryActions.renderTeamAreaHTML(
            story: baseStory,
            folderName: "City Hall",
            members: members,
            viewerId: 2,
            formerNames: [:],
            isTeamSite: true,
            isManagerOrOwner: true,
            readMode: "receipts",
            siteViewerIds: [1, 2, 3],
            receivers: [1, 2, 3],
            now: 1000
        )
        XCTAssertTrue(collapsedHTML.contains("NB-team-thread-collapsed"))
        XCTAssertTrue(collapsedHTML.contains("NB-team-thread-add-trigger"))
        XCTAssertTrue(collapsedHTML.contains("Comment for City Hall…"))
        XCTAssertFalse(collapsedHTML.contains("NB-team-thread-quiet"))
        XCTAssertFalse(collapsedHTML.contains("NB-team-comment-line"))

        // >= 1 comments: renders inline quiet stream with bold author inline on the same baseline as the body.
        var commentedStory = baseStory
        commentedStory["team_story"] = [
            "comments": 1,
            "comment_thread": [
                [
                    "id": "c1",
                    "user_id": 1,
                    "text": "Flagging for @devon before noon",
                    "mentions": [2],
                    "created_at": 700,
                ],
            ],
        ]
        let streamHTML = TeamStoryActions.renderTeamAreaHTML(
            story: commentedStory,
            folderName: "City Hall",
            members: members,
            viewerId: 2,
            formerNames: [:],
            isTeamSite: true,
            isManagerOrOwner: true,
            readMode: "receipts",
            siteViewerIds: [1, 2, 3],
            receivers: [1, 2, 3],
            now: 1000
        )
        XCTAssertFalse(streamHTML.contains("NB-team-thread-collapsed"))
        XCTAssertTrue(streamHTML.contains("NB-team-thread-quiet"))
        XCTAssertTrue(streamHTML.contains("NB-team-comment-inline"))
        XCTAssertTrue(streamHTML.contains("NB-team-comment-line"))
        XCTAssertTrue(streamHTML.contains("NB-team-face"))
        XCTAssertTrue(streamHTML.contains("NB-team-comment-author"))
        XCTAssertTrue(streamHTML.contains("NB-team-mention-you"))
        XCTAssertTrue(streamHTML.contains("Comment for City Hall…"))
        // Flat-team permissions: non-author active teammate sees Delete action.
        XCTAssertTrue(streamHTML.contains("team-story/delete-comment?id=c1"))
    }

    @MainActor func test_s10ActionLineMustReadAndFlatTeamPermissions() {
        // Verify flat-team principle: a member-role team root still grants full collaborative permissions.
        defer { TeamFeedList.shared.update(fromFeedList: nil) }
        TeamFeedList.shared.update(fromFeedList: [
            "user_id": 2,
            "team_folders": [
                "Harbor Dispatch": [
                    "id": 1,
                    "path": ["Harbor Dispatch"],
                    "root": true,
                    "team_id": 1,
                    "team_name": "Harbor Dispatch",
                    "role": "member",
                    "can_edit": false,
                    "members": [
                        ["user_id": 1, "username": "maya"],
                        ["user_id": 2, "username": "devon"],
                        ["user_id": 3, "username": "alex"],
                    ],
                ],
            ],
            "team_sites": ["84": "receipts"],
            "team_site_receivers": ["84": [1, 2, 3]],
        ])
        XCTAssertTrue(TeamFeedList.shared.isManagerOrOwner)

        let nowTs = 100_000
        let unackedStory: [AnyHashable: Any] = [
            "story_hash": "84:xyz",
            "story_feed_id": 84,
            "team_reads": [[1, nowTs - 100]],
            "team_story": [
                "claimed_by": 3,
                "status": "in_review",
                "must_read": [
                    "by": 1,
                    "at": nowTs - 52 * 60,
                    "acks": [[1, nowTs - 50 * 60]],
                    "audience": 3,
                ],
                "reactions": ["👀": [1, 2], "✅": [3]],
                "comments": 0,
            ],
        ]

        let html = TeamStoryActions.renderTeamAreaHTML(
            story: unackedStory,
            folderName: "Harbor Dispatch",
            members: members,
            viewerId: 2,
            formerNames: [:],
            isTeamSite: true,
            isManagerOrOwner: TeamFeedList.shared.isManagerOrOwner,
            readMode: "receipts",
            siteViewerIds: [1, 2, 3],
            receivers: [1, 2, 3],
            now: nowTs
        )
        // Action line has Claim, Status caret, Assign, Must read, Translate, Send to…, reactions, and quiet Read by.
        XCTAssertTrue(html.contains("alex has this"))
        XCTAssertTrue(html.contains("In review"))
        XCTAssertTrue(html.contains("team-story/assign"))
        XCTAssertTrue(html.contains("team-story/must-read"))
        XCTAssertTrue(html.contains("team-story/translate"))
        XCTAssertTrue(html.contains("team-story/push"))
        XCTAssertTrue(html.contains("Send to…"))
        XCTAssertTrue(html.contains("NB-team-bar-readby"))
        XCTAssertTrue(html.contains("1 of 3 read"))

        // Flat Must Read row shows author, relative time, ack count link, and outlined Got it button.
        XCTAssertTrue(html.contains("NB-team-bar-line-must"))
        XCTAssertTrue(html.contains("by maya"))
        XCTAssertTrue(html.contains("52 minutes ago"))
        XCTAssertTrue(html.contains("1 of 3 got it"))
        XCTAssertTrue(html.contains("NB-team-got-it"))
        XCTAssertFalse(html.contains("NB-team-acked-tag"))

        // Once acknowledged by viewer (user 2), Got it switches cleanly to You got it.
        var ackedStory = unackedStory
        var ts = ackedStory["team_story"] as! [String: Any]
        var mr = ts["must_read"] as! [String: Any]
        mr["acks"] = [[1, nowTs - 50 * 60], [2, nowTs - 10]]
        ts["must_read"] = mr
        ackedStory["team_story"] = ts

        let ackedHTML = TeamStoryActions.renderTeamAreaHTML(
            story: ackedStory,
            folderName: "Harbor Dispatch",
            members: members,
            viewerId: 2,
            formerNames: [:],
            isTeamSite: true,
            isManagerOrOwner: true,
            readMode: "personal",
            siteViewerIds: [1, 2, 3],
            receivers: [1, 2, 3],
            now: nowTs
        )
        XCTAssertTrue(ackedHTML.contains("NB-team-bar-line-acked"))
        XCTAssertTrue(ackedHTML.contains("NB-team-acked-tag"))
        XCTAssertTrue(ackedHTML.contains("You got it"))
        XCTAssertTrue(ackedHTML.contains("2 of 3 got it"))
        XCTAssertFalse(ackedHTML.contains("NB-team-got-it"))
        // Personal mode omits Read by from the action line.
        XCTAssertFalse(ackedHTML.contains("NB-team-bar-readby"))
    }

    // MARK: - Comment thread preservation, comment mutations, and earlier-comments paging

    func test_mergedTeamStoryPreservesExistingCommentThreadAndMoreFlag() throws {
        let existing: [String: Any] = [
            "comments": 25,
            "comment_thread": [
                ["id": "c1", "user_id": 1, "text": "First", "created_at": 100],
                ["id": "c2", "user_id": 2, "text": "Second", "created_at": 200],
            ],
            "comment_thread_more": true,
        ]
        // Incoming team_story from claim/status/reaction or realtime `team:story` lacks comment_thread.
        let incoming: [String: Any] = [
            "claimed_by": 2,
            "comments": 25,
        ]
        let merged = try XCTUnwrap(TeamStoryRules.mergedTeamStory(incoming, into: existing))
        let state = try XCTUnwrap(TeamStoryState(json: merged))
        XCTAssertEqual(state.claimedBy, 2)
        XCTAssertEqual(state.comments, 25)
        XCTAssertEqual(state.commentThread.map(\.id), ["c1", "c2"])
        XCTAssertTrue(state.commentThreadMore)

        // An empty incoming team_story still preserves an existing thread, while empty with no thread clears.
        let clearedWithThread = try XCTUnwrap(TeamStoryRules.mergedTeamStory([:], into: existing))
        XCTAssertEqual(TeamStoryState(json: clearedWithThread)?.commentThread.map(\.id), ["c1", "c2"])
        XCTAssertNil(TeamStoryRules.mergedTeamStory([:], into: nil))
    }

    func test_applyingCommentResponseUpdatesStateAndShowsAddedEditedAndDeletedComments() throws {
        let initial: [String: Any] = [
            "claimed_by": 2,
            "comments": 1,
            "comment_thread": [
                ["id": "c1", "user_id": 1, "text": "First", "created_at": 100],
            ],
            "comment_thread_more": true,
        ]

        // 1. Add comment: server returns team_story (without comment_thread) AND the new comment (with `at`).
        let addResp: [String: Any] = [
            "code": 1,
            "team_story": ["claimed_by": 2, "comments": 2],
            "comment": ["id": "c2", "user_id": 2, "text": "Second", "at": 200],
        ]
        let afterAdd = try XCTUnwrap(TeamStoryRules.applyingCommentResponse(addResp, to: initial))
        let addedState = try XCTUnwrap(TeamStoryState(json: afterAdd))
        XCTAssertEqual(addedState.comments, 2)
        XCTAssertEqual(addedState.commentThread.map(\.id), ["c1", "c2"])
        XCTAssertEqual(addedState.commentThread[1].text, "Second")
        XCTAssertEqual(addedState.commentThread[1].createdAt, 200)
        XCTAssertTrue(addedState.commentThreadMore)

        // 2. Edit comment: keeps thread & comment_thread_more and updates the edited comment in place.
        let editResp: [String: Any] = [
            "code": 1,
            "team_story": ["claimed_by": 2, "comments": 2],
            "comment": ["id": "c2", "user_id": 2, "text": "Second edited", "at": 200, "edited_at": 250],
        ]
        let afterEdit = try XCTUnwrap(TeamStoryRules.applyingCommentResponse(editResp, to: afterAdd))
        let editedState = try XCTUnwrap(TeamStoryState(json: afterEdit))
        XCTAssertEqual(editedState.commentThread.map(\.text), ["First", "Second edited"])
        XCTAssertEqual(editedState.commentThread[1].editedAt, 250)
        XCTAssertTrue(editedState.commentThreadMore)

        // 3. Delete comment: keeps thread, marks comment removed in place, and updates count.
        let deleteResp: [String: Any] = [
            "code": 1,
            "team_story": ["claimed_by": 2, "comments": 1],
            "comment": ["id": "c2", "user_id": 2, "at": 200, "removed": true],
        ]
        let afterDelete = try XCTUnwrap(TeamStoryRules.applyingCommentResponse(deleteResp, to: afterEdit))
        let deletedState = try XCTUnwrap(TeamStoryState(json: afterDelete))
        XCTAssertEqual(deletedState.comments, 1)
        XCTAssertEqual(deletedState.commentThread.map(\.id), ["c1", "c2"])
        XCTAssertTrue(deletedState.commentThread[1].removed)

        // 4. Delete sole remaining comment when server returns an empty team_story `{}`.
        let soleInitial: [String: Any] = [
            "comments": 1,
            "comment_thread": [["id": "c1", "user_id": 1, "text": "Only", "created_at": 100]],
        ]
        let soleDeleteResp: [String: Any] = [
            "code": 1,
            "team_story": [String: Any](),
            "comment": ["id": "c1", "user_id": 1, "at": 100, "removed": true],
        ]
        let afterSoleDelete = try XCTUnwrap(TeamStoryRules.applyingCommentResponse(soleDeleteResp, to: soleInitial))
        let soleDeletedState = try XCTUnwrap(TeamStoryState(json: afterSoleDelete))
        XCTAssertEqual(soleDeletedState.comments, 0)
        XCTAssertEqual(soleDeletedState.commentThread.count, 1)
        XCTAssertTrue(soleDeletedState.commentThread[0].removed)
    }

    func test_earlierCommentsUsesOldestIdPrependsPageAndKeepsCommentCount() throws {
        let current: [String: Any] = [
            "comments": 30,
            "comment_thread": [
                ["id": "c21", "user_id": 1, "text": "Page 2 first", "created_at": 210],
                ["id": "c22", "user_id": 2, "text": "Page 2 second (edited)", "created_at": 220],
            ],
            "comment_thread_more": true,
        ]
        XCTAssertEqual(TeamStoryRules.oldestCommentId(in: current), "c21")

        // Server returns older page including a duplicate id ("c21") that must not duplicate or overwrite existing.
        let olderPage = [
            TeamStoryComment(id: "c19", userId: 1, text: "Older 19", createdAt: 190),
            TeamStoryComment(id: "c20", userId: 2, text: "Older 20", createdAt: 200),
            TeamStoryComment(id: "c21", userId: 1, text: "Stale copy", createdAt: 210),
        ]
        let updated = TeamStoryRules.applyingEarlierComments(olderPage, hasMore: false, to: current)
        let state = try XCTUnwrap(TeamStoryState(json: updated))
        XCTAssertEqual(state.commentThread.map(\.id), ["c19", "c20", "c21", "c22"])
        XCTAssertEqual(state.commentThread[2].text, "Page 2 first")
        XCTAssertFalse(state.commentThreadMore)
        XCTAssertEqual(state.comments, 30, "Loading an earlier page must not shrink total comments to loaded count")
    }
}
