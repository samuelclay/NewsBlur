//
//  FeedDetailCardView.swift
//  NewsBlur
//
//  Created by David Sinclair on 2023-02-01.
//  Copyright © 2023 NewsBlur. All rights reserved.
//

import SwiftUI

/// Card view within the feed detail view, representing a story row in list layout or a story card in grid layout.
struct CardView: View {
    let feedDetailInteraction: FeedDetailInteraction

    let cache: StoryCache

    let dash: DashList?

    // @ObservedObject so grid/list cards re-dim when `story.isRead` flips
    // without needing a full StoryCache rebuild. See Story.swift.
    @ObservedObject var story: Story
    var listWidth: CGFloat? = nil
    var isInlineListHeader: Bool = false

    @State private var swipeDragOffset: CGFloat = 0
    @State private var settledSwipeOffset: CGFloat = 0
    @Environment(\.accessibilityReduceMotion) private var accessibilityReduceMotion
    @AppStorage("story_title_swipe_right") private var rightSwipe = "back"
    @AppStorage("story_title_swipe_left") private var leftSwipe = "read"
    @AppStorage("enable_story_swipes") private var swipeActionsEnabled = true
    @AppStorage("long_press_story_title") private var longPressAction = "show_actions"

    private var rightAction: StoryTitleSwipeAction { StoryTitleSwipePreference.action(rightSwipe, fallback: .back) }
    private var leftAction: StoryTitleSwipeAction { StoryTitleSwipePreference.action(leftSwipe, fallback: .read) }
    private var usesCustomSwipes: Bool { rightAction != .back || leftAction != .menu }
    
    var body: some View {
        ZStack {
            if isInlineListHeader {
                standardCardBody
                    .background(nonGridRowBackgroundColor)
                    // FeedDetailCardView.swift rebinds nested observers when StoryCache replaces a same-ID model.
                    .id(ObjectIdentifier(story))
                    // NewStoriesPill.swift animates only the cards' places when new stories arrive, not this swap.
                    .withoutNewStoryArrivalAnimation()
                    .overlay(alignment: .topTrailing) {
                        InlineListCollapseChevron(cache: cache)
                    }
                    .contentShape(Rectangle())
                    .onTapGesture {
                        guard cache.inlineStoryPhase != .collapsing && cache.inlineStoryPhase != .collapsed else {
                            return
                        }
                        feedDetailInteraction.hid(story: story)
                    }
            } else if story.isClusterStory {
                clusterCardBody
                    .contentShape(Rectangle())
                    .onTapGesture {
                        feedDetailInteraction.tapped(story: story, in: dash)
                    }
            } else if usesCustomSwipes && swipeActionsEnabled {
                StoryTitleSwipeView(cache: cache, storyID: story.id,
                                      rightAction: rightAction, leftAction: leftAction,
                                      isSaved: story.isSaved, isRead: story.isRead,
                                      canMarkRead: story.isReadAvailable,
                                      perform: performSwipeAction,
                                      open: { feedDetailInteraction.tapped(story: story, in: dash) }) {
                    standardCardBody.background(nonGridRowBackgroundColor)
                        // FeedDetailCardView.swift rebinds nested observers when StoryCache replaces a same-ID model.
                        .id(ObjectIdentifier(story))
                        // NewStoriesPill.swift animates only the cards' places when new stories arrive, not this swap.
                        .withoutNewStoryArrivalAnimation()
                }
                .accessibilityElement(children: .combine)
                .accessibilityValue(storyAccessibilityValue)
                .accessibilityAction(named: Text(story.isSaved ? NBLocalization.text("Unsave") : NBLocalization.text("Save")), toggleSavedState)
                .accessibilityAction(named: Text(story.isRead ? NBLocalization.text("Mark Unread") : NBLocalization.text("Mark Read")), toggleReadState)
            } else if cache.isNonGridStoryTitlesLayout {
                swipeableStandardCardBody
            } else {
                standardCardBody
                    .contentShape(Rectangle())
                    .onTapGesture {
                        feedDetailInteraction.tapped(story: story, in: dash)
                    }
            }
        }
        .modifier(ReaderEntrance(session: cache.motionSession, key: story.hash))
        .if(!isInlineListHeader && !story.isClusterStory && !cache.isNonGridStoryTitlesLayout && !usesCustomSwipes && swipeActionsEnabled) { view in
            view.swipeActions(edge: .trailing, allowsFullSwipe: true) {
                Button {
                    toggleReadState()
                } label: {
                    Label(story.isRead ? NBLocalization.text("Mark Unread") : NBLocalization.text("Mark Read"),
                          image: story.isRead ? "indicator-unread" : "indicator-read")
                }
                .tint(Color.themed([story.isRead ? 0xD4A020 : 0x4CAF50,
                                    story.isRead ? 0xC89628 : 0x4A9648,
                                    story.isRead ? 0xBF8C1C : 0x2E7D32,
                                    story.isRead ? 0xA67C00 : 0x1B5E20]))

                Button {
                    toggleSavedState()
                } label: {
                    Label(story.isSaved ? NBLocalization.text("Unsave") : NBLocalization.text("Save"), image: "saved-stories")
                }
                .tint(Color.themed([story.isSaved ? 0x00838F : 0x26C6DA,
                                    story.isSaved ? 0x007A86 : 0x1FB5C8,
                                    story.isSaved ? 0x00636E : 0x0FA3B5,
                                    story.isSaved ? 0x004A52 : 0x0B8FA0]))

                Button {
                    shareStory()
                } label: {
                    Label(NBLocalization.text("Share"), image: "email")
                }
                .tint(Color.themed([0x8E8E93, 0x847A6E, 0x545458, 0x48484A]))
            }
        }
        .if(!story.isClusterStory && (longPressAction == "show_actions" || cache.appDelegate.isMac)) { view in
            view.contextMenu {
                if let controller = cache.appDelegate.feedDetailViewController {
                    RowMenuContent(groups: RowActionMenus.story(story, controller: controller,
                                                                source: controller.view,
                                                                dashboard: cache.isDashboard))
                }
            }
        }
        .if(!story.isClusterStory && longPressAction != "show_actions" && !cache.appDelegate.isMac) { view in
            // FeedDetailCardView.swift lets a held shortcut win over StoryTitleSwipeView's tap.
            view.highPriorityGesture(LongPressGesture().onEnded { _ in
                RowActionMenus.performStoryShortcut(story, controller: cache.appDelegate.feedDetailViewController)
            })
        }
        .accessibilityIdentifier(storyAccessibilityIdentifier)
        .accessibilityElement(children: .contain)
    }

