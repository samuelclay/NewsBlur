//
//  WidgetBarView.swift
//  Widget Extension
//
//  Created by David Sinclair on 2019-12-23.
//  Copyright © 2021 NewsBlur. All rights reserved.
//

import SwiftUI

/// Color bars at the left of the feed cell.
struct WidgetBarView: View {
    /// The left bar color.
    var leftColor: Color?
    
    /// The right bar color.
    var rightColor: Color?

    /// Width of each of the two bars. The Story titles "Site color" choice sets it (WidgetStoryView.swift).
    var width: CGFloat = 4

    /// How far the bars stop short of the row's top and bottom.
    var inset: CGFloat = 0
    
    var body: some View {
        GeometryReader { geometry in
            Path { path in
                path.move(to: CGPoint(x: width / 2, y: inset))
                path.addLine(to: CGPoint(x: width / 2, y: geometry.size.height - inset))
            }
            .stroke(style: StrokeStyle(lineWidth: width, lineCap: inset > 0 ? .round : .butt))
            .foregroundColor(leftColor)
            
            Path { path in
                path.move(to: CGPoint(x: width * 1.5, y: inset))
                path.addLine(to: CGPoint(x: width * 1.5, y: geometry.size.height - inset))
            }
            .stroke(style: StrokeStyle(lineWidth: width, lineCap: inset > 0 ? .round : .butt))
            .foregroundColor(rightColor)
        }
    }
    
//    override func draw(_ rect: CGRect) {
//        guard let leftColor, let rightColor = rightColor, let context = UIGraphicsGetCurrentContext() else {
//            return
//        }
//
//        let height = bounds.height
//
//        context.setStrokeColor(leftColor.cgColor)
//        context.setLineWidth(4)
//        context.beginPath()
//        context.move(to: CGPoint(x: 2, y: 0))
//        context.addLine(to: CGPoint(x: 2, y: height))
//        context.strokePath()
//
//        context.setStrokeColor(rightColor.cgColor)
//        context.beginPath()
//        context.move(to: CGPoint(x: 6, y: 0))
//        context.addLine(to: CGPoint(x: 6, y: height))
//        context.strokePath()
//
//        let isDark = traitCollection.userInterfaceStyle == .dark
//
//        context.setStrokeColor(isDark ? UIColor.black.cgColor : UIColor.white.cgColor)
//        context.setLineWidth(1)
//        context.beginPath()
//        context.move(to: CGPoint(x: 0, y: 0.5))
//        context.addLine(to: CGPoint(x: bounds.width, y: 0.5))
//        context.strokePath()
//    }
}

struct WidgetTeamHeaderView: View {
    let title: String
    let badge: String?

    @Environment(\.colorScheme) private var colorScheme

    private var accentColor: Color {
        colorScheme == .dark
            ? Color(red: 0x8F / 255.0, green: 0xBD / 255.0, blue: 0xE8 / 255.0)
            : Color(red: 0x3F / 255.0, green: 0x6A / 255.0, blue: 0xA6 / 255.0)
    }

    private var pillBackground: Color {
        colorScheme == .dark
            ? Color(red: 0x8F / 255.0, green: 0xBD / 255.0, blue: 0xE8 / 255.0).opacity(0.18)
            : Color(red: 0x5C / 255.0, green: 0x89 / 255.0, blue: 0xC9 / 255.0).opacity(0.13)
    }

    var body: some View {
        // WidgetBarView.swift renders a compact top bar identifying a team folder in Light and Dark modes.
        HStack(spacing: 5) {
            Image(systemName: "person.2.fill")
                .font(.system(size: 10, weight: .semibold))
                .foregroundColor(accentColor)

            Text(title)
                .font(.custom("WhitneySSm-Medium", size: 11))
                .foregroundColor(.primary)
                .lineLimit(1)

            Spacer(minLength: 4)

            if let badge, !badge.isEmpty {
                Text(badge)
                    .font(.custom("WhitneySSm-Medium", size: 9.5))
                    .foregroundColor(accentColor)
                    .lineLimit(1)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(
                        Capsule()
                            .fill(pillBackground)
                    )
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 6)
        .padding(.bottom, 4)
    }
}

struct WidgetBarView_Previews: PreviewProvider {
    static var previews: some View {
        VStack(spacing: 0) {
            WidgetTeamHeaderView(title: "City Hall", badge: "Harbor Dispatch")
            Divider()
            WidgetBarView()
        }
    }
}
