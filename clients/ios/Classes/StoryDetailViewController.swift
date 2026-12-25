//
//  StoryDetailViewController.swift
//  NewsBlur
//
//  Created by David Sinclair on 2020-08-27.
//  Copyright © 2020 NewsBlur. All rights reserved.
//

import UIKit
import WebKit

/// StoryDetailObjCViewController.m installs this bridge without retaining its page through WebKit.
@objc(StoryReadyMessageHandler)
final class StoryReadyMessageHandler: NSObject, WKScriptMessageHandler {
    private weak var page: StoryDetailObjCViewController?

    @objc(initWithPage:)
    init(page: StoryDetailObjCViewController) {
        self.page = page
        super.init()
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.name == "newsblurStoryImage" {
            (page as? StoryDetailViewController)?.receiveImageMessage(message)
        } else if message.name == "newsblurStoryMedia" {
            (page as? StoryDetailViewController)?.receiveMediaMessage(message)
        } else if message.name == "newsblurStoryHeight" {
            page?.receiveStoryHeightMessage(message)
        } else if message.name == "newsblurDuoPagination" {
            page?.receiveDuoPaginationMessage(message)
        } else {
            page?.receiveStoryReadyMessage(message)
        }
    }
}

/// StoryDetailObjCViewController.m uses this web view for story pages on iOS and Mac Catalyst.
@objc(StoryTextWebView)
final class StoryTextWebView: WKWebView {
    weak var storyPage: StoryDetailViewController?

    override func buildMenu(with builder: UIMenuBuilder) {
        super.buildMenu(with: builder)
        guard builder.system === UIMenuSystem.context,
              let page = storyPage, let hash = page.activeStoryId else { return }

        var actions: [UIAction] = []
        if page.canHighlightText(in: hash) {
            actions.append(UIAction(title: NBLocalization.text("Highlight"), image: UIImage(systemName: "highlighter")) {
                [weak self] _ in
                self?.highlightSelectedText(in: hash)
            })
            actions.append(UIAction(title: NBLocalization.text("Quote"), image: UIImage(systemName: "quote.opening")) {
                [weak self] _ in
                self?.quoteSelectedText(in: hash)
            })
            actions.append(UIAction(title: NBLocalization.text("Send to…"), image: UIImage(systemName: "square.and.arrow.up")) {
                [weak self] _ in
                self?.sendSelectedText(in: hash)
            })
        }
        if page.canHideText(in: hash) {
            actions.append(UIAction(title: NBLocalization.text("Hide this text"), image: UIImage(systemName: "eye.slash")) {
                [weak self] _ in
                self?.hideSelectedText(in: hash)
            })
        }
        guard !actions.isEmpty else { return }

        let menu = UIMenu(options: .displayInline, children: actions)
        if builder.menu(for: .standardEdit) != nil {
            builder.insertSibling(menu, afterMenu: .standardEdit)
        } else {
            builder.insertChild(menu, atStartOfMenu: .root)
        }
    }

    private func highlightSelectedText(in hash: String) {
        // StoryDetailViewController.swift reads the selected passage inside #NB-story and clears selection.
        let script = """
        (() => {
            const selection = window.getSelection();
            const story = document.getElementById('NB-story');
            if (!story || !selection.rangeCount || !story.contains(selection.getRangeAt(0).commonAncestorContainer)) return '';
            const text = selection.toString().trim();
            selection.removeAllRanges();
            return text;
        })()
        """
        evaluateJavaScript(script) { [weak self] result, _ in
            guard let self, let page = self.storyPage, page.webView === self,
                  page.canHighlightText(in: hash), let text = result as? String, !text.isEmpty else { return }
            page.toggleHighlight(text: text, in: hash)
        }
    }

