import SwiftUI
import UIKit
import XCTest

@testable import NewsBlur

/// PremiumScreenTests.swift checks the premium screen (PremiumView.swift) where it doesn't depend on a plan: that it
/// opens before any feed list has made the App Store manager, and that the line under the Premium Pro card shows its
/// words as any translation orders them. The ways it can go wrong: the screen reads a manager no feed list has made
/// yet; the line splits its format on the literal %@, so a translation's %1$@ shows raw and the button's words land
/// at the end.
@MainActor final class Test_PremiumScreen: XCTestCase {
    /// SKPaymentQueue doesn't retain its observers, and each PremiumManager registers itself as one, so a manager a
    /// test makes stays alive for the rest of the run.
    private static var managersMadeInTests: [PremiumManager] = []

    /// Rule: the premium screen opens before any feed list has made the App Store manager (FeedsObjCViewController.m
    /// finishLoadingFeedListWithDict), as the settings menu lets it right after a sign in, and makes the one it and
    /// the feed list then keep.
    func test_thePremiumScreenOpensBeforeAnyFeedListHasMadeTheAppStoreManager() throws {
        let app = try XCTUnwrap(NewsBlurAppDelegate.shared())
        let kept = app.premiumManager
        app.premiumManager = nil
        defer { app.premiumManager = kept }

        let screen = PremiumViewHostingController()
        screen.loadViewIfNeeded()
        let made = try XCTUnwrap(app.premiumManager, "The screen makes the App Store manager it sells through")
        Self.managersMadeInTests.append(made)

        PremiumViewHostingController().loadViewIfNeeded()
        XCTAssertTrue(app.premiumManager === made, "Opening again keeps the same manager")
    }

    /// Rule: the line under the Premium Pro card shows the sentence its accessibility label reads, with the button's
    /// words where the translation's placeholder stands, styled there, and no placeholder left raw.
    func test_theLineShowsTheButtonsWordsWhereTheTranslationPutsThem() {
        let words = "See Premium Team"
        let cases = [
            ("Reading with coworkers? %@", "Reading with coworkers? See Premium Team"),
            ("%1$@, wenn Sie mit Kollegen lesen", "See Premium Team, wenn Sie mit Kollegen lesen"),
        ]
        for (format, sentence) in cases {
            let line = PremiumView.teamLine(format: format, words: words)
            XCTAssertEqual(String(line.characters), sentence, format)
            let styled = line.runs
                .filter { $0[AttributeScopes.SwiftUIAttributes.FontAttribute.self] != nil }
                .map { String(line[$0.range].characters) }
            XCTAssertEqual(styled, [words], format)
        }
    }
}