    private var storyAccessibilityIdentifier: String {
        "story-row-\(story.hash.isEmpty ? story.id : story.hash)"
    }

    private var storyAccessibilityValue: String {
        String(format: NBLocalization.text("%1$@, %2$@"),
               story.isRead ? NBLocalization.text("Read") : NBLocalization.text("Unread"),
               story.isSaved ? NBLocalization.text("Saved") : NBLocalization.text("Unsaved"))
    }

    @ViewBuilder
    private var standardCardBody: some View {
        if dash == nil, !cache.isDashboard, cache.isList || cache.isNonGridStoryTitlesLayout,
           !cache.appDelegate.storiesCollection.isDailyBriefing {
            ListStoryRow(
                story: story,
                image: previewImage,
                width: listWidth,
                suppressesSelectionHighlight: isInlineListHeader
            )
        } else {
            cardContent
        }
    }

    private var cardReadOpacity: Double {
        story.isRead ? Double(ReaderAppearance.readOpacity) : 1.0
    }

    private var readFadeAnimation: Animation? {
        StoryReadFade.animation(reduceMotion: accessibilityReduceMotion)
    }

    private var cardContent: some View {
        let keepsSelectionBackground = cache.isNonGridStoryTitlesLayout && !cache.isDashboard && story.isSelected
        return ZStack(alignment: .leading) {
            if keepsSelectionBackground {
                Rectangle().foregroundColor(highlightColor)
            }

            ZStack(alignment: .leading) {
                if !keepsSelectionBackground && (story.isSelected || cache.isGrid || cache.isDashboard) {
                    if cache.isNonGridStoryTitlesLayout || cache.isDashboard {
                        Rectangle().foregroundColor(highlightColor)
                    } else {
                        RoundedRectangle(cornerRadius: 10).foregroundColor(highlightColor)
                    }
                }

                CardFeedBarView(cache: cache, story: story)
                    .padding(.leading, 2)

                VStack(spacing: 0) {
                    if cache.isGrid, let previewImage {
                        gridPreview(image: previewImage)
                    }

                    HStack {
                        if !cache.isGrid, cache.settings.preview.isLeft, let previewImage {
                            listPreview(image: previewImage)
                        }

                        CardContentView(cache: cache, story: story)
                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                            .padding(.leading, cache.isNonGridStoryTitlesLayout ? 8 : (cache.settings.spacing == .compact ? 8 : 14))
                            .padding(.trailing, cache.isNonGridStoryTitlesLayout ? 6 : (cache.settings.spacing == .compact ? 6 : 8))
                            .padding([.top, .bottom], cache.isNonGridStoryTitlesLayout ? (cache.settings.spacing == .compact ? 8 : 10) : (cache.settings.spacing == .compact ? 10 : 15))

                        if !cache.isGrid, !cache.settings.preview.isLeft, let previewImage {
                            listPreview(image: previewImage)
                        }
                    }
                }
            }
            .compositingGroup()
            .opacity(cardReadOpacity)
            .animation(readFadeAnimation, value: cardReadOpacity)
            .animation(readFadeAnimation, value: story.isRead)
        }
        .if(cache.isGrid || cache.isDashboard) { view in
            view.clipShape(RoundedRectangle(cornerRadius: 10))
        }
        .if(story.isSelected && !cache.isNonGridStoryTitlesLayout) { view in
            view.padding(10)
        }
    }

