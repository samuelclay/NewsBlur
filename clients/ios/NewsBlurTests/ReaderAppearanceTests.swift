import XCTest

@testable import NewsBlur

/// ReaderAppearanceTests.swift: choices stored before a style setting was split in two (ReaderAppearance.swift).
final class Test_ReaderAppearance: XCTestCase {
    private let keys = ["st_title", "st_size", "fl_folders", "fl_fweight"]
    private var saved: [String: Any] = [:]
    // ReaderAppearance.set also copies the Story titles choices to the app group for the widget (shareWithWidget).
    private let group = UserDefaults(suiteName: "group.com.newsblur.NewsBlur-Group")
    private var savedWidgetStyle: Any?

    override func setUp() {
        super.setUp()
        let defaults = UserDefaults.standard
        saved = [:]
        for key in keys {
            if let value = defaults.object(forKey: key) { saved[key] = value }
            defaults.removeObject(forKey: key)
        }
        savedWidgetStyle = group?.object(forKey: "widget:story_style")
    }

    override func tearDown() {
        let defaults = UserDefaults.standard
        for key in keys {
            if let value = saved[key] { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
        }
        if let savedWidgetStyle { group?.set(savedWidgetStyle, forKey: "widget:story_style") } else { group?.removeObject(forKey: "widget:story_style") }
        super.tearDown()
    }

    // An old "larger" title was bold and extra large in one stored value. Choosing another weight replaces that
    // value, and the size it also stood for must not fall back to the default with it.
    func test_changingTheWeightOfAnOldLargerTitleKeepsItsSize() {
        UserDefaults.standard.set("larger", forKey: "st_title")
        XCTAssertEqual(ReaderAppearance.value("st_title"), "bold")
        XCTAssertEqual(ReaderAppearance.value("st_size"), "xl")

        ReaderAppearance.set("medium", for: "st_title")

        XCTAssertEqual(ReaderAppearance.value("st_title"), "medium")
        XCTAssertEqual(ReaderAppearance.value("st_size"), "xl")
    }

    func test_aSizeChosenSinceIsNotReplacedByTheOldLargerTitle() {
        UserDefaults.standard.set("larger", forKey: "st_title")
        UserDefaults.standard.set("s", forKey: "st_size")

        ReaderAppearance.set("medium", for: "st_title")

        XCTAssertEqual(ReaderAppearance.value("st_size"), "s")
    }

    // An old "quiet" folder style was its casing and its lighter weight in one stored value.
    func test_changingTheCasingOfOldQuietFoldersKeepsTheirWeight() {
        UserDefaults.standard.set("quiet", forKey: "fl_folders")
        XCTAssertEqual(ReaderAppearance.value("fl_folders"), "regular")
        let weight = ReaderAppearance.value("fl_fweight")
        XCTAssertNotEqual(weight, "medium", "Old quiet folders were lighter than this app's default Medium.")

        ReaderAppearance.set("caps", for: "fl_folders")

        XCTAssertEqual(ReaderAppearance.value("fl_folders"), "caps")
        XCTAssertEqual(ReaderAppearance.value("fl_fweight"), weight)
    }
}
