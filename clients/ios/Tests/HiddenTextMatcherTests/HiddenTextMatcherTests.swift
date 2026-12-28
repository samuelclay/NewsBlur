import XCTest

@testable import HiddenTextMatching

/// HiddenTextMatcherTests.swift checks that the trainer's Hide Text preview finds what the server removes, using the
/// cases in apps/analyzer/test_hidden_text.py. A preview that disagrees with apps/analyzer/hidden_text.py tells the
/// reader a pattern works when it won't, or the other way round.
final class Test_HiddenTextMatcher: XCTestCase {
    private let wordpressFooter = "<p>The post <a href=\"https://example.com/a\">A Very Long Title</a> appeared first on "
        + "<a href=\"https://example.com\">Example Site</a>.</p>"

    private func matches(_ html: String, _ pattern: String, isRegex: Bool = false) -> [String] {
        guard let regex = HiddenTextMatcher.compile(pattern, isRegex: isRegex) else {
            XCTFail("\(pattern) should compile")
            return []
        }
        return HiddenTextMatcher.matches(of: regex, in: HiddenTextMatcher.lines(inHTML: html)).matches
    }

    func test_wildcardFooterSpanningLinksMatchesItsWholeParagraph() {
        XCTAssertEqual(matches("<p>Story body.</p>" + wordpressFooter, "The post * appeared first on *"),
                       ["The post A Very Long Title appeared first on Example Site."])
    }

    func test_prefixMatchesOnlyItselfAndLeavesTheRestOfTheParagraph() {
        XCTAssertEqual(matches("<p>A lil somethin somethin: The real excerpt.</p>", "A lil somethin somethin:"),
                       ["A lil somethin somethin:"])
    }

    func test_trailingWildcardStopsAtTheEndOfItsParagraph() {
        XCTAssertEqual(matches("<p>Sponsored by Acme.</p><p>Keep this paragraph.</p>", "Sponsored by *"),
                       ["Sponsored by Acme."])
    }

    func test_trailingWildcardStopsAtTheEndOfAListItemInsideAParagraphlessDiv() {
        XCTAssertEqual(matches("<div>Intro <ul><li>Sponsored by Acme.</li><li>Keep this.</li></ul></div>",
                               "Sponsored by *"),
                       ["Sponsored by Acme."])
    }

    func test_wildcardDoesNotJoinTextAcrossALineBreak() {
        XCTAssertEqual(matches("<p>The post<br>Keep this line appeared first on here</p>", "The post * appeared"), [])
    }

    func test_matchingIgnoresCaseSpacingAndEntities() {
        XCTAssertEqual(matches("<p>THE  post\n<b>Tom &amp; Jerry</b> appeared first on Site</p><p>Body</p>",
                               "the post * appeared first on site").count, 1)
    }

    func test_wildcardBetweenWordsTakesTheLeastText() {
        XCTAssertEqual(matches("<p>The post A appeared, then the post B appeared.</p>", "The post * appeared"),
                       ["The post A appeared", "the post B appeared"])
    }

    func test_passageInTheStoryAndItsTextViewCountsOnceEvenWhenSpacedDifferently() {
        // TrainerHiddenTextSection.swift searches the story and its Text view article together.
        let article = "<div><p>Full article.</p><p>The post A Very Long Title  appeared first on\nExample Site.</p></div>"

        let found = matches("<p>Story body.</p>" + wordpressFooter + "<hr>" + article, "The post * appeared first on *")

        XCTAssertEqual(found, ["The post A Very Long Title appeared first on Example Site."])
    }

    func test_textInScriptsAndStylesIsNeverMatched() {
        let html = "<script>var ad = '<p>Sponsored by Acme.</p>';</script><style>p:after{content:'Sponsored by'}</style>"
            + "<p>Body</p>"

        XCTAssertEqual(matches(html, "Sponsored by *"), [])
    }

    func test_patternWithNothingButWildcardsIsRefused() {
        XCTAssertNil(HiddenTextMatcher.compile(" * ", isRegex: false))
        XCTAssertNil(HiddenTextMatcher.compile("**", isRegex: false))
    }

    func test_regexRunsPerLineIgnoringCase() {
        XCTAssertEqual(matches("<p>Line one</p><p>SPONSORED content</p>", "^sponsored.*", isRegex: true),
                       ["SPONSORED content"])
    }

    func test_runawayRegexGivesUpWithinItsBudget() {
        let html = "<p>" + String(repeating: "x", count: 5000) + "</p>"
        let regex = HiddenTextMatcher.compile("(x+x+)+y", isRegex: true)!

        let started = ProcessInfo.processInfo.systemUptime
        let result = HiddenTextMatcher.matches(of: regex, in: HiddenTextMatcher.lines(inHTML: html), budget: 0.05)

        XCTAssertTrue(result.timedOut)
        XCTAssertEqual(result.matches, [])
        XCTAssertLessThan(ProcessInfo.processInfo.systemUptime - started, 2)
    }
}