    private var swipeableStandardCardBody: some View {
        ZStack(alignment: .trailing) {
            if areSwipeActionsVisible {
                swipeActionButtons
            }

            standardCardBody
                // FeedDetailCardView.swift rebinds nested observers when a menu action replaces the Story model.
                .id(ObjectIdentifier(story))
                // NewStoriesPill.swift animates only the cards' places when new stories arrive, not this swap.
                .withoutNewStoryArrivalAnimation()
                .background(nonGridRowBackgroundColor)
                .frame(maxWidth: .infinity, alignment: .leading)
                .offset(x: swipeOffset)
                .contentShape(Rectangle())
                .onTapGesture {
                    if isSwipeRowOpen {
                        closeSwipeActions()
                    } else {
                        feedDetailInteraction.tapped(story: story, in: dash)
                    }
                }
                // FeedDetailCardView.swift disables the tap gesture with its content so exposed action buttons receive taps.
                .allowsHitTesting(!isSwipeRowOpen)
                // FeedDetailCardView.swift groups only the story so the exposed menu buttons remain individually accessible.
                .accessibilityElement(children: .combine)
                .accessibilityValue(storyAccessibilityValue)
        }
        .clipped()
        .onChange(of: cache.openSwipeStoryID) { newValue in
            guard newValue != story.id else { return }

            swipeDragOffset = 0
            settledSwipeOffset = 0
        }
        .simultaneousGesture(
            DragGesture(minimumDistance: 12, coordinateSpace: .local)
                .onChanged { value in
                    guard shouldTrackSwipe(for: value) else { return }

                    if cache.openSwipeStoryID != story.id {
                        cache.openSwipeStoryID = story.id
                        settledSwipeOffset = 0
                    }

                    swipeDragOffset = value.translation.width
                }
                .onEnded { value in
                    handleSwipeEnded(for: value)
                }
        )
    }

