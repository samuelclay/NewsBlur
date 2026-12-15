//
//  ListenVoiceBoost.swift
//  NewsBlur
//
//  Created by Claude on 2026-11-02.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import AVFoundation
import CoreAudio

/// ListenVoiceBoost.swift makes Listen's voice louder than 100% when the Music / Voice balance (ListenMusicCard.swift)
/// leans toward the voice. AVPlayer's volume stops at 1, and NewsBlur can't turn another app's music down, so a
/// boosted segment is rendered to a second file: every sample is multiplied by the boost and run through a lookahead
/// limiter (ListenVoiceLimiter), which keeps the louder voice from clipping, and ListenPlayer.swift plays that file.
///
/// The boost used to be an MTAudioProcessingTap on each segment's player item. On a device, taps on two items queued
/// back to back in an AVQueuePlayer silenced every other segment while the player kept advancing, so nothing in the
/// playback queue carries a tap or an audio mix any more.
enum ListenVoiceBoost {
    /// Below this the boost is inaudible, so the downloaded file plays as it is.
    private static let minimumGain: Float = 1.001

    /// How much louder than 100% a voice volume from ListenAudioMix.swift is, or 1 when it isn't boosted.
    static func gain(forVoiceVolume volume: Double) -> Float {
        let gain = Float(volume.isFinite ? volume : 1)
        return gain >= minimumGain ? gain : 1
    }

    private static let renderQueue = DispatchQueue(label: "com.newsblur.listen.voice-boost", qos: .userInitiated)

    /// Renders `source` boosted by `gain` to `destination` off the main thread. The completion runs on the main queue.
    static func render(_ source: URL, gain: Float, to destination: URL,
                       completion: @escaping (Result<URL, Error>) -> Void) {
        renderQueue.async {
            let result = Result { try render(source, gain: gain, to: destination) }
            DispatchQueue.main.async { completion(result) }
        }
    }

    /// Writes `source` to `destination` (a .caf file) with every sample boosted by `gain` and limited. The boosted
    /// file has exactly as many frames as the source, so the segment's place on the timeline doesn't move.
    @discardableResult
    static func render(_ source: URL, gain: Float, to destination: URL) throws -> URL {
        let input = try AVAudioFile(forReading: source)
        let format = input.processingFormat
        let channels = Int(format.channelCount)
        try? FileManager.default.removeItem(at: destination)
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatLinearPCM,
            AVSampleRateKey: format.sampleRate,
            AVNumberOfChannelsKey: channels,
            AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false
        ]
        let output = try AVAudioFile(forWriting: destination, settings: settings, commonFormat: format.commonFormat,
                                     interleaved: format.isInterleaved)
        var limiters = (0..<channels).map { _ in ListenVoiceLimiter(sampleRate: format.sampleRate) }
        let capacity: AVAudioFrameCount = 16384
        guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity), channels > 0,
              buffer.floatChannelData != nil, !format.isInterleaved else {
            throw ListenVoiceBoostError.unsupportedFormat
        }
        // ListenVoiceBoost.swift: the limiter holds each sample back by its lookahead, so the first `latency` frames
        // out are dropped and as many frames of silence are pushed through at the end to flush the last of the voice.
        var framesToDrop = limiters[0].latency
        var framesToFlush = limiters[0].latency

        func process(_ buffer: AVAudioPCMBuffer) throws {
            guard let data = buffer.floatChannelData else { return }
            let frames = Int(buffer.frameLength)
            for channel in 0..<channels {
                limiters[channel].process(UnsafeMutableBufferPointer(start: data[channel], count: frames), gain: gain)
            }
            let dropped = min(framesToDrop, frames)
            framesToDrop -= dropped
            guard dropped < frames else { return }
            if dropped > 0 {
                for channel in 0..<channels {
                    memmove(data[channel], data[channel] + dropped, (frames - dropped) * MemoryLayout<Float>.size)
                }
                buffer.frameLength = AVAudioFrameCount(frames - dropped)
            }
            try output.write(from: buffer)
        }

        while input.framePosition < input.length {
            try input.read(into: buffer, frameCount: capacity)
            guard buffer.frameLength > 0 else { break }
            try process(buffer)
        }
        while framesToFlush > 0, let data = buffer.floatChannelData {
            let frames = min(framesToFlush, Int(capacity))
            for channel in 0..<channels {
                memset(data[channel], 0, frames * MemoryLayout<Float>.size)
            }
            buffer.frameLength = AVAudioFrameCount(frames)
            framesToFlush -= frames
            try process(buffer)
        }
        return destination
    }
}

