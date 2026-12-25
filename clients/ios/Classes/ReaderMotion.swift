import UIKit
import SwiftUI

/// ReaderMotion.swift keeps story identity separate from reusable cells and SwiftUI view lifetime.
@objcMembers final class ReaderMotionSession: NSObject, ObservableObject {
    private var seen = Set<String>()
    /// Rows NewStoriesPill.swift slides in itself, which show from their first frame.
    private var arriving = Set<String>()
    private var starts = [String: CFTimeInterval]()
    private var batchStart: CFTimeInterval = 0
    private var batchIndex = 0
    @Published private(set) var presentationReady = true
    @Published private(set) var visit = 0
    @Published private(set) var entrancesStopped = false
    private let rowViews = NSHashTable<UIView>.weakObjects()
    fileprivate private(set) var hasPresented = false

    func reset() {
        seen.removeAll(); arriving.removeAll(); starts.removeAll(); batchStart = 0; batchIndex = 0
        hasPresented = false; presentationReady = true; entrancesStopped = false; visit += 1
    }

    func track(_ view: UIView) { rowViews.add(view) }

    func stopEntrances() {
        guard !entrancesStopped else { return }
        entrancesStopped = true
        starts.removeAll()
        // ReaderMotion.swift cancels only entrance presentation, preserving read opacity and swipe transforms.
        for view in rowViews.allObjects {
            view.layer.removeAnimation(forKey: "readerEntrance")
            view.layer.removeAnimation(forKey: "readerWaitingForAppearance")
        }
    }

    func prepareForAppearance() { if !hasPresented { presentationReady = false } }
    func didAppear() { hasPresented = true; presentationReady = true }
    fileprivate func releaseWaitingHolds() -> [UIView] {
        // ReaderMotion.swift clears any long opacity-0 holds tracked by this session once rows are allowed to present.
        let tracked = rowViews.allObjects
        for view in tracked {
            view.layer.removeAnimation(forKey: "readerWaitingForAppearance")
        }
        return tracked
    }
    func hasSeen(_ key: String) -> Bool { seen.contains(key) }
    func isArriving(_ key: String) -> Bool { arriving.contains(key) }
    func markArriving(_ key: String) {
        markSeen(key)
        arriving.insert(key)
    }
    func markSeen(_ key: String) {
        seen.insert(key)
        starts.removeValue(forKey: key)
    }
    func recordStart(_ start: CFTimeInterval, key: String) { starts[key] = start }
    func start(for key: String, at time: CFTimeInterval) -> CFTimeInterval? {
        guard !entrancesStopped, presentationReady, seen.insert(key).inserted else { return nil }
        starts[key] = time
        return time
    }
    func ongoingStart(for key: String) -> CFTimeInterval? {
        guard !entrancesStopped, let start = starts[key], CACurrentMediaTime() < start + 0.36 else { return nil }
        return start
    }

    func delay(for key: String) -> Double? {
        guard !entrancesStopped, presentationReady, seen.insert(key).inserted else { return nil }
        let now = CACurrentMediaTime()
        if now - batchStart > 0.1 { batchStart = now; batchIndex = 0 }
        defer { batchIndex += 1 }
        return min(Double(batchIndex) * 0.035, 0.175)
    }

    func start(for key: String, position: Int, maximumDelay: Double) -> CFTimeInterval? {
        start(for: key, visualPosition: Double(position), maximumDelay: maximumDelay)
    }

    func start(for key: String, frame: CGRect, viewport: CGRect) -> CFTimeInterval? {
        // ReaderMotion.swift orders variable-height SwiftUI cards by their top edge, including prefetched cards.
        let position = max(0, frame.minY - viewport.minY) / 100
        return start(for: key, visualPosition: position, maximumDelay: 0.175)
    }

    private func start(for key: String, visualPosition: Double, maximumDelay: Double) -> CFTimeInterval? {
        guard !entrancesStopped, presentationReady, seen.insert(key).inserted else { return nil }
        let now = CACurrentMediaTime()
        if now - batchStart > 0.1 { batchStart = now; batchIndex = 0 }
        // ReaderMotion.swift anchors the batch to screen order, never UIKit's willDisplay callback order.
        // ReaderMotion.swift compresses later gaps without starting the bottom rows simultaneously at a hard cap.
        let decay = 1 - min(0.035 / maximumDelay, 1)
        let start = batchStart + maximumDelay * (1 - pow(decay, max(visualPosition, 0)))
        starts[key] = start
        return start
    }
}