    private var clusterCardBody: some View {
        let palette = StoryCardPalette.current
        let text = StoryCardText(palette: palette, background: UIColor(clusterBackgroundColor), opacity: 1.0)
        let tightLayout = dash == nil && (listWidth ?? .infinity) < 320
        return ZStack(alignment: .leading) {
            Rectangle()
                .foregroundColor(clusterListBackgroundColor)

            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: cache.settings.spacing == .compact ? 6 : 8)
                    .foregroundColor(clusterBackgroundColor)

                CardFeedBarView(cache: cache, story: story)
                    .padding(.leading, 2)

                HStack(spacing: tightLayout ? 4 : 8) {
                    if let indicatorImage = clusterIndicatorImage {
                        Image(uiImage: indicatorImage)
                            .resizable()
                            .frame(width: story.score == 0 ? 10 : 12, height: story.score == 0 ? 10 : 12)
                    }

                    if let favicon = story.feed?.image {
                        Image(uiImage: favicon)
                            .resizable()
                            .frame(width: 16, height: 16)
                    }

                    Text(story.title)
                        .font(Font.custom("WhitneySSm-Medium", size: 13, relativeTo: .caption))
                        .foregroundColor(dash == nil ? text.tone("dark") : clusterTitleColor)
                        .lineLimit(1)
                        .truncationMode(.tail)

                    if !clusterBadgeText.isEmpty {
                        Text(clusterBadgeText)
                            .font(Font.custom("WhitneySSm-Medium", size: 9, relativeTo: .caption2))
                            .foregroundColor(dash == nil ? text.badge(clusterBadgeColor) : clusterBadgeColor)
                            .kerning(0.45)
                            .lineLimit(1)
                            .padding(.horizontal, tightLayout ? 4 : 7)
                            .frame(height: 16)
                            .overlay(
                                Capsule()
                                    .stroke(clusterBadgeColor, lineWidth: 1)
                            )
                            .layoutPriority(dash == nil ? 1 : 0)
                    }

                    Spacer(minLength: 4)

                    if let previewImage = clusterPreviewImage {
                        Image(uiImage: previewImage)
                            .resizable()
                            .scaledToFill()
                            .frame(width: 24, height: 24)
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                    }

                    Text(story.dateString)
                        .font(Font.custom("WhitneySSm-Medium", size: 10, relativeTo: .caption2))
                        .foregroundColor(dash == nil ? text.tone("light") : clusterMetaColor)
                        .lineLimit(1)
                        .layoutPriority(dash == nil ? 1 : 0)
                }
                .padding(.leading, tightLayout ? 11 : 13)
                .padding(.trailing, tightLayout ? 6 : 12)
            }
            .compositingGroup()
            .opacity(cardReadOpacity)
            .animation(readFadeAnimation, value: cardReadOpacity)
            .animation(readFadeAnimation, value: story.isRead)
            .padding(.leading, tightLayout ? 9 : 18)
            .padding(.trailing, tightLayout ? 5 : 10)
        }
        .frame(height: cache.settings.spacing == .compact ? 36 : 42)
    }
    
    var highlightColor: Color {
        if cache.isGrid || cache.isDashboard {
            return Color.themed([0xFDFCFA, 0xFAF5ED, 0x4F4F4F, 0x000000])
        } else {
            return Color.themed([0xFFFDEF, 0xEEE0CE, 0x303A40, 0x000000])
        }
    }
    
    var previewImage: UIImage? {
        guard cache.settings.preview != .none, let image = cache.appDelegate.cachedImage(forStoryHash: story.hash), image.isKind(of: UIImage.self) else {
            return nil
        }

        return image
    }

    var clusterPreviewImage: UIImage? {
        guard let image = cache.appDelegate.cachedImage(forStoryHash: story.hash), image.isKind(of: UIImage.self) else {
            return nil
        }

        return image
    }

    var clusterIndicatorImage: UIImage? {
        UIImage(named: StoryClusterDisplayDecision.indicatorImageName(forScore: story.score))
    }

    var clusterBadgeText: String {
        StoryClusterDisplayDecision.clusterTierBadgeText(forValue: story.clusterTier)
    }

    var clusterListBackgroundColor: Color {
        Color.themed([0xF4F4F4, 0xF3E2CB, 0x4F4F4F, 0x000000])
    }

    var clusterBackgroundColor: Color {
        Color.themed([0xE8F0F8, 0xECDEC9, 0x363C43, 0x101418])
    }

    var clusterTitleColor: Color {
        Color.themed([0x202020, 0x333333, 0xD8D8D8, 0xD0D0D0])
    }

    var clusterMetaColor: Color {
        Color.themed([0x808080, 0x8B7B6B, 0xA0A0A0, 0x8F8F8F])
    }

    var clusterBadgeColor: Color {
        if story.clusterTier == "title" {
            return Color.themed([0x5A8C6A, 0x6E865F, 0x7DC99A, 0x7DC99A])
        } else {
            return Color.themed([0xA88246, 0x9B7540, 0xD2A76B, 0xD2A76B])
        }
    }

    private var swipeOffset: CGFloat {
        clampedSwipeOffset(displayedSettledSwipeOffset + swipeDragOffset)
    }

    private var swipeActionWidth: CGFloat {
        84
    }

    private var maxSwipeOffset: CGFloat {
        swipeActionWidth * 3
    }

    private var openSwipeThreshold: CGFloat {
        maxSwipeOffset * 0.45
    }

    private var fullSwipeThreshold: CGFloat {
        maxSwipeOffset * 0.9
    }

    private var swipeAnimation: Animation {
        .spring(response: 0.28, dampingFraction: 0.88)
    }

    private var isSwipeRowOpen: Bool {
        cache.openSwipeStoryID == story.id && settledSwipeOffset != 0
    }

    private var displayedSettledSwipeOffset: CGFloat {
        cache.openSwipeStoryID == story.id ? settledSwipeOffset : 0
    }

    private var areSwipeActionsVisible: Bool {
        swipeOffset < -1
    }

    private var nonGridRowBackgroundColor: Color {
        Color.themed([0xE0E0E0, 0xF3E2CB, 0x363636, 0x000000])
    }

    private var swipeActionButtons: some View {
        HStack(spacing: 0) {
            swipeActionButton(title: story.isRead ? NBLocalization.text("Mark Unread") : NBLocalization.text("Mark Read"),
                              imageName: story.isRead ? "indicator-unread" : "indicator-read",
                              tint: Color.themed([story.isRead ? 0xD4A020 : 0x4CAF50,
                                                  story.isRead ? 0xC89628 : 0x4A9648,
                                                  story.isRead ? 0xBF8C1C : 0x2E7D32,
                                                  story.isRead ? 0xA67C00 : 0x1B5E20]),
                              action: toggleReadState)

            swipeActionButton(title: story.isSaved ? NBLocalization.text("Unsave") : NBLocalization.text("Save"),
                              imageName: "saved-stories",
                              tint: Color.themed([story.isSaved ? 0x00838F : 0x26C6DA,
                                                  story.isSaved ? 0x007A86 : 0x1FB5C8,
                                                  story.isSaved ? 0x00636E : 0x0FA3B5,
                                                  story.isSaved ? 0x004A52 : 0x0B8FA0]),
                              action: toggleSavedState)

            swipeActionButton(title: NBLocalization.text("Share"),
                              imageName: "email",
                              tint: Color.themed([0x8E8E93, 0x847A6E, 0x545458, 0x48484A]),
                              action: shareStory)
        }
        .frame(width: maxSwipeOffset)
        .frame(maxHeight: .infinity, alignment: .trailing)
    }

    private func swipeActionButton(title: String, imageName: String, tint: Color, action: @escaping () -> Void) -> some View {
        Button {
            action()
            closeSwipeActions()
        } label: {
            VStack(spacing: 4) {
                if let image = UIImage(named: imageName) {
                    Image(uiImage: image)
                        .renderingMode(.template)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 18, height: 18)
                }

                Text(title)
                    .font(Font.custom("WhitneySSm-Medium", size: 11, relativeTo: .caption2))
                    .lineLimit(2)
                    .multilineTextAlignment(.center)
            }
            .foregroundColor(.white)
            .frame(width: swipeActionWidth)
            .frame(maxHeight: .infinity)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .background(tint)
    }

    private func shouldTrackSwipe(for value: DragGesture.Value) -> Bool {
        guard swipeActionsEnabled else { return false }
        let horizontal = value.translation.width
        let vertical = value.translation.height

        guard abs(horizontal) > abs(vertical) else { return false }
        if !isSwipeRowOpen {
            return horizontal < 0
        }

        return true
    }

    private func handleSwipeEnded(for value: DragGesture.Value) {
        defer {
            swipeDragOffset = 0
        }

        guard shouldTrackSwipe(for: value) else {
            if value.translation.width > 32, isSwipeRowOpen {
                closeSwipeActions()
            }
            return
        }

        let proposedOffset = clampedSwipeOffset(displayedSettledSwipeOffset + value.translation.width)
        let predictedOffset = clampedSwipeOffset(displayedSettledSwipeOffset + value.predictedEndTranslation.width)

        if predictedOffset <= -fullSwipeThreshold {
            toggleReadState()
            closeSwipeActions()
            return
        }

        withAnimation(swipeAnimation) {
            if proposedOffset <= -openSwipeThreshold {
                cache.openSwipeStoryID = story.id
                settledSwipeOffset = -maxSwipeOffset
            } else {
                closeSwipeActions(animated: false)
            }
        }
    }

    private func closeSwipeActions() {
        closeSwipeActions(animated: true)
    }

    private func closeSwipeActions(animated: Bool) {
        let update = {
            if cache.openSwipeStoryID == story.id {
                cache.openSwipeStoryID = nil
            }

            swipeDragOffset = 0
            settledSwipeOffset = 0
        }

        guard animated else {
            update()
            return
        }

        withAnimation(swipeAnimation) {
            update()
        }
    }

    private func clampedSwipeOffset(_ candidate: CGFloat) -> CGFloat {
        min(0, max(-maxSwipeOffset, candidate))
    }

    private func performSwipeAction(_ action: StoryTitleSwipeAction) {
        switch action {
        case .read: toggleReadState()
        case .save: toggleSavedState()
        case .share: shareStory()
        case .back: cache.appDelegate.showFeedsList(animated: true)
        case .menu: break
        }
    }

    private func toggleReadState() {
        cache.appDelegate.storiesCollection.toggleStoryUnread(story.dictionary)
        let hash = story.hash.isEmpty ? story.id : story.hash
        // FeedDetailCardView.swift refreshes the existing Story in place so the read fade starts immediately.
        let refreshed = cache.appDelegate.feedDetailViewController?.refreshVisibleReadState(forStoryHash: hash)
            ?? cache.refreshReadState(forStoryHash: hash)
        if !refreshed {
            cache.appDelegate.feedDetailViewController?.reload()
        }
    }

    private func toggleSavedState() {
        cache.appDelegate.storiesCollection.toggleStorySaved(story.dictionary)
        cache.appDelegate.feedDetailViewController.reload()
    }

    private func shareStory() {
        cache.appDelegate.activeStory = story.dictionary
        cache.appDelegate.showSend(to: cache.appDelegate.feedDetailViewController,
                                   sender: cache.appDelegate.feedDetailViewController.view)
    }
    
    @ViewBuilder
    func gridPreview(image: UIImage) -> some View {
        Image(uiImage: image)
            .resizable()
            .scaledToFill()
            .frame(height: (cache.settings.gridHeight ?? 300) / 3)
            .cornerRadius(10, corners: .topRight)
            .padding(0)
            .padding(.leading, 8)
    }
    
    @ViewBuilder
    func listPreview(image: UIImage) -> some View {
        let isLeft = cache.settings.preview.isLeft
        
        if cache.isNonGridStoryTitlesLayout {
            if cache.settings.preview.isSmall {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: 60, height: 48)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                    .padding(.vertical, 14)
                    .padding(.leading, isLeft ? 14 : 0)
                    .padding(.trailing, isLeft ? 0 : 14)
            } else {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: listPreviewWidth)
                    .frame(maxHeight: .infinity)
                    .clipped()
                    .padding(.leading, isLeft ? 2 : 0)
            }
        } else if cache.settings.preview.isSmall {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
                .frame(width: listPreviewWidth)
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .padding([.top, .bottom], 10)
                .padding(.leading, isLeft ? 15 : -10)
                .padding(.trailing, isLeft ? -10 : 10)
        } else {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
                .frame(width: listPreviewWidth + 10)
                .clipped()
                .padding(.leading, isLeft ? 8 : -10)
                .padding(.trailing, isLeft ? -10 : 0)
        }
    }
    
    var listPreviewWidth: CGFloat {
        if cache.isMagazine {
            switch cache.settings.content {
                case .title:
                    return 150
                case .short:
                    return 200
                case .medium:
                    return 300
                case .long:
                    return 350
            }
        } else {
            return 80
        }
    }
}

