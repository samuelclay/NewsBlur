//
//  ShareQuoteTests.swift
//  NewsBlurTests
//
//  Unit tests for S10 Story Share quote extraction, HTML entity decoding, external "Send to…"
//  formatting, POST param construction, unshare normalization, and slide-over composer states.
//

import XCTest
import UIKit

@testable import NewsBlur

@MainActor final class Test_ShareQuote: XCTestCase {

    // MARK: - Quote Extraction & HTML Entity Decoding

    func test_extractQuoteAndCommentPrefersStructuredQuoteAndStripsLeadingBlockquote() {
        let parts = StoryShareQuoteHelper.extractQuoteAndComment(
            sharedQuote: "  Use Vec<String>, wrap in <div> & keep &lt;div&gt; literal  ",
            commentQuote: nil,
            rawComments: "<blockquote>Old &amp; stale quote</blockquote>\nMy thoughts &lt;here&gt; &amp; &#39;now&#39;."
        )
        XCTAssertEqual(parts.quote, "Use Vec<String>, wrap in <div> & keep &lt;div&gt; literal")
        XCTAssertEqual(parts.comment, "My thoughts <here> & 'now'.")
        XCTAssertTrue(parts.hasQuote)
        XCTAssertTrue(parts.hasComment)
    }

    func test_extractQuoteAndCommentFallsBackToLeadingBlockquoteForLegacyShares() {
        let parts = StoryShareQuoteHelper.extractQuoteAndComment(
            sharedQuote: nil,
            commentQuote: nil,
            rawComments: "<blockquote>First line<br/>Second line &mdash; &ldquo;cited&rdquo;</blockquote>\nComment body"
        )
        XCTAssertEqual(parts.quote, "First line\nSecond line \u{2014} \u{201C}cited\u{201D}")
        XCTAssertEqual(parts.comment, "Comment body")
    }

    func test_extractQuoteAndCommentHandlesQuoteOnlyShareWithoutCommentBody() {
        let parts = StoryShareQuoteHelper.extractQuoteAndComment(
            sharedQuote: nil,
            commentQuote: nil,
            rawComments: "<blockquote>Just a passage &amp; nothing else</blockquote>"
        )
        XCTAssertEqual(parts.quote, "Just a passage & nothing else")
        XCTAssertEqual(parts.comment, "")
        XCTAssertTrue(parts.hasQuote)
        XCTAssertFalse(parts.hasComment)
    }

    func test_decodeHTMLEntitiesDecodesInSinglePassWithoutDoubleUnescaping() {
        // ShareQuoteTests.swift verifies `&amp;lt;` decodes once to `&lt;` rather than `<`.
        let decoded = StoryShareQuoteHelper.decodeHTMLEntities("&amp;lt;script&amp;gt; &quot;hi&quot; &#039;yo&#x27; &#8212;")
        XCTAssertEqual(decoded, "&lt;script&gt; \"hi\" 'yo' \u{2014}")
    }

    func test_extractQuoteFromStoryAndCommentDictPrefersCommentQuote() {
        let story: [AnyHashable: Any] = [
            "shared_quote": "Story level quote",
            "shared_comments": "<blockquote>Story level quote</blockquote>\nStory comment",
        ]
        let comment: [AnyHashable: Any] = [
            "quote": "Comment level <code> & quote",
            "comments": "<blockquote>Comment level &lt;code&gt; &amp; quote</blockquote>\nEdited body",
        ]
        let parts = StoryShareQuoteHelper.extractQuoteAndComment(story: story, comment: comment)
        XCTAssertEqual(parts.quote, "Comment level <code> & quote")
        XCTAssertEqual(parts.comment, "Edited body")
    }

    // MARK: - External "Send to…" Formatting & NBActivityItemSource

    func test_formatSendToTextUsesExactEditorialFormat() {
        let formatted = StoryShareQuoteHelper.formatSendToText(
            quote: "  The web belongs to readers.  ",
            title: "Why RSS Matters",
            urlString: "https://example.com/rss"
        )
        XCTAssertEqual(formatted, "\u{201C}The web belongs to readers.\u{201D} \u{2014} Why RSS Matters\nhttps://example.com/rss")
    }

