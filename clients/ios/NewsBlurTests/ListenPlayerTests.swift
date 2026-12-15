import AVFoundation
import XCTest

@testable import NewsBlur

/// ListenPlayerTests.swift: which story Listen moves on to when one ends or Next story is tapped
/// (ListenPlayer.swift upNextStories). Every test uses the list order StoriesCollection.m builds from the stories
/// it is given, with intelligence filtering off so each story keeps a place in the list.
final class Test_ListenPlayerUpNext: XCTestCase {
    private func story(_ name: String, read: Bool) -> [String: Any] {
        ["story_hash": hash(name), "story_title": name, "read_status": read ? 1 : 0, "story_feed_id": 1]
    }

    private func hash(_ name: String) -> String {
        "listen-player-tests:\(name)"
    }

    private func collection(_ stories: [[String: Any]], saved: Bool = false, read: Bool = false) -> StoriesCollection {
        let collection = StoriesCollection()
        collection.showHiddenStories = true
        collection.isSavedView = saved
        collection.isReadView = read
        collection.setStories(stories)
        return collection
    }

    private func upNext(after name: String, in collection: StoriesCollection, limit: Int = 10) -> [String] {
        ListenPlayer.upNextStories(after: hash(name), in: collection, limit: limit)
            .compactMap { $0["story_hash"] as? String }
    }

    func test_feeds_and_folders_continue_to_unread_stories_only() {
        let collection = collection([story("a", read: true), story("b", read: false), story("c", read: true),
                                     story("d", read: false), story("e", read: false)])
        XCTAssertEqual(upNext(after: "b", in: collection), [hash("d"), hash("e")])
    }

    func test_saved_stories_follow_the_list_order_although_every_story_is_read() {
        // ListenPlayerTests.swift: Saved Stories sorted oldest first with everything read must still advance.
        let collection = collection([story("a", read: true), story("b", read: true), story("c", read: true),
                                     story("d", read: true)], saved: true)
        XCTAssertEqual(upNext(after: "b", in: collection), [hash("c"), hash("d")])
    }

    func test_read_stories_follow_the_list_order() {
        let collection = collection([story("a", read: true), story("b", read: true), story("c", read: true)], read: true)
        XCTAssertEqual(upNext(after: "a", in: collection), [hash("b"), hash("c")])
    }

    func test_nothing_before_the_current_story_is_played() {
        let unreadBefore = collection([story("a", read: false), story("b", read: false), story("c", read: true)])
        XCTAssertEqual(upNext(after: "b", in: unreadBefore), [])
        let savedLast = collection([story("a", read: true), story("b", read: true)], saved: true)
        XCTAssertEqual(upNext(after: "b", in: savedLast), [])
    }

    func test_limit_caps_the_list_and_a_missing_story_has_no_next() {
        let collection = collection([story("a", read: true), story("b", read: true), story("c", read: true),
                                     story("d", read: true)], saved: true)
        XCTAssertEqual(upNext(after: "a", in: collection, limit: 2), [hash("b"), hash("c")])
        XCTAssertEqual(upNext(after: "a", in: collection, limit: 0), [])
        XCTAssertEqual(upNext(after: "not-loaded", in: collection), [])
    }
}

final class Test_ListenNarratorHandoff: XCTestCase {
    // ListenPlayerTests.swift: resolve the narrator from the actual manifest request, without downloading speech.
    private final class Server: AFHTTPSessionManager {
        var segmentFile: URL?
        var cappedTier: String?
        var deliverLastSegment: (() -> Void)?

