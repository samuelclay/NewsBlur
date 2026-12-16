// swift-tools-version: 6.0

import PackageDescription

// Package.swift excludes iOS interfaces from the portable logic targets.
let iOSInterfaceResources = [
    "AuthorizeServicesViewController.xib",
    "FeedChooserViewController.xib",
    "FirstTimeUserAddFriendsViewController.xib",
    "FirstTimeUserAddNewsBlurViewController.xib",
    "FirstTimeUserAddSitesViewController.xib",
    "FirstTimeUserViewController.xib",
    "FontListViewController.xib",
    "FontSettingsViewController.xib",
    "LaunchScreen.xib",
    "LaunchScreenDev.xib",
    "MenuViewController.xib",
    "PremiumViewController.xib",
    "ShareViewController~ipad.xib",
    "StoryPagesViewController.xib",
]

let package = Package(
    name: "NewsBluriOSLogic",
    platforms: [
        .macOS(.v13),
    ],
    products: [
        .library(
            name: "StoryAutoCollapseDecision",
            targets: ["StoryAutoCollapseDecision"]
        ),
    ],
    targets: [
        .target(
            name: "StoryAutoCollapseDecision",
            path: "Classes",
            exclude: iOSInterfaceResources,
            sources: ["StoryAutoCollapseDecision.swift", "ClassifierScope.swift"]
        ),
        .testTarget(
            name: "StoryAutoCollapseDecisionTests",
            dependencies: ["StoryAutoCollapseDecision"],
            path: "Tests/StoryAutoCollapseDecisionTests"
        ),
        .testTarget(
            name: "StoryDetailHighlightTests",
            path: "Tests/StoryDetailHighlightTests"
        ),
        .target(
            name: "HiddenTextMatching",
            path: "Classes",
            exclude: iOSInterfaceResources,
            sources: ["HiddenTextMatcher.swift"]
        ),
        .testTarget(
            name: "HiddenTextMatcherTests",
            dependencies: ["HiddenTextMatching"],
            path: "Tests/HiddenTextMatcherTests"
        ),
        .target(
            name: "FeedSubscriptionURLs",
            path: "Classes",
            exclude: iOSInterfaceResources,
            sources: ["FeedSubscriptionURL.swift"]
        ),
        .target(
            name: "FeedSubscriptionRequest",
            path: "Subscribe Extension",
            exclude: ["Info.plist", "Subscribe Extension.entitlements",
                      "SubscribeIcon@2x.png", "SubscribeIcon@3x.png"],
            sources: ["FeedSubscriptionRequest.swift"]
        ),
        .testTarget(
            name: "FeedSubscriptionTests",
            dependencies: ["FeedSubscriptionURLs", "FeedSubscriptionRequest"],
            path: "Tests/FeedSubscriptionTests"
        ),
        .target(
            name: "WidgetTimeline",
            path: "Widget Extension",
            exclude: ["Assets.xcassets", "Info.plist", "WidgetExtension.entitlements"],
            sources: ["WidgetTimeline.swift", "WidgetSource.swift", "WidgetStoryPagination.swift"]
        ),
        .testTarget(
            name: "WidgetTimelineTests",
            dependencies: ["WidgetTimeline"],
            path: "Tests/WidgetTimelineTests"
        ),
        .target(
            name: "NotificationTestAck",
            path: "Story Notification Service Extension",
            exclude: ["Info.plist", "Story Notification Service Extension.entitlements",
                      "NotificationService.h", "NotificationService.m"],
            sources: ["NotificationTestAck.swift"]
        ),
        .testTarget(
            name: "NotificationTestAckTests",
            dependencies: ["NotificationTestAck"],
            path: "Tests/NotificationTestAckTests"
        ),
    ]
)
