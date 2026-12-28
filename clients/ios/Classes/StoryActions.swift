//
//  StoryActions.swift
//  NewsBlur
//
//  The buttons under a story that a reader turns on and off from the Style screen
//  (ReaderAppearance.swift): Email and the sharing services the web reader offers
//  (media/js/newsblur/common/assetmodel.js third_party_sharing_services). Which ones show is an
//  account preference shared with the web, kept by Listen/ListenPreferences.swift. This file draws
//  the buttons for StoryDetailObjCViewController.m and does what each one does when tapped.
//

import MessageUI
import UIKit

/// One sharing service: its key in the account's story_share_<key> preference, the name a reader sees,
/// and its icon in the bundle's sharing folder (clients/ios/static/sharing).
struct StorySharingService {
    let key: String
    let title: String
    let icon: String

    var preferenceKey: String { "story_share_" + key }
}

@objcMembers
final class StoryActions: NSObject {
    /// The services in the web's order. Only the first three names are translated; the rest are brands.
    /// Two of the web's are left out: Pocket shut down in 2025, and Delicious no longer takes saves and has
    /// no HTTPS page to send a story to. Their stored preferences are ignored.
    static var services: [StorySharingService] {
        [
            StorySharingService(key: "copyurl", title: NBLocalization.text("Copy URL"), icon: "copyurl.png"),
            StorySharingService(key: "copytext", title: NBLocalization.text("Copy Text"), icon: "copytext.png"),
            StorySharingService(key: "print", title: NBLocalization.text("Print"), icon: "print.png"),
            StorySharingService(key: "facebook", title: "Facebook", icon: "facebook.png"),
            StorySharingService(key: "twitter", title: "X / Twitter", icon: "twitter.png"),
            StorySharingService(key: "reddit", title: "Reddit", icon: "reddit.png"),
            StorySharingService(key: "tumblr", title: "Tumblr", icon: "tumblr.png"),
            StorySharingService(key: "blogger", title: "Blogger", icon: "blogger.png"),
            StorySharingService(key: "pinboard", title: "Pinboard", icon: "pinboard.png"),
            StorySharingService(key: "raindrop", title: "Raindrop", icon: "raindrop.svg"),
            StorySharingService(key: "whatsapp", title: "WhatsApp", icon: "whatsapp.png"),
            StorySharingService(key: "bluesky", title: "Bluesky", icon: "bluesky.svg"),
            StorySharingService(key: "mastodon", title: "Mastodon", icon: "mastodon.svg"),
            StorySharingService(key: "pinterest", title: "Pinterest", icon: "pinterest.png"),
            StorySharingService(key: "buffer", title: "Buffer", icon: "buffer.png"),
            StorySharingService(key: "diigo", title: "Diigo", icon: "diigo.png"),
            StorySharingService(key: "evernote", title: "Evernote", icon: "evernote.png"),
            StorySharingService(key: "instapaper", title: "Instapaper", icon: "instapaper.png"),
            StorySharingService(key: "livejournal", title: "LiveJournal", icon: "livejournal.png"),
            StorySharingService(key: "flipboard", title: "Flipboard", icon: "flipboard.png"),
            StorySharingService(key: "lineme", title: "Line.me", icon: "lineme.png"),
            StorySharingService(key: "hackernews", title: "Hacker News", icon: "hackernews.png"),
            StorySharingService(key: "telegram", title: "Telegram", icon: "telegram.png"),
            StorySharingService(key: "linkedin", title: "LinkedIn", icon: "linkedin.png"),
            StorySharingService(key: "readwise", title: "Readwise", icon: "readwise.png"),
            StorySharingService(key: "wallabag", title: "Wallabag", icon: "wallabag.svg"),
        ]
    }

    /// The account preference key of every service, for ListenPreferences.swift to sync.
    static let servicePreferenceKeys: [String] = services.map(\.preferenceKey)

    /// UserDefaults key controlling whether story actions also render at the bottom of story documents.
    /// Defaults to Off on iPhone Duo (avoiding a solo actions bar spilling onto page 2) and On elsewhere.
    static let bottomActionsPreferenceKey = "story_show_bottom_actions"