/// StoryReadFade defines the shared unread <-> read fade timing across UIKit and SwiftUI story views.
/// Matches FeedDetailTableCell.m's accessibility policy: system Reduce Motion disables read fades,
/// while the in-app movement-only `reduce_motion` preference keeps opacity fades intact.
@objcMembers final class StoryReadFade: NSObject {
    static let duration: TimeInterval = 0.28

    static var isEnabled: Bool {
        !UIAccessibility.isReduceMotionEnabled
    }

    static var animation: Animation? {
        animation(reduceMotion: UIAccessibility.isReduceMotionEnabled)
    }

    static func animation(reduceMotion: Bool) -> Animation? {
        reduceMotion ? nil : .easeOut(duration: duration)
    }
}

@objcMembers final class ReaderMotion: NSObject {
    static var reduceMotion: Bool {
        UserDefaults.standard.bool(forKey: "reduce_motion") || UIAccessibility.isReduceMotionEnabled
    }
    static let preferenceDidChangeNotification = Notification.Name("NewsBlurReduceMotionChanged")
    private static let animatedViews = NSHashTable<UIView>.weakObjects()

    static func preferencesDidChange() {
        // ReaderMotion.swift removes only spatial tracks, leaving an in-flight fade at its original time.
        if reduceMotion {
            for view in animatedViews.allObjects {
                view.layer.removeAnimation(forKey: "readerPop")
                for key in ["readerEntrance", "readerControlChange"] {
                    guard let group = view.layer.animation(forKey: key)?.copy() as? CAAnimationGroup else { continue }
                    group.animations = group.animations?.filter { ($0 as? CAPropertyAnimation)?.keyPath == "opacity" }
                    view.layer.add(group, forKey: key)
                }
            }
        }
        NotificationCenter.default.post(name: preferenceDidChangeNotification, object: nil)
    }

    private static var themeSnapshotKey: UInt8 = 0

