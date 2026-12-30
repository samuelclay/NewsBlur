//
//  TrainerView.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-04-02.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import SwiftUI

/// A protocol of interaction between the trainer view and the enclosing view controller.
@MainActor protocol TrainerInteraction {
    var isStoryTrainer: Bool { get set }
    /// TrainerViewController.swift keeps the natural language prompt state across TrainerView reloads.
    var aiPrompts: TrainerAIPromptModel { get }
    func reloadTrainerContext()
    func dismissTrainer()
}

extension TrainerInteraction {
    func dismissTrainer() {}
}

struct TrainerView: View {
    var interaction: TrainerInteraction

    @ObservedObject var cache: StoryCache

    /// TeamTraining.swift's answer for a team site: its Focus rule and who set each rule. TrainerViewController.swift
    /// passes the one it keeps across reloads.
    @ObservedObject var teamTraining = TeamTrainingModel()

    let columns = [GridItem(.adaptive(minimum: 50))]

    @State private var scopeOverrides: [String: ClassifierScope] = [:]

    @State private var showExplainerExamples = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            WindowLightSheetHeader(
                title: interaction.isStoryTrainer
                    ? NBLocalization.text("Train Story")
                    : NBLocalization.text("Train Site"),
                bottomPadding: 4,
                closeAccessibilityId: "trainer-close-button",
                onClose: { interaction.dismissTrainer() }
            )

