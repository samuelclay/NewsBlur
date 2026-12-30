import UIKit
import ObjectiveC

@MainActor final class FeedSubscriptionCoordinator: NSObject {
    private weak var app: NewsBlurAppDelegate?
    private let defaults: UserDefaults?
    private var ready = false
    private var generation = 0
    private var pendingURL: URL?
    private var pendingAccount: String?
    private var pendingHost: String?
    private var openingFeedID: String?
    private var confirmedFeedID: String?
    private var isSubscribing = false
    private var inFlightURL: URL?
    private var needsReload = false
    private var errorMessage: String?

    init(app: NewsBlurAppDelegate, defaults: UserDefaults? = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")) {
        self.app = app
        self.defaults = defaults
    }

    func accept(_ url: URL) -> Bool {
        guard let feedURL = FeedSubscriptionURL.parse(url) else { return false }
        if feedURL == inFlightURL { return true }
        errorMessage = nil
        if let confirmedFeedID, let app {
            clearConfirmedFeed(confirmedFeedID, app: app)
            openingFeedID = nil
        }
        pendingURL = feedURL
        pendingAccount = ready ? app?.activeUsername : nil
        pendingHost = app?.url
        resume()
        return true
    }

    func showUpdatedSubscription(_ id: String) {
        guard let app else { return }
        pendingAccount = app.activeUsername
        pendingHost = app.url
        confirmedFeedID = id
        openingFeedID = id
        needsReload = true
        app.reloadFeedsView(false)
    }

    func resetForAccountChange() {
        for key in ["share:token", "share:host", "share:username", "subscription:pending-feed",
                    "widget:source_catalog", "widget:source_favicons", "widget:feeds_array", "widget:show_folder"] {
            defaults?.removeObject(forKey: key)
        }
        generation += 1
        ready = false
        isSubscribing = false
        inFlightURL = nil
        openingFeedID = nil
        confirmedFeedID = nil
        errorMessage = nil
        needsReload = false
        // FeedSubscriptionCoordinator.swift preserves links received before the user signs in.
        if pendingAccount != nil { pendingURL = nil }
        pendingAccount = nil
    }

    func feedsDidLoad() {
        ready = true
        needsReload = false
        if openingFeedID == nil, pendingURL == nil, !isSubscribing { openingFeedID = confirmedFeedID }
        resume()
    }

    func feedsDidFail() {
        guard needsReload else { return }
        needsReload = false
        openingFeedID = nil
        // FeedSubscriptionCoordinator.swift retains the confirmed destination while FeedsObjCViewController.m reports the refresh error.
        if pendingURL != nil { resume() }
    }

    func resume() {
        guard ready, let app, let account = app.activeUsername, !account.isEmpty,
              app.feedsViewController != nil, app.dictFeeds != nil else { return }
        if let pending = defaults?.dictionary(forKey: "subscription:pending-feed") {
            if pending["username"] as? String == account,
               pending["host"] as? String == app.url,
               let feedID = pending["feed_id"] as? String, let number = Int(feedID), number > 0 {
                if confirmedFeedID != feedID {
                    confirmedFeedID = feedID
                    openingFeedID = feedID
                    pendingAccount = account
                    pendingHost = app.url
                    needsReload = true
                    app.reloadFeedsView(false)
                    return
                }
            } else {
                defaults?.removeObject(forKey: "subscription:pending-feed")
            }
        }
        guard !needsReload else { return }
        if let owner = pendingAccount, owner != account || pendingHost != app.url {
            pendingURL = nil
            openingFeedID = nil
            confirmedFeedID = nil
            pendingAccount = nil
            return
        }
        if let feedID = openingFeedID {
            openingFeedID = nil
            if app.dictFeeds[feedID] != nil {
                app.pendingFolder = nil
                let navigationGeneration = generation
                let host = app.url
                app.popToRoot(completion: { [weak self, weak app] in
                    guard let self, let app, self.generation == navigationGeneration,
                          app.activeUsername == account, app.url == host else { return }
                    self.openSubscribedFeed(feedID, app: app)
                    // FeedSubscriptionCoordinator.swift retains the handoff across failed refreshes and app termination.
                    self.clearConfirmedFeed(feedID, app: app)
                })
            } else {
                clearConfirmedFeed(feedID, app: app)
                showError("The site was subscribed, but its feed could not be loaded. Refresh your sites and try again.")
            }
            return
        }
        if let message = errorMessage {
            showError(message)
            return
        }
        guard !isSubscribing, let url = pendingURL else { return }
        pendingURL = nil
        pendingAccount = account
        pendingHost = app.url
        isSubscribing = true
        inFlightURL = url
        let requestGeneration = generation
        let host = app.url ?? ""
        app.post("\(host)/reader/add_url", parameters: ["url": url.absoluteString, "folder": ""], success: { [weak self] _, response in
            guard let self, self.generation == requestGeneration,
                  self.app?.activeUsername == account, self.app?.url == host else { return }
            self.isSubscribing = false
            self.inFlightURL = nil
            if self.pendingURL != nil {
                self.resume()
                return
            }
            guard let response = response as? [String: Any], let feedID = FeedSubscriptionURL.feedID(in: response) else {
                self.showError((response as? [String: Any])?["message"] as? String ?? "NewsBlur could not subscribe to this feed.")
                return
            }
            self.showUpdatedSubscription(feedID)
        }, failure: { [weak self] task, error in
            guard let self, self.generation == requestGeneration,
                  self.app?.activeUsername == account, self.app?.url == host else { return }
            self.isSubscribing = false
            self.inFlightURL = nil
            if (task?.response as? HTTPURLResponse)?.statusCode == 403 {
                // FeedSubscriptionCoordinator.swift retains the latest requested URL through the login reset.
                self.pendingURL = self.pendingURL ?? url
                self.pendingAccount = nil
                self.app?.showLogin()
                return
            }
            if self.pendingURL != nil {
                self.resume()
                return
            }
            self.showError(error?.localizedDescription ?? "NewsBlur could not subscribe to this feed.")
        })
    }

