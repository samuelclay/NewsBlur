//
//  SplitViewDelegate.swift
//  NewsBlur
//
//  Created by David Sinclair on 2020-08-27.
//  Copyright © 2020 NewsBlur. All rights reserved.
//

import UIKit

/// Split view delegate.
class SplitViewDelegate: NSObject, UISplitViewControllerDelegate {
    private weak var collapsingDetailController: DetailViewController?
    private var compactRestorationGeneration: UInt?
    
    func splitViewController(_ svc: UISplitViewController, topColumnForCollapsingToProposedTopColumn proposedTopColumn: UISplitViewController.Column) -> UISplitViewController.Column {
        guard let detailNavController = (svc as? SplitViewController)?.readerNavigationController,
              let detailController = detailNavController.viewControllers[0] as? DetailViewController else {
            return .primary
        }

        let hasFeed = detailController.isFeedShown
        let hasStory = detailController.hasVisibleStoryForSidebarLayout || detailController.isStoryShown
        let topColumn = SplitCollapseColumnDecision.topColumn(
            hasFeed: hasFeed,
            hasStory: hasStory,
            proposedTopColumn: splitCollapseTopColumn(for: proposedTopColumn)
        )
        
        collapsingDetailController?.cancelCompactNavigationRestoration()
        collapsingDetailController = detailController
        compactRestorationGeneration = detailController.beginCompactNavigationRestoration(showFeed: hasFeed, showStory: hasStory)
        detailController.collapseToSingleColumn()
        
        return uiSplitViewColumn(for: topColumn)
    }

    func splitViewControllerDidCollapse(_ svc: UISplitViewController) {
        guard let detail = collapsingDetailController, let generation = compactRestorationGeneration else { return }
        detail.completeCompactNavigationRestoration(generation: generation, split: svc)
    }
    
    func splitViewController(_ svc: UISplitViewController, displayModeForExpandingToProposedDisplayMode proposedDisplayMode: UISplitViewController.DisplayMode) -> UISplitViewController.DisplayMode {
        let previousCollapsingDetail = collapsingDetailController
        collapsingDetailController = nil
        compactRestorationGeneration = nil
        guard let detailNavController = (svc as? SplitViewController)?.readerNavigationController,
              let detailController = detailNavController.viewControllers[0] as? DetailViewController else {
            previousCollapsingDetail?.cancelCompactNavigationRestoration()
            return proposedDisplayMode
        }
        if previousCollapsingDetail !== detailController {
            previousCollapsingDetail?.cancelCompactNavigationRestoration()
        }
        
        let feeds = detailController.appDelegate.feedsViewController
        let wasShowingFeeds = feeds != nil && detailController.appDelegate.feedsNavigationController?.topViewController === feeds
        detailController.expandToTwoColumns()
        // SplitViewDelegate.swift clears any remaining compact restoration after expandToTwoColumns() consumes it,
        // including for subclasses that override expandToTwoColumns() without calling super.
        detailController.cancelCompactNavigationRestoration()
        if detailController.isDuoFullscreenReader {
            return detailController.fullscreenSidebarPresentation == .fullscreen ? .secondaryOnly : .oneOverSecondary
        }

        if detailController.isPhone, detailController.storyTitlesOnLeft, !detailController.isDiscoverSitesVisible {
            // SplitViewDelegate.swift preserves the compact source screen before expansion reparents its navigation stack.
            if wasShowingFeeds {
                return detailController.behavior == .overlay ? .oneOverSecondary : .oneBesideSecondary
            }
            // SplitViewDelegate.swift must not restore a pre-fold three-column proposal while the phone reader is visible.
            return .secondaryOnly
        }
        
        return proposedDisplayMode
    }

    func splitViewControllerDidExpand(_ svc: UISplitViewController) {
        guard let detailNavController = (svc as? SplitViewController)?.readerNavigationController,
              let detailController = detailNavController.viewControllers.first as? DetailViewController else {
            return
        }
        // SplitViewDelegate.swift enforces full-screen Duo reading if UIKit completed expansion with a stale primary overlay.
        detailController.finishDuoFullscreenExpansionIfNeeded(in: svc)
    }
    
    func splitViewController(_ svc: UISplitViewController, willChangeTo displayMode: UISplitViewController.DisplayMode) {
        switch displayMode {
            case .automatic:
                NSLog("split will change to automatic")
            case .secondaryOnly:
                NSLog("split will change to secondary only")
            case .oneBesideSecondary:
                NSLog("split will change to one beside secondary")
            case .oneOverSecondary:
                NSLog("split will change to one over secondary")
            case .twoBesideSecondary:
                NSLog("split will change to two beside secondary")
            case .twoOverSecondary:
                NSLog("split will change to two over secondary")
            case .twoDisplaceSecondary:
                NSLog("split will change to two displace secondary")
            default:
                NSLog("split will change to an unexpected mode")
        }

        // If display mode changed away from secondaryOnly while temporary fullscreen is active,
        // something external (e.g. Mac sidebar toggle) changed the mode, so exit temporary fullscreen.
        if let detail = NewsBlurAppDelegate.shared?.detailViewController,
           detail.isTemporaryFullScreen,
           displayMode != .secondaryOnly {
            detail.resetTemporaryFullScreenIfNeeded()
        }

        NewsBlurAppDelegate.shared?.detailViewController.syncFullscreenSidebarPresentation(for: displayMode)
        NewsBlurAppDelegate.shared?.feedsViewController.updateSidebarButton(for: displayMode)
        NewsBlurAppDelegate.shared?.feedDetailViewController.updateSidebarButton(for: displayMode)
    }

    private func splitCollapseTopColumn(for column: UISplitViewController.Column) -> SplitCollapseTopColumn {
        switch column {
        case .secondary:
            return .secondary
        default:
            return .primary
        }
    }

    private func uiSplitViewColumn(for column: SplitCollapseTopColumn) -> UISplitViewController.Column {
        switch column {
        case .secondary:
            return .secondary
        case .primary:
            return .primary
        }
    }
}
