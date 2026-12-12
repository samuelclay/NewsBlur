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
                if (parameters as? [String: String])?["index"] == "2" {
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

    func test_continuous_narration_activates_the_audio_session_once_across_segments() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        var activations = 0
        let queue = NarrationQueue()
        let player = ListenPlayer(player: queue) { _ in
            activations += 1
        }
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
        func waitUntil(_ description: String, _ condition: @escaping () -> Bool) throws {
            let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in condition() }, object: nil)
            let result = XCTWaiter.wait(for: [ready], timeout: SimulatorTestTiming.realWorkTimeout)
            guard result == .completed else {
                let message = "\(description). Segment \(player.segmentIndex), status \(player.status)"
                throw NSError(domain: "ListenPlayerTests", code: 1, userInfo: [NSLocalizedDescriptionKey: message])
            }
        }
        try waitUntil("The first segment should start with the second queued behind it") {
            queue.playbackRequests > 0 && queue.items().count == 2
        }
        try queue.finishCurrentItem()
        try waitUntil("The queued segment should play and request the third segment") {
            player.segmentIndex == 1 && server.deliverLastSegment != nil
        }
        try queue.finishCurrentItem()
        try waitUntil("Listen should buffer while the third segment downloads") {
            player.segmentIndex == 2 && player.status == .buffering
        }

        let deliverLastSegment = try XCTUnwrap(server.deliverLastSegment)
        let requestsBeforeLastClip = queue.playbackRequests
        deliverLastSegment()
        server.deliverLastSegment = nil
        try waitUntil("Listen should start the late-arriving clip") { queue.playbackRequests > requestsBeforeLastClip }
        XCTAssertEqual(activations, 1, "Queued and late-arriving paragraphs must leave the active mixer alone")

        player.pause()
        player.play()
        XCTAssertEqual(activations, 2, "Resuming after a pause must reacquire the audio session")
    }

    /// Half a second of a 220 Hz tone peaking near 0.05, as a 16 kbps mono MP3.
    private static let quietToneMP3 =
        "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" +
        "VxwTUmJupnZnGATmdBVRngkmNw4YSP/7EMQ/gkSEGwYO/2AAdgLk9Y7gBgKom6rud21+n9wxfL4xAjMwJtofMG4DVTG+oCNYybDI" +
        "yDARKxPNs1H/7P//sVoocAboCamMUVmrIXg5DE38jdJYzM30+n3/pmANwcX7BzenOIRm//sSxEgDxKwZBA5/gACGA2DBz/AAAgAF" +
        "vEQ2TAMLxoV1Zg6ZtOMRN+wDyCDyLSAHknEGPZ5rxkhJmRkcdBxR2N0Dbszx8WIGLEITy3ywKvVbnvYaSAPCeTiqgEpeYwHyV5a4" +
        "ubPWnlvr//sQxE6CRFgbBg7/YABsAuU1juAGaPQutezckEoksWUUVJsJdzbYGZHKAVIKILHCwIpAMk71iUqKTKIU4OYWxZRZh927" +
        "TDVMQU1FMy4xMDBVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVX/+xLEWQNFeC8kLPWAiQyLpIXNMGFVVVVVVVVVVVVVVVVVVVVVVVVV" +
        "VVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVX/+xDES4PEMDja" +
        "DDzFCAAANIAAAARVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV" +
        "VVVVVVVVVVVVVVVVVVVVVVVVVQ=="

    /// ListenPlayerTests.swift: on a device, audio taps on queued segments silenced every other paragraph while the
    /// player kept advancing, so a boosted voice must reach the queue as plain files with the boost already in them.
    func test_a_boosted_voice_plays_rendered_files_with_no_audio_tap_in_the_queue() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let queue = NarrationQueue()
        let player = ListenPlayer(player: queue) { _ in }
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

        func waitUntil(_ description: String, _ condition: @escaping () -> Bool) throws {
            let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in condition() }, object: nil)
            let result = XCTWaiter.wait(for: [ready], timeout: SimulatorTestTiming.realWorkTimeout)
            guard result == .completed else {
                let message = "\(description). Segment \(player.segmentIndex), status \(player.status)"
                throw NSError(domain: "ListenPlayerTests", code: 1, userInfo: [NSLocalizedDescriptionKey: message])
            }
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
        try waitUntil("The first segment should start with the second queued behind it") {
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
        try waitUntil("The segments should play unboosted once the balance rests at 100%") {
            let files = queuedFiles()
            return files.count == 2 && files.allSatisfy { ((try? peak(of: $0)) ?? 1) < 0.07 }
        }
        XCTAssertEqual(player.segmentIndex, 0, "Changing the boost must not move the story")
        XCTAssertTrue(queue.items().allSatisfy { $0.audioMix == nil })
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