    private func quoteSelectedText(in hash: String) {
        // StoryDetailViewController.swift reads the selected passage inside #NB-story, clears selection, and opens/updates S10 share.
        let script = """
        (() => {
            const selection = window.getSelection();
            const story = document.getElementById('NB-story');
            if (!story || !selection.rangeCount || !story.contains(selection.getRangeAt(0).commonAncestorContainer)) return '';
            const text = selection.toString().trim();
            selection.removeAllRanges();
            return text;
        })()
        """
        evaluateJavaScript(script) { [weak self] result, _ in
            guard let self, let page = self.storyPage, page.webView === self,
                  page.canHighlightText(in: hash), let text = result as? String, !text.isEmpty else { return }
            page.openShareDialog(quotedText: text)
        }
    }

    private func sendSelectedText(in hash: String) {
        // StoryDetailViewController.swift reads selected text + anchor rect inside #NB-story and invokes external Send to….
        let script = """
        (() => {
            const selection = window.getSelection();
            const story = document.getElementById('NB-story');
            if (!story || !selection.rangeCount || !story.contains(selection.getRangeAt(0).commonAncestorContainer)) return null;
            const range = selection.getRangeAt(0);
            const text = selection.toString().trim();
            if (!text) return null;
            const rect = range.getBoundingClientRect();
            selection.removeAllRanges();
            return {
                text: text,
                x: rect.left,
                y: rect.top,
                width: Math.max(rect.width, 1),
                height: Math.max(rect.height, 1)
            };
        })()
        """
        evaluateJavaScript(script) { [weak self] result, _ in
            guard let self, let page = self.storyPage, page.webView === self,
                  page.canHighlightText(in: hash),
                  let hit = result as? [String: Any],
                  let text = hit["text"] as? String, !text.isEmpty else { return }
            let x = (hit["x"] as? NSNumber)?.doubleValue ?? Double(self.bounds.midX)
            let y = (hit["y"] as? NSNumber)?.doubleValue ?? Double(self.bounds.midY)
            let w = max((hit["width"] as? NSNumber)?.doubleValue ?? 1, 1)
            let h = max((hit["height"] as? NSNumber)?.doubleValue ?? 1, 1)
            page.sendQuotedText(text, anchorRect: CGRect(x: x, y: y, width: w, height: h))
        }
    }

    private func hideSelectedText(in hash: String) {
        // StoryDetailObjCViewController.m also renders comments and related stories outside #NB-story.
        let script = """
        (() => {
            const selection = window.getSelection();
            const story = document.getElementById('NB-story');
            if (!story || !selection.rangeCount || !story.contains(selection.getRangeAt(0).commonAncestorContainer)) return '';
            return selection.toString().trim();
        })()
        """
        evaluateJavaScript(script) { [weak self] result, _ in
            guard let self, let page = self.storyPage, let app = page.appDelegate, page.webView === self,
                  page.canHideText(in: hash), let text = result as? String, !text.isEmpty else { return }
            app.openTrainStory(app.storyPagesViewController.settingsPresentationBarButton, hiddenText: text)
        }
    }
}

/// An individual story.
class StoryDetailViewController: StoryDetailObjCViewController {
    var openingImage = false
    private var imageLongPressStartedDuringScroll = false
    /// Listen/ListenStoryBridge.swift: the manifest whose paragraphs this page has mapped for follow-along.
    var listenMappedManifestId: String?
    /// Listen/ListenStoryBridge.swift: the Listen button state last drawn, so only real changes redraw it.
    var listenButtonState: String?
    var listenObservers: [NSObjectProtocol] = []

    deinit {
        listenObservers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        (webView as? StoryTextWebView)?.storyPage = self
        listenObservePlayer()
        let longPress = UILongPressGestureRecognizer(target: self, action: #selector(longPressImage(_:)))
        longPress.delegate = self
        longPress.cancelsTouchesInView = false
        // StoryDetailViewController.swift preserves WebKit text selection while giving images their own preview.
        for case let tap as UITapGestureRecognizer in webView.gestureRecognizers ?? [] where tap.numberOfTapsRequired == 1 {
            tap.require(toFail: longPress)
        }
        webView.addGestureRecognizer(longPress)
    }

    override func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
        if gestureRecognizer is UILongPressGestureRecognizer {
            imageLongPressStartedDuringScroll = webView.scrollView.isDragging || webView.scrollView.isDecelerating
        }
        return super.gestureRecognizer(gestureRecognizer, shouldReceive: touch)
    }