    static func beginThemeTransition(_ window: UIWindow?) -> UIView? {
        guard let window, !window.isHidden,
              UIApplication.shared.applicationState == .active,
              let snapshot = window.snapshotView(afterScreenUpdates: false) else { return nil }
        // ReaderMotion.swift captures the current presentation before replacing an interrupted crossfade.
        (objc_getAssociatedObject(window, &themeSnapshotKey) as? UIView)?.removeFromSuperview()
        snapshot.frame = window.bounds
        snapshot.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        snapshot.isUserInteractionEnabled = false
        snapshot.accessibilityElementsHidden = true
        window.addSubview(snapshot)
        objc_setAssociatedObject(window, &themeSnapshotKey, snapshot, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        return snapshot
    }

    static func finishThemeTransition(_ snapshot: UIView) {
        snapshot.superview?.layoutIfNeeded()
        // ReaderMotion.swift lets SwiftUI and the article WebView publish the new theme under the cover.
        DispatchQueue.main.async {
            UIView.animate(withDuration: 0.3,
                           delay: 0, options: [.curveEaseOut, .beginFromCurrentState, .allowUserInteraction]) {
                snapshot.alpha = 0
            } completion: { _ in
                if let window = snapshot.superview,
                   objc_getAssociatedObject(window, &themeSnapshotKey) as? UIView === snapshot {
                    objc_setAssociatedObject(window, &themeSnapshotKey, nil, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
                }
                snapshot.removeFromSuperview()
            }
        }
    }

    private static var sessionKey: UInt8 = 0
    private static var feedPresentationKey: UInt8 = 0
    private static let waitingViews = NSHashTable<UIView>.weakObjects()
    private final class FeedPresentation: NSObject {
        let views = NSMapTable<UIView, NSString>.weakToStrongObjects()
        var isPresenting = false
        var lastVisit: Int?
        var lastScrollTop: CGFloat?
    }
    private static let reduceMotionObserver = NotificationCenter.default.addObserver(
        forName: UIAccessibility.reduceMotionStatusDidChangeNotification, object: nil, queue: .main
    ) { _ in
        if UIAccessibility.isReduceMotionEnabled { finishPendingEntrancesForReducedMotion() }
        preferencesDidChange()
    }
    static func session(_ owner: NSObject) -> ReaderMotionSession {
        if let session = objc_getAssociatedObject(owner, &sessionKey) as? ReaderMotionSession { return session }
        let session = ReaderMotionSession()
        objc_setAssociatedObject(owner, &sessionKey, session, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        return session
    }

    static func row(_ view: UIView, key: String, owner: NSObject, scrolling: Bool) {
        let session = session(owner)
        if scrolling && (owner is FeedDetailObjCViewController || owner is FeedsObjCViewController) { session.stopEntrances() }
        guard prepareRow(view, key: key, owner: owner, session: session) else { return }
        if let delay = session.delay(for: key) {
            let start = CACurrentMediaTime() + (scrolling ? min(delay, 0.09) : delay)
            session.recordStart(start, key: key)
            animateEntrance(view, start: start, distance: scrolling ? 8 : 16)
        } else if view.layer.animation(forKey: "readerEntrance") == nil, let start = session.ongoingStart(for: key) {
            animateEntrance(view, start: start, distance: scrolling ? 8 : 16)
        }
    }

    static func row(_ view: UIView, key: String, owner: NSObject, scrolling: Bool, position: Int) {
        let session = session(owner)
        if scrolling && (owner is FeedDetailObjCViewController || owner is FeedsObjCViewController) { session.stopEntrances() }
        guard prepareRow(view, key: key, owner: owner, session: session) else { return }
        if session.hasSeen(key), view.layer.animation(forKey: "readerEntrance") != nil { return }
        guard let start = session.start(for: key, position: position, maximumDelay: scrolling ? 0.09 : 0.175)
            ?? session.ongoingStart(for: key) else { return }
        let isFeedList = owner is FeedsObjCViewController
        animateEntrance(view, start: start, distance: scrolling ? 8 : (isFeedList ? 12 : 16),
                        fadeDuration: isFeedList ? 0.24 : 0.18)
    }

    private static func prepareRow(_ view: UIView, key: String, owner: NSObject, session: ReaderMotionSession) -> Bool {
        session.track(view)
        if session.entrancesStopped {
            view.layer.removeAnimation(forKey: "readerEntrance")
            view.layer.removeAnimation(forKey: "readerWaitingForAppearance")
            waitingViews.remove(view)
            return false
        }
        guard view.window != nil, session.presentationReady else {
            // ReaderMotion.swift holds cached story content through preparation/push without changing reusable view alpha.
            // ReaderMotion.swift keeps rows prepared behind the article visible when returning to an already presented list.
            if session.hasPresented {
                session.markSeen(key)
                view.layer.removeAnimation(forKey: "readerEntrance")
                view.layer.removeAnimation(forKey: "readerWaitingForAppearance")
                waitingViews.remove(view)
            } else if owner is FeedDetailObjCViewController, !session.hasSeen(key) {
                _ = reduceMotionObserver
                waitingViews.add(view)
                let hold = CABasicAnimation(keyPath: "opacity")
                hold.fromValue = 0; hold.toValue = 0; hold.duration = 3600
                view.layer.add(hold, forKey: "readerWaitingForAppearance")
            }
            return false
        }
        view.layer.removeAnimation(forKey: "readerWaitingForAppearance")
        waitingViews.remove(view)
        return true
    }

    static func finishPendingEntrancesForReducedMotion() {
        // ReaderMotion.swift responds immediately if accessibility changes during an in-progress navigation push.
        for view in waitingViews.allObjects { view.layer.removeAnimation(forKey: "readerWaitingForAppearance") }
        waitingViews.removeAllObjects()
    }

    static func presentRows(_ table: UITableView, owner: NSObject) {
        let session = session(owner)
        session.didAppear()
        for view in session.releaseWaitingHolds() {
            waitingViews.remove(view)
        }
        table.layoutIfNeeded()
        for cell in table.visibleCells {
            guard let path = table.indexPath(for: cell) else { continue }
            table.delegate?.tableView?(table, willDisplay: cell, forRowAt: path)
        }
    }

    private static func feedPresentation(_ owner: NSObject) -> FeedPresentation {
        if let presentation = objc_getAssociatedObject(owner, &feedPresentationKey) as? FeedPresentation { return presentation }
        let presentation = FeedPresentation()
        objc_setAssociatedObject(owner, &feedPresentationKey, presentation, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        return presentation
    }

    static func registerFeedView(_ view: UIView, key: String, owner: NSObject) {
        let views = feedPresentation(owner).views
        if let previous = views.object(forKey: view), previous as String != key {
            view.layer.removeAnimation(forKey: "readerEntrance")
        }
        views.setObject(key as NSString, forKey: view)
    }

    static func removeFeedView(_ view: UIView, owner: NSObject) {
        feedPresentation(owner).views.removeObject(forKey: view)
        view.layer.removeAnimation(forKey: "readerEntrance")
    }

    static func presentFeedRows(_ table: UITableView?, owner: NSObject) {
        guard let table, visible(table) else { return }
        let presentation = feedPresentation(owner)
        guard !presentation.isPresenting else { return }
        presentation.isPresenting = true
        defer { presentation.isPresenting = false }
        let session = session(owner)
        session.didAppear()
        let viewport = table.bounds.inset(by: table.adjustedContentInset)
        // ReaderMotion.swift collects only registered display views; querying table rows here can re-enter UIKit layout.
        let rows = presentation.views.keyEnumerator().allObjects.compactMap { object -> (UIView, String, CGRect)? in
            guard let view = object as? UIView, visible(view), view.isDescendant(of: table),
                  let key = presentation.views.object(forKey: view) as String? else { return nil }
            let frame = view.convert(view.bounds, to: table)
            guard frame.width > 0, frame.height > 0, frame.intersects(viewport) else { return nil }
            return (view, key, frame)
        }.sorted { left, right in
            left.2.minY == right.2.minY ? left.2.minX < right.2.minX : left.2.minY < right.2.minY
        }
        let scrollTop = table.contentOffset.y + table.adjustedContentInset.top
        // ReaderMotion.swift tracks scrollTop per session visit so wheel and scrollbar scrolling stop feed entrances too.
        if presentation.lastVisit != session.visit {
            presentation.lastVisit = session.visit
            presentation.lastScrollTop = rows.isEmpty ? nil : scrollTop
        } else if let previousScrollTop = presentation.lastScrollTop, abs(scrollTop - previousScrollTop) > 0.5 {
            session.stopEntrances()
            presentation.lastScrollTop = scrollTop
        } else if !rows.isEmpty {
            presentation.lastScrollTop = scrollTop
        }
        if table.isDragging || table.isDecelerating {
            session.stopEntrances()
        }
        let enteringCount = session.entrancesStopped ? 0 : rows.filter { !session.hasSeen($0.1) }.count
        let step = enteringCount > 1 ? min(0.035, 0.175 / Double(enteringCount - 1)) : 0
        let batchStart = CACurrentMediaTime()
        var nextPosition = 0
        for (view, key, _) in rows {
            guard prepareRow(view, key: key, owner: owner, session: session) else {
                if session.entrancesStopped { session.markSeen(key) }
                continue
            }
            if session.hasSeen(key), view.layer.animation(forKey: "readerEntrance") != nil { continue }
            let start: CFTimeInterval?
            if session.hasSeen(key) {
                start = session.ongoingStart(for: key)
            } else {
                start = session.start(for: key, at: batchStart + Double(nextPosition) * step)
                nextPosition += 1
            }
            if let start { animateEntrance(view, start: start, distance: 12, fadeDuration: 0.24) }
        }
    }

    @objc(positionForIndexPath:table:) static func position(for indexPath: IndexPath, table: UITableView) -> Int {
        let visibleTop = table.contentOffset.y + table.adjustedContentInset.top
        let first = visibleTop <= 0.5 ? IndexPath(row: 0, section: 0)
            : table.indexPathForRow(at: CGPoint(x: table.bounds.midX, y: visibleTop + 1))
                ?? table.indexPathsForVisibleRows?.min() ?? indexPath
        func ordinal(_ path: IndexPath) -> Int {
            path.row + (0..<path.section).reduce(0) { $0 + table.numberOfRows(inSection: $1) + 1 }
        }
        return max(0, ordinal(indexPath) - ordinal(first))
    }

    /// ReaderMotion.swift retires a presentation copy; data and reusable cells update immediately.
    static func leave(_ view: UIView) {
        guard view.window != nil, !view.isHidden,
              view.alpha > 0, let host = view.superview,
              let snapshot = view.snapshotView(afterScreenUpdates: false) else { return }
        snapshot.frame = view.frame
        snapshot.isUserInteractionEnabled = false
        snapshot.accessibilityElementsHidden = true
        host.addSubview(snapshot)
        UIView.animate(withDuration: 0.22, delay: 0, options: [.curveEaseOut]) {
            snapshot.alpha = 0
            if !reduceMotion { snapshot.transform = CGAffineTransform(translationX: 0, y: -8) }
        } completion: { _ in snapshot.removeFromSuperview() }
    }

    static func retireLoadingRows(_ table: UITableView) {
        guard table.window != nil,
              !table.isHidden, table.alpha > 0, let host = table.superview else { return }
        // ReaderMotion.swift inspects existing views: visibleCells can force layout during a data reload
        // and invoke FeedDetailObjCViewController.m's pagination callbacks before the reload is complete.
        func loadingCells(in view: UIView) -> [NBLoadingCell] {
            if let cell = view as? NBLoadingCell { return [cell] }
            if view is UITableViewCell { return [] }
            return view.subviews.flatMap { loadingCells(in: $0) }
        }
        for cell in loadingCells(in: table) where !cell.isHidden && cell.alpha > 0 {
            let frame = cell.convert(cell.bounds, to: host).intersection(table.frame)
            guard !frame.isNull, !frame.isEmpty else { continue }
            guard let snapshot = cell.snapshotView(afterScreenUpdates: false) else { continue }
            snapshot.frame = frame
            snapshot.isUserInteractionEnabled = false
            snapshot.accessibilityElementsHidden = true
            host.addSubview(snapshot)
            UIView.animate(withDuration: 0.24, delay: 0, options: [.curveEaseOut]) {
                snapshot.alpha = 0
                if !reduceMotion { snapshot.transform = CGAffineTransform(translationX: 0, y: -10) }
            } completion: { _ in snapshot.removeFromSuperview() }
        }
    }

    static func enter(_ view: UIView, delay: Double = 0, distance: CGFloat = 8) {
        animateEntrance(view, start: CACurrentMediaTime() + delay, distance: distance)
    }

    private static func animateEntrance(_ view: UIView, start: CFTimeInterval, distance: CGFloat, fadeDuration: Double = 0.18) {
        view.layer.removeAnimation(forKey: "readerEntrance")
        animatedViews.add(view)
        _ = reduceMotionObserver
        // ReaderMotion.swift uses additive presentation motion so toolbar and swipe transforms remain owned by navigation.
        let lift = CASpringAnimation(keyPath: "transform.translation.y")
        lift.isAdditive = true
        #if targetEnvironment(macCatalyst)
        lift.fromValue = distance * 0.65
        #else
        lift.fromValue = distance
        #endif
        lift.toValue = 0
        lift.mass = 1; lift.stiffness = 300; lift.damping = 23
        lift.duration = 0.36
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0; fade.toValue = view.layer.opacity; fade.duration = fadeDuration
        let group = CAAnimationGroup()
        group.animations = reduceMotion ? [fade] : [lift, fade]; group.duration = 0.36
        group.beginTime = view.layer.convertTime(start, from: nil)
        group.fillMode = .backwards
        view.layer.add(group, forKey: "readerEntrance")
    }

    static func pop(_ view: UIView) {
        guard !reduceMotion else { return }
        animatedViews.add(view)
        let animation = CAKeyframeAnimation(keyPath: "transform.scale")
        animation.values = [1, 0.86, 1.12, 1]
        animation.keyTimes = [0, 0.2, 0.65, 1]
        animation.duration = 0.32
        view.layer.add(animation, forKey: "readerPop")
    }

    static func cascade(_ views: [UIView]) {
        for (index, view) in views.filter({ !$0.isHidden }).enumerated() {
            enter(view, delay: min(Double(index) * 0.03, 0.15), distance: 8)
        }
    }

    private static var controlsKey: UInt8 = 0
    private struct ControlState: Equatable {
        let label: String
        let enabled: Bool
        let selected: Bool
    }
    private final class ControlPresentation: NSObject {
        var states = [ObjectIdentifier: ControlState]()
    }

    private static func visible(_ view: UIView) -> Bool {
        guard view.window != nil else { return false }
        var ancestor: UIView? = view
        while let current = ancestor {
            if current.isHidden || current.alpha <= 0 { return false }
            ancestor = current.superview
        }
        return true
    }

    // ReaderMotion.swift observes actual appearances, not setup time or the identity of the next story.
    static func controls(_ views: [UIView], in container: UIView) {
        let presentation = objc_getAssociatedObject(container, &controlsKey) as? ControlPresentation ?? ControlPresentation()
        objc_setAssociatedObject(container, &controlsKey, presentation, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
        guard visible(container) else {
            presentation.states.removeAll()
            views.forEach { $0.layer.removeAnimation(forKey: "readerEntrance") }
            return
        }
        func label(_ view: UIView) -> String {
            // ReaderMotion.swift ignores UIKit's lazy decorative image labels while retaining custom button titles.
            func titles(_ child: UIView) -> [String] {
                [(child as? UILabel)?.text, (child as? UIButton)?.currentTitle].compactMap { $0 }
                    + child.subviews.flatMap(titles)
            }
            var seen = Set<String>()
            return ([view.accessibilityLabel].compactMap { $0 } + titles(view))
                .filter { !$0.isEmpty && seen.insert($0).inserted }
                .joined(separator: "|")
        }
        var states = [ObjectIdentifier: ControlState]()
        var entering = [UIView]()
        for view in views where visible(view) {
            let key = ObjectIdentifier(view)
            let control = view as? UIControl
            let state = ControlState(label: label(view), enabled: control?.isEnabled ?? true, selected: control?.isSelected ?? false)
            states[key] = state
            if let previous = presentation.states[key] {
                if previous != state, view.layer.animation(forKey: "readerEntrance") == nil {
                    let fade = CABasicAnimation(keyPath: "opacity")
                    fade.fromValue = view.layer.opacity * 0.6
                    fade.toValue = view.layer.opacity
                    fade.duration = 0.18
                    let lift = CABasicAnimation(keyPath: "transform.translation.y")
                    lift.isAdditive = true
                    lift.fromValue = 2
                    lift.toValue = 0
                    lift.duration = 0.22
                    let change = CAAnimationGroup()
                    change.animations = reduceMotion ? [fade] : [fade, lift]
                    change.duration = 0.22
                    animatedViews.add(view)
                    view.layer.add(change, forKey: "readerControlChange")
                }
            } else {
                entering.append(view)
            }
        }
        presentation.states = states
        cascade(entering)
    }

    // ReaderMotion.swift uses public view hierarchy APIs for UIKit's vertical and navigation bars.
    static func toolbarControls(_ bar: UIView) {
        func controlsIn(_ view: UIView) -> [UIView] {
            if view is UIControl { return [view] }
            return view.subviews.flatMap(controlsIn)
        }
        let controls = bar.subviews.flatMap(controlsIn).sorted {
            let lhs = $0.convert($0.bounds, to: bar), rhs = $1.convert($1.bounds, to: bar)
            return abs(lhs.minY - rhs.minY) > 8 ? lhs.minY < rhs.minY : lhs.minX < rhs.minX
        }
        self.controls(controls, in: bar)
    }

    static func screen(_ controller: UIViewController) {
        // ReaderMotion.swift leaves the reader's identity-based row and article choreography to its own hooks.
        guard !(controller is FeedsObjCViewController), !(controller is FeedDetailObjCViewController),
              !(controller is StoryDetailObjCViewController), !(controller is StoryPagesObjCViewController),
              !(controller is MenuViewController) else { return }
        func sections(_ view: UIView, depth: Int) -> [UIView] {
            guard !view.isHidden, view.alpha > 0 else { return [] }
            if let table = view as? UITableView { return table.visibleCells.sorted { $0.frame.minY < $1.frame.minY } }
            if let collection = view as? UICollectionView {
                return collection.visibleCells.sorted {
                    $0.frame.minY == $1.frame.minY ? $0.frame.minX < $1.frame.minX : $0.frame.minY < $1.frame.minY
                }
            }
            if depth == 0 || view is UIControl || view is UILabel || view is UIImageView { return [view] }
            return view.subviews.flatMap { sections($0, depth: depth - 1) }
        }
        cascade(Array(sections(controller.view, depth: 3).prefix(40)))
    }

    static func finishRefresh(_ control: UIRefreshControl) {
        guard control.isRefreshing else { control.endRefreshing(); return }
        let check = UIImageView(image: UIImage(systemName: "checkmark.circle.fill"))
        check.tintColor = control.tintColor
        check.frame = CGRect(x: control.bounds.midX - 12, y: control.bounds.midY - 12, width: 24, height: 24)
        control.addSubview(check)
        pop(check)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32) {
            leave(check)
            check.removeFromSuperview()
            control.endRefreshing()
        }
    }
}

private struct ReaderMotionViewportKey: EnvironmentKey {
    static let defaultValue = CGRect.zero
}

extension EnvironmentValues {
    var readerMotionViewport: CGRect {
        get { self[ReaderMotionViewportKey.self] }
        set { self[ReaderMotionViewportKey.self] = newValue }
    }
}

struct ReaderEntrance: ViewModifier {
    @ObservedObject var session: ReaderMotionSession
    let key: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("reduce_motion") private var reduceMotionPreference = false
    @Environment(\.readerMotionViewport) private var viewport
    @State private var appeared = false
    @State private var appearedVisit = -1

    private var isVisible: Bool {
        session.entrancesStopped || session.isArriving(key) || (appeared && appearedVisit == session.visit)
    }

    func body(content: Content) -> some View {
        content.modifier(ReaderEntranceEffect(progress: isVisible ? 1 : 0,
                                             stopped: session.entrancesStopped,
                                             reduceMotion: reduceMotion || reduceMotionPreference))
            .background(GeometryReader { geometry in
                Color.clear
                    .onAppear { reveal(in: geometry.frame(in: .global)) }
                    .onChange(of: geometry.frame(in: .global)) { reveal(in: $0) }
                    .onChange(of: viewport) { _ in reveal(in: geometry.frame(in: .global)) }
                    .onChange(of: session.presentationReady) { _ in reveal(in: geometry.frame(in: .global)) }
                    .onChange(of: session.visit) { _ in
                        appeared = false
                        reveal(in: geometry.frame(in: .global))
                    }
            })
    }

    private func reveal(in frame: CGRect) {
        // ReaderMotion.swift waits for the viewport, not SwiftUI's offscreen prefetch callback.
        guard !appeared || appearedVisit != session.visit else { return }
        guard session.presentationReady, !viewport.isEmpty, frame.intersects(viewport) else { return }
        if appearedVisit != session.visit { appeared = false; appearedVisit = session.visit }
        guard let start = session.start(for: key, frame: frame, viewport: viewport) else { appeared = true; return }
        let delay = max(0, start - CACurrentMediaTime())
        withAnimation(.spring(response: 0.36, dampingFraction: 0.76).delay(delay)) { appeared = true }
    }
}

private struct ReaderEntranceEffect: AnimatableModifier {
    var progress: CGFloat
    let stopped: Bool
    let reduceMotion: Bool
    var animatableData: CGFloat {
        get { progress }
        set { progress = newValue }
    }

    func body(content: Content) -> some View {
        // ReaderMotion.swift bypasses even an already scheduled SwiftUI spring as soon as scrolling starts.
        content.opacity(stopped ? 1 : Double(progress)).offset(y: stopped || reduceMotion ? 0 : 12 * (1 - progress))
    }
}