        override func post(_ url: String, parameters: Any?, progress: ((Progress) -> Void)?,
                           success: ((URLSessionDataTask, Any?) -> Void)?,
                           failure: ((URLSessionDataTask?, Error) -> Void)?) -> URLSessionDataTask? {
            let task = URLSession.shared.dataTask(with: URL(string: url)!)
            var reply: [String: Any] = ["code": 1, "playback_state": [:]]
            if url.hasSuffix("/listen/manifest") {
                let choices = (parameters as? [String: String])?["voice_choices"] ?? "{}"
                let voices = (try? JSONDecoder().decode([String: String].self, from: Data(choices.utf8))) ?? [:]
                reply["manifest_id"] = "test"
                if segmentFile != nil {
                    reply["segments"] = (0..<3).map { ["index": $0, "duration": 2] }
                }
                reply["voice"] = ["voice_id": voices["en"] ?? "default"]
            }
            if url.hasSuffix("/listen/segment"), let segmentFile {
                reply["url"] = segmentFile.absoluteString
                if let cappedTier, (parameters as? [String: String])?["index"] == "1" {
                    reply = ["code": -1, "reason": "cap_reached",
                             "message": "Listening resets on January 1.",
                             "audio_url": "/listen/stream/cap-notice.mp3",
                             "usage": ["tier": cappedTier, "is_archive_tier": true, "seconds_remaining": 0]]
                } else if (parameters as? [String: String])?["index"] == "2" {
                    deliverLastSegment = { success?(task, reply) }
                    return task
                }
            }
            success?(task, reply)
            return task
        }

        override func get(_ url: String, parameters: Any?, progress: ((Progress) -> Void)?,
                          success: ((URLSessionDataTask, Any?) -> Void)?,
                          failure: ((URLSessionDataTask?, Error) -> Void)?) -> URLSessionDataTask? {
            let task = URLSession.shared.dataTask(with: URL(string: url)!)
            DispatchQueue.main.async { success?(task, ["playback_state": [:]]) }
            return task
        }
    }

    // ListenPlayerTests.swift controls when the queue advances so a headless runner needs no audio output.
    private final class NarrationQueue: AVQueuePlayer {
        private(set) var playbackRequests = 0

        override func playImmediately(atRate rate: Float) {
            playbackRequests += 1
        }

        func finishCurrentItem() throws {
            let item = try XCTUnwrap(currentItem)
            advanceToNextItem()
            NotificationCenter.default.post(name: AVPlayerItem.didPlayToEndTimeNotification, object: item)
        }
    }