            VStack(alignment: .leading, spacing: 6) {
                Text(trainerQuestion)
                    .font(.system(size: 14.5, weight: .medium))
                    .foregroundColor(textColor)

                if let team {
                    TeamTrainingLines(team: team, font: font(named: "WhitneySSm-Medium", size: 12))
                        .padding(.vertical, 2)
                }

                explainerBanner
            }
            .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding + WindowLightSheetMetrics.headerTitleInset)
            .padding(.bottom, 10)

            List {
                if cache.startsWithHiddenText { hiddenTextCard }
                Section(content: {
                    VStack(alignment: .leading) {
                        if interaction.isStoryTrainer {
                            Text(NBLocalization.text("Choose one or more words from the title:"))
                                .font(font(named: "WhitneySSm-Medium", size: 12))
                                .foregroundColor(secondaryTextColor)
                                .padding([.top], 10)

                            WrappingHStack(models: titleWords, horizontalSpacing: 1) { word in
                                Button(action: {
                                    if addingTitle.isEmpty {
                                        addingTitle = word
                                    } else {
                                        addingTitle.append(" \(word)")
                                    }
                                }, label: {
                                    TrainerWord(word: word)
                                })
                                .buttonStyle(BorderlessButtonStyle())
                                .padding([.top, .bottom], 5)
                            }

                            if !addingTitle.isEmpty {
                                HStack {
                                    Button(action: TeamTrainingFixtures.guarded {
                                        cache.appDelegate.toggleTitleClassifier(addingTitle, feedId: feed?.id, score: 0)
                                        addingTitle = ""
                                    }, label: {
                                        TrainerCapsule(score: .none, header: "Title", value: addingTitle)
                                    })
                                    .buttonStyle(BorderlessButtonStyle())
                                    .padding([.top, .bottom], 5)

                                    Button {
                                        addingTitle = ""
                                    } label: {
                                        Image(systemName: "xmark.circle.fill")
                                            .imageScale(.large)
                                            .foregroundColor(.gray)
                                    }
                                }
                            }
                        }

                        WrappingHStack(models: titles) { title in
                            classifierRow(
                                type: "title", capsule: TrainerCapsule(score: title.score, header: "Title", value: title.name, count: title.count, showsScope: true, scope: scopeBinding(for: "title", name: title.name, default: title.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                    handleScopeChange(classifierType: "title", name: title.name, score: title.score, defaultScope: title.scope, defaultFolderName: title.folderName, newScope: newScope)
                                }),
                                score: title.score,
                                onTap: { cache.appDelegate.toggleTitleClassifier(title.name, feedId: feed?.id, score: 0, scope: currentScope(for: "title", name: title.name, default: title.scope).rawValue, folderName: currentFolderName(for: "title", name: title.name, default: title.scope, defaultFolderName: title.folderName)) },
                                onDislike: { cache.appDelegate.toggleTitleClassifier(title.name, feedId: feed?.id, score: title.score == .dislike ? 0 : -1, scope: currentScope(for: "title", name: title.name, default: title.scope).rawValue, folderName: currentFolderName(for: "title", name: title.name, default: title.scope, defaultFolderName: title.folderName)) },
                                onSuperDislike: { cache.appDelegate.toggleTitleClassifier(title.name, feedId: feed?.id, score: title.score == .superDislike ? 0 : -2, scope: currentScope(for: "title", name: title.name, default: title.scope).rawValue, folderName: currentFolderName(for: "title", name: title.name, default: title.scope, defaultFolderName: title.folderName)) }
                            )
                        }

                        if !titleRegexes.isEmpty {
                            WrappingHStack(models: titleRegexes) { item in
                                classifierRow(
                                    type: "title_regex", capsule: TrainerCapsule(score: item.score, header: "Title", value: item.name, count: item.count, isRegex: true, showsScope: true, scope: scopeBinding(for: "title_regex", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "title_regex", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleTitleRegexClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "title_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "title_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleTitleRegexClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "title_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "title_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleTitleRegexClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "title_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "title_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        TrainerRegexInput(sectionType: .title, story: cache.selected, feedId: feed?.id, appDelegate: cache.appDelegate, fontBuilder: font, cache: cache)

                        Spacer().frame(height: 8)
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(story: "Story Title", feed: "Titles & Phrases")
                })

                Section(content: {
                    VStack(alignment: .leading) {
                        WrappingHStack(models: authors) { author in
                            classifierRow(
                                type: "author", capsule: TrainerCapsule(score: author.score, header: "Author", value: author.name, count: author.count, showsScope: true, scope: scopeBinding(for: "author", name: author.name, default: author.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                    handleScopeChange(classifierType: "author", name: author.name, score: author.score, defaultScope: author.scope, defaultFolderName: author.folderName, newScope: newScope)
                                }),
                                score: author.score,
                                onTap: { cache.appDelegate.toggleAuthorClassifier(author.name, feedId: feed?.id, scope: currentScope(for: "author", name: author.name, default: author.scope).rawValue, folderName: currentFolderName(for: "author", name: author.name, default: author.scope, defaultFolderName: author.folderName)) },
                                onDislike: { cache.appDelegate.toggleAuthorClassifier(author.name, feedId: feed?.id, score: author.score == .dislike ? 0 : -1, scope: currentScope(for: "author", name: author.name, default: author.scope).rawValue, folderName: currentFolderName(for: "author", name: author.name, default: author.scope, defaultFolderName: author.folderName)) },
                                onSuperDislike: { cache.appDelegate.toggleAuthorClassifier(author.name, feedId: feed?.id, score: author.score == .superDislike ? 0 : -2, scope: currentScope(for: "author", name: author.name, default: author.scope).rawValue, folderName: currentFolderName(for: "author", name: author.name, default: author.scope, defaultFolderName: author.folderName)) }
                            )
                        }

                        if !authorRegexes.isEmpty {
                            WrappingHStack(models: authorRegexes) { item in
                                classifierRow(
                                    type: "author_regex", capsule: TrainerCapsule(score: item.score, header: "Author", value: item.name, count: item.count, isRegex: true, showsScope: true, scope: scopeBinding(for: "author_regex", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "author_regex", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleAuthorRegexClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "author_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "author_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleAuthorRegexClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "author_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "author_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleAuthorRegexClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "author_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "author_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        TrainerRegexInput(sectionType: .author, story: cache.selected, feedId: feed?.id, appDelegate: cache.appDelegate, fontBuilder: font, cache: cache)

                        Spacer().frame(height: 8)
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(story: "Story Author", feed: "Authors")
                })

                Section(content: {
                    WrappingHStack(models: tags) { tag in
                        classifierRow(
                            type: "tag", capsule: TrainerCapsule(score: tag.score, header: "Tag", value: tag.name, count: tag.count, showsScope: true, scope: scopeBinding(for: "tag", name: tag.name, default: tag.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                handleScopeChange(classifierType: "tag", name: tag.name, score: tag.score, defaultScope: tag.scope, defaultFolderName: tag.folderName, newScope: newScope)
                            }),
                            score: tag.score,
                            onTap: { cache.appDelegate.toggleTagClassifier(tag.name, feedId: feed?.id, scope: currentScope(for: "tag", name: tag.name, default: tag.scope).rawValue, folderName: currentFolderName(for: "tag", name: tag.name, default: tag.scope, defaultFolderName: tag.folderName)) },
                            onDislike: { cache.appDelegate.toggleTagClassifier(tag.name, feedId: feed?.id, score: tag.score == .dislike ? 0 : -1, scope: currentScope(for: "tag", name: tag.name, default: tag.scope).rawValue, folderName: currentFolderName(for: "tag", name: tag.name, default: tag.scope, defaultFolderName: tag.folderName)) },
                            onSuperDislike: { cache.appDelegate.toggleTagClassifier(tag.name, feedId: feed?.id, score: tag.score == .superDislike ? 0 : -2, scope: currentScope(for: "tag", name: tag.name, default: tag.scope).rawValue, folderName: currentFolderName(for: "tag", name: tag.name, default: tag.scope, defaultFolderName: tag.folderName)) }
                        )
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(story: "Story Categories & Tags", feed: "Categories & Tags")
                })

                Section(content: {
                    VStack(alignment: .leading) {
                        if !texts.isEmpty {
                            WrappingHStack(models: texts) { item in
                                classifierRow(
                                    type: "text", capsule: TrainerCapsule(score: item.score, header: "Text", value: item.name, count: item.count, showsScope: true, scope: scopeBinding(for: "text", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "text", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleTextClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "text", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleTextClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "text", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleTextClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "text", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        if !textRegexes.isEmpty {
                            WrappingHStack(models: textRegexes) { item in
                                classifierRow(
                                    type: "text_regex", capsule: TrainerCapsule(score: item.score, header: "Text", value: item.name, count: item.count, isRegex: true, showsScope: true, scope: scopeBinding(for: "text_regex", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "text_regex", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleTextRegexClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "text_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleTextRegexClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "text_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleTextRegexClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "text_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "text_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        TrainerRegexInput(sectionType: .text, story: cache.selected, feedId: feed?.id, appDelegate: cache.appDelegate, fontBuilder: font, cache: cache)

                        Spacer().frame(height: 8)
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(story: "Story Text", feed: "Text & Phrases")
                })

                if !cache.startsWithHiddenText { hiddenTextCard }

                Section(content: {
                    VStack(alignment: .leading) {
                        if !urls.isEmpty {
                            WrappingHStack(models: urls) { item in
                                classifierRow(
                                    type: "url", capsule: TrainerCapsule(score: item.score, header: "URL", value: item.name, count: item.count, showsScope: true, scope: scopeBinding(for: "url", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "url", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleUrlClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "url", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleUrlClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "url", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleUrlClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "url", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        if !urlRegexes.isEmpty {
                            WrappingHStack(models: urlRegexes) { item in
                                classifierRow(
                                    type: "url_regex", capsule: TrainerCapsule(score: item.score, header: "URL", value: item.name, count: item.count, isRegex: true, showsScope: true, scope: scopeBinding(for: "url_regex", name: item.name, default: item.scope), isPremiumArchive: isArchive, onScopeChanged: { newScope in
                                        handleScopeChange(classifierType: "url_regex", name: item.name, score: item.score, defaultScope: item.scope, defaultFolderName: item.folderName, newScope: newScope)
                                    }),
                                    score: item.score,
                                    onTap: { cache.appDelegate.toggleUrlRegexClassifier(item.name, feedId: feed?.id, scope: currentScope(for: "url_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onDislike: { cache.appDelegate.toggleUrlRegexClassifier(item.name, feedId: feed?.id, score: item.score == .dislike ? 0 : -1, scope: currentScope(for: "url_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) },
                                    onSuperDislike: { cache.appDelegate.toggleUrlRegexClassifier(item.name, feedId: feed?.id, score: item.score == .superDislike ? 0 : -2, scope: currentScope(for: "url_regex", name: item.name, default: item.scope).rawValue, folderName: currentFolderName(for: "url_regex", name: item.name, default: item.scope, defaultFolderName: item.folderName)) }
                                )
                            }
                        }

                        TrainerRegexInput(sectionType: .url, story: cache.selected, feedId: feed?.id, appDelegate: cache.appDelegate, fontBuilder: font, cache: cache)

                        Spacer().frame(height: 8)
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(story: "Story URL", feed: "URLs")
                })

                Section(content: {
                    TrainerAIFilterCard(model: interaction.aiPrompts, feed: feed,
                                        story: interaction.isStoryTrainer ? cache.selected : nil,
                                        isPremiumArchive: isArchive, currentFolderName: currentFolderName,
                                        fontBuilder: font, team: team)
                        .listRowBackground(rowBackground)
                }, header: {
                    TrainerAIFilterHeader(model: interaction.aiPrompts, font: font(named: "WhitneySSm-Medium", size: 16),
                                          color: textColor, fontBuilder: font)
                })

                Section(content: {
                    HStack {
                        if let feed = feed {
                            let siteScore = score(key: "feeds", value: feed.id)
                            Button(action: TeamTrainingFixtures.guarded {
                                cache.appDelegate.toggleFeedClassifier(feed.id)
                            }, label: {
                                TrainerCapsule(score: siteScore, header: "Site", image: feed.image, value: feed.name)
                            })
                            .buttonStyle(BorderlessButtonStyle())
                            .modifier(TeamTrainerNameMenu(text: team?.setBy("feeds", feed.id)))
                            .padding([.top, .bottom], 5)

                            if let mark = team?.focusMark(score: Int(siteScore.rawValue), scope: .feed) {
                                TeamFocusMark(label: mark)
                            }
                        }
                    }
                    .listRowBackground(rowBackground)
                }, header: {
                    header(feed: "Everything by This Publisher")
                })
            }
            .font(font(named: "WhitneySSm-Medium", size: 12))
            .scrollContentBackground(.hidden)
            .background(listBackground)
        }
        .background(listBackground)
        .onAppear {
            reload()
        }
    }

    private var hiddenTextCard: some View {
        Section {
            hiddenTextSection.listRowBackground(rowBackground)
        } header: {
            TrainerHiddenTextHeader(font: font(named: "WhitneySSm-Medium", size: 16), color: textColor,
                                    isPremiumArchive: isArchive, isPremiumPro: cache.appDelegate.isPremiumPro)
        }
    }

    func font(named: String, size: CGFloat) -> Font {
        return Font.custom(named, size: size + cache.settings.fontSize.offset, relativeTo: .caption)
    }

    func reload() {
        interaction.reloadTrainerContext()
        addingTitle = ""
        interaction.aiPrompts.prepare(feedId: feed?.id, storyHash: interaction.isStoryTrainer ? cache.selected?.hash : nil)
        teamTraining.prepare(feedId: feed?.id)
    }

    // MARK: - Team

    /// What a team site's trainer shows of the team (TeamTraining.swift), or nil on any other site.
    var team: TeamTrainerTeam? {
        TeamTrainerTeam(feedId: feed?.id, siteTitle: feed?.name ?? "", answer: teamTraining.answer)
    }

    /// The scope a rule is saved at, for its Focus mark: a scope changed in this trainer, or the one the site's
    /// classifiers give it.
    func savedScope(type: String, name: String) -> ClassifierScope {
        scopeOverrides[ClassifierScopeResolver.overrideKey(type: type, name: name)] ??
            ClassifierScopeResolver.resolveInfo(from: feed?.classifiers, classifierKey: TeamTraining.payloadKey(type), name: name).scope
    }

    // MARK: - Classifier Row

    /// One rule's capsule. On a team site it also carries the "All sites" caption, its Focus mark when its liked
    /// training sends a Focus rule's notifications, and who set it on press and hold (TeamTraining.swift).
    func classifierRow(type: String, capsule: TrainerCapsule, score: Feed.Score, onTap: @escaping () -> Void, onDislike: @escaping () -> Void, onSuperDislike: @escaping () -> Void) -> some View {
        let team = team
        let mark = team?.focusMark(score: Int(score.rawValue), scope: savedScope(type: type, name: capsule.value))
        return HStack(spacing: 4) {
            Button(action: TeamTrainingFixtures.guarded(onTap)) {
                TrainerCapsule(score: capsule.score, header: capsule.header, image: capsule.image, value: capsule.value, count: capsule.count, isRegex: capsule.isRegex, showsScope: capsule.showsScope, scope: capsule.$scope, isPremiumArchive: capsule.isPremiumArchive, onScopeChanged: capsule.onScopeChanged, globalCaption: team?.allSitesCaption, onDislike: TeamTrainingFixtures.guarded(onDislike), onSuperDislike: TeamTrainingFixtures.guarded(onSuperDislike))
            }
            .buttonStyle(BorderlessButtonStyle())
            .modifier(TeamTrainerNameMenu(text: team?.setBy(TeamTraining.payloadKey(type), capsule.value)))

            if let mark {
                TeamFocusMark(label: mark)
            }
        }
        .padding([.top, .bottom], 5)
    }

    // MARK: - Explainer Banner

    var superDislikeColor: Color {
        Color.themed([0x6B0001, 0x6B0001, 0xFF6B6B, 0xFF6B6B])
    }

    var likeColor: Color {
        Color.themed([0x34912E, 0x34912E, 0x7ECE72, 0x7ECE72])
    }

    var dislikeColor: Color {
        Color.themed([0xA90103, 0xA90103, 0xE87272, 0xE87272])
    }

    var separatorTextColor: Color {
        Color.themed([0xAAAAAA, 0xAAAAAA, 0x777777, 0x777777])
    }

    var explainerLineColor: Color {
        Color.themed([0xCCCCCC, 0xCCCCCC, 0x555555, 0x555555])
    }

    var explainerBodyColor: Color {
        Color.themed([0x777777, 0x777777, 0xAAAAAA, 0xAAAAAA])
    }

    var explainerBanner: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button(action: { withAnimation { showExplainerExamples.toggle() } }) {
                HStack(spacing: 0) {
                    explainerHierarchyChain
                    Spacer()
                    Text("\u{24D8}")
                        .font(.system(size: 14))
                        .foregroundColor(separatorTextColor)
                }
                .padding(.vertical, 5)
                .padding(.horizontal, 4)
                .background(
                    RoundedRectangle(cornerRadius: 8)
                        .fill(Color.themed([0x000000, 0x000000, 0xFFFFFF, 0xFFFFFF]).opacity(0.06))
                )
            }
            .buttonStyle(PlainButtonStyle())

            if showExplainerExamples {
                explainerExamples
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
    }

    /// TrainerView.swift orders the levels like compute_story_score in NewsBlurAppDelegate.m: Hide beats Like beats
    /// Dislike. An AI filter match is a like or a dislike in that order, so it has no level of its own. Narrow
    /// trainers drop the BEATS labels so the levels fit.
    var explainerHierarchyChain: some View {
        ViewThatFits(in: .horizontal) {
            explainerHierarchyChain(compact: false)
            explainerHierarchyChain(compact: true)
        }
    }

    func explainerHierarchyChain(compact: Bool) -> some View {
        HStack(spacing: 0) {
            explainerPill(NBLocalization.text("Hide", context: "training level"), color: superDislikeColor, bgOpacity: 0.1, icon: "hand.thumbsdown.fill", iconSize: 10, isSuperDislike: true, compact: compact)
            explainerSeparator(compact: compact)
            explainerPill(NBLocalization.text("Like"), color: likeColor, bgOpacity: 0.1, icon: "hand.thumbsup.fill", iconSize: 9, compact: compact)
            explainerSeparator(compact: compact)
            explainerPill(NBLocalization.text("Dislike"), color: dislikeColor, bgOpacity: 0.1, icon: "hand.thumbsdown.fill", iconSize: 9, compact: compact)
        }
        .fixedSize()
    }

    func explainerPill(_ label: String, color: Color, bgOpacity: Double, icon: String, iconSize: CGFloat, isSuperDislike: Bool = false, compact: Bool = false) -> some View {
        HStack(spacing: 3) {
            Text(label)
                .font(.system(size: 11, weight: .bold))
                .foregroundColor(color)
            if isSuperDislike {
                DoubleThumbsDownIcon(size: iconSize + 2, color: color)
            } else {
                Image(systemName: icon)
                    .font(.system(size: iconSize))
                    .foregroundColor(color)
            }
        }
        .padding(.horizontal, compact ? 6 : 8)
        .padding(.vertical, 4)
        .background(
            RoundedRectangle(cornerRadius: 6)
                .fill(color.opacity(bgOpacity))
        )
    }

    func explainerSeparator(compact: Bool) -> some View {
        HStack(spacing: 3) {
            Rectangle().fill(explainerLineColor).frame(width: compact ? 4 : 8, height: 1)
            if compact {
                Image(systemName: "chevron.right")
                    .font(.system(size: 7, weight: .bold))
                    .foregroundColor(separatorTextColor)
            } else {
                Text(NBLocalization.text("BEATS"))
                    .font(.system(size: 7, weight: .medium))
                    .tracking(0.5)
                    .foregroundColor(separatorTextColor)
            }
            Rectangle().fill(explainerLineColor).frame(width: compact ? 4 : 8, height: 1)
        }
        .padding(.horizontal, 1)
    }

    var explainerExamples: some View {
        VStack(alignment: .leading, spacing: 10) {
            Divider()
                .padding(.top, 6)

            VStack(alignment: .leading, spacing: 4) {
                Text(NBLocalization.text("Like beats any number of dislikes:"))
                    .font(.system(size: 11, weight: .bold))
                    .foregroundColor(textColor)

                HStack(spacing: 4) {
                    examplePill("tech", color: dislikeColor, icon: "hand.thumbsdown.fill")
                    examplePill("review", color: dislikeColor, icon: "hand.thumbsdown.fill")
                    examplePill("John Gruber", color: likeColor, icon: "hand.thumbsup.fill")
                }

                HStack(spacing: 6) {
                    Text("\u{2192}")
                        .font(.system(size: 12))
                        .foregroundColor(explainerBodyColor)
                    Text(NBLocalization.text("Story is shown (like wins)"))
                        .font(.system(size: 10, weight: .medium))
                        .italic()
                        .foregroundColor(likeColor)
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(NBLocalization.text("Hide beats any number of likes:"))
                    .font(.system(size: 11, weight: .bold))
                    .foregroundColor(textColor)

                HStack(spacing: 4) {
                    examplePill("John Gruber", color: likeColor, icon: "hand.thumbsup.fill")
                    examplePill("Apple", color: likeColor, icon: "hand.thumbsup.fill")
                    examplePill("sponsored", color: superDislikeColor, icon: "hand.thumbsdown.fill", isSuperDislike: true)
                }

                HStack(spacing: 6) {
                    Text("\u{2192}")
                        .font(.system(size: 12))
                        .foregroundColor(explainerBodyColor)
                    Text(NBLocalization.text("Story is always hidden"))
                        .font(.system(size: 10, weight: .medium))
                        .italic()
                        .foregroundColor(superDislikeColor)
                }
            }
        }
        .padding(.top, 4)
    }

    func examplePill(_ label: String, color: Color, icon: String, isSuperDislike: Bool = false) -> some View {
        HStack(spacing: 3) {
            Text(label)
                .font(.system(size: 10))
                .foregroundColor(color)
            if isSuperDislike {
                DoubleThumbsDownIcon(size: 10, color: color)
            } else {
                Image(systemName: icon)
                    .font(.system(size: 8))
                    .foregroundColor(color)
            }
        }
        .padding(.horizontal, 8)
        .frame(height: 22)
        .background(
            RoundedRectangle(cornerRadius: 6)
                .fill(color.opacity(0.1))
        )
    }

    /// TrainerView.swift translates the whole question, then colors the two inserted verbs wherever the language places them.
    var trainerQuestion: AttributedString {
        let template = interaction.isStoryTrainer
            ? NBLocalization.text("What do you 👍 %1$@ and 👎 %2$@ about this story?")
            : NBLocalization.text("What do you 👍 %1$@ and 👎 %2$@ about this site?")
        let likeMarker = "\u{E000}"
        let dislikeMarker = "\u{E001}"
        var question = AttributedString(String(format: template, likeMarker, dislikeMarker))
        for (marker, word, color) in [(likeMarker, NBLocalization.text("like"), Color.green), (dislikeMarker, NBLocalization.text("dislike"), Color.red)] {
            guard let range = question.range(of: marker) else { continue }
            var replacement = AttributedString(word)
            replacement.foregroundColor = color
            question.replaceSubrange(range, with: replacement)
        }
        return question
    }

    var listBackground: Color { WindowLightSheetPalette.background }

    var rowBackground: Color { WindowLightSheetPalette.surface }

    var textColor: Color { WindowLightSheetPalette.textPrimary }

    var secondaryTextColor: Color { WindowLightSheetPalette.textSecondary }

    @ViewBuilder
    func header(story: String? = nil, feed: String) -> some View {
        if let story {
            Text(interaction.isStoryTrainer ? story : feed)
                .font(font(named: "WhitneySSm-Medium", size: 16))
                .foregroundColor(textColor)
        } else {
            Text(feed)
                .font(font(named: "WhitneySSm-Medium", size: 16))
                .foregroundColor(textColor)
        }
    }

    func score(key: String, value: String) -> Feed.Score {
        guard let classifiers = feed?.classifiers(for: key),
              let score = classifiers[value] as? Int else {
            return .none
        }

        return Feed.Score(rawValue: score) ?? (score > 0 ? .like : score < 0 ? .dislike : .none)
    }

    var titleWords: [String] {
        if interaction.isStoryTrainer, let story = cache.selected {
            return story.title.components(separatedBy: .whitespaces)
        } else {
            return []
        }
    }

    @State private var addingTitle = ""


    var feed: Feed? {
        return cache.currentFeed ?? cache.selected?.feed
    }

    var isArchive: Bool {
        return cache.appDelegate.isPremiumArchive
    }

    /// The folder every folder scope saves to, by the full path apps/reader/models.py flatten_folders gives it.
    var currentFolderName: String {
        guard let feedId = feed?.id else { return "" }
        return ClassifierFolderPath.serverPath(forFeed: feedId, appDelegate: cache.appDelegate)
    }

    // MARK: - Scope

    func scopeBinding(for type: String, name: String, default defaultScope: ClassifierScope) -> Binding<ClassifierScope> {
        let key = ClassifierScopeResolver.overrideKey(type: type, name: name)
        return Binding(
            get: { scopeOverrides[key] ?? defaultScope },
            set: { scopeOverrides[key] = $0 }
        )
    }

    func currentScope(for type: String, name: String, default defaultScope: ClassifierScope) -> ClassifierScope {
        return ClassifierScopeResolver.effectiveScope(
            overrides: scopeOverrides,
            type: type,
            name: name,
            default: defaultScope
        )
    }

    func currentFolderName(
        for type: String,
        name: String,
        default defaultScope: ClassifierScope,
        defaultFolderName: String
    ) -> String {
        let key = ClassifierScopeResolver.overrideKey(type: type, name: name)
        if let overrideScope = scopeOverrides[key] {
            return overrideScope == .folder ? currentFolderName : ""
        }
        return defaultScope == .folder ? defaultFolderName : ""
    }

    func handleScopeChange(
        classifierType: String,
        name: String,
        score: Feed.Score,
        defaultScope: ClassifierScope,
        defaultFolderName: String,
        newScope: ClassifierScope
    ) {
        let key = ClassifierScopeResolver.overrideKey(type: classifierType, name: name)
        let oldScope = currentScope(for: classifierType, name: name, default: defaultScope)
        let oldFolderName = currentFolderName(
            for: classifierType,
            name: name,
            default: defaultScope,
            defaultFolderName: defaultFolderName
        )
        scopeOverrides[key] = newScope

        // TrainerView.swift: a trainer drawn from TeamTraining.swift's fixtures never saves.
        guard let feedId = feed?.id, TeamTrainingFixtures.state == nil else { return }
        cache.appDelegate.changeClassifierScope(
            classifierType,
            value: name,
            feedId: feedId,
            score: Int(score.rawValue),
            oldScope: oldScope.rawValue,
            oldFolderName: oldFolderName,
            scope: newScope.rawValue,
            folderName: newScope == .folder ? currentFolderName : ""
        )
    }

    // MARK: - Classifiers

    var titles: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.titles ?? []
        } else {
            return feed?.titles ?? []
        }
    }

    var authors: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.authors ?? []
        } else {
            return feed?.authors ?? []
        }
    }

    var authorRegexes: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.authorRegexes ?? []
        } else {
            return feed?.authorRegex ?? []
        }
    }

    var tags: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.tags ?? []
        } else {
            return feed?.tags ?? []
        }
    }

    var titleRegexes: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.titleRegexes ?? []
        } else {
            return feed?.titleRegex ?? []
        }
    }

    var texts: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.texts ?? []
        } else {
            return feed?.texts ?? []
        }
    }

    var textRegexes: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.textRegexes ?? []
        } else {
            return feed?.textRegex ?? []
        }
    }

    var urls: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.urls ?? []
        } else {
            return feed?.urls ?? []
        }
    }

    var urlRegexes: [Feed.Training] {
        if interaction.isStoryTrainer {
            return cache.selected?.urlRegexes ?? []
        } else {
            return feed?.urlRegex ?? []
        }
    }

}

//#Preview {
//    TrainerViewController()
//}

extension ClassifierFolderPath {
    /// TrainerView.swift's folder for the site being trained, which every folder scope it saves names. It lives here,
    /// not in ClassifierScope.swift, because Package.swift compiles that file without NewsBlurAppDelegate.
    @MainActor static func serverPath(forFeed feedId: String, appDelegate: NewsBlurAppDelegate) -> String {
        serverPath(forFeed: feedId, folderOrder: appDelegate.dictFoldersArray as? [String] ?? [],
                   folders: appDelegate.dictFolders as? [String: Any] ?? [:])
    }
}
