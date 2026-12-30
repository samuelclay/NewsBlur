//
//  TeamScheduleTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamScheduleTests.swift: protects Coverage and schedules rules (Step 18 I1–I3, TeamSchedule.swift,
/// TeamNotifications.swift, TeamRuleEditor.swift, TeamActivityLog.swift).
final class TeamScheduleTests: XCTestCase {
    private let names: [Int: String] = [10: "maya", 11: "priya", 12: "devon"]

    func testDaysGridProjectsWeeklyOvernightOverlapLanesAndOverrides() {
        let shifts = [
            TeamShift(userId: 11, days: 31, date: nil, startMinute: 540, endMinute: 1020),
            TeamShift(userId: 12, days: 64, date: nil, startMinute: 1320, endMinute: 360),
            TeamShift(userId: 10, days: 1, date: nil, startMinute: 600, endMinute: 840),
            TeamShift(userId: 10, days: 0, date: "2026-12-25", startMinute: 480, endMinute: 960),
        ]
        let grid = TeamScheduleRules.buildWeekGrid(
            shifts: shifts, memberName: { self.names[$0] },
            scheduleTimezone: "UTC", viewerTimezone: "UTC"
        )
        XCTAssertEqual(grid.weeklyCount, 3)
        XCTAssertEqual(grid.overrides.count, 1)
        XCTAssertEqual(grid.overrides[0].date, "2026-12-25")
        XCTAssertEqual(grid.rows[0].segments.count, 3)
        XCTAssertTrue(grid.rows[0].segments[0].fromPrevious)
        XCTAssertEqual(grid.rows[0].lanes, 2)
        XCTAssertEqual(grid.rows[0].coveredMinutes, 840)
        XCTAssertEqual(grid.gapHours, 120.0, accuracy: 0.01)
    }

    func testTimezoneDualTimeConversionIncludingHalfHourOffsets() {
        let winter = Date(timeIntervalSince1970: 1768478400) // 2026-01-15T12:00:00Z
        XCTAssertNil(TeamScheduleRules.formatLocalRangeNote(
            start: 540, end: 1020, scheduleTz: "America/New_York", viewerTz: "America/New_York", referenceDate: winter
        ))
        let nyToLA = TeamScheduleRules.convertMinute(540, from: "America/New_York", to: "America/Los_Angeles", referenceDate: winter)
        XCTAssertEqual(nyToLA?.minute, 360)
        let utcToIST = TeamScheduleRules.convertMinute(540, from: "UTC", to: "Asia/Kolkata", referenceDate: winter)
        XCTAssertEqual(utcToIST?.minute, 870)
    }

    func testShiftEndPromptWindowAndRecentHandoffSuppression() {
        let now = 100_000
        let prompt = TeamScheduleRules.shiftEndPrompt(
            onDuty: [11], nextChange: now + 15 * 60, nextOnDuty: [12], viewerId: 11, now: now, latestHandoff: nil
        )
        XCTAssertEqual(prompt?.minutesLeft, 15)
        XCTAssertEqual(prompt?.nextOnDuty, [12])

        XCTAssertNil(TeamScheduleRules.shiftEndPrompt(
            onDuty: [11], nextChange: now + 45 * 60, nextOnDuty: [12], viewerId: 11, now: now, latestHandoff: nil
        ))
        let recent = TeamHandoffNote(id: 1, folderId: 3, authorId: 11, author: "priya", text: "Done", createdAt: now - 300)
        XCTAssertNil(TeamScheduleRules.shiftEndPrompt(
            onDuty: [11], nextChange: now + 15 * 60, nextOnDuty: [12], viewerId: 11, now: now, latestHandoff: recent
        ))
    }

    func testTimeOffPermissionsAndActivePreference() {
        XCTAssertTrue(TeamScheduleRules.canManageTimeOff(teamIsActive: true, canEditFolders: false, targetUserId: 11, viewerId: 11))
        XCTAssertFalse(TeamScheduleRules.canManageTimeOff(teamIsActive: true, canEditFolders: false, targetUserId: 12, viewerId: 11))
        XCTAssertTrue(TeamScheduleRules.canManageTimeOff(teamIsActive: true, canEditFolders: true, targetUserId: 12, viewerId: 10))
        XCTAssertFalse(TeamScheduleRules.canManageTimeOff(teamIsActive: false, canEditFolders: true, targetUserId: 10, viewerId: 10))

        let picked = TeamScheduleRules.timeOffForUser([
            TeamTimeOff(id: 2, userId: 11, starts: "2026-12-28", ends: "2026-12-30", active: false),
            TeamTimeOff(id: 1, userId: 11, starts: "2026-12-16", ends: "2026-12-18", active: true),
        ], userId: 11)
        XCTAssertEqual(picked?.id, 1)
    }