    private func waitUntil(_ player: ListenPlayer, _ description: String, _ condition: @escaping () -> Bool) throws {
        let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in condition() }, object: nil)
        let result = XCTWaiter.wait(for: [ready], timeout: SimulatorTestTiming.realWorkTimeout)
        guard result == .completed else {
            let message = "\(description). Segment \(player.segmentIndex), status \(player.status)"
            throw NSError(domain: "ListenPlayerTests", code: 1, userInfo: [NSLocalizedDescriptionKey: message])
        }
    }

    func test_continuous_narration_activates_the_audio_session_once_across_segments() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        var activations = 0
        let queue = NarrationQueue()
        let player = ListenPlayer(player: queue, activateSession: { _ in
            activations += 1
        })
        let server = Server()
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".wav")
        let format = try XCTUnwrap(AVAudioFormat(standardFormatWithSampleRate: 44100, channels: 1))
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 88200))
        buffer.frameLength = buffer.frameCapacity
        try AVAudioFile(forWriting: url, settings: format.settings).write(from: buffer)
        server.segmentFile = url
        let oldManager = app.networkManager
        app.networkManager = server
        let key = ListenAudioMix.playOverOtherAudioKey
        let oldMix = UserDefaults.standard.object(forKey: key)
        ListenAudioMix.playsOverOtherAudio = true
        defer {
            player.stop(saving: false)
            app.networkManager = oldManager
            UserDefaults.standard.set(oldMix, forKey: key)
            try? FileManager.default.removeItem(at: url)
        }

        player.start(story: ["story_hash": "1:listen-session", "story_feed_id": 1])
        try waitUntil(player, "The first segment should start with the second queued behind it") {
            queue.playbackRequests > 0 && queue.items().count == 2
        }
        let requestsBeforeAdvance = queue.playbackRequests
        try queue.finishCurrentItem()
        try waitUntil(player, "The queued segment should play and request the third segment") {
            player.segmentIndex == 1 && server.deliverLastSegment != nil
        }
        XCTAssertGreaterThan(queue.playbackRequests, requestsBeforeAdvance,
                             "A queue that advances paused must resume the next paragraph")
        try queue.finishCurrentItem()
        try waitUntil(player, "Listen should buffer while the third segment downloads") {
            player.segmentIndex == 2 && player.status == .buffering
        }

        let deliverLastSegment = try XCTUnwrap(server.deliverLastSegment)
        let requestsBeforeLastClip = queue.playbackRequests
        deliverLastSegment()
        server.deliverLastSegment = nil
        try waitUntil(player, "Listen should start the late-arriving clip") { queue.playbackRequests > requestsBeforeLastClip }
        XCTAssertEqual(activations, 1, "Queued and late-arriving paragraphs must leave the active mixer alone")

        player.pause()
        player.play()
        XCTAssertEqual(activations, 2, "Resuming after a pause must reacquire the audio session")
    }

    /// A quiet 220 Hz tone encoded as mono MP3, like the files delivered by Listen.
    private static let quietToneMP3 =
        "//MgxAAIaE5kAM5eISzZactuBRwM2Ylh8UAphMAcZxsZ1qNXs79+8AAAAAA8PHoBtyW0AP/zIsQFCLgesbgL3gMiFZuDOKUFCgoK" +
        "CgkFBQUFCgoKCgkFBQUFCgoKCisAYDgCUxp2VbgI//MgxAoIQDpcZubYIhs0TjzghlDaWtGITH3f+n////////4dAAEwHHw4kA38" +
        "QFmjUYGi2P/zIMQQCBg2clgW0gYkPo0AjnOFP/f693r/y70dagABPwBxuGCgUMohGWVgGVndylIFm9f/8yDEFgdwNnZYHswGR/+i" +
        "T//R3lIcAfUjDxpHmwyBqA0DgBkj6P4/lT66AIIQRAjIFO31//MixB8FYDZwYVsAAgu6tFHYsmubok47L8s05975nD8QKL/gcYKf" +
        "4od3/8hzmJ//gQaLi5H/8yDEMRAJwnyzmygAm///chFOLow7/+XpCwAJ1RGIGm+FJCwkySxeC53RwdANEC/HAmGv//MgxBcOWXqI" +
        "AZI4AOIo0F4jf5UaERsV/9SxIePIDX//Hh9zSiOaO/8oDwSAQTMqTEFNRf/zIMQEAAADSAHAAAAzLjEwMKqqqqqqqqqqqqqqqqqq" +
        "qqqqqqqqqqqqqqqqqqqqqqqqqqo="

    /// ListenPlayerTests.swift: on a device, audio taps on queued segments silenced every other paragraph while the
    /// player kept advancing, so a boosted voice must reach the queue as plain files with the boost already in them.
    func test_a_boosted_voice_plays_rendered_files_with_no_audio_tap_in_the_queue() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let queue = NarrationQueue()
        let player = ListenPlayer(player: queue, activateSession: { _ in })
        let server = Server()
        // ListenPlayerTests.swift: segments arrive as MP3, so the boost is rendered from a real one.
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp3")
        try XCTUnwrap(Data(base64Encoded: Self.quietToneMP3)).write(to: url)
        server.segmentFile = url
        let oldManager = app.networkManager
        app.networkManager = server
        let defaults = UserDefaults.standard
        let oldMix = defaults.object(forKey: ListenAudioMix.playOverOtherAudioKey)
        let oldVolume = defaults.object(forKey: ListenAudioMix.voiceVolumeKey)
        ListenAudioMix.playsOverOtherAudio = true
        ListenAudioMix.voiceVolume = 4
        defer {
            player.stop(saving: false)
            app.networkManager = oldManager
            defaults.set(oldMix, forKey: ListenAudioMix.playOverOtherAudioKey)
            defaults.set(oldVolume, forKey: ListenAudioMix.voiceVolumeKey)
            try? FileManager.default.removeItem(at: url)
        }

        func queuedFiles() -> [URL] {
            queue.items().compactMap { ($0.asset as? AVURLAsset)?.url }
        }
        func peak(of file: URL) throws -> Float {
            let audio = try AVAudioFile(forReading: file)
            let samples = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: audio.processingFormat,
                                                         frameCapacity: AVAudioFrameCount(audio.length)))
            try audio.read(into: samples)
            let channel = try XCTUnwrap(samples.floatChannelData)[0]
            return UnsafeBufferPointer(start: channel, count: Int(samples.frameLength)).map(abs).max() ?? 0
        }

        player.start(story: ["story_hash": "1:listen-boost", "story_feed_id": 1])
        try waitUntil(player, "The first segment should start with the second queued behind it") {
            queue.playbackRequests > 0 && queue.items().count == 2
        }
        if ListenAudioMix.isAvailable {
            for file in queuedFiles() {
                XCTAssertEqual(try peak(of: file), 0.19, accuracy: 0.03, "The voice at 400% plays four times as loud")
            }
        }
        XCTAssertTrue(queue.items().allSatisfy { $0.audioMix == nil }, "No queued segment may carry an audio tap")

        // ListenPlayerTests.swift: back at 100%, the segment playing is swapped for the download itself.
        ListenAudioMix.voiceVolume = 1
        try waitUntil(player, "The segments should play unboosted once the balance rests at 100%") {
            let files = queuedFiles()
            return files.count == 2 && files.allSatisfy { ((try? peak(of: $0)) ?? 1) < 0.07 }
        }
        XCTAssertEqual(player.segmentIndex, 0, "Changing the boost must not move the story")
        XCTAssertTrue(queue.items().allSatisfy { $0.audioMix == nil })

        let requests = queue.playbackRequests
        try queue.finishCurrentItem()
        player.pause()
        try waitUntil(player, "The queued paragraph should become current while paused") { player.segmentIndex == 1 }
        XCTAssertEqual(queue.playbackRequests, requests, "A pause at the paragraph boundary must be respected")
    }

    func test_archive_cap_waits_for_the_playing_paragraph_then_offers_extra() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let queue = NarrationQueue()
        var notices: [ListenPlaybackError] = []
        let player = ListenPlayer(player: queue, limitNotice: { if let error = $0 { notices.append(error) } },
                                  activateSession: { _ in })
        let server = Server()
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp3")
        try XCTUnwrap(Data(base64Encoded: Self.quietToneMP3)).write(to: url)
        server.segmentFile = url
        server.cappedTier = "archive"
        let oldManager = app.networkManager
        app.networkManager = server
        defer {
            player.stop(saving: false)
            app.networkManager = oldManager
            try? FileManager.default.removeItem(at: url)
        }

        player.start(story: ["story_hash": "1:listen-cap", "story_feed_id": 1])
        try waitUntil(player, "The next segment should hit the cap during playback") {
            player.usage?.secondsRemaining == 0 && queue.playbackRequests > 0
        }
        XCTAssertTrue(player.wantsToPlay)
        XCTAssertNil(player.playbackError)
        XCTAssertTrue(notices.isEmpty)
        try queue.finishCurrentItem()
        try waitUntil(player, "Playback should stop at the denied paragraph") { player.status == .failed }
        let error = try XCTUnwrap(player.playbackError)
        XCTAssertEqual(error.upgrade, .archiveExtra)
        XCTAssertEqual(error.audioURL?.absoluteString, ListenAPI.shared.baseURL + "/listen/stream/cap-notice.mp3")
        XCTAssertEqual(notices, [error])
        XCTAssertFalse(error.retryable)
        XCTAssertEqual(player.segmentIndex, 1)

        // The new denial takes precedence over the last known tier after an upgrade.
        server.cappedTier = "archive_extra"
        player.play()
        XCTAssertEqual(notices.map(\.upgrade), [.archiveExtra, .pro])
        server.cappedTier = "pro"
        player.play()
        XCTAssertEqual(notices.map(\.upgrade), [.archiveExtra, .pro, .none])
    }

    func test_limit_notice_plays_server_audio_releases_session_and_stays_silent_without_audio() throws {
        // ListenPlayerTests.swift: cap notices play ElevenLabs audio from audio_url, clean up on end, and
        // never fall back to system speech when audio_url is absent or fails to download.
        final class RecordingPlayer: AVPlayer {
            var playCount = 0
            var pauseCount = 0
            override func play() { playCount += 1 }
            override func pause() { pauseCount += 1 }
        }

        let defaults = UserDefaults.standard
        let oldMix = defaults.object(forKey: ListenAudioMix.playOverOtherAudioKey)
        let oldVolume = defaults.object(forKey: ListenAudioMix.voiceVolumeKey)
        ListenAudioMix.playsOverOtherAudio = false
        ListenAudioMix.voiceVolume = 1

        let audioCopy = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp3")
        try XCTUnwrap(Data(base64Encoded: Self.quietToneMP3)).write(to: audioCopy)

        var requestedURLs: [URL] = []
        var createdPlayers: [RecordingPlayer] = []
        var activations = 0
        var releases = 0
        var shouldFailDownload = false

        let notice = ListenLimitNotice(
            downloadAudio: { url, _, completion in
                requestedURLs.append(url)
                if shouldFailDownload {
                    completion(.failure(ListenAudioDownloadError.empty))
                } else {
                    completion(.success(audioCopy))
                }
                return nil
            },
            makePlayer: { item in
                let recorder = RecordingPlayer(playerItem: item)
                createdPlayers.append(recorder)
                return recorder
            },
            activateSession: { activations += 1 },
            releaseSession: { releases += 1 }
        )
        defer {
            notice.update(nil)
            defaults.set(oldMix, forKey: ListenAudioMix.playOverOtherAudioKey)
            defaults.set(oldVolume, forKey: ListenAudioMix.voiceVolumeKey)
            try? FileManager.default.removeItem(at: audioCopy)
        }

        let noticeURL = try XCTUnwrap(URL(string: "https://www.newsblur.com/listen/stream/cap-notice.mp3"))
        notice.update(ListenPlaybackError(message: "Limit reached.", upgrade: .archiveExtra,
                                          retryable: false, audioURL: noticeURL))
        XCTAssertEqual(requestedURLs, [noticeURL])
        XCTAssertTrue(ListenLimitNotice.isPlayingAudio)
        XCTAssertEqual(activations, 1)
        XCTAssertEqual(releases, 0)
        XCTAssertEqual(createdPlayers.count, 1)
        XCTAssertEqual(createdPlayers[0].playCount, 1)

        // Ending the item releases the audio session and deletes the temp MP3.
        let item = try XCTUnwrap(createdPlayers[0].currentItem)
        NotificationCenter.default.post(name: AVPlayerItem.didPlayToEndTimeNotification, object: item)
        XCTAssertFalse(ListenLimitNotice.isPlayingAudio)
        XCTAssertEqual(releases, 1)
        XCTAssertFalse(FileManager.default.fileExists(atPath: audioCopy.path))

        // Failed download stays silent and releases the session without starting a player.
        shouldFailDownload = true
        notice.update(ListenPlaybackError(message: "Limit reached.", upgrade: .archiveExtra,
                                          retryable: false, audioURL: noticeURL))
        XCTAssertFalse(ListenLimitNotice.isPlayingAudio)
        XCTAssertEqual(createdPlayers.count, 1)
        XCTAssertEqual(releases, 2)

        // Missing audio_url stays silent without requesting any download or audio session.
        notice.update(ListenPlaybackError(message: "Limit reached.", upgrade: .archiveExtra,
                                          retryable: false, audioURL: nil))
        XCTAssertFalse(ListenLimitNotice.isPlayingAudio)
        XCTAssertEqual(requestedURLs.count, 2)
        XCTAssertEqual(activations, 1)
        XCTAssertEqual(releases, 2)
    }

    func test_podcast_handoff_continues_the_rotation_and_closing_either_player_restarts_it() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let previousManager = app.networkManager
        let defaults = UserDefaults.standard
        let key = ListenPreferences.rotationsKey
        let previousRotation = defaults.object(forKey: key)
        app.networkManager = Server()
        defaults.set(#"{"en":[{"voice_id":"a"},{"voice_id":"b"},{"voice_id":"c"}]}"#, forKey: key)
        let player = ListenPlayer.shared
        let podcast = ListenMediaPlayer.shared
        let item = ListenMediaItem(storyHash: "1:podcast", mediaURL: "file:///no-podcast.mp3", title: "", feedId: nil)
        defer {
            player.stop(saving: false)
            podcast.stop(saving: false)
            ListenQueue.shared.reset()
            app.networkManager = previousManager
            defaults.set(previousRotation, forKey: key)
        }

        func playStory(_ hash: String) -> String? {
            player.start(story: ["story_hash": hash])
            return player.manifest?.voice?.id
        }

        XCTAssertEqual(playStory("1:first"), "a")
        podcast.start(item)
        XCTAssertEqual(playStory("1:next"), "b")
        player.stop()
        XCTAssertEqual(playStory("1:new"), "a")
        podcast.start(item)
        podcast.stop()
        XCTAssertEqual(playStory("1:again"), "a")
    }
}

