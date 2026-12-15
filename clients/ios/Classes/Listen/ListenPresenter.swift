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

/// ListenPresenter.swift reads the server's localized reset and upgrade instructions without requesting
/// more metered audio. When the screen is locked only the alert waits for the listener to return.
final class ListenLimitNotice: NSObject, AVSpeechSynthesizerDelegate {
    static let shared = ListenLimitNotice()
    private var speech: AVSpeechSynthesizer?
    private var utterance: AVSpeechUtterance?
    private var backgroundTask: UIBackgroundTaskIdentifier = .invalid
    private var pending: ListenPlaybackError?
    private weak var alert: UIAlertController?

    override init() {
        super.init()
        NotificationCenter.default.addObserver(self, selector: #selector(presentIfActive),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    func update(_ error: ListenPlaybackError?) {
        endSpeech()
        speech?.stopSpeaking(at: .immediate)
        alert?.dismiss(animated: false)
        pending = error
        guard let error else { return }
        DispatchQueue.main.async { self.presentIfActive() }
        let line = AVSpeechUtterance(string: error.message)
        utterance = line
        backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "Listen limit") { self.endSpeech() }
        let language = NBLocalization.resolvedLanguage
        // ListenPresenter.swift: the first lookup of installed voices can block while iOS loads its catalog.
        DispatchQueue.global(qos: .userInitiated).async {
            let voice = AVSpeechSynthesisVoice(language: language)
            DispatchQueue.main.async {
                guard self.utterance === line else { return }
                line.voice = voice
                let synthesizer = self.speech ?? AVSpeechSynthesizer()
                // Let iOS mix the notice with music and release its own session when speech finishes.
                synthesizer.usesApplicationAudioSession = false
                synthesizer.delegate = self
                self.speech = synthesizer
                synthesizer.speak(line)
            }
        }
    }

    private func endSpeech() {
        utterance = nil
        if backgroundTask != .invalid {
            UIApplication.shared.endBackgroundTask(backgroundTask)
            backgroundTask = .invalid
        }
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        if utterance === self.utterance { endSpeech() }
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        if utterance === self.utterance { endSpeech() }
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