    private func clearConfirmedFeed(_ feedID: String, app: NewsBlurAppDelegate) {
        if let pending = defaults?.dictionary(forKey: "subscription:pending-feed"),
           pending["feed_id"] as? String == feedID,
           pending["username"] as? String == app.activeUsername,
           pending["host"] as? String == app.url {
            defaults?.removeObject(forKey: "subscription:pending-feed")
        }
        if confirmedFeedID == feedID { confirmedFeedID = nil }
    }

    private func openSubscribedFeed(_ feedID: String, app: NewsBlurAppDelegate) {
        // FeedSubscriptionCoordinator.swift follows ordinary feed selection, without starting a notification story lookup.
        app.feedsViewController.loadWorkItem?.cancel()
        app.detailViewController.dismissDiscoverSites()
        app.feedDetailViewController.beginExplicitFeedSelection()
        app.feedDetailViewController.cancelMarkStoryReadTimer()
        app.cleanUpTryFeed()
        app.pendingFolder = nil
        app.pendingDailyBriefingStoryHash = nil
        app.inFindingStoryMode = false
        app.findingStoryStartDate = nil
        app.findingStoryDictionary = nil
        app.tryFeedFeedId = nil
        app.tryFeedStoryId = nil
        app.tryFeedStoryTitle = nil
        app.skipTryFeedCleanup = false
        app.feedsViewController.clearDashboard()
        app.storiesCollection.reset()
        app.storiesCollection.inSearch = false
        app.storiesCollection.searchQuery = nil
        app.storiesCollection.savedSearchQuery = nil
        // FeedSubscriptionCoordinator.swift shows a newly subscribed site's stories even when they are all already read.
        app.storiesCollection.readFilterOverride = "all"
        app.loadFolder(nil, feedID: feedID)
    }

    private func showError(_ message: String) {
        errorMessage = message
        guard let root = app?.window?.rootViewController, root.viewIfLoaded?.window != nil else { return }
        var presenter = root
        while let presented = presenter.presentedViewController { presenter = presented }
        guard !(presenter is UIAlertController), !presenter.isBeingDismissed else { return }
        errorMessage = nil
        let alert = UIAlertController(title: NBLocalization.text("Unable to Subscribe"), message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: NBLocalization.text("OK"), style: .default) { [weak self] _ in self?.resume() })
        presenter.present(alert, animated: true)
    }
}

@MainActor private var feedSubscriptionCoordinatorKey: UInt8 = 0

extension NewsBlurAppDelegate {
    @MainActor var feedSubscriptionCoordinator: FeedSubscriptionCoordinator {
        if let coordinator = objc_getAssociatedObject(self, &feedSubscriptionCoordinatorKey) as? FeedSubscriptionCoordinator {
            return coordinator
        }
        let coordinator = FeedSubscriptionCoordinator(app: self)
        objc_setAssociatedObject(self, &feedSubscriptionCoordinatorKey, coordinator, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        return coordinator
    }

    @MainActor @objc func handleFeedSubscriptionURL(_ url: URL) -> Bool {
        feedSubscriptionCoordinator.accept(url)
    }

    @MainActor @objc func feedSubscriptionsDidLoad() { feedSubscriptionCoordinator.feedsDidLoad() }
    @MainActor @objc func feedSubscriptionsDidFail() { feedSubscriptionCoordinator.feedsDidFail() }
    @MainActor @objc func resumeFeedSubscription() { feedSubscriptionCoordinator.resume() }
    @MainActor @objc func resetFeedSubscriptionForAccountChange() { feedSubscriptionCoordinator.resetForAccountChange() }
}
