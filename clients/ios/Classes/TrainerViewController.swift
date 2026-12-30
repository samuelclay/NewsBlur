//
//  TrainerViewController.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-04-01.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import SwiftUI

@objc class TrainerViewController: BaseViewController {
    @objc var isStoryTrainer = false
    
    @objc var isFeedLoaded = false

    private struct RetainedStoryContext {
        let storyHash: String
        let feedID: String
        let account: String?
        let host: String?
        let classifiers: AnyDictionary
    }

    private var retainedStoryContext: RetainedStoryContext?
    private var retainedStoryCache: StoryCache?

    /// TrainerAIPromptSection.swift's drafts and prompt tests for the site or story being trained.
    lazy var aiPrompts: TrainerAIPromptModel = {
        let model = TrainerAIPromptModel()
        // TrainerViewController.swift: a trainer drawn from TeamTraining.swift's fixtures saves no classifier.
        if TeamTrainingFixtures.state != nil {
            model.savePrompt = { _, _, _, _, _, _ in }
            model.changeScope = { _, _, _, _, _, _, _, _ in }
        }
        return model
    }()

    /// TeamTraining.swift's answer for a team site's trainer, asked once an opening.
    lazy var teamTraining = TeamTrainingModel()

    lazy var hostingController = makeHostingController()
    
    var trainerView: TrainerView {
        return hostingController.rootView
    }
    
    var storyCache: StoryCache {
        guard isStoryTrainer else { return appDelegate.feedDetailViewController.storyCache }
        if let retainedStoryCache { return retainedStoryCache }
        let cache = StoryCache()
        retainedStoryCache = cache
        return cache
    }

    @objc func captureRetainedStoryContext() {
        guard let story = appDelegate.activeStory,
              let hash = story["story_hash"] as? String,
              let rawFeedID = story["story_feed_id"],
              let feedID = appDelegate.feedIdWithoutSearchQuery("\(rawFeedID)") else {
            retainedStoryContext = nil
            return
        }

        if let context = retainedStoryContext,
           context.storyHash != hash || context.feedID != feedID ||
            context.account != appDelegate.activeUsername || context.host != appDelegate.url {
            retainedStoryContext = nil
        }
        guard let classifiers = appDelegate.storiesCollection.activeClassifiers[feedID] as? AnyDictionary else { return }
        // TrainerViewController.swift captures only the article retained when fullscreen source browsing begins.
        retainedStoryContext = RetainedStoryContext(storyHash: hash, feedID: feedID,
                                                    account: appDelegate.activeUsername, host: appDelegate.url,
                                                    classifiers: NSDictionary(dictionary: classifiers, copyItems: true) as! AnyDictionary)
    }

    @objc func resetForAccountChange() {
        retainedStoryContext = nil
        retainedStoryCache?.reloadForTraining(story: nil)
        retainedStoryCache = nil
        // TrainerAIPromptSection.swift's drafts, prompt tests and scope choices belong to the account that made them.
        aiPrompts.resetForAccountChange()
        teamTraining.reset()
    }

    @objc func restoreRetainedStoryClassifiers() {
        captureRetainedStoryContext()
        guard let context = retainedStoryContext,
              appDelegate.storiesCollection.activeClassifiers[context.feedID] == nil else { return }
        // NewsBlurAppDelegate.m's classifier actions read and update this feed-keyed map; preserve every browsed-feed entry.
        appDelegate.storiesCollection.activeClassifiers[context.feedID] = context.classifiers
    }
    
    private func makeHostingController() -> UIHostingController<TrainerView> {
        let trainerView = TrainerView(interaction: self, cache: storyCache, teamTraining: teamTraining)
        let trainerController = UIHostingController(rootView: trainerView)
        trainerController.view.translatesAutoresizingMaskIntoConstraints = false
        
        return trainerController
    }
    
    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = WindowLightSheetPalette.uiBackground

        addChild(hostingController)
        view.addSubview(hostingController.view)
        hostingController.view.backgroundColor = .clear
        hostingController.didMove(toParent: self)
        
        NSLayoutConstraint.activate([
            hostingController.view.topAnchor.constraint(equalTo: view.topAnchor),
            hostingController.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            hostingController.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            hostingController.view.bottomAnchor.constraint(equalTo: view.bottomAnchor)
        ])
        
//        changedLayout()
    }
    
    /// NewsBlurAppDelegate.m starts a new session once. reload() also runs on appearance and after saves.
    @objc(beginStoryTrainingWithHiddenText:)
    func beginStoryTraining(hiddenText: String?) {
        isStoryTrainer = true
        isFeedLoaded = true
        let draft = (hiddenText ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        storyCache.hiddenTextPattern = String(draft.prefix(HiddenTextMatcher.maximumPatternLength))
        storyCache.hiddenTextIsRegex = false
        storyCache.startsWithHiddenText = !draft.isEmpty
        reload()
    }

    func reloadTrainerContext() {
        if isStoryTrainer {
            restoreRetainedStoryClassifiers()
            storyCache.reloadForTraining(story: appDelegate.activeStory as? AnyDictionary)
        } else {
            storyCache.reload()
        }
        TeamTrainingFixtures.layClassifiers(feedId: (storyCache.currentFeed ?? storyCache.selected?.feed)?.id, on: appDelegate)
    }

    @objc func reload() {
        reloadTrainerContext()
        let cache = storyCache
        let feed = cache.currentFeed ?? cache.selected?.feed
        aiPrompts.prepare(feedId: feed?.id, storyHash: isStoryTrainer ? cache.selected?.hash : nil)
        teamTraining.prepare(feedId: feed?.id)
        let freshView = TrainerView(interaction: self, cache: storyCache, teamTraining: teamTraining)
        hostingController.rootView = freshView
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        reload()
    }

    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        // TrainerViewController.swift: the next opening asks a team site's training again (TeamTraining.swift).
        teamTraining.endOpening()
    }
}

extension TrainerViewController: TrainerInteraction {
    func dismissTrainer() {
        dismiss(animated: true)
    }
}