enum ListenVoiceBoostError: Error {
    case unsupportedFormat
}

/// A lookahead peak limiter for the boosted voice (ListenVoiceBoost.swift). Each boosted sample is held back by the
/// lookahead while the limiter tracks the loudest sample still waiting to play, and the gain eases toward what that
/// sample needs, so a loud syllable is already turned down when it reaches the output instead of being clamped there.
/// The envelope releases slowly after the loudest sample has played, so the gain doesn't pump between syllables, and
/// a final clamp catches anything the easing missed, so no output sample exceeds the ceiling.
struct ListenVoiceLimiter {
    /// The loudest a sample may get after the boost, just under full scale (about -1 dBFS).
    static let ceiling: Float = 0.89
    static let lookahead: Double = 0.005
    static let releaseTime: Double = 0.12

    private var delay: [Float]
    private var position = 0
    /// The levels still waiting to play, kept as a queue of falling levels so its front is always the loudest
    /// (a sliding-window maximum). Fixed-size ring buffers, so processing never allocates.
    private var peakLevels: [Float]
    private var peakTimes: [Int]
    private var peakHead = 0
    private var peakCount = 0
    private var time = 0
    private var envelope: Float = 0
    private var reduction: Float = 1
    /// Gets the gain all but 0.03% of the way to its target within one lookahead.
    private let smoothing: Float
    private let release: Float

    init(sampleRate: Double) {
        let rate = sampleRate > 0 ? sampleRate : 44100
        let length = max(1, Int(rate * Self.lookahead))
        delay = Array(repeating: 0, count: length)
        peakLevels = Array(repeating: 0, count: length + 1)
        peakTimes = Array(repeating: 0, count: length + 1)
        smoothing = Float(exp(-8 / Double(length)))
        release = Float(exp(-1 / (Self.releaseTime * rate)))
    }

    /// The samples the lookahead holds back, so output sample `index + latency` is input sample `index`.
    var latency: Int { delay.count }

    mutating func process(_ samples: UnsafeMutableBufferPointer<Float>, gain: Float) {
        let ceiling = Self.ceiling
        // ListenVoiceBoost.swift: the window is every sample in the delay plus the one arriving, since the sample
        // leaving the delay this step arrived `latency` steps ago.
        let window = peakLevels.count
        for index in samples.indices {
            let boosted = samples[index] * gain
            let level = abs(boosted)
            while peakCount > 0 {
                let back = (peakHead + peakCount - 1) % window
                guard peakLevels[back] <= level else { break }
                peakCount -= 1
            }
            if peakCount > 0, peakTimes[peakHead] <= time - window {
                peakHead = (peakHead + 1) % window
                peakCount -= 1
            }
            let slot = (peakHead + peakCount) % window
            peakLevels[slot] = level
            peakTimes[slot] = time
            peakCount += 1
            time += 1
            envelope = max(peakLevels[peakHead], envelope * release)
            let needed = envelope > ceiling ? ceiling / envelope : 1
            reduction = needed + (reduction - needed) * smoothing
            let delayed = delay[position]
            delay[position] = boosted
            position = position + 1 == delay.count ? 0 : position + 1
            samples[index] = min(ceiling, max(-ceiling, delayed * reduction))
        }
    }
}
