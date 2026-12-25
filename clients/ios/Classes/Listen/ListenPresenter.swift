//
//  ListenPresenter.swift
//  NewsBlur
//
//  Created by Claude on 2026-10-21.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import AVFoundation
import StoreKit
import SwiftUI
import UIKit

/// ListenPresenter.swift presents Now Playing and voice settings: a page sheet on iPhone, a form sheet on iPad and Mac.
enum ListenPresenter {
    private static weak var nowPlaying: UIViewController?

    static func presentNowPlaying() {
        guard ListenPlayer.shared.isActive || ListenMediaPlayer.shared.isActive else { return }
        if let nowPlaying, nowPlaying.presentingViewController != nil { return }
        let controller = ListenHostingController(rootView: AnyView(
            NavigationStack {
                ListenNowPlayingRoot()
            }
        ))
        nowPlaying = controller
        present(controller)
    }

    /// Voice settings on their own, from Preferences.
    static func presentVoiceSettings(from presenter: UIViewController?) {
        let controller = ListenHostingController(rootView: AnyView(
            NavigationStack {
                ListenVoiceSettingsView(showsDoneButton: true)
            }
        ))
        present(controller, from: presenter)
    }

    static func dismissNowPlaying(completion: (() -> Void)? = nil) {
        guard let nowPlaying, nowPlaying.presentingViewController != nil else {
            completion?()
            return
        }
        nowPlaying.dismiss(animated: true, completion: completion)
    }

    /// Dismisses Listen sheets first so the premium screen isn't stacked under them (NewsBlurAppDelegate.m).
    static func showUpgrade(_ upgrade: ListenPlaybackError.Upgrade) {
        guard let appDelegate = NewsBlurAppDelegate.shared() else { return }
        dismissNowPlaying {
            switch upgrade {
            case .archive: appDelegate.showPremiumDialogForArchive()
            case .archiveExtra: appDelegate.showPremiumDialogForArchiveExtra()
            case .pro: appDelegate.showPremiumDialogForPro()
            case .none: break
            }
        }
    }

    private static func present(_ controller: UIViewController, from presenter: UIViewController? = nil) {
        guard let appDelegate = NewsBlurAppDelegate.shared() else { return }
        controller.overrideUserInterfaceStyle = ListenColors.interfaceStyle
        if appDelegate.isPhone {
            controller.modalPresentationStyle = .pageSheet
            if let sheet = controller.sheetPresentationController {
                sheet.detents = [.large()]
                sheet.prefersGrabberVisible = true
                sheet.preferredCornerRadius = nil
            }
        } else {
            controller.modalPresentationStyle = .formSheet
            controller.preferredContentSize = CGSize(width: 460, height: 720)
        }
        var top: UIViewController? = presenter ?? appDelegate.splitViewController
        while let presented = top?.presentedViewController, !presented.isBeingDismissed {
            top = presented
        }
        top?.present(controller, animated: true)
    }
}

/// ListenPresenter.swift plays the server's free ElevenLabs spoken cap notice in the reader's voice and
/// presents the localized reset and upgrade alert. When the screen is locked the voice still plays while
/// the alert waits for the listener to return; if audio is missing or fails to load, it stays silent.
final class ListenLimitNotice: NSObject {
    static let shared = ListenLimitNotice()
    /// True while a spoken limit notice is downloading or playing, so ListenPlayer.swift keeps the audio
    /// session active until the notice finishes.
    private(set) static var isPlayingAudio = false

    typealias DownloadAudio = (URL, String, @escaping (Result<URL, Error>) -> Void) -> URLSessionDownloadTask?
    typealias PlayerFactory = (AVPlayerItem) -> AVPlayer

    private let downloadAudio: DownloadAudio
    private let makePlayer: PlayerFactory
    private let activateSession: () -> Void
    private let releaseSession: () -> Void

    private var generation = 0
    private var downloadTask: URLSessionDownloadTask?
    private var player: AVPlayer?
    private var endObserver: NSObjectProtocol?
    private var failObserver: NSObjectProtocol?
    private var itemStatusObservation: NSKeyValueObservation?
    private var tempFiles: [URL] = []
    private var backgroundTask: UIBackgroundTaskIdentifier = .invalid
    private var holdsSession = false
    private var pending: ListenPlaybackError?
    private weak var alert: UIAlertController?

