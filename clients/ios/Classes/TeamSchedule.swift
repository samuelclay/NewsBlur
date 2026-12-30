//
//  TeamSchedule.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import SwiftUI

/// TeamSchedule.swift: Coverage and schedules models, pure rules, and API actions for iOS and macOS (Step 18 I1–I3,
/// mirroring media/js/newsblur/common/team_schedules.js and apps/team/{schedules,time_off,handoffs,coverage_report}.py).

// MARK: - Models

struct TeamShift: Equatable, Identifiable {
    let id: String
    var userId: Int
    /// Weekly bitmask Mon=1 .. Sun=64; 0 when `date` is set (dated override, Q2).
    var days: Int
    /// Optional ISO date "YYYY-MM-DD" for a dated override that replaces that day's weekly shifts (Q2).
    var date: String?
    var startMinute: Int
    var endMinute: Int

    init(id: String = UUID().uuidString, userId: Int, days: Int, date: String? = nil, startMinute: Int, endMinute: Int) {
        self.id = id
        self.userId = userId
        self.days = days
        self.date = date
        self.startMinute = startMinute
        self.endMinute = endMinute
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let userId = TeamReadStatus.intValue(dict["user_id"]) else { return nil }
        let days = TeamReadStatus.intValue(dict["days"]) ?? 0
        let rawDate = (dict["date"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let start = TeamReadStatus.intValue(dict["start_minute"]) ?? 0
        let end = TeamReadStatus.intValue(dict["end_minute"]) ?? 0
        self.id = "\(userId)-\(days)-\(rawDate ?? "w")-\(start)-\(end)"
        self.userId = userId
        self.days = days
        self.date = rawDate
        self.startMinute = start
        self.endMinute = end
    }

    var jsonDictionary: [String: Any] {
        var dict: [String: Any] = [
            "user_id": userId,
            "days": date != nil ? 0 : days,
            "start_minute": startMinute,
            "end_minute": endMinute,
        ]
        if let date { dict["date"] = date }
        return dict
    }
}

struct TeamSchedule: Equatable {
    let id: Int?
    let folderId: Int?
    /// "timetable" or "rotation"
    var kind: String
    var timezone: String
    var shifts: [TeamShift]
    var turnDays: Int
    var turnMinute: Int
    var turnAnchor: String?
    var turnOrder: [Int]
    var perTurn: Int
    let turnOverrideUserId: Int?
    let turnOverrideUntil: Int?

    init(id: Int? = nil, folderId: Int? = nil, kind: String = "timetable", timezone: String = TimeZone.current.identifier,
         shifts: [TeamShift] = [], turnDays: Int = 7, turnMinute: Int = 540, turnAnchor: String? = nil,
         turnOrder: [Int] = [], perTurn: Int = 1, turnOverrideUserId: Int? = nil, turnOverrideUntil: Int? = nil) {
        self.id = id
        self.folderId = folderId
        self.kind = kind
        self.timezone = timezone
        self.shifts = shifts
        self.turnDays = turnDays
        self.turnMinute = turnMinute
        self.turnAnchor = turnAnchor
        self.turnOrder = turnOrder
        self.perTurn = perTurn
        self.turnOverrideUserId = turnOverrideUserId
        self.turnOverrideUntil = turnOverrideUntil
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], let kind = dict["kind"] as? String else { return nil }
        id = TeamReadStatus.intValue(dict["id"])
        folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.kind = kind
        timezone = (dict["timezone"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "UTC"
        shifts = (dict["shifts"] as? [Any] ?? []).compactMap(TeamShift.init(json:))
        turnDays = TeamReadStatus.intValue(dict["turn_days"]) ?? 7
        turnMinute = TeamReadStatus.intValue(dict["turn_minute"]) ?? 540
        turnAnchor = (dict["turn_anchor"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        turnOrder = (dict["turn_order"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        perTurn = TeamReadStatus.intValue(dict["per_turn"]) ?? 1
        turnOverrideUserId = TeamReadStatus.intValue(dict["turn_override_user_id"])
        turnOverrideUntil = TeamReadStatus.intValue(dict["turn_override_until"])
    }
}

struct TeamTimeOff: Equatable, Identifiable {
    let id: Int
    let userId: Int
    let username: String?
    let starts: String
    let ends: String?
    let covers: [Int: Int]
    let active: Bool
    let createdById: Int?

    init(id: Int, userId: Int, username: String? = nil, starts: String, ends: String? = nil,
         covers: [Int: Int] = [:], active: Bool = false, createdById: Int? = nil) {
        self.id = id
        self.userId = userId
        self.username = username
        self.starts = starts
        self.ends = ends
        self.covers = covers
        self.active = active
        self.createdById = createdById
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let userId = TeamReadStatus.intValue(dict["user_id"]),
              let starts = dict["starts"] as? String else { return nil }
        self.id = id
        self.userId = userId
        self.username = dict["username"] as? String
        self.starts = starts
        self.ends = (dict["ends"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        var map: [Int: Int] = [:]
        if let rawCovers = dict["covers"] as? [String: Any] {
            for (k, v) in rawCovers {
                if let fid = Int(k), let cid = TeamReadStatus.intValue(v) {
                    map[fid] = cid
                }
            }
        }
        self.covers = map
        self.active = (dict["active"] as? NSNumber)?.boolValue == true
        self.createdById = TeamReadStatus.intValue(dict["created_by_id"])
    }
}

struct TeamHandoffNote: Equatable, Identifiable {
    struct Target: Equatable {
        let userId: Int
        let username: String
    }

    let id: Int
    let folderId: Int
    let authorId: Int?
    let author: String?
    let authorPhotoURL: String?
    let text: String
    let forUserIds: [Int]
    let forUsers: [Target]
    let forUntil: Int?
    let createdAt: Int
    let canDelete: Bool

    init(id: Int, folderId: Int, authorId: Int?, author: String?, authorPhotoURL: String? = nil,
         text: String, forUserIds: [Int] = [], forUsers: [Target] = [], forUntil: Int? = nil,
         createdAt: Int, canDelete: Bool = false) {
        self.id = id
        self.folderId = folderId
        self.authorId = authorId
        self.author = author
        self.authorPhotoURL = authorPhotoURL
        self.text = text
        self.forUserIds = forUserIds
        self.forUsers = forUsers
        self.forUntil = forUntil
        self.createdAt = createdAt
        self.canDelete = canDelete
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let folderId = TeamReadStatus.intValue(dict["folder_id"]),
              let text = dict["text"] as? String else { return nil }
        self.id = id
        self.folderId = folderId
        self.authorId = TeamReadStatus.intValue(dict["author_id"])
        self.author = dict["author"] as? String
        self.authorPhotoURL = dict["author_photo_url"] as? String
        self.text = text
        self.forUserIds = (dict["for_user_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.forUsers = (dict["for_users"] as? [Any] ?? []).compactMap { item in
            guard let t = item as? [String: Any], let uid = TeamReadStatus.intValue(t["user_id"]),
                  let name = t["username"] as? String else { return nil }
            return Target(userId: uid, username: name)
        }
        self.forUntil = TeamReadStatus.intValue(dict["for_until"])
        self.createdAt = TeamReadStatus.intValue(dict["created_at"]) ?? 0
        self.canDelete = (dict["can_delete"] as? NSNumber)?.boolValue == true
    }
}

struct TeamFirstReadSummary: Equatable {
    let medianSeconds: Int?
    let meanSeconds: Int?
    let storiesIn: Int
    let read: Int?
    let withinHour: Int?

    init(medianSeconds: Int?, meanSeconds: Int?, storiesIn: Int, read: Int?, withinHour: Int?) {
        self.medianSeconds = medianSeconds
        self.meanSeconds = meanSeconds
        self.storiesIn = storiesIn
        self.read = read
        self.withinHour = withinHour
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        medianSeconds = TeamReadStatus.intValue(dict["median_seconds"])
        meanSeconds = TeamReadStatus.intValue(dict["mean_seconds"])
        storiesIn = TeamReadStatus.intValue(dict["in"]) ?? 0
        read = TeamReadStatus.intValue(dict["read"])
        withinHour = TeamReadStatus.intValue(dict["within_hour"])
    }
}

struct TeamTrendWeek: Equatable, Identifiable {
    let start: String
    let end: String
    let summary: TeamFirstReadSummary
    var id: String { start }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let start = dict["start"] as? String,
              let end = dict["end"] as? String,
              let summary = TeamFirstReadSummary(json: dict) else { return nil }
        self.start = start
        self.end = end
        self.summary = summary
    }
}

struct TeamScheduleNoticeChoices: Equatable {
    var phone: Bool
    var browser: Bool
    var email: Bool

    static let allOn = TeamScheduleNoticeChoices(phone: true, browser: true, email: true)
    var anyOn: Bool { phone || browser || email }

    init(phone: Bool = true, browser: Bool = true, email: Bool = true) {
        self.phone = phone
        self.browser = browser
        self.email = email
    }

    init(json: Any?) {
        guard let dict = json as? [String: Any] else {
            self = .allOn
            return
        }
        phone = (dict["phone"] as? NSNumber)?.boolValue ?? true
        browser = (dict["browser"] as? NSNumber)?.boolValue ?? true
        email = (dict["email"] as? NSNumber)?.boolValue ?? true
    }
}

// MARK: - Days grid & pure schedule rules

struct TeamDaysGridSegment: Equatable, Identifiable {
    let id: String
    let shiftIndex: Int
    let userId: Int
    let username: String
    let startMinute: Int
    let endMinute: Int
    let startFraction: Double
    let widthFraction: Double
    let lane: Int
    let label: String
    let localNote: String?
    let fromPrevious: Bool
    let continuesNext: Bool
}

struct TeamDaysGridGap: Equatable {
    let startMinute: Int
    let endMinute: Int
    let startFraction: Double
    let widthFraction: Double
}

struct TeamDaysGridRow: Equatable, Identifiable {
    let dayIndex: Int
    let dayBit: Int
    let dayName: String
    var segments: [TeamDaysGridSegment]
    var gaps: [TeamDaysGridGap]
    var lanes: Int
    var coveredMinutes: Int
    var id: Int { dayIndex }
}

struct TeamDatedOverride: Equatable, Identifiable {
    let id: String
    let shiftIndex: Int
    let userId: Int
    let username: String
    let date: String
    let startMinute: Int
    let endMinute: Int
    let label: String
    let localNote: String?
}

struct TeamDaysGrid: Equatable {
    let rows: [TeamDaysGridRow]
    let weeklyCount: Int
    let overrides: [TeamDatedOverride]
    let gapHours: Double
}

struct TeamDutyStatus: Equatable {
    let onDuty: [Int]
    let fallback: Bool
    let primary: String
    let nextLine: String?
    let viewerOnDuty: Bool
    let isRotation: Bool
}

struct TeamShiftEndPrompt: Equatable {
    let minutesLeft: Int
    let nextOnDuty: [Int]
}

struct TeamScheduleNoticeCopy: Equatable {
    let title: String
    let body: String
    let actionLabel: String
}

struct TeamTrendBar: Equatable, Identifiable {
    let start: String
    let end: String
    let label: String
    let medianSeconds: Int?
    let medianText: String
    let heightFraction: Double
    let storiesIn: Int
    let storiesRead: Int?
    let slow: Bool
    var id: String { start }
}

enum TeamHandoffRealtimeEvent: Equatable {
    case updated(folderId: Int, note: TeamHandoffNote)
    case deleted(folderId: Int, noteId: Int?, latest: TeamHandoffNote?)
}

enum TeamScheduleRules {
    static let dayBits = [1, 2, 4, 8, 16, 32, 64]
    static let minutesPerDay = 1440
    static let escalateOptions = [5, 15, 30, 60]
    static let handoffVisibleSeconds = 24 * 60 * 60
    static let shiftEndPromptSeconds = 30 * 60
    static let recentHandoffGraceSeconds = 60 * 60
    static let commonTimezones = [
        "UTC",
        "America/New_York",
        "America/Chicago",
        "America/Denver",
        "America/Los_Angeles",
        "America/Anchorage",
        "Pacific/Honolulu",
        "America/Toronto",
        "America/Sao_Paulo",
        "Europe/London",
        "Europe/Dublin",
        "Europe/Paris",
        "Europe/Berlin",
        "Europe/Madrid",
        "Europe/Stockholm",
        "Europe/Helsinki",
        "Africa/Johannesburg",
        "Asia/Dubai",
        "Asia/Kolkata",
        "Asia/Singapore",
        "Asia/Hong_Kong",
        "Asia/Tokyo",
        "Asia/Seoul",
        "Australia/Sydney",
        "Pacific/Auckland",
    ]

    static var dayShortNames: [String] {
        [
            NBLocalization.text("Mon"),
            NBLocalization.text("Tue"),
            NBLocalization.text("Wed"),
            NBLocalization.text("Thu"),
            NBLocalization.text("Fri"),
            NBLocalization.text("Sat"),
            NBLocalization.text("Sun"),
        ]
    }

    static var dayInitials: [String] {
        [
            NBLocalization.text("M"),
            NBLocalization.text("T"),
            NBLocalization.text("W"),
            NBLocalization.text("T"),
            NBLocalization.text("F"),
            NBLocalization.text("S"),
            NBLocalization.text("S"),
        ]
    }

    static func timezoneChoices(current: String?, local: String = TimeZone.current.identifier) -> [String] {
        var list = commonTimezones
        for tz in [local, current].compactMap({ $0 }) where !tz.isEmpty && !list.contains(tz) {
            list.insert(tz, at: 0)
        }
        return list
    }

    static func formatMinute(_ minute: Int, locale: Locale = .current) -> String {
        let clamped = ((minute % minutesPerDay) + minutesPerDay) % minutesPerDay
        let hour = clamped / 60
        let min = clamped % 60
        var comps = DateComponents()
        comps.year = 2026; comps.month = 1; comps.day = 5; comps.hour = hour; comps.minute = min
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        guard let date = cal.date(from: comps) else {
            return String(format: "%02d:%02d", hour, min)
        }
        let fmt = DateFormatter()
        fmt.locale = locale
        fmt.timeZone = TimeZone(secondsFromGMT: 0)
        fmt.dateStyle = .none
        fmt.timeStyle = .short
        return fmt.string(from: date)
    }

    static func formatRange(start: Int, end: Int, locale: Locale = .current) -> String {
        if start == end { return NBLocalization.text("All day") }
        let s = formatMinute(start, locale: locale)
        let e = formatMinute(end, locale: locale)
        if end < start {
            return String(format: NBLocalization.text("%1$@ – %2$@ (next day)"), s, e)
        }
        return String(format: NBLocalization.text("%1$@ – %2$@"), s, e)
    }

    /// Q1 dual-time conversion: convert a minute-of-day from scheduleTz to viewerTz at referenceDate.
    static func convertMinute(_ minute: Int, from fromTzId: String, to toTzId: String, referenceDate: Date = Date()) -> (minute: Int, dayDelta: Int)? {
        guard fromTzId != toTzId,
              let fromTz = TimeZone(identifier: fromTzId),
              let toTz = TimeZone(identifier: toTzId) else { return nil }
        let offFrom = fromTz.secondsFromGMT(for: referenceDate) / 60
        let offTo = toTz.secondsFromGMT(for: referenceDate) / 60
        if offFrom == offTo { return nil }
        let shifted = minute + (offTo - offFrom)
        let dayDelta = Int(floor(Double(shifted) / Double(minutesPerDay)))
        let localMinute = ((shifted % minutesPerDay) + minutesPerDay) % minutesPerDay
        return (localMinute, dayDelta)
    }

    static func formatLocalRangeNote(start: Int, end: Int, scheduleTz: String, viewerTz: String = TimeZone.current.identifier,
                                     locale: Locale = .current, referenceDate: Date = Date()) -> String? {
        guard start != end, scheduleTz != viewerTz,
              let ls = convertMinute(start, from: scheduleTz, to: viewerTz, referenceDate: referenceDate),
              let le = convertMinute(end, from: scheduleTz, to: viewerTz, referenceDate: referenceDate) else { return nil }
        let range = formatRange(start: ls.minute, end: le.minute, locale: locale)
        return String(format: NBLocalization.text("%@ your time"), range)
    }

    static func formatISODate(_ iso: String, locale: Locale = .current) -> String {
        let parts = iso.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return iso }
        var comps = DateComponents()
        comps.year = parts[0]; comps.month = parts[1]; comps.day = parts[2]; comps.hour = 12
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(secondsFromGMT: 0)!
        guard let date = cal.date(from: comps) else { return iso }
        let fmt = DateFormatter()
        fmt.locale = locale
        fmt.timeZone = TimeZone(secondsFromGMT: 0)
        fmt.setLocalizedDateFormatFromTemplate("MMMd")
        return fmt.string(from: date)
    }

    static func todayISOLocal(_ date: Date = Date()) -> String {
        let fmt = DateFormatter()
        fmt.calendar = Calendar(identifier: .gregorian)
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.timeZone = .current
        fmt.dateFormat = "yyyy-MM-dd"
        return fmt.string(from: date)
    }

    static func dateFromISO(_ iso: String) -> Date? {
        let fmt = DateFormatter()
        fmt.calendar = Calendar(identifier: .gregorian)
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.timeZone = .current
        fmt.dateFormat = "yyyy-MM-dd"
        return fmt.date(from: iso)
    }

    /// Days grid geometry (W1/I1): projects weekly repeating shifts Mon–Sun (wrapping overnight shifts onto the
    /// following day), assigns non-overlapping lanes, computes uncovered gap spans/hours, and extracts dated overrides.
    static func buildWeekGrid(shifts: [TeamShift], memberName: (Int) -> String?, scheduleTimezone: String,
                              viewerTimezone: String = TimeZone.current.identifier, locale: Locale = .current,
                              referenceDate: Date = Date()) -> TeamDaysGrid {
        let names = dayShortNames
        var rows = (0..<7).map { d in
            TeamDaysGridRow(dayIndex: d, dayBit: dayBits[d], dayName: names[d],
                            segments: [], gaps: [], lanes: 1, coveredMinutes: 0)
        }
        var weeklyCount = 0
        var overrides: [TeamDatedOverride] = []

        for (index, shift) in shifts.enumerated() {
            let username = memberName(shift.userId) ?? NBLocalization.text("Former teammate")
            let start = max(0, min(minutesPerDay - 1, shift.startMinute))
            let end = max(0, min(minutesPerDay - 1, shift.endMinute))
            let label = formatRange(start: start, end: end, locale: locale)
            let localNote = formatLocalRangeNote(start: start, end: end, scheduleTz: scheduleTimezone,
                                                 viewerTz: viewerTimezone, locale: locale, referenceDate: referenceDate)
            if let date = shift.date, !date.isEmpty {
                overrides.append(TeamDatedOverride(
                    id: "\(index)-\(date)-\(shift.userId)", shiftIndex: index, userId: shift.userId,
                    username: username, date: date, startMinute: start, endMinute: end, label: label, localNote: localNote
                ))
                continue
            }
            guard shift.days > 0 else { continue }
            weeklyCount += 1
            let allDay = start == end
            let overnight = !allDay && end < start
            for day in 0..<7 where (shift.days & dayBits[day]) != 0 {
                if allDay {
                    rows[day].segments.append(TeamDaysGridSegment(
                        id: "\(index)-\(day)-all", shiftIndex: index, userId: shift.userId, username: username,
                        startMinute: 0, endMinute: minutesPerDay, startFraction: 0, widthFraction: 1,
                        lane: 0, label: label, localNote: localNote, fromPrevious: false, continuesNext: false
                    ))
                } else if !overnight {
                    rows[day].segments.append(TeamDaysGridSegment(
                        id: "\(index)-\(day)-day", shiftIndex: index, userId: shift.userId, username: username,
                        startMinute: start, endMinute: end,
                        startFraction: Double(start) / Double(minutesPerDay),
                        widthFraction: Double(end - start) / Double(minutesPerDay),
                        lane: 0, label: label, localNote: localNote, fromPrevious: false, continuesNext: false
                    ))
                } else {
                    rows[day].segments.append(TeamDaysGridSegment(
                        id: "\(index)-\(day)-eve", shiftIndex: index, userId: shift.userId, username: username,
                        startMinute: start, endMinute: minutesPerDay,
                        startFraction: Double(start) / Double(minutesPerDay),
                        widthFraction: Double(minutesPerDay - start) / Double(minutesPerDay),
                        lane: 0, label: label, localNote: localNote, fromPrevious: false, continuesNext: true
                    ))
                    let nextDay = (day + 1) % 7
                    if end > 0 {
                        rows[nextDay].segments.append(TeamDaysGridSegment(
                            id: "\(index)-\(nextDay)-morn", shiftIndex: index, userId: shift.userId, username: username,
                            startMinute: 0, endMinute: end, startFraction: 0,
                            widthFraction: Double(end) / Double(minutesPerDay),
                            lane: 0, label: label, localNote: localNote, fromPrevious: true, continuesNext: false
                        ))
                    }
                }
            }
        }

        var totalCovered = 0
        for r in 0..<7 {
            rows[r].segments.sort { ($0.startMinute, $0.userId) < ($1.startMinute, $1.userId) }
            var laneEnds: [Int] = []
            for i in rows[r].segments.indices {
                let seg = rows[r].segments[i]
                var placed = -1
                for l in laneEnds.indices where laneEnds[l] <= seg.startMinute {
                    placed = l
                    break
                }
                if placed == -1 {
                    placed = laneEnds.count
                    laneEnds.append(seg.endMinute)
                } else {
                    laneEnds[placed] = seg.endMinute
                }
                rows[r].segments[i] = TeamDaysGridSegment(
                    id: seg.id, shiftIndex: seg.shiftIndex, userId: seg.userId, username: seg.username,
                    startMinute: seg.startMinute, endMinute: seg.endMinute, startFraction: seg.startFraction,
                    widthFraction: seg.widthFraction, lane: placed, label: seg.label, localNote: seg.localNote,
                    fromPrevious: seg.fromPrevious, continuesNext: seg.continuesNext
                )
            }
            rows[r].lanes = max(1, laneEnds.count)

            var merged: [(Int, Int)] = []
            for seg in rows[r].segments {
                if let last = merged.last, seg.startMinute <= last.1 {
                    merged[merged.count - 1].1 = max(last.1, seg.endMinute)
                } else {
                    merged.append((seg.startMinute, seg.endMinute))
                }
            }
            var cursor = 0
            for interval in merged {
                if interval.0 > cursor {
                    rows[r].gaps.append(TeamDaysGridGap(
                        startMinute: cursor, endMinute: interval.0,
                        startFraction: Double(cursor) / Double(minutesPerDay),
                        widthFraction: Double(interval.0 - cursor) / Double(minutesPerDay)
                    ))
                }
                rows[r].coveredMinutes += (interval.1 - interval.0)
                cursor = interval.1
            }
            if cursor < minutesPerDay {
                rows[r].gaps.append(TeamDaysGridGap(
                    startMinute: cursor, endMinute: minutesPerDay,
                    startFraction: Double(cursor) / Double(minutesPerDay),
                    widthFraction: Double(minutesPerDay - cursor) / Double(minutesPerDay)
                ))
            }
            totalCovered += rows[r].coveredMinutes
        }

        overrides.sort { ($0.date, $0.startMinute) < ($1.date, $1.startMinute) }
        let gapHours = (Double(7 * minutesPerDay - totalCovered) / 60.0 * 10.0).rounded() / 10.0
        return TeamDaysGrid(rows: rows, weeklyCount: weeklyCount, overrides: overrides, gapHours: gapHours)
    }

    static func dutyStatus(onDuty: [Int]?, fallback: Bool, nextChange: Int?, nextOnDuty: [Int]?,
                           isRotation: Bool, memberName: (Int) -> String?, viewerId: Int?,
                           now: Int = Int(Date().timeIntervalSince1970), locale: Locale = .current) -> TeamDutyStatus? {
        guard let onDuty else { return nil }
        func displayNames(_ ids: [Int]) -> String {
            let names: [String] = ids.compactMap { uid in
                if let viewerId, uid == viewerId { return NBLocalization.text("you") }
                return memberName(uid)
            }
            return TeamReadStatus.listNames(names)
        }
        let primary: String
        if !onDuty.isEmpty {
            primary = String(format: NBLocalization.text("On duty: %@"), displayNames(onDuty))
        } else if fallback {
            primary = NBLocalization.text("Gap in schedule — falling back to assigned teammates")
        } else {
            primary = NBLocalization.text("No one on duty right now")
        }
        var nextLine: String?
        if let nextChange {
            let when = formatShortTime(unix: nextChange, now: now, locale: locale)
            if let next = nextOnDuty, !next.isEmpty {
                nextLine = String(format: NBLocalization.text("Next: %1$@ at %2$@"), displayNames(next), when)
            } else {
                nextLine = String(format: NBLocalization.text("Shift ends %@"), when)
            }
        }
        return TeamDutyStatus(
            onDuty: onDuty, fallback: fallback, primary: primary, nextLine: nextLine,
            viewerOnDuty: viewerId.map { onDuty.contains($0) } ?? false, isRotation: isRotation
        )
    }

    static func formatShortTime(unix: Int, now: Int = Int(Date().timeIntervalSince1970), locale: Locale = .current) -> String {
        let d = Date(timeIntervalSince1970: TimeInterval(unix))
        let n = Date(timeIntervalSince1970: TimeInterval(now))
        let fmt = DateFormatter()
        fmt.locale = locale
        if Calendar.current.isDate(d, inSameDayAs: n) {
            fmt.dateStyle = .none
            fmt.timeStyle = .short
        } else {
            fmt.setLocalizedDateFormatFromTemplate("EEEjm")
        }
        return fmt.string(from: d)
    }

    /// Q9: Anyone can manage their own Time off; anyone who can edit folders can manage any teammate's Time off.
    static func canManageTimeOff(teamIsActive: Bool, canEditFolders: Bool, targetUserId: Int, viewerId: Int?) -> Bool {
        guard teamIsActive else { return false }
        if let viewerId, targetUserId == viewerId { return true }
        return canEditFolders
    }

    static func timeOffForUser(_ list: [TeamTimeOff], userId: Int) -> TeamTimeOff? {
        let matches = list.filter { $0.userId == userId }
        if let active = matches.first(where: \.active) { return active }
        return matches.sorted { $0.starts < $1.starts }.first
    }

    static func timeOffBadgeText(_ entry: TeamTimeOff, locale: Locale = .current) -> String {
        if entry.active {
            if let ends = entry.ends {
                return String(format: NBLocalization.text("On Time off until %@"), formatISODate(ends, locale: locale))
            }
            return NBLocalization.text("On Time off (until back)")
        }
        if let ends = entry.ends {
            return String(format: NBLocalization.text("Time off %1$@ – %2$@"),
                          formatISODate(entry.starts, locale: locale), formatISODate(ends, locale: locale))
        }
        return String(format: NBLocalization.text("Time off from %@"), formatISODate(entry.starts, locale: locale))
    }

    static func parseHandoffMessage(_ message: String) -> TeamHandoffRealtimeEvent? {
        guard message.hasPrefix("team:handoff:") else { return nil }
        let rest = String(message.dropFirst("team:handoff:".count))
        guard let sep = rest.firstIndex(of: ":"),
              let folderId = Int(rest[..<sep]) else { return nil }
        let jsonStr = String(rest[rest.index(after: sep)...])
        guard let data = jsonStr.data(using: .utf8),
              let dict = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return nil }
        if (dict["deleted"] as? NSNumber)?.boolValue == true {
            let noteId = TeamReadStatus.intValue(dict["note_id"])
            let latest = TeamHandoffNote(json: dict["latest"])
            return .deleted(folderId: folderId, noteId: noteId, latest: latest)
        }
        guard let note = TeamHandoffNote(json: dict) else { return nil }
        return .updated(folderId: folderId, note: note)
    }

    static func isHandoffVisible(_ note: TeamHandoffNote, now: Int = Int(Date().timeIntervalSince1970)) -> Bool {
        if (now - note.createdAt) <= handoffVisibleSeconds { return true }
        if let until = note.forUntil, until > now { return true }
        return false
    }

    static func isHandoffPinned(_ note: TeamHandoffNote, now: Int = Int(Date().timeIntervalSince1970)) -> Bool {
        guard let until = note.forUntil else { return false }
        return until > now
    }

    static func shiftEndPrompt(onDuty: [Int]?, nextChange: Int?, nextOnDuty: [Int]?, viewerId: Int?,
                               now: Int = Int(Date().timeIntervalSince1970), latestHandoff: TeamHandoffNote?) -> TeamShiftEndPrompt? {
        guard let viewerId, let onDuty, onDuty.contains(viewerId), let nextChange else { return nil }
        let left = nextChange - now
        guard left > 0 && left <= shiftEndPromptSeconds else { return nil }
        if let latest = latestHandoff, latest.authorId == viewerId, (now - latest.createdAt) < recentHandoffGraceSeconds {
            return nil
        }
        return TeamShiftEndPrompt(minutesLeft: max(1, Int(ceil(Double(left) / 60.0))), nextOnDuty: nextOnDuty ?? [])
    }

    static func noticeCopy(kind: String, actorName: String?, text: String?, extra: [String: Any], hasStory: Bool) -> TeamScheduleNoticeCopy? {
        let folderTitle = extra["folder_title"] as? String ?? ""
        switch kind {
        case "cover_started":
            let offName = (extra["off_username"] as? String) ?? actorName ?? NBLocalization.text("A teammate")
            let rawFolders = (extra["folders"] as? [Any] ?? []).compactMap { item -> String? in
                if let s = item as? String { return s }
                return (item as? [String: Any])?["title"] as? String
            }
            let folders = rawFolders.isEmpty ? folderTitle : TeamReadStatus.listNames(rawFolders)
            let body = folders.isEmpty
                ? String(format: NBLocalization.text("%@ is on Time off and you're covering."), offName)
                : String(format: NBLocalization.text("You're covering %1$@ while %2$@ is on Time off."), folders, offName)
            return TeamScheduleNoticeCopy(
                title: String(format: NBLocalization.text("Covering for %@"), offName),
                body: body,
                actionLabel: NBLocalization.text("Open")
            )
        case "cover_ended":
            let backName = (extra["off_username"] as? String) ?? actorName ?? NBLocalization.text("Your teammate")
            return TeamScheduleNoticeCopy(
                title: String(format: NBLocalization.text("%@ is back from Time off"), backName),
                body: NBLocalization.text("Your Time off cover has ended."),
                actionLabel: NBLocalization.text("Open")
            )
        case "your_turn":
            let title = folderTitle.isEmpty
                ? NBLocalization.text("Your turn on duty")
                : String(format: NBLocalization.text("Your turn on %@"), folderTitle)
            return TeamScheduleNoticeCopy(
                title: title,
                body: (text?.isEmpty == false ? text! : NBLocalization.text("You're on duty for this rotation now.")),
                actionLabel: NBLocalization.text("Open folder")
            )
        case "handoff":
            let author = actorName ?? NBLocalization.text("A teammate")
            let title = folderTitle.isEmpty
                ? String(format: NBLocalization.text("%@ left a handoff note"), author)
                : String(format: NBLocalization.text("%1$@ left a handoff note in %2$@"), author, folderTitle)
            return TeamScheduleNoticeCopy(title: title, body: text ?? "", actionLabel: NBLocalization.text("Open folder"))
        case "escalation":
            let count = TeamReadStatus.intValue(extra["count"]) ?? 1
            let minutes = TeamReadStatus.intValue(extra["minutes"]) ?? 15
            let title = folderTitle.isEmpty
                ? NBLocalization.text("Unread story escalated")
                : String(format: NBLocalization.text("Unread in %@"), folderTitle)
            let body = count == 1
                ? String(format: NBLocalization.text("1 story went unread for %d minutes."), minutes)
                : String(format: NBLocalization.text("%1$d stories went unread for %2$d minutes."), count, minutes)
            return TeamScheduleNoticeCopy(
                title: title,
                body: body,
                actionLabel: hasStory ? NBLocalization.text("Open story") : NBLocalization.text("Open folder")
            )
        case "unread_folder":
            let days = TeamReadStatus.intValue(extra["days"]) ?? 1
            let title = folderTitle.isEmpty
                ? NBLocalization.text("Team folder has gone unread")
                : String(format: NBLocalization.text("%@ has gone unread"), folderTitle)
            let body = days == 1
                ? NBLocalization.text("No one has read it in 1 day.")
                : String(format: NBLocalization.text("No one has read it in %d days."), days)
            return TeamScheduleNoticeCopy(title: title, body: body, actionLabel: NBLocalization.text("Open folder"))
        default:
            return nil
        }
    }

    static func formatDuration(_ seconds: Int?) -> String? {
        guard let seconds else { return nil }
        let s = max(0, seconds)
        if s < 60 { return NBLocalization.text("< 1m") }
        let mins = Int((Double(s) / 60.0).rounded())
        if mins < 60 { return String(format: NBLocalization.text("%dm"), mins) }
        let hours = mins / 60
        let remMins = mins % 60
        if hours < 24 {
            return remMins > 0
                ? String(format: NBLocalization.text("%1$dh %2$dm"), hours, remMins)
                : String(format: NBLocalization.text("%dh"), hours)
        }
        let days = hours / 24
        let remHours = hours % 24
        return remHours > 0
            ? String(format: NBLocalization.text("%1$dd %2$dh"), days, remHours)
            : String(format: NBLocalization.text("%dd"), days)
    }

    static func trendBars(_ weeks: [TeamTrendWeek], locale: Locale = .current) -> [TeamTrendBar] {
        let maxMedian = weeks.compactMap(\.summary.medianSeconds).max() ?? 0
        return weeks.map { week in
            let med = week.summary.medianSeconds
            let frac: Double
            if let med, maxMedian > 0 {
                frac = max(0.08, Double(med) / Double(maxMedian))
            } else {
                frac = 0
            }
            return TeamTrendBar(
                start: week.start,
                end: week.end,
                label: formatISODate(week.start, locale: locale),
                medianSeconds: med,
                medianText: formatDuration(med) ?? NBLocalization.text("—"),
                heightFraction: frac,
                storiesIn: week.summary.storiesIn,
                storiesRead: week.summary.read,
                slow: (med ?? 0) > 8 * 3600
            )
        }
    }
}

// MARK: - Server Actions

@MainActor enum TeamScheduleActions {
    static func saveSchedule(teamId: Int, folderId: Int?, schedule: TeamSchedule,
                             completion: @escaping (TeamSchedule?, String?) -> Void) {
        var params: [String: Any] = [
            "team_id": teamId,
            "kind": schedule.kind,
            "timezone": schedule.timezone,
        ]
        if let folderId { params["folder_id"] = folderId }
        if schedule.kind == "timetable" {
            let dicts = schedule.shifts.map(\.jsonDictionary)
            if let data = try? JSONSerialization.data(withJSONObject: dicts),
               let json = String(data: data, encoding: .utf8) {
                params["shifts"] = json
            }
        } else {
            params["turn_days"] = schedule.turnDays
            params["turn_minute"] = schedule.turnMinute
            if let anchor = schedule.turnAnchor { params["turn_anchor"] = anchor }
            if let data = try? JSONSerialization.data(withJSONObject: schedule.turnOrder),
               let json = String(data: data, encoding: .utf8) {
                params["turn_order"] = json
            }
            params["per_turn"] = schedule.perTurn
        }
        TeamStoryActions.request(path: "/team/schedules/save", parameters: params, post: true) { dict, err in
            if let err { completion(nil, err); return }
            completion(TeamSchedule(json: dict?["schedule"]), nil)
        }
    }

    static func deleteSchedule(teamId: Int, folderId: Int?, completion: @escaping (String?) -> Void) {
        var params: [String: Any] = ["team_id": teamId]
        if let folderId { params["folder_id"] = folderId }
        TeamStoryActions.request(path: "/team/schedules/delete", parameters: params, post: true) { _, err in
            completion(err)
        }
    }

    static func handOnRotation(teamId: Int, folderId: Int?, toUserId: Int? = nil,
                               completion: @escaping (TeamSchedule?, String?) -> Void) {
        var params: [String: Any] = ["team_id": teamId]
        if let folderId { params["folder_id"] = folderId }
        if let toUserId { params["to_user_id"] = toUserId }
        TeamStoryActions.request(path: "/team/schedules/turn", parameters: params, post: true) { dict, err in
            if let err { completion(nil, err); return }
            completion(TeamSchedule(json: dict?["schedule"]), nil)
        }
    }

    static func saveTimeOff(teamId: Int, userId: Int, starts: String, ends: String?, covers: [Int: Int],
                            timeOffId: Int? = nil, completion: @escaping (TeamTimeOff?, String?) -> Void) {
        var params: [String: Any] = [
            "team_id": teamId,
            "user_id": userId,
            "starts": starts,
            "ends": ends ?? "",
        ]
        if let timeOffId { params["time_off_id"] = timeOffId }
        var coverDict: [String: Any] = [:]
        for (fid, cid) in covers { coverDict[String(fid)] = cid }
        if let data = try? JSONSerialization.data(withJSONObject: coverDict),
           let json = String(data: data, encoding: .utf8) {
            params["covers"] = json
        }
        TeamStoryActions.request(path: "/team/time_off/save", parameters: params, post: true) { dict, err in
            if let err { completion(nil, err); return }
            completion(TeamTimeOff(json: dict?["time_off"]), nil)
        }
    }

    static func endTimeOff(teamId: Int, userId: Int, timeOffId: Int?, completion: @escaping (String?) -> Void) {
        var params: [String: Any] = ["team_id": teamId, "user_id": userId]
        if let timeOffId { params["time_off_id"] = timeOffId }
        TeamStoryActions.request(path: "/team/time_off/end", parameters: params, post: true) { _, err in
            completion(err)
        }
    }

    static func addHandoff(teamId: Int, folderId: Int, text: String,
                           completion: @escaping (TeamHandoffNote?, String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/handoffs/add",
            parameters: ["team_id": teamId, "folder_id": folderId, "text": text],
            post: true
        ) { dict, err in
            if let err { completion(nil, err); return }
            let note = TeamHandoffNote(json: dict?["note"])
            if let note {
                TeamFeedList.shared.updateHandoff(folderId: folderId, note: note)
            }
            completion(note, nil)
        }
    }

    static func fetchHandoffs(teamId: Int, folderId: Int, page: Int = 1,
                              completion: @escaping ([TeamHandoffNote], Bool, String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/handoffs",
            parameters: ["team_id": teamId, "folder_id": folderId, "page": page],
            post: false
        ) { dict, err in
            if let err { completion([], false, err); return }
            let notes = (dict?["notes"] as? [Any] ?? []).compactMap(TeamHandoffNote.init(json:))
            let hasMore = (dict?["has_more"] as? NSNumber)?.boolValue == true
            completion(notes, hasMore, nil)
        }
    }

    static func deleteHandoff(teamId: Int, noteId: Int, completion: @escaping (String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/handoffs/delete",
            parameters: ["team_id": teamId, "note_id": noteId],
            post: true
        ) { dict, err in
            if let err { completion(err); return }
            if let fid = TeamReadStatus.intValue(dict?["folder_id"]) {
                TeamFeedList.shared.updateHandoff(folderId: fid, note: TeamHandoffNote(json: dict?["latest"]))
            }
            completion(nil)
        }
    }

    static func fetchCoverageTrend(teamId: Int, folderId: Int,
                                   completion: @escaping ([TeamTrendWeek], String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/coverage/trend",
            parameters: ["team_id": teamId, "folder_id": folderId],
            post: false
        ) { dict, err in
            if let err { completion([], err); return }
            let weeks = (dict?["weeks"] as? [Any] ?? []).compactMap(TeamTrendWeek.init(json:))
            completion(weeks, nil)
        }
    }

    static func saveScheduleNoticeChoices(_ choices: TeamScheduleNoticeChoices,
                                          completion: @escaping (TeamScheduleNoticeChoices?, String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/notices/schedule_choices",
            parameters: [
                "phone": choices.phone ? 1 : 0,
                "browser": choices.browser ? 1 : 0,
                "email": choices.email ? 1 : 0,
            ],
            post: true
        ) { dict, err in
            if let err { completion(nil, err); return }
            completion(TeamScheduleNoticeChoices(json: dict?["schedule_choices"]), nil)
        }
    }

    static func saveCoverageReport(teamId: Int, on: Bool, completion: @escaping (Bool?, String?) -> Void) {
        TeamStoryActions.request(
            path: "/team/coverage/report",
            parameters: ["team_id": teamId, "on": on ? 1 : 0],
            post: true
        ) { dict, err in
            if let err { completion(nil, err); return }
            let saved = (dict?["coverage_report"] as? NSNumber)?.boolValue ?? on
            completion(saved, nil)
        }
    }

    static func presentHandoffSheet(teamId: Int, folderId: Int, folderTitle: String) {
        let root = TeamHandoffSheetView(teamId: teamId, folderId: folderId, folderTitle: folderTitle)
        let host = UIHostingController(rootView: root)
        host.modalPresentationStyle = .formSheet
        guard let presenter = TeamMarkRead.topPresenter() else { return }
        presenter.present(host, animated: true)
    }
}
