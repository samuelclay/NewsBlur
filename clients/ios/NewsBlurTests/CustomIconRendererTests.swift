import XCTest
import UIKit

@testable import NewsBlur

@MainActor
final class Test_CustomIconRenderer: XCTestCase {
    private let icon_size = CGSize(width: 28, height: 28)

    func test_repeated_emoji_requests_reuse_the_rendered_image() throws {
        let data: [AnyHashable: Any] = ["icon_type": "emoji", "icon_data": "📰"]
        let first = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))
        let second = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))

        XCTAssertTrue(first === second, "Scrolling should reuse an emoji bitmap instead of drawing it again.")
        XCTAssertEqual(first.pngData(), CustomIconRenderer.emojiToImage("📰", size: icon_size)?.pngData())
    }

    func test_repeated_uploaded_icon_requests_reuse_the_resized_image() throws {
        let source = UIGraphicsImageRenderer(size: CGSize(width: 4, height: 4)).image { context in
            UIColor.red.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 4, height: 4))
        }
        let encoded = try XCTUnwrap(source.pngData()).base64EncodedString()
        let data: [AnyHashable: Any] = ["icon_type": "upload", "icon_data": "data:image/png;base64,\(encoded)"]
        let first = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))
        let second = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))

        XCTAssertTrue(first === second, "Scrolling should not decode and resize the same upload again.")
        XCTAssertEqual(first.size, icon_size)
    }

    func test_repeated_preset_requests_reuse_the_tinted_image() throws {
        let data = preset_data(color: "#ff5722")
        let first = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))
        let second = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))

        XCTAssertTrue(first === second, "Scrolling should not load and tint the same preset again.")
        let expected = CustomIconRenderer.presetIcon(
            "folder", iconSet: "lucide", size: icon_size, color: CustomIconRenderer.colorFromHex("#ff5722")
        )
        XCTAssertEqual(first.pngData(), expected?.pngData())
    }

    func test_editing_icon_configuration_never_returns_the_old_bitmap() throws {
        let original_data = preset_data(color: "#ff5722")
        let original = try XCTUnwrap(CustomIconRenderer.renderIcon(original_data, size: icon_size))
        let changes = [
            ["icon_color": "#0088ff"],
            ["icon_data": "star"],
            ["icon_set": "heroicons-solid"],
            ["icon_type": "emoji", "icon_data": "⭐️"],
        ]

        for change in changes {
            let edited_data = original_data.merging(change) { _, new_value in new_value }
            let edited = try XCTUnwrap(CustomIconRenderer.renderIcon(edited_data, size: icon_size))
            XCTAssertFalse(original === edited)
            XCTAssertNotEqual(original.pngData(), edited.pngData(), "Changed settings must change the pixels: \(change)")
        }

        XCTAssertNil(CustomIconRenderer.renderIcon(["icon_type": "none", "icon_data": "folder"], size: icon_size))
    }

    func test_icon_sizes_do_not_share_a_bitmap() throws {
        let data: [AnyHashable: Any] = ["icon_type": "emoji", "icon_data": "🌳"]
        let small = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: CGSize(width: 16, height: 16)))
        let wide = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: CGSize(width: 28, height: 16)))
        let large = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))

        XCTAssertEqual(small.size, CGSize(width: 16, height: 16))
        XCTAssertEqual(wide.size, CGSize(width: 28, height: 16))
        XCTAssertEqual(large.size, icon_size)
        XCTAssertFalse(small === wide)
        XCTAssertFalse(wide === large)
    }

    func test_cached_icons_match_fresh_drawing_after_appearance_changes() throws {
        let data = preset_data(color: "#95968e")
        for style in [UIUserInterfaceStyle.light, .dark] {
            for scale: CGFloat in [2, 3] {
                let traits = UITraitCollection(traitsFrom: [
                    UITraitCollection(userInterfaceStyle: style),
                    UITraitCollection(displayScale: scale),
                    UITraitCollection(accessibilityContrast: .high),
                ])
                traits.performAsCurrent {
                    let cached = CustomIconRenderer.renderIcon(data, size: icon_size)
                    let fresh = CustomIconRenderer.presetIcon(
                        "folder", iconSet: "lucide", size: icon_size,
                        color: CustomIconRenderer.colorFromHex("#95968e")
                    )
                    XCTAssertNotNil(cached)
                    XCTAssertEqual(cached?.scale, fresh?.scale)
                    XCTAssertEqual(cached?.pngData(), fresh?.pngData())
                }
            }
        }
    }

    func test_invalid_configuration_does_not_reuse_a_previous_image() {
        XCTAssertNil(CustomIconRenderer.renderIcon(nil, size: icon_size))
        XCTAssertNil(CustomIconRenderer.renderIcon(["icon_type": "emoji"], size: icon_size))
        XCTAssertNil(CustomIconRenderer.renderIcon(["icon_type": "emoji", "icon_data": ""], size: icon_size))
        XCTAssertNil(CustomIconRenderer.renderIcon(["icon_type": "upload", "icon_data": "invalid"], size: icon_size))
        XCTAssertNil(CustomIconRenderer.renderIcon(["icon_type": "preset", "icon_data": "not-an-icon"], size: icon_size))
    }

    func test_repeated_icon_rendering_performance() {
        let configurations: [[AnyHashable: Any]] = [
            ["icon_type": "emoji", "icon_data": "📰"],
            ["icon_type": "emoji", "icon_data": "🌳"],
            preset_data(color: "#95968e"),
        ]
        measure {
            for _ in 0..<100 {
                for configuration in configurations {
                    autoreleasepool {
                        _ = CustomIconRenderer.renderIcon(configuration, size: icon_size)
                    }
                }
            }
        }
    }

    /// Rule: a preset saved with no color of its own (none, or the web's default "#000000") is drawn in the theme's
    /// text color, in every place that draws custom icons, so it reads on the dark themes' backgrounds; a preset with a
    /// color keeps it. A filled square's middle shows the color drawn.
    func test_a_preset_with_no_color_of_its_own_is_drawn_in_the_themes_text_color() throws {
        let manager = try XCTUnwrap(ThemeManager.shared)
        let defaults = UserDefaults.standard
        let keys = ["theme_style", "theme_light", "theme_dark"]
        let saved = keys.map { defaults.object(forKey: $0) }
        let originalTheme = manager.theme
        defer {
            manager.theme = originalTheme
            for (key, value) in zip(keys, saved) {
                if let value { defaults.set(value, forKey: key) } else { defaults.removeObject(forKey: key) }
            }
        }
        let square: [AnyHashable: Any] = ["icon_type": "preset", "icon_data": "stop", "icon_set": "heroicons-solid"]
        for (theme, text) in [(ThemeStyleLight, 0x4C4D4A), (ThemeStyleDark, 0xE8E8E8), (ThemeStyleLight, 0x4C4D4A)] {
            manager.theme = theme
            for color in [nil, "", "#000000"] as [String?] {
                var data = square
                if let color { data["icon_color"] = color }
                let image = try XCTUnwrap(CustomIconRenderer.renderIcon(data, size: icon_size))
                assert_color(try middle_color(image), text, "\(theme), color \(color ?? "none")")
                let chooser = try XCTUnwrap(TeamFolderLook.customIcon(data as NSDictionary, size: 40))
                assert_color(try middle_color(chooser), text, "the team folder settings draw it the same, \(theme)")
            }
            let red = try XCTUnwrap(CustomIconRenderer.renderIcon(square.merging(["icon_color": "#e53935"]) { $1 }, size: icon_size))
            assert_color(try middle_color(red), 0xE53935, "A preset with a color keeps it, \(theme)")
        }
    }

    private func middle_color(_ image: UIImage) throws -> Int {
        let cgImage = try XCTUnwrap(image.cgImage)
        var pixel = [UInt8](repeating: 0, count: 4)
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let context = try XCTUnwrap(CGContext(data: &pixel, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4, space: space,
                                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.interpolationQuality = .none
        context.draw(cgImage, in: CGRect(x: -(cgImage.width / 2), y: -(cgImage.height / 2), width: cgImage.width, height: cgImage.height))
        XCTAssertEqual(pixel[3], 255, "The middle of the square is drawn")
        return Int(pixel[0]) << 16 | Int(pixel[1]) << 8 | Int(pixel[2])
    }

    private func assert_color(_ actual: Int, _ expected: Int, _ message: String, file: StaticString = #filePath, line: UInt = #line) {
        let close = [16, 8, 0].allSatisfy { shift in abs((actual >> shift & 0xFF) - (expected >> shift & 0xFF)) <= 3 }
        XCTAssertTrue(close, "\(message): \(String(format: "%06X", actual)) is not \(String(format: "%06X", expected))", file: file, line: line)
    }

    private func preset_data(color: String) -> [AnyHashable: Any] {
        ["icon_type": "preset", "icon_data": "folder", "icon_set": "lucide", "icon_color": color]
    }
}
