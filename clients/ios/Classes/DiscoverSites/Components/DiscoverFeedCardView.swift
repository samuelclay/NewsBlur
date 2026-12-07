//
//  DiscoverFeedCardView.swift
//  NewsBlur
//
//  Created by Claude on 2026-03-05.
//  Copyright 2026 NewsBlur. All rights reserved.
//

import SwiftUI

@available(iOS 15.0, *)
struct DiscoverFeedCardView: View {
    @EnvironmentObject var discovery: DiscoverSitesViewModel
    @ObservedObject private var appearance = DiscoverStoryAppearanceObserver.shared
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let feed: DiscoverPopularFeed
    var showStories: Bool = false
    var selection: Binding<Bool>? = nil
    var selectionStatus: String? = nil
    var onTryFeed: ((DiscoverPopularFeed) -> Void)?
    var onOpenStory: ((DiscoverPopularFeed, DiscoverStory) -> Void)?
    var onAddFeed: ((DiscoverPopularFeed) -> Void)?
    // DiscoverFeedCardView.swift lets a Describe result decorate the shared card with the judge's verdict and the
    // story titles stored with the search, which have no story hashes to open.
    var verdict: DescribeResult? = nil
    var headlines: [DescribeResultStory] = []

    @ViewBuilder
    var body: some View {
        if let selection, selectionStatus == nil {
            // DiscoverFeedCardView.swift treats the entire chooser card as one selection control.
            Button { selection.wrappedValue.toggle() } label: {
                cardContent
                    .contentShape(RoundedRectangle(cornerRadius: 14))
                    .opacity(selection.wrappedValue ? 1 : 0.5)
            }
            .buttonStyle(DiscoverBundleSelectionButtonStyle())
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.18), value: selection.wrappedValue)
            .accessibilityLabel(String(format: NBLocalization.text("Include %@"), feed.feedTitle))
            .accessibilityValue(selection.wrappedValue ? NBLocalization.text("Included in bundle") : NBLocalization.text("Not included in bundle"))
            .accessibilityAddTraits(selection.wrappedValue ? .isSelected : [])
            .accessibilityIdentifier("discover-bundle-feed-\(feed.id)")
        } else {
            cardContent
        }
    }

    private var cardContent: some View {
        let cardShape = RoundedRectangle(cornerRadius: 14, style: .continuous)
        let revision = appearance.revision
        return VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 12) {
                HStack(alignment: .top, spacing: 12) {
                    DiscoverFeedIconView(feed: feed)
                        .frame(width: 32, height: 32)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(feed.feedTitle.isEmpty ? feed.feedAddress : feed.feedTitle)
                            .font(.headline)
                            .foregroundColor(DiscoverColors.textPrimary)
                            .lineLimit(2)
                        Text(URL(string: feed.feedLink.isEmpty ? feed.feedAddress : feed.feedLink)?.host ?? feed.feedAddress)
                            .font(.caption)
                            .foregroundColor(DiscoverColors.textSecondary)
                            .lineLimit(1)
                    }
                    Spacer(minLength: 0)
                }
                if let verdict {
                    verdictView(verdict)
                }
                if hasStatistics {
                    statisticsView
                }

                if let description = feed.rawFeedDict["description"] as? String, !description.isEmpty {
                    Text(description)
                        .font(.subheadline)
                        .foregroundColor(DiscoverColors.textSecondary)
                        .lineLimit(3)
                }
            }
            .padding(.horizontal, 16)
            .padding(.top, 16)
            .padding(.bottom, 12)

            if !headlines.isEmpty {
                hairlineDivider
                storyRowsSection {
                    let visibleHeadlines = Array(headlines.prefix(3))
                    ForEach(Array(visibleHeadlines.enumerated()), id: \.element.id) { index, headline in
                        let isLast = index == visibleHeadlines.count - 1
                        headlineRow(headline, index: index + 1, isLast: isLast, appearanceRevision: revision)
                        if !isLast && StoryRowLayout.usesTableSeparator {
                            hairlineDivider
                        }
                    }
                }
            }

            if showStories && !feed.stories.isEmpty {
                hairlineDivider
                storyRowsSection {
                    let visibleStories = Array(feed.stories.prefix(3))
                    ForEach(Array(visibleStories.enumerated()), id: \.element.id) { index, story in
                        let isLast = index == visibleStories.count - 1
                        if let onOpenStory, selection == nil {
                            let isSelected = discovery.selectedPreviewStoryID == story.id
                            Button { onOpenStory(feed, story) } label: {
                                storyRow(story, index: index + 1, isSelected: isSelected, isLast: isLast,
                                         appearanceRevision: revision)
                            }
                            .buttonStyle(DiscoverStoryButtonStyle(isSelected: isSelected))
                            .disabled(discovery.isPreparingPreview)
                            .accessibilityIdentifier("discover-story-\(story.id)")
                            .accessibilityAddTraits(isSelected ? .isSelected : [])
                        } else {
                            storyRow(story, index: index + 1, isSelected: false, isLast: isLast,
                                     appearanceRevision: revision)
                        }
                        if !isLast && StoryRowLayout.usesTableSeparator {
                            hairlineDivider
                        }
                    }
                }
            }

            hairlineDivider
            HStack(spacing: 8) {
                if let onTryFeed, selection == nil {
                    Button(action: { onTryFeed(feed) }) {
                        Label(NBLocalization.text("Try"), systemImage: "doc.text.magnifyingglass")
                            .frame(minWidth: 62, minHeight: 44)
                    }
                    .fixedSize(horizontal: true, vertical: false)
                    .accessibilityLabel(String(format: NBLocalization.text("Try %@"), feed.feedTitle))
                    .accessibilityIdentifier("discover-try-feed-\(feed.id)")
                    .disabled(discovery.isPreparingPreview)
                    .foregroundColor(DiscoverColors.tryButtonText)
                }
                if let selection {
                    if let selectionStatus {
                        Label(selectionStatus, systemImage: "checkmark.circle.fill")
                            .foregroundColor(DiscoverColors.accent).frame(minHeight: 44)
                    } else {
                        Label(selection.wrappedValue ? NBLocalization.text("Included in bundle") : NBLocalization.text("Include in bundle"),
                              systemImage: selection.wrappedValue ? "checkmark.circle.fill" : "circle")
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .foregroundColor(DiscoverColors.accent)
                    }
                } else if isSubscribed {
                    Spacer(minLength: 0)
                    Label(NBLocalization.text("Subscribed"), systemImage: "checkmark.circle.fill")
                        .foregroundColor(DiscoverColors.accent)
                        .frame(minHeight: 44)
                } else {
                    Spacer(minLength: 16)
                    DiscoverFolderPicker(viewModel: discovery,
                                         identifier: "discover-folder-picker-\(feed.id)")
                    Button(action: { onAddFeed?(feed) }) {
                        Label(NBLocalization.text("Add"), systemImage: "plus")
                            .padding(.horizontal, 16)
                            .frame(minHeight: 44)
                            .foregroundColor(.white)
                            .background(DiscoverColors.accent, in: RoundedRectangle(cornerRadius: 10))
                    }
                    .fixedSize(horizontal: true, vertical: false)
                    .accessibilityLabel(String(format: NBLocalization.text("Add %@"), feed.feedTitle))
                    .accessibilityIdentifier("discover-add-feed-\(feed.id)")
                    .disabled(discovery.isAdding)
                }
            }
            .font(.subheadline.weight(.semibold))
            .buttonStyle(.plain)
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 16)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .clipShape(cardShape)
        .windowLightCard(cornerRadius: 14)
    }

    private var hairlineDivider: some View {
        Rectangle()
            .fill(DiscoverColors.separator)
            .frame(height: 0.75)
    }

    @ViewBuilder
    private func storyRowsSection<Content: View>(@ViewBuilder content: () -> Content) -> some View {
        let isCard = StoryRowLayout.name == "card"
        let isBlock = StoryRowLayout.drawsBlock
        VStack(alignment: .leading, spacing: 0) {
            content()
        }
        .padding(.vertical, isBlock ? 4 : 0)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(isCard ? Color(uiColor: StoryRowLayout.groundColor(for: WindowLightSheetPalette.uiSurface)) : Color.clear)
    }

    // MARK: - Statistics

    private var statisticsView: some View {
        Group {
            if let freshness = feed.freshness() {
                if #available(iOS 16.0, *) {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 12) {
                            if hasCounts { countsView }
                            freshnessView(freshness)
                        }
                        .fixedSize(horizontal: true, vertical: false)
                        stackedStatistics(freshness)
                    }
                } else {
                    stackedStatistics(freshness)
                }
            } else if hasCounts {
                countsView
            }
        }
        .font(.caption)
        .foregroundColor(DiscoverColors.textSecondary)
    }

    // DiscoverFeedCardView.swift leaves out a count with nothing to say, so a feed nobody subscribes to and that
    // posts no stories a month shows only its freshness, with no empty slot or spacing before it.
    private var hasCounts: Bool {
        feed.numSubscribers > 0 || feed.averageStoriesPerMonth > 0
    }

    private var hasStatistics: Bool {
        hasCounts || feed.freshness() != nil
    }

    private var countsView: some View {
        HStack(spacing: 12) {
            if let subscriberLabel = feed.subscriberLabel {
                Label(subscriberLabel, systemImage: "person.2")
                    .accessibilityIdentifier("discover-subscribers-\(feed.id)")
            }
            if feed.averageStoriesPerMonth > 0 {
                Text(verbatim: NBLocalization.plural("%@ stories/month", groupedCount: feed.averageStoriesPerMonth))
                    .accessibilityIdentifier("discover-story-count-\(feed.id)")
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private func stackedStatistics(_ freshness: DiscoverFeedFreshness) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            if hasCounts { countsView }
            freshnessView(freshness)
        }
    }

    private func freshnessView(_ freshness: DiscoverFeedFreshness) -> some View {
        HStack(spacing: 6) {
            Circle()
                .fill(DiscoverColors.freshnessDot(freshness.status))
                .frame(width: 6, height: 6)
                .accessibilityHidden(true)
            Text(freshness.label)
                .foregroundColor(DiscoverColors.freshnessText(freshness.status))
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("discover-freshness-\(feed.id)")
    }

    // MARK: - Describe Verdict

    // DiscoverFeedCardView.swift follows the describe_feeds_view.js card tags: a score pill, a source badge and the reason.
    private func verdictView(_ verdict: DescribeResult) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(verdict.scoreLabel)
                    .font(.caption.weight(.bold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(DiscoverColors.scoreBackground(verdict.scoreTone), in: Capsule())
                    .foregroundColor(DiscoverColors.scoreText(verdict.scoreTone))
                    .accessibilityLabel(verdict.judged
                        ? String(format: NBLocalization.text("Match score %@"), verdict.scoreLabel) : verdict.scoreLabel)
                    .accessibilityIdentifier("discover-describe-score-\(feed.id)")
                Label(verdict.sourceLabel, systemImage: verdict.isFromWeb ? "globe" : "dot.radiowaves.up.forward")
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(DiscoverColors.sourceBackground(fromWeb: verdict.isFromWeb), in: Capsule())
                    .foregroundColor(DiscoverColors.sourceText(fromWeb: verdict.isFromWeb))
                    .accessibilityIdentifier("discover-describe-source-\(feed.id)")
            }
            Text(verdict.reasonLabel)
                .font(.subheadline)
                .foregroundColor(verdict.hasVerdict ? DiscoverColors.textPrimary : DiscoverColors.textSecondary)
                .lineLimit(4)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("discover-describe-reason-\(feed.id)")
        }
    }

    private func headlineRow(_ headline: DescribeResultStory, index: Int, isLast: Bool,
                             appearanceRevision: Int) -> some View {
        DiscoverStoryTitleRowView(
            feed: feed,
            headline: headline,
            index: index,
            isLast: isLast,
            appearanceRevision: appearanceRevision
        )
    }

    // MARK: - Story Row

    private func storyRow(_ story: DiscoverStory, index: Int, isSelected: Bool, isLast: Bool,
                          appearanceRevision: Int) -> some View {
        DiscoverStoryTitleRowView(
            feed: feed,
            story: story,
            index: index,
            isSelected: isSelected,
            isLast: isLast,
            appearanceRevision: appearanceRevision
        )
    }

    private var isSubscribed: Bool {
        if discovery.addedFeedURLs.contains(feed.feedAddress) { return true }

        guard let appDelegate = NewsBlurAppDelegate.shared() else { return false }
        return appDelegate.dictFeeds?.object(forKey: feed.id) != nil
    }
}