    init(downloadAudio: @escaping DownloadAudio = { url, name, completion in
             ListenAudioDownloader.shared.download(url, name: name, completion: completion)
         },
         makePlayer: @escaping PlayerFactory = { AVPlayer(playerItem: $0) },
         activateSession: @escaping () -> Void = {
             ListenPlayer.shared.activateAudioSession(forNarration: !ListenMediaPlayer.shared.wantsToPlay)
         },
         releaseSession: @escaping () -> Void = {
             ListenPlayer.shared.audioMixDidChange()
         }) {
        self.downloadAudio = downloadAudio
        self.makePlayer = makePlayer
        self.activateSession = activateSession
        self.releaseSession = releaseSession
        super.init()
        NotificationCenter.default.addObserver(self, selector: #selector(presentIfActive),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    deinit {
        NotificationCenter.default.removeObserver(self)
    }

    func update(_ error: ListenPlaybackError?) {
        alert?.dismiss(animated: false)
        pending = error
        guard let error else {
            stopAudio(releaseSession: true)
            return
        }
        DispatchQueue.main.async { self.presentIfActive() }
        guard let audioURL = error.audioURL else {
            stopAudio(releaseSession: true)
            return
        }
        stopAudio(releaseSession: false)
        holdsSession = true
        Self.isPlayingAudio = true
        backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "Listen limit") { [weak self] in
            DispatchQueue.main.async { self?.stopAudio(releaseSession: true) }
        }
        let generation = self.generation
        let name = "limit-notice-\(UUID().uuidString)"
        downloadTask = downloadAudio(audioURL, name) { [weak self] result in
            guard let self, self.generation == generation else {
                if case .success(let file) = result {
                    try? FileManager.default.removeItem(at: file)
                }
                return
            }
            self.downloadTask = nil
            switch result {
            case .success(let file):
                self.tempFiles.append(file)
                self.prepareAndPlay(file, generation: generation)
            case .failure(let error):
                NSLog("Listen limit notice failed to download: %@", error as NSError)
                self.stopAudio(releaseSession: true)
            }
        }
    }

    private func prepareAndPlay(_ file: URL, generation: Int) {
        let gain = ListenVoiceBoost.gain(forVoiceVolume: ListenAudioMix.effectiveVoiceVolume)
        guard gain > 1 else {
            play(file)
            return
        }
        let boostedURL = file.deletingPathExtension().appendingPathExtension("boost.caf")
        ListenVoiceBoost.render(file, gain: gain, to: boostedURL) { [weak self] result in
            guard let self, self.generation == generation else {
                try? FileManager.default.removeItem(at: boostedURL)
                return
            }
            switch result {
            case .success(let boosted):
                self.tempFiles.append(boosted)
                self.play(boosted)
            case .failure(let error):
                NSLog("Listen limit notice couldn't be boosted: %@", error as NSError)
                try? FileManager.default.removeItem(at: boostedURL)
                self.play(file)
            }
        }
    }