    /// Posted when `showsBottomActions` changes so Style and open story views refresh immediately.
    static let bottomActionsDidChangeNotification = Notification.Name("NBStoryBottomActionsDidChange")

    /// True when the active iOS layout is an expanded iPhone Duo context (2-up paged reader,
    /// Duo fullscreen capability, or iOS 27 vertical reader toolbar).
    @objc static func isCurrentDuoContext() -> Bool {
        guard let appDelegate = NewsBlurAppDelegate.shared() else { return false }
        if appDelegate.detailViewController?.canToggleDuoFullscreenReader == true {
            return true
        }
        if appDelegate.storyPagesViewController?.isDuoPagedReaderActive == true {
            return true
        }
        if appDelegate.storyPagesViewController?.usesVerticalReaderToolbar == true {
            return true
        }
        return false
    }

    /// Whether bottom-of-story actions render in `#NB-sideoptions-container` for the given Duo context.
    /// Explicit user choices override the default; unset defaults to Off on iPhone Duo and On on non-Duo.
    @objc(showsBottomActionsForDuo:defaults:)
    static func showsBottomActions(isDuo: Bool, defaults: UserDefaults = .standard) -> Bool {
        if defaults.object(forKey: bottomActionsPreferenceKey) != nil {
            return defaults.bool(forKey: bottomActionsPreferenceKey)
        }
        return !isDuo
    }

    /// Convenience accessor for the active device/layout context.
    @objc static var showsBottomActions: Bool {
        showsBottomActions(isDuo: isCurrentDuoContext())
    }

    /// Persists the reader's choice for bottom-of-story actions and refreshes open story views.
    @objc(setShowsBottomActions:defaults:)
    static func setShowsBottomActions(_ shows: Bool, defaults: UserDefaults = .standard) {
        defaults.set(shows, forKey: bottomActionsPreferenceKey)
        defaults.synchronize()
        NotificationCenter.default.post(name: bottomActionsDidChangeNotification, object: nil)
        ListenStoryBridge.refreshStoryButtons()
    }

    /// Convenience mutator using `.standard` defaults.
    @objc(setShowsBottomActions:)
    static func setShowsBottomActions(_ shows: Bool) {
        setShowsBottomActions(shows, defaults: .standard)
    }

    /// Whether a service is offered here and the reader has it turned on.
    static func isEnabled(service key: String) -> Bool {
        let preferenceKey = "story_share_" + key
        return servicePreferenceKeys.contains(preferenceKey) && ListenPreferences.isActionOn(preferenceKey)
    }

    /// A value only this run of the app knows, carried in the links of the Email and sharing buttons. A link
    /// in a story's own content, or a frame inside it, cannot name it, so it cannot pass for one of the buttons
    /// (StoryDetailObjCViewController.m checks it before anything is sent).
    static let buttonToken = UUID().uuidString

    /// Whether a navigation asking for Email (a nil service) or a sharing service may be acted on: it carries
    /// this run's token, and the button it claims to be is one the reader has turned on.
    @objc(allowsService:token:)
    static func allows(service: String?, token: String?) -> Bool {
        guard let token, token == buttonToken else { return false }
        guard let service else { return ListenPreferences.showsStoryButton("email") }
        return isEnabled(service: service)
    }

    // MARK: - Drawing

    private static var iconCache = [String: String]()

    /// An icon from the sharing folder as a data URL. The story page has an HTTPS base URL, so it cannot load
    /// bundle files by name (StoryDetailObjCViewController.m embedResourcesInCSS); only the icons of the
    /// buttons a reader turned on are put in the page.
    private static func iconDataURL(_ file: String) -> String {
        if let cached = iconCache[file] { return cached }
        let name = (file as NSString).deletingPathExtension
        let type = (file as NSString).pathExtension
        var result = ""
        if let url = Bundle.main.url(forResource: name, withExtension: type, subdirectory: "sharing"),
           let data = try? Data(contentsOf: url) {
            let mime = type == "svg" ? "image/svg+xml" : "image/png"
            result = "data:\(mime);base64,\(data.base64EncodedString())"
        }
        iconCache[file] = result
        return result
    }