    func test_formatSendToTextHandlesMissingTitleOrURLCleanly() {
        XCTAssertEqual(
            StoryShareQuoteHelper.formatSendToText(quote: "Only quote", title: "", urlString: "https://example.com/a"),
            "\u{201C}Only quote\u{201D}\nhttps://example.com/a"
        )
        XCTAssertEqual(
            StoryShareQuoteHelper.formatSendToText(quote: "Only quote", title: "Headline", urlString: nil),
            "\u{201C}Only quote\u{201D} \u{2014} Headline"
        )
        XCTAssertEqual(
            StoryShareQuoteHelper.formatSendToText(quote: nil, title: "Headline", urlString: "https://example.com/a"),
            "Headline\nhttps://example.com/a"
        )
    }

    func test_activityItemSourceWithQuotedTextDeliversExactFormatToMessagingCopyMailNotesAndAirDrop() throws {
        let url = try XCTUnwrap(URL(string: "https://newsblur.com/story/42"))
        let source = try XCTUnwrap(NBActivityItemSource(
            url: url,
            authorName: "Sam",
            text: "<p>Full story HTML</p>",
            title: "Building NewsBlur",
            feedTitle: "NewsBlur Blog",
            quotedText: "Good tools stay out of the way."
        ))
        let expected = "\u{201C}Good tools stay out of the way.\u{201D} \u{2014} Building NewsBlur\nhttps://newsblur.com/story/42"
        let activityVC = UIActivityViewController(activityItems: [source], applicationActivities: nil)

        XCTAssertEqual(source.activityViewControllerPlaceholderItem(activityVC) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .message) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .copyToPasteboard) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .mail) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .airDrop) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: UIActivity.ActivityType("com.apple.mobilenotes.SharingExtension")) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: nil) as? String, expected)
        XCTAssertEqual(source.activityViewController(activityVC, subjectForActivityType: .mail), "Building NewsBlur")
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .addToReadingList) as? URL, url)
    }

    func test_activityItemSourceWithoutQuotedTextPreservesLegacyMailAndMessageBehavior() throws {
        let url = try XCTUnwrap(URL(string: "https://newsblur.com/story/42"))
        let source = try XCTUnwrap(NBActivityItemSource(
            url: url,
            authorName: "Sam",
            text: "<html>body</html>",
            title: "Building NewsBlur",
            feedTitle: "NewsBlur Blog"
        ))
        let activityVC = UIActivityViewController(activityItems: [source, url], applicationActivities: nil)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .mail) as? String, "<html>body</html>")
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .message) as? URL, url)
        XCTAssertEqual(source.activityViewController(activityVC, itemForActivityType: .copyToPasteboard) as? String, "Building NewsBlur")
    }

    // MARK: - Share & Unshare Parameters

    func test_buildShareParametersHandlesQuoteOnlyQuotePlusCommentAndExplicitEmptyQuoteClearing() {
        let quoteOnly = StoryShareQuoteHelper.buildShareParameters(
            feedId: "12",
            storyId: "story-1",
            comments: "   ",
            quote: "Highlighted line & <note>",
            sourceUserId: nil,
            postToServices: []
        )
        XCTAssertEqual(quoteOnly["feed_id"] as? String, "12")
        XCTAssertEqual(quoteOnly["story_id"] as? String, "story-1")
        XCTAssertEqual(quoteOnly["comments"] as? String, "<blockquote>Highlighted line &amp; &lt;note&gt;</blockquote>")
        XCTAssertEqual(quoteOnly["quote"] as? String, "Highlighted line & <note>")
        XCTAssertNil(quoteOnly["source_user_id"])

        let quoteAndComment = StoryShareQuoteHelper.buildShareParameters(
            feedId: "12",
            storyId: "story-1",
            comments: "Worth reading",
            quote: "Key sentence",
            sourceUserId: "99",
            postToServices: []
        )
        XCTAssertEqual(quoteAndComment["comments"] as? String, "<blockquote>Key sentence</blockquote>\nWorth reading")
        XCTAssertEqual(quoteAndComment["quote"] as? String, "Key sentence")
        XCTAssertEqual(quoteAndComment["source_user_id"] as? String, "99")

        // Clearing a quote MUST explicitly include `"quote": ""` so backend removes prior MSharedStory.quote.
        let clearedQuote = StoryShareQuoteHelper.buildShareParameters(
            feedId: "12",
            storyId: "story-1",
            comments: "Keeping comment only",
            quote: nil,
            sourceUserId: nil,
            postToServices: []
        )
        XCTAssertNotNil(clearedQuote["quote"], "quote key must be explicitly sent when cleared")
        XCTAssertEqual(clearedQuote["quote"] as? String, "")
        XCTAssertEqual(clearedQuote["comments"] as? String, "Keeping comment only")

        let unshare = StoryShareQuoteHelper.buildUnshareParameters(feedId: "12", storyId: "story-1")
        XCTAssertEqual(unshare["feed_id"] as? String, "12")
        XCTAssertEqual(unshare["story_id"] as? String, "story-1")
    }

    // MARK: - S10 ShareViewController Modes, Quotes, Highlights, Expand/Compact, Unshare

    func test_shareModeTracksSingleQuoteReplacementAndCTATitle() throws {
        let (app, share) = makeFixture(highlights: ["Single highlight"])
        share.setSiteInfo("share", setUserId: nil, setUsername: nil, setReplyId: nil)

        XCTAssertEqual(share.headerLabel.text, "Share to Blurblog")
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Share")
        XCTAssertTrue(share.inlineSubmitButton.isEnabled)
        XCTAssertFalse(share.hasVisibleQuoteCard)
        XCTAssertEqual(share.composerUI?.isDeleteButtonVisible, false)
        XCTAssertEqual(share.composerUI?.isQuoteButtonVisible, true)
        XCTAssertNil(share.storyTitle?.superview, "S10 share sheet must omit redundant story title preview")

        // Attaching first quote updates CTA and shows straight-left-bar quote card
        share.quotedText = "First quoted passage"
        XCTAssertTrue(share.hasVisibleQuoteCard)
        XCTAssertEqual(share.composerUI?.quotePreviewText, "First quoted passage")
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Share with comment")

        // Setting a second quote replaces the previous quote (single quote per share)
        share.quotedText = "Replacement passage"
        XCTAssertEqual(share.quotedText, "Replacement passage")
        XCTAssertEqual(share.composerUI?.quotePreviewText, "Replacement passage")

        // Removing quote hides card and reverts CTA to "Share" when comment is empty
        share.quotedText = nil
        XCTAssertFalse(share.hasVisibleQuoteCard)
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Share")

        // Verify quote card uses square left corners + straight 3pt accent bar (NO curved left border)
        let quoteCard = try XCTUnwrap(findView(identifier: "share-quote-card", in: share.view))
        XCTAssertFalse(quoteCard.layer.maskedCorners.contains(.layerMinXMinYCorner))
        XCTAssertFalse(quoteCard.layer.maskedCorners.contains(.layerMinXMaxYCorner))
        let accentBar = try XCTUnwrap(findView(identifier: "share-quote-accent-bar", in: share.view))
        XCTAssertEqual(accentBar.layer.cornerRadius, 0)
        _ = app
    }

    func test_editSharePreservesExistingQuoteInCardAndLoadsOnlyCommentBody() {
        let (app, share) = makeFixture(highlights: [])
        app.activeStory["shared"] = true
        app.activeStory["shared_quote"] = "Quoted <saved> & kept"
        app.activeStory["shared_comments"] = "<blockquote>Quoted &lt;saved&gt; &amp; kept</blockquote>\nMy actual comment"
        app.activeComment = [
            "user_id": 42,
            "quote": "Quoted <saved> & kept",
            "comments": "<blockquote>Quoted &lt;saved&gt; &amp; kept</blockquote>\nMy actual comment",
        ]

        share.setSiteInfo("edit-share", setUserId: nil, setUsername: nil, setReplyId: nil)

        XCTAssertEqual(share.headerLabel.text, "Edit share")
        XCTAssertEqual(share.quotedText, "Quoted <saved> & kept")
        XCTAssertTrue(share.hasVisibleQuoteCard)
        XCTAssertEqual(share.commentField.text, "My actual comment")
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Update")
        XCTAssertEqual(share.composerUI?.isDeleteButtonVisible, true)
        XCTAssertEqual(share.composerUI?.isQuoteButtonVisible, true)
    }

    func test_replyAndEditReplyModesHideQuoteAndDeleteControlsAndGateSubmitOnComment() {
        let (app, share) = makeFixture(highlights: ["Highlight A", "Highlight B"])
        app.activeComment = [
            "user_id": 7,
            "comments": "Friend comment",
            "replies": [["reply_id": "r1", "comments": "Existing &amp; reply"]],
        ]

        share.setSiteInfo("reply", setUserId: "7", setUsername: "alice", setReplyId: nil)
        XCTAssertEqual(share.headerLabel.text, "Reply to @alice")
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Reply")
        XCTAssertFalse(share.inlineSubmitButton.isEnabled)
        XCTAssertEqual(share.composerUI?.isQuoteButtonVisible, false)
        XCTAssertEqual(share.composerUI?.isDeleteButtonVisible, false)
        XCTAssertFalse(share.hasVisibleQuoteCard)

        share.commentField.text = "Great point!"
        NotificationCenter.default.post(name: UITextView.textDidChangeNotification, object: share.commentField)
        XCTAssertTrue(share.inlineSubmitButton.isEnabled)

        share.setSiteInfo("edit-reply", setUserId: "7", setUsername: "alice", setReplyId: "r1")
        XCTAssertEqual(share.headerLabel.text, "Edit reply")
        XCTAssertEqual(share.inlineSubmitButton.title(for: .normal), "Save reply")
        XCTAssertEqual(share.commentField.text, "Existing & reply")
        XCTAssertTrue(share.inlineSubmitButton.isEnabled)
        XCTAssertEqual(share.composerUI?.isQuoteButtonVisible, false)
        XCTAssertEqual(share.composerUI?.isDeleteButtonVisible, false)
    }

    func test_highlightPickerSwitchesBetweenDirectAttachAndNativeMenu() {
        let (app, share) = makeFixture(highlights: [])
        share.setSiteInfo("share", setUserId: nil, setUsername: nil, setReplyId: nil)
        XCTAssertEqual(share.composerUI?.quotePickerShowsMenuAsPrimaryAction, false)
        XCTAssertNil(share.composerUI?.quotePickerMenu)

        // 1 highlight: direct tap (no menu)
        app.activeStory["highlights"] = ["Only highlight"]
        share.refreshHighlightsUI()
        XCTAssertEqual(share.composerUI?.quotePickerShowsMenuAsPrimaryAction, false)
        XCTAssertNil(share.composerUI?.quotePickerMenu)

        // 2+ highlights: native UIMenu as primary action
        app.activeStory["highlights"] = ["First highlight", "Second highlight"]
        share.refreshHighlightsUI()
        XCTAssertEqual(share.composerUI?.quotePickerShowsMenuAsPrimaryAction, true)
        XCTAssertEqual(share.composerUI?.quotePickerMenu?.children.count, 2)
    }

    func test_expandCompactToggleAndFloatingInPlaceUpdatePreserveDraft() {
        let (app, share) = makeFixture(highlights: [])
        let host = UIViewController()
        host.loadViewIfNeeded()
        host.view.frame = CGRect(x: 0, y: 0, width: 1024, height: 768)
        let window = UIWindow(frame: host.view.frame)
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer {
            StoryShareSlideOverPresenter.shared.dismissFloatingOverlay(animated: false)
            window.isHidden = true
        }

        app.window = window
        app.shareViewController = share
        app.simulateNonPhone = true

        StoryShareSlideOverPresenter.shared.present(
            appDelegate: app,
            type: "share",
            userId: nil,
            username: nil,
            replyId: nil,
            quotedText: nil
        )
        XCTAssertTrue(StoryShareSlideOverPresenter.shared.isFloatingOverlayVisible(for: share))
        XCTAssertFalse(share.isExpanded)
        XCTAssertEqual(share.composerUI?.expandToggleTitle, "Expand")

        share.toggleExpandedDetent()
        XCTAssertTrue(share.isExpanded)
        XCTAssertEqual(share.composerUI?.expandToggleTitle, "Compact")

        // User starts typing a comment, then quotes a passage from the live story behind/beside the card.
        share.commentField.text = "Draft comment in progress"
        StoryShareSlideOverPresenter.shared.present(
            appDelegate: app,
            type: "share",
            userId: nil,
            username: nil,
            replyId: nil,
            quotedText: "Newly selected quote"
        )
        XCTAssertEqual(share.commentField.text, "Draft comment in progress",
                       "Quoting while slide-over is open must preserve in-progress comment draft")
        XCTAssertEqual(share.quotedText, "Newly selected quote")

        app.hideShareView(true)
        XCTAssertFalse(StoryShareSlideOverPresenter.shared.isFloatingOverlayVisible(for: share))
        XCTAssertNil(share.quotedText)
        XCTAssertEqual(share.commentField.text, "")
    }

    func test_finishUnshareClearsSharedFlagsAndCommentsWhilePreservingIntelligence() throws {
        let (app, share) = makeFixture(highlights: [])
        app.activeStory["shared"] = true
        app.activeStory["shared_by_user"] = true
        app.activeStory["shared_comments"] = "<blockquote>Quote</blockquote>\nComment"
        app.activeStory["shared_quote"] = "Quote"
        app.activeStory["intelligence"] = ["feed": 1, "author": 0, "title": 0, "tags": 0]
        app.activeComment = ["user_id": 42, "comments": "Comment"]
        app.storiesCollection.setStories([app.activeStory as NSDictionary])
        app.testPages.view = UIView()
        app.testPage.view = UIView()

        let response: NSDictionary = [
            "code": 1,
            "story": [
                "story_hash": "1:quote-story",
                "id": "quote-story",
                "story_feed_id": 1,
                "share_count": 0,
                "comment_count": 0,
                "friend_comments": [],
                "friend_shares": [],
                "public_comments": [],
            ],
            "user_profiles": [],
        ]

        share.finishUnshareThisStory(response as? [AnyHashable: Any])

        XCTAssertNil(app.activeComment)
        XCTAssertEqual(app.activeStory["shared"] as? Bool, false)
        XCTAssertEqual(app.activeStory["shared_by_user"] as? Bool, false)
        XCTAssertEqual(app.activeStory["shared_quote"] as? String, "")
        XCTAssertEqual(app.activeStory["shared_comments"] as? String, "")
        XCTAssertEqual((app.activeStory["intelligence"] as? NSDictionary)?["feed"] as? Int, 1)
        let stories = try XCTUnwrap(app.storiesCollection.activeFeedStories as? [NSDictionary])
        XCTAssertEqual(stories.first?["shared"] as? Bool, false)
        XCTAssertEqual(app.testPage.commentRefreshes, 1)
    }

    // MARK: - Helpers

    private func makeFixture(highlights: [String]) -> (ShareQuoteTestApp, ShareViewController) {
        let app = ShareQuoteTestApp()
        let story: NSMutableDictionary = [
            "story_hash": "1:quote-story",
            "id": "quote-story",
            "story_feed_id": 1,
            "story_title": "Quote Fixture Story",
            "story_permalink": "https://example.com/quote-story",
            "story_content": "<p>Body</p>",
            "highlights": highlights,
            "read_status": 1,
        ]
        app.storiesCollection = StoriesCollection()
        app.storiesCollection.appDelegate = app
        app.storiesCollection.setStories([story])
        app.activeStory = story as? [AnyHashable: Any]
        app.dictSocialProfile = ["user_id": 42]
        app.testPage.appDelegate = app
        app.testPage.activeStory = story.mutableCopy() as? NSMutableDictionary
        app.testPages.currentPage = app.testPage

        let share = ShareViewController(nibName: nil, bundle: nil)
        share.appDelegate = app
        share.loadViewIfNeeded()
        return (app, share)
    }

    private func findView(identifier: String, in root: UIView) -> UIView? {
        if root.accessibilityIdentifier == identifier { return root }
        for subview in root.subviews {
            if let match = findView(identifier: identifier, in: subview) {
                return match
            }
        }
        return nil
    }
}

@MainActor private final class ShareQuoteTestApp: NewsBlurAppDelegate {
    let testFeed = ShareQuoteTestFeed()
    let testPages = StoryPagesViewController()
    let testPage = ShareQuoteTestPage()
    var simulateNonPhone = false
    override var isPhone: Bool { simulateNonPhone ? false : super.isPhone }
    override var feedDetailViewController: FeedDetailViewController! { testFeed }
    override var storyPagesViewController: StoryPagesViewController! { testPages }
    override func changeActiveFeedDetailRow() {}
}

@MainActor private final class ShareQuoteTestFeed: FeedDetailViewController {
    override func reloadWithSizing() {}
    override func redrawUnreadStory() {}
}

@MainActor private final class ShareQuoteTestPage: StoryDetailViewController {
    var commentRefreshes = 0
    override func refreshComments(_ replyId: String!) { commentRefreshes += 1 }
}
