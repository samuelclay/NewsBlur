//
//  StorySettings.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-04-04.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import Foundation

@MainActor class StorySettings {
    let defaults = UserDefaults.standard
    
    enum Content: String, RawRepresentable {
        case title
        case short
        case medium
        case long
        
        static let titleLimit = 6
        
        static let contentLimit = 10
        
        var baseLimit: Int {
            switch self {
                case .title:
                    return 2
                case .short:
                    return 1
                case .medium:
                    return 2
                case .long:
                    return 3
            }
        }
    }
    
    var content: Content {
        let string = ReaderAppearance.linearValue(ReaderAppearance.previewTextKey)
        if let value = Content(rawValue: string) {
            return value
        } else {
            return .short
        }
    }
    
    enum Preview: String, RawRepresentable {
        case none
        case smallLeft = "small_left"
        case largeLeft = "large_left"
        case largeRight = "large_right"
        case smallRight = "small_right"
        
        var isLeft: Bool {
            return [.smallLeft, .largeLeft].contains(self)
        }
        
        var isSmall: Bool {
            return [.smallLeft, .smallRight].contains(self)
        }
    }
    
    var preview: Preview {
        let string = ReaderAppearance.linearValue(ReaderAppearance.previewImageKey)
        if let value = Preview(rawValue: string) {
            return value
        } else {
            return .smallRight
        }
    }
    
    enum FontSize: String, RawRepresentable {
        case xs
        case small
        case medium
        case large
        case xl
        
        var offset: CGFloat {
            switch self {
                case .xs:
                    return -2
                case .small:
                    return -1
                case .medium:
                    return 0
                case .large:
                    return 1
                case .xl:
                    return 2
            }
        }
    }
    
    var fontSize: FontSize {
        if let value = FontSize(rawValue: ReaderAppearance.titleFontSize) {
            return value
        } else {
            return .medium
        }
    }
    
    enum Spacing: String, RawRepresentable {
        case tight
        case compact
        case comfortable
        case roomy
        case airy
    }
    
    var spacing: Spacing {
        if let value = Spacing(rawValue: ReaderAppearance.linearValue(ReaderAppearance.titleSpacingKey)) {
            return value
        } else {
            return .comfortable
        }
    }
    
    var gridColumns: Int {
        // StorySettings.swift delegates column resolution to StoryGridLayout.swift using sg_cols (with legacy grid_columns fallback).
        let app = NewsBlurAppDelegate.shared
        let detail = app?.detailViewController
        let width = detail?.viewIfLoaded?.bounds.width ?? app?.window?.bounds.width ?? (app?.isCompactWidth == true ? 390 : 1024)
        let isPhoneOrCompact = detail?.isPhoneOrCompact ?? (app?.isCompactWidth ?? false)
        return StoryGridLayout.columnCount(preference: ReaderAppearance.value("sg_cols"),
                                           width: width,
                                           isPhoneOrCompact: isPhoneOrCompact)
    }

    func gridColumns(forWidth width: CGFloat, isPhoneOrCompact: Bool) -> Int {
        StoryGridLayout.columnCount(preference: ReaderAppearance.value("sg_cols"),
                                    width: width,
                                    isPhoneOrCompact: isPhoneOrCompact)
    }

    /// Returns an explicit card height when the user picks Short/Medium/Tall, or nil for "auto" so Grid cards size to content with no void.
    var gridHeight: CGFloat? {
        StoryGridLayout.fixedHeight(preference: ReaderAppearance.value("sg_height"))
    }
    
    enum DashboardLayout: String, RawRepresentable {
        case none
        case single
        case vertical
        case horizontal
    }
    
    var dashboardLayout: DashboardLayout {
        guard let pref = UserDefaults.standard.string(forKey: "dashboard_layout"), let layout = DashboardLayout(rawValue: pref) else {
            return .vertical
        }
        
        return layout
    }
    
    var dashboardSpeed: Int {
        return 500
        
//        let speed = UserDefaults.standard.integer(forKey: "dashboard_speed")
//        
//        if speed == 0 {
//            NSLog("🎛️ dashboard speed is 0, defaulting to 500ms")
//            return 500
//        } else {
//            NSLog("🎛️ dashboard speed is \(speed)ms")
//            return speed
//        }
    }
}