    private static func buttonHTML(classes: String, action: String, title: String, icon: String) -> String {
        let label = (title as NSString).encodingHTMLEntities() ?? title
        return "  <div class=\"NB-share-button \(classes) NB-button\">"
            + "    <a href=\"http://ios.newsblur.com/\(action)\"><div>"
            + "      <span class=\"NB-sideoption-text\">\(label)</span>"
            + "      <span class=\"NB-icon\" style=\"background-image: url(&quot;\(iconDataURL(icon))&quot;)\"></span>"
            + "    </div></a>"
            + "  </div>"
    }

    /// The Email button and each sharing service a reader turned on, in the web's order, for
    /// StoryDetailObjCViewController.m getSideOptions. They come before Train, as on the web.
    static var enabledButtonsHTML: [String] {
        var buttons = [String]()
        if ListenPreferences.showsStoryButton("email") {
            buttons.append(buttonHTML(classes: "NB-email-button", action: "email/\(buttonToken)",
                                      title: NBLocalization.text("Email"), icon: "email.svg"))
        }
        for service in services where ListenPreferences.isActionOn(service.preferenceKey) {
            buttons.append(buttonHTML(classes: "NB-service-button NB-service-\(service.key)",
                                      action: "send-to/\(service.key)/\(buttonToken)", title: service.title,
                                      icon: service.icon))
        }
        return buttons
    }

    // MARK: - What a button does

    /// encodeURIComponent, as the web builds its share URLs (media/js/newsblur/reader/reader.js).
    private static func encode(_ string: String) -> String {
        var allowed = CharacterSet.alphanumerics
        allowed.insert(charactersIn: "-_.!~*'()")
        return string.addingPercentEncoding(withAllowedCharacters: allowed) ?? ""
    }

    private static func title(of story: [AnyHashable: Any]) -> String {
        let title = story["story_title"] as? String ?? ""
        return (title as NSString).decodingHTMLEntities() ?? title
    }

    private static func permalink(of story: [AnyHashable: Any]) -> String {
        story["story_permalink"] as? String ?? ""
    }

    /// The page a service opens to share this story: the same URL reader.js send_story_to_<service> builds.
    static func shareURL(service: String, story: [AnyHashable: Any]) -> URL? {
        let url = encode(permalink(of: story))
        let title = encode(title(of: story))
        let tags = encode((story["story_tags"] as? [String] ?? []).joined(separator: ", "))
        let address: String
        switch service {
        case "facebook": address = "https://www.facebook.com/sharer/sharer.php?u=\(url)&t=\(title)"
        case "twitter": address = "https://x.com/intent/post?text=\(title)&url=\(url)&via=NewsBlur"
        case "reddit": address = "https://www.reddit.com/submit?url=\(url)&title=\(title)"
        case "tumblr": address = "https://www.tumblr.com/share?v=3&u=\(url)&t=\(title)"
        case "blogger": address = "https://www.blogger.com/blog-this.g?n=\(title)&source=newsblur&b=\(url)"
        case "pinboard": address = "https://pinboard.in/add?url=\(url)&title=\(title)&tags=\(tags)"
        case "raindrop": address = "https://app.raindrop.io/add?link=\(url)&title=\(title)&tags=\(tags)"
        case "whatsapp": address = "https://api.whatsapp.com/send?text=\(title)%20\(url)"
        case "bluesky": address = "https://bsky.app/intent/compose?text=\(title)%20\(url)"
        case "mastodon": address = "https://mastodon.social/share?text=\(title)%20\(url)"
        case "pinterest": address = "https://www.pinterest.com/pin/find/?url=\(url)"
        case "buffer": address = "https://bufferapp.com/add?source=newsblur&url=\(url)&text=\(title)"
        case "diigo": address = "https://www.diigo.com/post?url=\(url)&title=\(title)&tags=\(tags)"
        case "evernote": address = "https://www.evernote.com/clip.action?url=\(url)&title=\(title)&tags=\(tags)"
        case "instapaper": address = "https://www.instapaper.com/edit?url=\(url)&title=\(title)"
        case "livejournal": address = "https://www.livejournal.com/update.bml?subject=\(title)&event=\(url)"
        case "flipboard": address = "https://share.flipboard.com/bookmarklet/popout?v=2&title=\(title)&url=\(url)"
        case "lineme": address = "https://social-plugins.line.me/lineit/share?url=\(url)"
        case "hackernews": address = "https://news.ycombinator.com/submitlink?t=\(title)&u=\(url)"
        case "telegram": address = "https://telegram.me/share/url?url=\(url)&text=\(title)"
        case "linkedin": address = "https://www.linkedin.com/sharing/share-offsite/?url=\(url)"
        case "readwise": address = "https://readwise.io/save?url=\(url)&title=\(title)"
        case "wallabag": address = "https://app.wallabag.it/bookmarklet?url=\(url)"
        default: return nil
        }
        return URL(string: address)
    }

