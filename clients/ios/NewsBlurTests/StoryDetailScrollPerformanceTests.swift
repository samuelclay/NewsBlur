import XCTest
import WebKit
@testable import NewsBlur

@MainActor final class Test_StoryDetailScrollPerformance: XCTestCase {
    func test_repeatedClampedToolbarOffsetDoesNotMutateAdjacentScrollViews() {
        let pages = makePages()
        pages.setToolbarOffset(44)
        let next = pages.nextPage as! DetailScrollProbe
        let previous = pages.previousPage as! DetailScrollProbe
        let current = pages.currentPage as! DetailScrollProbe
        next.trackedScroll.offsetWrites = 0
        previous.trackedScroll.offsetWrites = 0
        current.gradientUpdates = 0
        pages.statusUpdates = 0

        for _ in 0..<500 { pages.setToolbarOffset(44) }

        XCTAssertEqual(next.trackedScroll.offsetWrites, 0)
        XCTAssertEqual(previous.trackedScroll.offsetWrites, 0)
        XCTAssertEqual(current.gradientUpdates, 0)
        XCTAssertEqual(pages.statusUpdates, 0)
    }

    func test_changedOffsetStillSynchronizesToolbarAndTopAdjacentPages() {
        let pages = makePages()
        pages.setToolbarOffset(20)
        XCTAssertEqual(pages.storyToolbar.transform.ty, -20)
        XCTAssertEqual(pages.nextPage.webView.scrollView.contentOffset.y, -80)
        XCTAssertEqual(pages.previousPage.webView.scrollView.contentOffset.y, -80)
        XCTAssertEqual((pages.currentPage as! DetailScrollProbe).gradientUpdates, 1)
    }

    func test_newAdjacentPageSynchronizesEvenWhenToolbarIsAlreadyHidden() {
        let pages = makePages()
        pages.setToolbarOffset(44)
        pages.nextPage.webView.scrollView.contentOffset.y = -100
        pages.setToolbarOffset(44)
        XCTAssertEqual(pages.nextPage.webView.scrollView.contentOffset.y, -56)
    }

    func test_scrolledAdjacentPageKeepsItsReadingPosition() {
        let pages = makePages()
        pages.nextPage.webView.scrollView.contentOffset.y = 400
        pages.setToolbarOffset(44)
        XCTAssertEqual(pages.nextPage.webView.scrollView.contentOffset.y, 400)
    }

    func test_scrollHandlerAlreadyUpdatedBeforeToolbarTransformIsApplied() {
        let pages = makePages()
        pages.toolbarScrollHandler.handleScrollDelta(20, atTop: false, atBottom: false, nearTop: true)
        pages.setToolbarOffset(pages.toolbarScrollHandler.toolbarOffset)

        XCTAssertEqual(pages.storyToolbar.transform.ty, -20)
        XCTAssertEqual((pages.currentPage as! DetailScrollProbe).gradientUpdates, 1)
    }

    func test_resetHandlerStillRestoresHiddenToolbarAndAdjacentPages() {
        let pages = makePages()
        pages.setToolbarOffset(44)
        pages.toolbarScrollHandler.reset()
        pages.setToolbarOffset(0)

        XCTAssertEqual(pages.storyToolbar.transform, .identity)
        XCTAssertEqual(pages.nextPage.webView.scrollView.contentOffset.y, -100)
        XCTAssertEqual(pages.previousPage.webView.scrollView.contentOffset.y, -100)
    }

    func test_changedToolbarUpdatesGradientForAdjacentPageAlreadyAtTarget() {
        let pages = makePages()
        let next = pages.nextPage as! DetailScrollProbe
        next.trackedScroll.contentOffset.y = -80
        next.trackedScroll.offsetWrites = 0
        pages.setToolbarOffset(20)

        XCTAssertEqual(next.trackedScroll.offsetWrites, 0)
        XCTAssertEqual(next.gradientUpdates, 1)
    }