    func testHandoffRealtimeParserAndNoticeCopy() {
        let updated = TeamScheduleRules.parseHandoffMessage(
            "team:handoff:42:{\"id\":9,\"folder_id\":42,\"author_id\":11,\"author\":\"priya\",\"text\":\"Watch courts\",\"created_at\":1000}"
        )
        if case let .updated(folderId, note) = updated {
            XCTAssertEqual(folderId, 42)
            XCTAssertEqual(note.id, 9)
            XCTAssertEqual(note.text, "Watch courts")
        } else {
            XCTFail("expected updated handoff")
        }

        let deleted = TeamScheduleRules.parseHandoffMessage(
            "team:handoff:42:{\"deleted\":true,\"note_id\":9,\"latest\":null}"
        )
        XCTAssertEqual(deleted, .deleted(folderId: 42, noteId: 9, latest: nil))
        XCTAssertNil(TeamScheduleRules.parseHandoffMessage("team:notice:{}"))

        for kind in ["cover_started", "cover_ended", "your_turn", "handoff", "escalation", "unread_folder"] {
            let copy = TeamScheduleRules.noticeCopy(
                kind: kind, actorName: "priya", text: "Note",
                extra: ["folder_title": "Courts", "off_username": "priya", "count": 2, "minutes": 15, "days": 3],
                hasStory: true
            )
            XCTAssertNotNil(copy, "missing copy for \(kind)")
        }
    }

    func testCheckupTimeOffAndNotScheduledCellsAreCalmOffAndEscalationParamsClear() {
        let offCell = TeamNotifyCell(json: ["cell": "time_off", "until": "2026-12-20"])
        let offView = TeamNotifyRules.cellView(offCell)
        XCTAssertEqual(offView.tone, .off)
        XCTAssertEqual(offView.word, "On Time off")

        let unschedCell = TeamNotifyCell(json: ["cell": "not_scheduled"])
        let unschedView = TeamNotifyRules.cellView(unschedCell)
        XCTAssertEqual(unschedView.tone, .off)
        XCTAssertEqual(unschedView.word, "Not on shift")

        let place = TeamRulePlace(folderId: 3, feedId: nil, title: "Courts")
        let saved = TeamNotifyRule(json: [
            "rule_id": 5, "place": ["kind": "folder", "folder_id": 3, "folder_path": ["Courts"]],
            "trigger": "every", "audience": "on_duty", "phone": true, "escalate_minutes": 15,
        ])!
        var clearFields = TeamRuleFields()
        clearFields.clearEscalate = true
        let req = TeamNotifyRules.ruleRequest(teamId: 1, place: place, rule: saved, fields: clearFields)
        XCTAssertEqual(req?.parameters["escalate_minutes"], "")

        let sentences = TeamNotifyRules.ruleSentences(saved, names: { _ in "" })
        XCTAssertTrue(sentences.contains { $0.contains("whoever is on duty") })
        XCTAssertTrue(sentences.contains { $0.contains("15 minutes") })
    }

    func testCoverageDurationAndTrendBarScaling() {
        XCTAssertEqual(TeamScheduleRules.formatDuration(30), "< 1m")
        XCTAssertEqual(TeamScheduleRules.formatDuration(900), "15m")
        XCTAssertEqual(TeamScheduleRules.formatDuration(5400), "1h 30m")
        XCTAssertEqual(TeamScheduleRules.formatDuration(90000), "1d 1h")

        let w1 = TeamTrendWeek(json: ["start": "2026-12-01", "end": "2026-12-07", "median_seconds": 1800, "in": 10, "read": 8])!
        let w2 = TeamTrendWeek(json: ["start": "2026-12-08", "end": "2026-12-14", "median_seconds": 36000, "in": 12, "read": 9])!
        let bars = TeamScheduleRules.trendBars([w1, w2])
        XCTAssertEqual(bars.count, 2)
        XCTAssertFalse(bars[0].slow)
        XCTAssertTrue(bars[1].slow)
        XCTAssertEqual(bars[1].heightFraction, 1.0, accuracy: 0.001)
    }
}
