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
              let page = storyPage, let hash = page.activeStoryId,
              page.canHideText(in: hash) else { return }

        let hide = UIAction(title: NBLocalization.text("Hide this text"), image: UIImage(systemName: "eye.slash")) {
            [weak self] _ in
            self?.hideSelectedText(in: hash)
        }
        let menu = UIMenu(options: .displayInline, children: [hide])
        if builder.menu(for: .standardEdit) != nil {
            builder.insertSibling(menu, afterMenu: .standardEdit)
        } else {
            builder.insertChild(menu, atStartOfMenu: .root)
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
    fileprivate func canHideText(in hash: String) -> Bool {
        guard let app = appDelegate, app.isPremiumArchive,
              app.storyPagesViewController?.currentPage === self,
              activeStoryId == hash, app.activeStory?["story_hash"] as? String == hash,
              let feedID = app.activeStory?["story_feed_id"] else { return false }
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