    // StoryDetailScrollPerformanceTests.swift verifies #20: setNavigationBarFadeAlpha: must update its stored
    // ivar directly inside the reentry guard so a short upward scroll after a blank tap does not snap hidden.
    func test_blankTapRestorePersistsNavigationBarFadeAlphaAcrossShortUpwardScroll() throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let previousWindow = scene.windows.first { $0.isKeyWindow }
        let window = UIWindow(windowScene: scene)
        let app = FadeAlphaTestAppDelegate()
        let pages = FadeAlphaPagesProbe(nibName: nil, bundle: nil)
        pages.appDelegate = app
        app.reader = pages
        pages.storyToolbar = StoryToolbar()
        pages.storyToolbar.isHidden = true
        pages.traverseView = UIView()
        pages.toolbarScrollHandler = StoryToolbarScrollHandler()
        pages.setValue(true, forKey: "doneInitialDisplay")
        let page = DetailScrollProbe()
        page.appDelegate = app
        page.view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1024))
        page.trackedScroll.contentSize = CGSize(width: 768, height: 3000)
        page.trackedScroll.contentInset = UIEdgeInsets(top: 64, left: 0, bottom: 0, right: 0)
        page.trackedScroll.contentOffset = CGPoint(x: 0, y: 400)
        pages.currentPage = page
        let nav = UINavigationController(rootViewController: pages)
        window.addSubview(nav.view)
        nav.view.addSubview(pages.view)
        window.isHidden = false
        defer {
            pages.view.removeFromSuperview()
            nav.view.removeFromSuperview()
            window.isHidden = true
            previousWindow?.makeKey()
        }
        XCTAssertNotNil(pages.viewIfLoaded?.window)
        XCTAssertTrue(pages.navigationController === nav)

        pages.setNavigationBarFadeAlpha(1.0)
        pages.setNavigationBarFadeAlpha(0.0)
        XCTAssertEqual(pages.navigationBarFadeAlpha, 0.0, accuracy: 0.001)
        XCTAssertEqual(nav.navigationBar.alpha, 0.0, accuracy: 0.001)

        pages.perform(NSSelectorFromString("tappedStory"))
        XCTAssertEqual(pages.navigationBarFadeAlpha, 1.0, accuracy: 0.001)
        XCTAssertEqual(nav.navigationBar.alpha, 1.0, accuracy: 0.001)
        XCTAssertEqual(pages.navBarFadeAccumulator, 0.0, accuracy: 0.001)

        // Simulate a short upward scroll below the 20pt reveal threshold, then releasing the drag.
        page.trackedScroll.simulatedDragging = true
        page.observeValue(forKeyPath: "contentOffset", of: page.trackedScroll,
                          change: [.oldKey: NSValue(cgPoint: CGPoint(x: 0, y: 400)),
                                   .newKey: NSValue(cgPoint: CGPoint(x: 0, y: 392))],
                          context: nil)
        page.trackedScroll.simulatedDragging = false
        page.observeValue(forKeyPath: "contentOffset", of: page.trackedScroll,
                          change: [.oldKey: NSValue(cgPoint: CGPoint(x: 0, y: 392)),
                                   .newKey: NSValue(cgPoint: CGPoint(x: 0, y: 392))],
                          context: nil)

        XCTAssertEqual(pages.navigationBarFadeAlpha, 1.0, accuracy: 0.001,
                       "Scroll-end snap after a blank-tap peek and short upward scroll must keep the nav bar visible")
        XCTAssertEqual(nav.navigationBar.alpha, 1.0, accuracy: 0.001)
        XCTAssertEqual(pages.navBarFadeAccumulator, 0.0, accuracy: 0.001)
    }

    // StoryDetailScrollPerformanceTests.swift verifies #33: live appearance switches refresh lead image state.
    func test_applyReaderAppearanceRefreshesLeadImageScript() {
        let pages = makePages()
        let currentWeb = (pages.currentPage as! DetailScrollProbe).webView as! DetailWebProbe
        pages.applyReaderAppearance()
        XCTAssertEqual(currentWeb.evaluatedScripts.count, 1)
        XCTAssertTrue(currentWeb.evaluatedScripts[0].contains("NB-sd-"))
        XCTAssertTrue(currentWeb.evaluatedScripts[0].contains("newsblurMarkLeadImage()"))
    }

    private func makePages() -> DetailPagesProbe {
        let pages = DetailPagesProbe()
        pages.storyToolbar = StoryToolbar()
        pages.toolbarScrollHandler = StoryToolbarScrollHandler()
        pages.toolbarScrollHandler.toolbarHeight = 44
        pages.currentPage = DetailScrollProbe()
        pages.nextPage = DetailScrollProbe()
        pages.previousPage = DetailScrollProbe()
        return pages
    }
}