// FeedDetailCardView.swift renders a zero-height-overhead collapse chevron overlay on the selected
// List row while its inline StoryPagesView is expanded underneath.
private struct InlineListCollapseChevron: View {
    @ObservedObject var cache: StoryCache

    var body: some View {
        let isHidden = cache.inlineStoryPhase == .collapsing || cache.inlineStoryPhase == .collapsed
        Image(systemName: "chevron.up")
            .font(.system(size: 10, weight: .semibold))
            .foregroundColor(Color.themed([0x5A5A5A, 0x5C4F3E, 0xC8C8C8, 0xB8B8B8]))
            .frame(width: 20, height: 18)
            .background(
                Capsule()
                    .fill(Color.themed([0xF5F5F3, 0xEFE1CE, 0x3C4146, 0x1E1E1E]).opacity(0.84))
            )
            .overlay(
                Capsule()
                    .stroke(Color.themed([0x000000, 0x4A3A28, 0xFFFFFF, 0xFFFFFF]).opacity(0.10), lineWidth: 0.5)
            )
            .padding(.top, 5)
            .padding(.trailing, 8)
            .opacity(isHidden ? 0 : 1)
            .animation(.easeInOut(duration: 0.14), value: cache.inlineStoryPhase)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

// FeedDetailCardView.swift keeps the SwiftUI gestures and inline reader around the same
// measured, themed title row as Split. The cell itself doesn't handle taps or swipes.
struct ListStoryRow: View {
    @ObservedObject var story: Story
    let image: UIImage?
    let width: CGFloat?
    var suppressesSelectionHighlight: Bool = false
    @ObservedObject private var appearance = StoryTitleAppearanceObserver.shared

    static func makeConfiguration(
        story: Story,
        image: UIImage?,
        appearance: StoryTitleAppearanceObserver,
        suppressesSelectionHighlight: Bool = false
    ) -> StoryTitleRowConfiguration {
        let feed = story.feed
        return StoryTitleRowConfiguration(
            storyID: story.hash,
            title: story.title,
            excerpt: story.longContent,
            authors: story.author,
            timestamp: story.timestamp,
            tags: story.dictionary["story_tags"] as? [String] ?? [],
            siteTitle: feed?.name ?? "",
            rawFeedDict: feed?.dictionary as? [String: Any] ?? [:],
            storyIndex: story.index + 1,
            textSizeOverride: nil,
            expectsImage: image != nil,
            storyImage: image,
            siteFavicon: feed?.image,
            isSelected: suppressesSelectionHighlight ? false : story.isSelected,
            isLast: false,
            minHeight: 36,
            appearanceRevision: appearance.revision,
            layoutCache: appearance.layoutCache,
            isRiver: feed?.isRiverOrSocial ?? false,
            isRead: story.isRead,
            isReadAvailable: story.isReadAvailable,
            isSaved: story.isSaved,
            isShared: story.isShared,
            score: Int32(story.score),
            rowBackgroundColor: nil
        )
    }

    var body: some View {
        let configuration = Self.makeConfiguration(
            story: story,
            image: image,
            appearance: appearance,
            suppressesSelectionHighlight: suppressesSelectionHighlight
        )
        let label = [
            configuration.isRiver && ReaderAppearance.isLinearOn("st_site") ? configuration.siteTitle : "",
            story.title,
            ReaderAppearance.isLinearOn("st_author") ? story.author : "",
            ReaderAppearance.isLinearOn("st_time") ? story.dateString : "",
            configuration.effectivePreview
        ].filter { !$0.isEmpty }
        StoryTitleRow(configuration: configuration, width: width)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(label.joined(separator: ", "))
    }
}

struct CardContentView: View {
    let cache: StoryCache

    @ObservedObject var story: Story
    @ScaledMetric(relativeTo: .caption) private var captionScale: CGFloat = 1

    var body: some View {
        VStack(alignment: .leading) {
            if let feed = story.feed {
                let showIcon = ReaderAppearance.isLinearOn("st_siteicon") && feed.image != nil
                let showSite = feed.isRiverOrSocial && ReaderAppearance.isLinearOn("st_site") && !feed.name.isEmpty
                if showIcon || showSite {
                    HStack {
                        if showIcon, let feedImage = feed.image {
                            Image(uiImage: feedImage)
                                .resizable()
                                .frame(width: 16, height: 16)
                        }
                        if showSite {
                            Text(feed.name)
                                .font(font(named: bylineFontName, size: 12))
                                .lineLimit(1)
                                .foregroundColor(feedColor)
                        }
                    }
                    .padding(.leading, cache.settings.spacing == .compact ? 20 : 24)
                }
            }
            
            HStack(alignment: .top) {
                if let unreadImage, ReaderAppearance.isLinearOn("st_dot") {
                    Image(uiImage: unreadImage)
                        .resizable()
                        .frame(width: 10, height: 10)
                        .padding(.top, 4)
                        .padding(.leading, 5)
                }
                
                VStack(alignment: .leading) {
                    HStack(alignment: .top) {
                        if story.isSaved, let image = UIImage(named: "saved-stories") {
                            Image(uiImage: image)
                                .resizable()
                                .frame(width: 16, height: 16)
                                .padding(.top, 3)
                        }
                        
                        if story.isShared, let image = UIImage(named: "share") {
                            Image(uiImage: image)
                                .resizable()
                                .frame(width: 16, height: 16)
                                .padding(.top, 3)
                        }
                        
                        Text(story.title)
                            // FeedDetailCardView.swift: cards take the title weight and size chosen for story
                            // titles (ReaderAppearance.swift), as the list rows in FeedDetailTableCell.m do.
                            .font(font(ReaderAppearance.titleFont(size: 16, read: story.isRead)))
                            .foregroundColor(titleColor)
                            .lineLimit(titleLimit)
                            .truncationMode(.tail)
                        
                        if !cache.isDashboard, cache.isList {
                            Spacer()
                            
                            Text(story.dateAndAuthor)
                                .font(font(named: bylineFontName, size: 12))
                                .foregroundColor(dateAndAuthorColor)
                                .padding([.top, .leading, .trailing], 5)
                        }
                    }
                    .padding(.bottom, cache.settings.spacing == .compact ? -5 : 0)
                    
                    if cache.isGrid || cache.settings.content != .title {
                        Text(content)
                            // FeedDetailCardView.swift: the preview's own size and weight (ReaderAppearance.swift).
                            // Gazette's serif carries to the cards (StoryRowLayout.swift).
                            .font(font(ReaderAppearance.previewFont(size: 14)))
                            .foregroundColor(contentColor)
                            .lineLimit(contentLimit)
                            .truncationMode(.tail)
                            .padding(.top, 5)
                            .padding(.bottom, cache.settings.spacing == .compact ? -5 : 0)
                    }
                    
                    if cache.isDashboard || !cache.isList {
                        Spacer()
                        
                        Text(story.dateAndAuthor)
                            .font(font(named: bylineFontName, size: 12))
                            .foregroundColor(dateAndAuthorColor)
                            .padding(.top, 5)
                    }
                }.padding(.leading, -4)
            }
        }
    }
    
    var unreadImage: UIImage? {
        guard story.isReadAvailable else {
            return nil
        }
        
        switch story.score {
        case -1:
            return UIImage(named: "indicator-hidden")
        case 1:
            return UIImage(named: "indicator-focus")
        default:
            return UIImage(named: "indicator-unread")
        }
    }
    
    // Keep the descriptor chosen by ReaderAppearance.swift. Gazette's system serif cannot be
    // reconstructed by passing its private font name to Font.custom.
    private func font(_ base: UIFont) -> Font {
        let size = (base.pointSize + cache.settings.fontSize.offset) * captionScale
        return Font(base.withSize(size))
    }

    func font(named: String, size: CGFloat) -> Font {
        return Font.custom(named, size: size + cache.settings.fontSize.offset, relativeTo: .caption)
    }
    
    var titleLimit: Int {
        if cache.isDashboard {
            return cache.settings.content.baseLimit * 2
        } else if cache.isList {
            return cache.settings.content.baseLimit
        } else if cache.isMagazine {
            return cache.settings.content.baseLimit * 4
        } else if cache.isGrid {
            return StorySettings.Content.titleLimit
        } else {
            return cache.settings.content.baseLimit * 2
        }
    }
    
    var contentLimit: Int {
        if cache.isDashboard {
            return cache.settings.content.baseLimit * 2
        } else if cache.isList {
            return cache.settings.content.baseLimit
        } else if cache.isMagazine {
            return cache.settings.content.baseLimit * 4
        } else if cache.isGrid {
            return StorySettings.Content.contentLimit
        } else {
            return cache.settings.content.baseLimit * 2
        }
    }
    
    var content: String {
        if cache.isMagazine {
            return story.longContent
        } else {
            return story.shortContent
        }
    }
    
    var feedColor: Color {
        return bylineColor
    }
    
    var titleColor: Color {
        if story.isSelected {
            return Color.themed([0x686868, 0xA0A0A0])
        } else {
            // FeedDetailCardView.swift: card titles take the Story titles color (ReaderAppearance.swift),
            // and read dimming fades the whole card uniformly via ReaderAppearance.readOpacity.
            return Color(ReaderAppearance.storyColor("st_color", read: false))
        }
    }
    
    /// FeedDetailCardView.swift: the card's site name and its date and author. They keep the colors they have
    /// always had, whatever color the preview is given.
    var bylineColor: Color {
        if story.isSelected {
            return Color.themed([0x888785, 0x686868, 0xA9A9A9, 0x989898])
        } else {
            return Color.themed([0x404040, 0x404040, 0xC0C0C0, 0xB0B0B0])
        }
    }

    var contentColor: Color {
        if story.isSelected {
            return Color.themed([0x888785, 0x686868, 0xA9A9A9, 0x989898])
        } else {
            // FeedDetailCardView.swift: card previews take the Story titles preview color.
            return Color(ReaderAppearance.storyColor("st_pcolor", read: false))
        }
    }
    
    /// FeedDetailCardView.swift: a card keeps its own shape under every row layout and takes only the layout's
    /// type (StoryRowLayout.swift): Terminal's fixed width byline here, Gazette's serif in the title and preview.
    var bylineFontName: String {
        StoryRowLayout.usesMonoByline ? "Menlo-Regular" : "WhitneySSm-Medium"
    }

    var dateAndAuthorColor: Color {
        return bylineColor
    }
}

struct CardFeedBarView: View {
    let cache: StoryCache

    @ObservedObject var story: Story


    var body: some View {
        GeometryReader { geometry in
            if let colorBar {
                Path { path in
                    path.move(to: CGPoint(x: 0, y: 0))
                    path.addLine(to: CGPoint(x: 0, y: geometry.size.height))
                }
                .stroke(Color(colorBar.left), lineWidth: 4)
                
                Path { path in
                    path.move(to: CGPoint(x: 4, y: 0))
                    path.addLine(to: CGPoint(x: 4, y: geometry.size.height))
                }
                .stroke(Color(colorBar.right), lineWidth: 4)
            }
        }
    }
    
    var colorBar: (left: UIColor, right: UIColor)? {
        guard let feed = story.feed, let left = feed.colorBarLeft, let right = feed.colorBarRight else {
            return nil
        }

        return (left: left, right: right)
    }
}