    @objc func longPressImage(_ gesture: UILongPressGestureRecognizer) {
        guard gesture.state == .began, !imageLongPressStartedDuringScroll,
              canOpenStoryImage(accessibility: true), presentedViewController == nil else { return }
        let point = gesture.location(in: webView)
        let offset = webView.scrollView.contentOffset
        webView.evaluateJavaScript("newsblurOpenImageAt(\(point.x), \(point.y), \(offset.x), \(offset.y), \(webView.bounds.width), true)")
    }
    fileprivate func canHighlightText(in hash: String) -> Bool {
        guard let app = appDelegate,
              isCurrentVisibleStoryPage,
              activeStoryId == hash,
              activeStory?["story_hash"] as? String == hash else { return false }
        return !(activeStory?["is_daily_briefing_summary"] as? Bool ?? false)
    }

    fileprivate func toggleHighlight(text: String, in hash: String) {
        guard canHighlightText(in: hash) else { return }
        let existing = (activeStory?["highlights"] as? [String] ?? []).filter { !$0.isEmpty }
        var updated = existing
        if updated.contains(text) {
            updated.removeAll { $0 == text }
        } else {
            updated.append(text)
        }
        applyUpdatedHighlights(updated, in: hash)
    }

    private func removeHighlight(at index: Int, fallbackText: String, in hash: String) {
        guard canHighlightText(in: hash) else { return }
        var updated = (activeStory?["highlights"] as? [String] ?? []).filter { !$0.isEmpty }
        if index >= 0 && index < updated.count {
            updated.remove(at: index)
        } else if !fallbackText.isEmpty {
            if updated.contains(fallbackText) {
                updated.removeAll { $0 == fallbackText }
            } else if let partialIndex = updated.firstIndex(where: { $0.contains(fallbackText) }) {
                updated.remove(at: partialIndex)
            } else {
                return
            }
        } else {
            return
        }
        applyUpdatedHighlights(updated, in: hash)
    }

    private func applyUpdatedHighlights(_ highlights: [String], in hash: String) {
        guard let app = appDelegate,
              let story = activeStory as? [AnyHashable: Any],
              story["story_hash"] as? String == hash else { return }
        let wasSaved = (story["starred"] as? Bool) ?? ((story["starred"] as? NSNumber)?.boolValue ?? false)
        guard let saved = app.storiesCollection.updateStoryHighlights(highlights, forStory: story) else { return }
        activeStory = (saved as NSDictionary).mutableCopy() as? NSMutableDictionary
        applyStoryHighlights()
        app.shareViewController?.refreshHighlightsUI()
        if !wasSaved {
            refreshHeader()
            app.feedDetailViewController?.reloadWithSizing()
        }
    }

    @objc(openShareDialogWithQuotedText:)
    func openShareDialog(quotedText: String?) {
        guard let app = appDelegate, let story = activeStory as? [AnyHashable: Any] else { return }
        app.activeStory = story
        let userId = app.dictSocialProfile?["user_id"].map { String(describing: $0) }
        app.activeComment = StoryShareQuoteHelper.currentUserShareComment(in: story, userId: userId)
        let isShared = StoryShareQuoteHelper.isStorySharedByCurrentUser(story, userId: userId)
        let type = isShared ? "edit-share" : "share"
        app.showShareView(type, setUserId: nil, setUsername: nil, setReplyId: nil, sourceRect: nil, quotedText: quotedText)
    }

    fileprivate func sendQuotedText(_ quotedText: String, anchorRect: CGRect) {
        guard let app = appDelegate, let story = activeStory as? [AnyHashable: Any] else { return }
        let trimmed = quotedText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        app.activeStory = story
        let hostVC: UIViewController = app.storyPagesViewController ?? self
        app.showSend(to: hostVC, sender: NSValue(cgRect: anchorRect), quotedText: trimmed)
    }

    @objc var canHighlightCurrentStory: Bool {
        guard let hash = activeStoryId, canHighlightText(in: hash) else { return false }
        if let existingPresented = presentedViewController,
           existingPresented !== appDelegate.shareNavigationController,
           existingPresented !== appDelegate.shareViewController {
            return false
        }
        return true
    }