    private func play(_ file: URL) {
        activateSession()
        let item = AVPlayerItem(url: file)
        let player = makePlayer(item)
        player.volume = Float(min(1, ListenAudioMix.effectiveVoiceVolume))
        self.player = player
        endObserver = NotificationCenter.default.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification,
                                                             object: item, queue: .main) { [weak self] _ in
            self?.stopAudio(releaseSession: true)
        }
        failObserver = NotificationCenter.default.addObserver(forName: AVPlayerItem.failedToPlayToEndTimeNotification,
                                                              object: item, queue: .main) { [weak self] _ in
            self?.stopAudio(releaseSession: true)
        }
        itemStatusObservation = item.observe(\.status, options: [.new]) { [weak self] item, _ in
            guard item.status == .failed else { return }
            DispatchQueue.main.async { self?.stopAudio(releaseSession: true) }
        }
        player.play()
    }

    private func stopAudio(releaseSession shouldRelease: Bool) {
        generation += 1
        downloadTask?.cancel()
        downloadTask = nil
        player?.pause()
        player = nil
        itemStatusObservation = nil
        if let endObserver {
            NotificationCenter.default.removeObserver(endObserver)
        }
        endObserver = nil
        if let failObserver {
            NotificationCenter.default.removeObserver(failObserver)
        }
        failObserver = nil
        for file in tempFiles {
            try? FileManager.default.removeItem(at: file)
        }
        tempFiles.removeAll()
        if backgroundTask != .invalid {
            UIApplication.shared.endBackgroundTask(backgroundTask)
            backgroundTask = .invalid
        }
        if shouldRelease {
            let hadSession = holdsSession
            holdsSession = false
            Self.isPlayingAudio = false
            if hadSession {
                releaseSession()
            }
        }
    }

    @objc private func presentIfActive() {
        guard let error = pending, UIApplication.shared.applicationState == .active,
              let app = NewsBlurAppDelegate.shared(), var top = app.splitViewController as UIViewController? else { return }
        while let presented = top.presentedViewController, !presented.isBeingDismissed {
            top = presented
        }
        if let transition = top.transitionCoordinator,
           transition.animate(alongsideTransition: nil, completion: { _ in
               DispatchQueue.main.async { self.presentIfActive() }
           }) { return }
        guard top.viewIfLoaded?.window != nil, !(top is UIAlertController) else { return }
        pending = nil
        let alert = UIAlertController(title: NBLocalization.text("Listening limit reached"),
                                      message: error.message, preferredStyle: .alert)
        alert.overrideUserInterfaceStyle = ListenColors.interfaceStyle
        if let title = error.upgrade.title {
            alert.addAction(UIAlertAction(title: title, style: .default) { [weak alert] _ in
                let upgrade = { ListenPresenter.showUpgrade(error.upgrade) }
                if let transition = alert?.transitionCoordinator,
                   transition.animate(alongsideTransition: nil, completion: { _ in upgrade() }) { return }
                upgrade()
            })
            alert.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        } else {
            alert.addAction(UIAlertAction(title: NBLocalization.text("OK"), style: .default))
        }
        self.alert = alert
        top.present(alert, animated: true)
        if error.upgrade == .archiveExtra, let manager = app.premiumManager {
            let updatePrice = { [weak alert, weak manager] in
                guard let alert, let manager, let price = Self.extraPrice(manager) else { return }
                alert.message = error.message + "\n\n" + price
            }
            updatePrice()
            if manager.premiumArchiveExtraProduct == nil || manager.premiumArchiveProduct == nil {
                manager.loadProducts(completion: updatePrice)
            }
        }
    }

    /// The difference between annual prices, not a quote for Apple's prorated charge today.
    static func extraPrice(_ manager: PremiumManager) -> String? {
        guard let extra = manager.premiumArchiveExtraProduct else { return nil }
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.locale = extra.priceLocale
        guard let price = formatter.string(from: extra.price) else { return nil }
        guard let archive = manager.premiumArchiveProduct,
              let currency = extra.priceLocale.currency, currency == archive.priceLocale.currency,
              extra.price.compare(archive.price) == .orderedDescending,
              let difference = formatter.string(from: extra.price.subtracting(archive.price)) else {
            return String(format: NBLocalization.text("%@/year"), price)
        }
        return String(format: NBLocalization.text("%1$@ per year (%2$@ more per year)"), price, difference)
    }
}

/// Hosts a Listen SwiftUI screen with the NewsBlur theme's background (ListenPresenter.swift).
final class ListenHostingController: UIHostingController<AnyView> {
    private var themeObserver: NSObjectProtocol?

    override init(rootView: AnyView) {
        super.init(rootView: rootView)
        themeObserver = NotificationCenter.default.addObserver(forName: ListenThemeObserver.didChange, object: nil,
                                                               queue: .main) { [weak self] _ in
            self?.applyTheme()
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        if let themeObserver {
            NotificationCenter.default.removeObserver(themeObserver)
        }
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        applyTheme()
    }

    private func applyTheme() {
        overrideUserInterfaceStyle = ListenColors.interfaceStyle
        view.backgroundColor = ListenColors.uiColor(light: 0xF0F2ED, sepia: 0xF3E8D8, medium: 0x2C2C2E, dark: 0x111111)
    }
}