// DiscoverFeedCardView.swift shares the exact favicon rendering with onboarding interest cards.
@available(iOS 15.0, *)
struct DiscoverFeedIconView: View {
    let feed: DiscoverPopularFeed

    @ViewBuilder
    var body: some View {
        if let faviconData = feed.faviconData,
           !faviconData.isEmpty,
           let data = Data(base64Encoded: faviconData),
           let uiImage = UIImage(data: data) {
            Image(uiImage: uiImage)
                .resizable()
                .aspectRatio(contentMode: .fit)
                .frame(width: 24, height: 24)
                .clipShape(RoundedRectangle(cornerRadius: 4))
        } else if let faviconUrl = feed.faviconUrl, !faviconUrl.isEmpty,
                  let url = URL(string: faviconUrl, relativeTo: URL(string: NewsBlurAppDelegate.shared()?.url ?? "https://www.newsblur.com"))?.absoluteURL {
            AsyncImage(url: url) { phase in
                switch phase {
                case .success(let image):
                    image
                        .resizable()
                        .aspectRatio(contentMode: .fit)
                        .clipShape(RoundedRectangle(cornerRadius: 4))
                case .failure:
                    defaultFavicon
                default:
                    defaultFavicon
                        .opacity(0.4)
                }
            }
        } else {
            defaultFavicon
        }
    }

