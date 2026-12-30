//
//  AddSiteSheetViewController.swift
//  NewsBlur
//
//  Created by Claude on 2026-02-23.
//  Copyright 2026 NewsBlur. All rights reserved.
//

import SwiftUI

@available(iOS 15.0, *)
@objc class AddSiteSheetViewController: BaseViewController {
    static var sharedViewModel: AddSiteViewModel?
    static var viewModelFactory: (() -> AddSiteViewModel)?

    private var hostingController: UIHostingController<AddSiteView>?
    private var viewModel: AddSiteViewModel?
    private weak var sheetController: UISheetPresentationController?
    private var compactDetentIdentifier: UISheetPresentationController.Detent.Identifier = .medium
    private var isEditingInput = false

    @objc var initialFeedAddress: String?
    /// A team folder to pick when the sheet opens, as a team folder's menu opens it (TeamMenuActions.swift).
    var initialTeamDestination: TeamAddDestination?
    var editingLogin: FeedLoginTarget?
    @objc var onDismiss: (() -> Void)?
    @objc var onSuccess: (() -> Void)?
    @objc var shouldReloadFeedsOnSuccess = true

    override func viewDidLoad() {
        super.viewDidLoad()

        updateBackgroundColor()

        let viewModel: AddSiteViewModel
        if let editingLogin {
            viewModel = AddSiteViewModel()
            viewModel.loginTarget = editingLogin
        } else if let existing = Self.sharedViewModel, existing.isCurrentAccount,
                  existing.loginTarget == nil, !FeedLoginTarget.hasUserInfo(existing.searchText) {
            viewModel = existing
            // Only override search text if an explicit address was passed
            if let address = initialFeedAddress, !address.isEmpty {
                viewModel.searchText = address
                viewModel.autocompleteResults = []
            }
            // Clear transient state from previous presentation
            viewModel.isAdding = false
            viewModel.errorMessage = nil
            viewModel.addedSuccess = false
        } else {
            viewModel = Self.viewModelFactory?() ?? AddSiteViewModel()
            if let address = initialFeedAddress, !address.isEmpty {
                viewModel.searchText = address
            }
            Self.sharedViewModel = viewModel
        }
        self.viewModel = viewModel
        if let initialTeamDestination {
            viewModel.pick(initialTeamDestination)
            viewModel.showAddFolder = false
        } else if viewModel.teamDestination != nil {
            // AddSiteSheetViewController.swift: a team folder picked on an earlier opening that added nothing is let
            // go, so Add Site opened on its own adds to the person's own folders until a team folder is picked again.
            viewModel.selectedFolder = ""
        }

        viewModel.onResultsAppeared = { [weak self] in
            self?.expandSheet()
        }
        viewModel.onResultsCleared = { [weak self] in
            guard let self, !self.isEditingInput else { return }
            self.shrinkSheet()
        }

        let addSiteView = AddSiteView(
            viewModel: viewModel,
            onDismiss: { [weak self] in
                self?.dismiss(animated: true)
            },
            onEditingChanged: { [weak self] isEditing in
                guard let self else { return }
                self.isEditingInput = isEditing
                if isEditing {
                    self.expandSheet()
                } else if self.viewModel?.loginTarget == nil, self.viewModel?.autocompleteResults.isEmpty == true {
                    self.shrinkSheet()
                }
            },
            onDiscover: { [weak self] tab in
                self?.dismiss(animated: true) {
                    let discover = DiscoverSitesViewController()
                    discover.initialTab = tab
                    NewsBlurAppDelegate.shared()?.detailViewController.showDiscoverSites(discover)
                }
            },
            onDescribe: { [weak self] prompt in
                // AddSiteSheetViewController.swift hands the description to Discover Sites and leaves the sheet clean.
                self?.dismiss(animated: true) {
                    Self.sharedViewModel?.searchText = ""
                    Self.sharedViewModel?.autocompleteResults = []
                    let discover = DiscoverSitesViewController()
                    discover.initialTab = .describe
                    discover.initialDescribePrompt = prompt
                    NewsBlurAppDelegate.shared()?.detailViewController.showDiscoverSites(discover)
                }
            }
        )


        let hostingController = UIHostingController(rootView: addSiteView)
        hostingController.view.backgroundColor = .clear
        self.hostingController = hostingController

        addChild(hostingController)
        view.addSubview(hostingController.view)
        hostingController.didMove(toParent: self)

        hostingController.view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            hostingController.view.topAnchor.constraint(equalTo: view.topAnchor),
            hostingController.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            hostingController.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            hostingController.view.bottomAnchor.constraint(equalTo: view.bottomAnchor)
        ])

        viewModel.onAdded = { [weak self, weak viewModel] in
            guard let self, let viewModel else { return }
            if Self.sharedViewModel === viewModel { Self.sharedViewModel = nil }
            self.dismiss(animated: true) {
                guard viewModel.isCurrentAccount else { return }
                self.onSuccess?()
                if let updatedID = viewModel.updatedFeedID {
                    self.appDelegate?.feedSubscriptionCoordinator.showUpdatedSubscription(String(updatedID))
                } else if self.shouldReloadFeedsOnSuccess {
                    self.appDelegate?.reloadFeedsView(false)
                }
            }
        }
    }

    @objc func setSheetController(_ sheet: UISheetPresentationController?) {
        self.sheetController = sheet
        if #available(iOS 16.0, *), UIDevice.current.userInterfaceIdiom == .pad {
            compactDetentIdentifier = .init("add-site-compact")
            sheet?.detents = [
                .custom(identifier: compactDetentIdentifier) { context in
                    // AddSiteSheetViewController.swift fits the Dual-Hero + 3x2 discovery layout comfortably on iPad.
                    min(context.maximumDetentValue, max(450, context.maximumDetentValue * 0.46))
                },
                .large()
            ]
        } else {
            compactDetentIdentifier = .medium
            sheet?.detents = [.medium(), .large()]
        }
        sheet?.selectedDetentIdentifier = editingLogin == nil ? compactDetentIdentifier : .large
        sheet?.prefersGrabberVisible = true
        sheet?.prefersScrollingExpandsWhenScrolledToEdge = true
        sheet?.preferredCornerRadius = nil
    }

    private func expandSheet() {
        guard let sheet = sheetController ?? navigationController?.sheetPresentationController else { return }
        sheet.animateChanges {
            sheet.selectedDetentIdentifier = .large
        }
    }

    private func shrinkSheet() {
        guard let sheet = sheetController ?? navigationController?.sheetPresentationController else { return }
        sheet.animateChanges {
            sheet.selectedDetentIdentifier = compactDetentIdentifier
        }
    }

    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        if let viewModel, Self.sharedViewModel === viewModel,
           viewModel.loginTarget != nil || FeedLoginTarget.hasUserInfo(viewModel.searchText) {
            Self.sharedViewModel = nil
        }
    }

    private func updateBackgroundColor() {
        view.backgroundColor = WindowLightSheetPalette.uiBackground
    }
}