@MainActor private final class DetailPagesProbe: StoryPagesObjCViewController {
    var statusUpdates = 0
    override func updateStatusBarState() { statusUpdates += 1 }
}

@MainActor private final class FadeAlphaTestAppDelegate: NewsBlurAppDelegate {
    weak var reader: StoryPagesViewController?
    override var storyPagesViewController: StoryPagesViewController! { reader }
    override var isMac: Bool { false }
}

@MainActor private final class FadeAlphaPagesProbe: StoryPagesViewController {
    override func loadView() { view = UIView(frame: CGRect(x: 0, y: 0, width: 768, height: 1024)) }
    override func viewDidLoad() {}
    override func viewWillAppear(_ animated: Bool) {}
    override func viewDidAppear(_ animated: Bool) {}
    override func viewWillDisappear(_ animated: Bool) {}
    override func viewDidDisappear(_ animated: Bool) {}
    override func viewWillLayoutSubviews() {}
    override func viewDidLayoutSubviews() {}
    override var isPhone: Bool { false }
    override var useCustomToolbar: Bool { false }
    override var usesVerticalReaderToolbar: Bool { false }
    override var allowFullscreen: Bool { true }
    override func updateStatusBarState() {}
}

@MainActor private final class DetailScrollProbe: StoryDetailViewController {
    let trackedScroll = DetailOffsetProbe()
    var gradientUpdates = 0

    init() {
        super.init(nibName: nil, bundle: nil)
        let web = DetailWebProbe(frame: .zero, configuration: WKWebViewConfiguration())
        web.trackedScroll = trackedScroll
        webView = web
        trackedScroll.contentInset.top = 100
        trackedScroll.contentOffset.y = -100
    }

    required init?(coder: NSCoder) { super.init(coder: coder) }

    deinit {
        // StoryDetailScrollPerformanceTests.swift never installs the real web view's KVO observer.
        webView = nil
    }

    override func updateFeedTitleGradientPosition() { gradientUpdates += 1 }
    override func updateContentInset(forNavigationBarAlpha alpha: CGFloat, maintainVisualPosition: Bool, force: Bool) {}
    override func updateContentInset(forNavigationBarAlpha alpha: CGFloat, maintainVisualPosition: Bool) {}
}

@MainActor private final class DetailWebProbe: WKWebView {
    var trackedScroll = DetailOffsetProbe()
    var evaluatedScripts: [String] = []
    override var scrollView: UIScrollView { trackedScroll }
    override func evaluateJavaScript(_ javaScriptString: String, completionHandler: ((Any?, Error?) -> Void)? = nil) {
        evaluatedScripts.append(javaScriptString)
    }
}

@MainActor private final class DetailOffsetProbe: UIScrollView {
    var offsetWrites = 0
    var simulatedDragging = false
    override var isDragging: Bool { simulatedDragging }
    override var isTracking: Bool { simulatedDragging }
    override var isDecelerating: Bool { false }
    override var contentOffset: CGPoint {
        didSet { offsetWrites += 1 }
    }
}