    private var defaultFavicon: some View {
        Image(systemName: "globe")
            .font(.system(size: 14))
            .foregroundColor(DiscoverColors.textSecondary)
            .frame(width: 24, height: 24)
    }
}

@available(iOS 15.0, *)
private struct DiscoverBundleSelectionButtonStyle: PrimitiveButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        // DiscoverFeedCardView.swift requires a completed tap: releasing a scroll inside
        // a large plain Button can otherwise change the bundle's selection on iOS 26.
        configuration.label
            .onTapGesture { configuration.trigger() }
            .accessibilityAction { configuration.trigger() }
    }
}

@available(iOS 15.0, *)
private struct DiscoverStoryButtonStyle: ButtonStyle {
    let isSelected: Bool

    func makeBody(configuration: Configuration) -> some View {
        // DiscoverFeedCardView.swift lets block layouts draw their native site-color selection ring inside
        // FeedDetailTableCell, while edge-to-edge list rows get a subtle tint overlay for selection and press.
        let usesBlockRing = StoryRowLayout.drawsBlock
        let overlayOpacity: Double = usesBlockRing ? 0 : (configuration.isPressed ? 0.14 : (isSelected ? 0.08 : 0))
        configuration.label
            .overlay(
                Rectangle()
                    .fill(DiscoverColors.accent.opacity(overlayOpacity))
                    .allowsHitTesting(false)
            )
            .opacity(usesBlockRing && configuration.isPressed ? 0.92 : 1)
    }
}