/// ListenPlayerTests.swift: the listening allowance reads in the period apps/listen/usage.py sends. Premium Archive
/// and Archive Extra reset at midnight on the 1st of the month, Premium Pro at midnight on Sunday, both in the
/// account's timezone, which `resets_at` carries as its offset.
final class Test_ListenUsageAllowance: XCTestCase {
    private var savedLanguage: Any?
    private var savedTimeZone = NSTimeZone.default

    override func setUp() {
        super.setUp()
        savedLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
        savedTimeZone = NSTimeZone.default
        // A device west of the account, where midnight in New York is still the evening before.
        NSTimeZone.default = TimeZone(identifier: "Pacific/Honolulu")!
    }

    override func tearDown() {
        NSTimeZone.default = savedTimeZone
        UserDefaults.standard.set(savedLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    private func usage(tier: String, period: String, limit: Double, resetsAt: String) -> ListenUsage {
        ListenUsage(json: ["tier": tier, "is_archive_tier": true, "period": period, "seconds_used": 1800,
                           "seconds_limit": limit, "seconds_remaining": limit - 1800, "resets_at": resetsAt])!
    }

    func test_monthlyAllowanceSaysThisMonthAndResetsOnTheFirst() throws {
        let archive = usage(tier: "archive", period: "month", limit: 3600, resetsAt: "2026-12-01T00:00:00-05:00")

        XCTAssertTrue(try XCTUnwrap(archive.allowanceLeftText).hasSuffix(" left this month"))
        XCTAssertTrue(try XCTUnwrap(archive.allowanceOfLimitText).hasSuffix(" of listening left this month"))
        let reset = try XCTUnwrap(archive.resetText)
        XCTAssertTrue(reset.hasPrefix("Resets on "), reset)
        XCTAssertTrue(reset.contains("December"), reset)
    }

    func test_weeklyAllowanceSaysThisWeekAndResetsOnSunday() throws {
        let pro = usage(tier: "pro", period: "week", limit: 36000, resetsAt: "2026-11-29T00:00:00-05:00")

        XCTAssertTrue(try XCTUnwrap(pro.allowanceLeftText).hasSuffix(" left this week"))
        XCTAssertTrue(try XCTUnwrap(pro.allowanceOfLimitText).hasSuffix(" of listening left this week"))
        XCTAssertEqual(pro.resetText, "Resets Sunday")
    }
}