    @objc(handleHighlightTapAt:completion:)
    func handleHighlightTap(at point: CGPoint, completion: @escaping (Bool) -> Void) {
        guard canHighlightCurrentStory, let hash = activeStoryId else {
            completion(false)
            return
        }
        let offset = webView.scrollView.contentOffset
        let width = webView.bounds.size.width
        let script = String(format: "newsblurHighlightAt(%f, %f, %f, %f, %f)", point.x, point.y, offset.x, offset.y, width)
        webView.evaluateJavaScript(script) { [weak self] result, _ in
            guard let self,
                  self.activeStoryId == hash,
                  self.isCurrentVisibleStoryPage,
                  let hit = result as? [String: Any] else {
                completion(false)
                return
            }
            self.presentHighlightActionSheet(forHit: hit, at: point)
            completion(true)
        }
    }

    @objc(presentHighlightActionSheetForHit:atPoint:)
    func presentHighlightActionSheet(forHit hit: [String: Any], at point: CGPoint) {
        guard let hash = activeStoryId, canHighlightCurrentStory else { return }
        let index = (hit["index"] as? NSNumber)?.intValue ?? -1
        let fragmentText = hit["text"] as? String ?? ""
        let highlights = StoryShareQuoteHelper.storyHighlights(from: activeStory as? [AnyHashable: Any])
        let resolvedText: String
        if index >= 0 && index < highlights.count {
            resolvedText = highlights[index]
        } else {
            resolvedText = fragmentText.trimmingCharacters(in: .whitespacesAndNewlines)
        }

        let x = (hit["x"] as? NSNumber)?.doubleValue ?? Double(point.x)
        let y = (hit["y"] as? NSNumber)?.doubleValue ?? Double(point.y)
        let w = max((hit["width"] as? NSNumber)?.doubleValue ?? 1, 1)
        let h = max((hit["height"] as? NSNumber)?.doubleValue ?? 1, 1)
        let anchorRect = CGRect(x: x, y: y, width: w, height: h)

        let sheet = UIAlertController(title: nil, message: nil, preferredStyle: .actionSheet)
        if !resolvedText.isEmpty {
            sheet.addAction(UIAlertAction(title: NBLocalization.text("Quote in Share"), style: .default) { [weak self] _ in
                self?.openShareDialog(quotedText: resolvedText)
            })
            sheet.addAction(UIAlertAction(title: NBLocalization.text("Send to…"), style: .default) { [weak self] _ in
                self?.sendQuotedText(resolvedText, anchorRect: anchorRect)
            })
        }
        sheet.addAction(UIAlertAction(title: NBLocalization.text("Remove Highlight"), style: .destructive) { [weak self] _ in
            self?.removeHighlight(at: index, fallbackText: fragmentText, in: hash)
        })
        sheet.addAction(UIAlertAction(title: NBLocalization.text("Cancel"), style: .cancel))
        if let popover = sheet.popoverPresentationController {
            popover.sourceView = webView
            popover.sourceRect = anchorRect
        }

        let presenter: UIViewController
        if let shareNav = appDelegate.shareNavigationController,
           shareNav.presentingViewController != nil,
           shareNav.presentedViewController == nil {
            presenter = shareNav
        } else {
            presenter = self
        }
        presenter.present(sheet, animated: true)
    }

    fileprivate func canHideText(in hash: String) -> Bool {
        guard let app = appDelegate, app.isPremiumArchive,
              isCurrentVisibleStoryPage,
              activeStoryId == hash,
              let feedID = activeStory?["story_feed_id"] else { return false }
        return (Int(String(describing: feedID)) ?? 0) > 0
    }

    /// Convenience initializer to load a new instance of this class from the XIB.
    ///
    /// - Parameter pageIndex: The page index of the story.
    convenience init(pageIndex: Int) {
        self.init(nibName: "StoryDetailViewController", bundle: nil)
        
        self.appDelegate = NewsBlurAppDelegate.shared()
        self.pageIndex = pageIndex
    }
}