@available(iOS 15.0, *)
struct DiscoverFolderPicker: View {
    @ObservedObject var viewModel: DiscoverSitesViewModel
    let identifier: String

    var body: some View {
        Menu {
            Button { viewModel.selectedFolder = "" } label: {
                Label(NBLocalization.text("Top Level"), systemImage: viewModel.selectedFolder.isEmpty ? "checkmark" : "folder")
            }
            ForEach(viewModel.folders, id: \.self) { folder in
                Button { viewModel.selectedFolder = folder } label: {
                    Label(viewModel.folderDisplayName(folder),
                          systemImage: viewModel.selectedFolder == folder ? "checkmark" : "folder")
                }
            }
        } label: {
            HStack(spacing: 6) {
                Text(viewModel.selectedFolder.isEmpty ? NBLocalization.text("Top Level") : viewModel.displayFolder)
                    .font(.subheadline)
                    .lineLimit(1)
                    .truncationMode(.tail)
                Image(systemName: "chevron.down")
                    .font(.caption2)
            }
            .foregroundColor(DiscoverColors.textPrimary)
            .padding(.horizontal, 10)
            .frame(minHeight: 44)
            .background(DiscoverColors.textFieldBackground, in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(DiscoverColors.border, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(NBLocalization.text("Add to folder"))
        .accessibilityValue(viewModel.displayFolder)
        .accessibilityIdentifier(identifier)
    }
}