    /// What Copy Text puts on the clipboard: the title, the link and the story as plain text, as on the web.
    static func plainText(of story: [AnyHashable: Any]) -> String {
        let content = (story["original_text"] as? String) ?? (story["story_content"] as? String) ?? ""
        let text = ((content as NSString).convertHTML() as NSString?)?.decodingHTMLEntities() ?? content
        return [title(of: story), permalink(of: story), text.trimmingCharacters(in: .whitespacesAndNewlines)]
            .joined(separator: "\n\n")
    }

    private static func confirm(_ message: String, in view: UIView) {
        MBProgressHUD.hide(for: view, animated: false)
        guard let hud = MBProgressHUD.showAdded(to: view, animated: true) else { return }
        hud.mode = MBProgressHUDModeText
        hud.removeFromSuperViewOnHide = true
        hud.labelText = message
        hud.hide(true, afterDelay: 1)
    }

    /// A tapped sharing button. Copy URL and Copy Text confirm over the story, Print opens the print sheet
    /// from the button, and every other service opens its share page in the browser.
    @objc(sendStory:toService:webView:sourceRect:)
    static func send(story: [AnyHashable: Any]?, to service: String, webView: UIView, sourceRect: CGRect) {
        guard let story, isEnabled(service: service) else { return }
        switch service {
        case "copyurl":
            UIPasteboard.general.string = permalink(of: story)
            confirm(NBLocalization.text("Copied URL"), in: webView)
        case "copytext":
            UIPasteboard.general.string = plainText(of: story)
            confirm(NBLocalization.text("Copied text"), in: webView)
        case "print":
            let printer = UIPrintInteractionController.shared
            let info = UIPrintInfo(dictionary: nil)
            info.outputType = .general
            info.jobName = title(of: story)
            printer.printInfo = info
            printer.printFormatter = webView.viewPrintFormatter()
            if UIDevice.current.userInterfaceIdiom == .phone {
                printer.present(animated: true, completionHandler: nil)
            } else {
                printer.present(from: sourceRect, in: webView, animated: true, completionHandler: nil)
            }
        default:
            guard let url = shareURL(service: service, story: story) else { return }
            UIApplication.shared.open(url, options: [:], completionHandler: nil)
        }
    }

    // MARK: - Email

    private static let mailDelegate = MailDelegate()

    private final class MailDelegate: NSObject, MFMailComposeViewControllerDelegate {
        func mailComposeController(_ controller: MFMailComposeViewController, didFinishWith result: MFMailComposeResult,
                                   error: Error?) {
            controller.dismiss(animated: true)
        }
    }

    /// The Email button: a new message with the story's title and link. A device with no mail account set
    /// up gets the Send To sheet (NewsBlurAppDelegate.m showSendTo:sender:) instead, pointing at the button.
    @objc(emailStory:from:webView:sourceRect:)
    static func email(story: [AnyHashable: Any]?, from presenter: UIViewController, webView: UIView, sourceRect: CGRect) {
        guard let story, let appDelegate = NewsBlurAppDelegate.shared() else { return }
        guard MFMailComposeViewController.canSendMail() else {
            let anchor = appDelegate.storyPagesViewController?.view ?? webView
            let point = webView.convert(CGPoint(x: sourceRect.midX, y: sourceRect.midY), to: anchor)
            appDelegate.showSend(to: presenter, sender: NSValue(cgPoint: point))
            return
        }
        let mail = MFMailComposeViewController()
        mail.mailComposeDelegate = mailDelegate
        mail.setSubject(title(of: story))
        mail.setMessageBody("\(title(of: story))\n\(permalink(of: story))", isHTML: false)
        presenter.present(mail, animated: true)
    }
}
