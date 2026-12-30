//
//  ScopeToggleView.swift
//  NewsBlur
//
//  Created by Samuel Clay on 2026-03-03.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI

/// Three small scope icons (feed, folder, global) that let users change classifier scope.
struct ScopeToggleView: View {
    let classifierType: String
    @Binding var activeScope: ClassifierScope
    let score: Feed.Score
    let isPremiumArchive: Bool
    var onScopeChanged: ((ClassifierScope) -> Void)?
    /// False for a site outside any folder, which has no folder for a folder scope to apply to.
    var isFolderAvailable = true
    /// On a team site, what the global scope reaches (TeamTraining.swift allSitesCaption): the person's own sites, not
    /// the team's. nil on any other site.
    var globalCaption: String? = nil

    @State private var tooltipText: String?
    @State private var tooltipCaption: String?
    @State private var shakeAmount: CGFloat = 0

    /// The tooltip after a scope is chosen: its label, and under the global scope's, the caption when there is one.
    static func tooltip(for scope: ClassifierScope, classifierType: String, globalCaption: String?) -> (text: String, caption: String?) {
        (scope.label(for: classifierType), scope == .global ? globalCaption : nil)
    }

    var body: some View {
        HStack(spacing: 3) {
            ForEach(ClassifierScope.allCases, id: \.self) { scope in
                Image(systemName: scope.iconName)
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(iconColor(for: scope))
                    .opacity(opacity(for: scope))
                    .frame(width: 18, height: 18)
                    .contentShape(Rectangle())
                    .onTapGesture {
                        handleTap(scope)
                    }
                    .accessibilityHint(scope == .global ? Text(verbatim: globalCaption ?? "") : Text(verbatim: ""))
            }
        }
        .modifier(ShakeEffect(amount: shakeAmount))
        .overlay(tooltipOverlay, alignment: .top)
    }

    private func iconColor(for scope: ClassifierScope) -> Color {
        let isActive = scope == activeScope
        let isScored = score == .like || score == .dislike

        if !isActive {
            return isScored ? .white : Color(white: 0.55)
        }

        if isScored {
            return .white
        }

        // Active icon on neutral gray capsule — use bright distinct colors
        return scope.activeColor
    }

    private func opacity(for scope: ClassifierScope) -> Double {
        if scope == activeScope { return 1.0 }
        // ScopeToggleView.swift dims the folder icon further when there is no folder to scope to.
        return scope == .folder && !isFolderAvailable ? 0.2 : 0.5
    }

    private func handleTap(_ scope: ClassifierScope) {
        if scope == activeScope { return }

        if scope != .feed && !isPremiumArchive {
            deny(NBLocalization.text("Premium Archive"))
            return
        }

        if scope == .folder && !isFolderAvailable {
            deny(NBLocalization.text("This site isn't in a folder"))
            return
        }

        onScopeChanged?(scope)
        activeScope = scope
        let tooltip = Self.tooltip(for: scope, classifierType: classifierType, globalCaption: globalCaption)
        tooltipText = tooltip.text
        tooltipCaption = tooltip.caption

        // ScopeToggleView.swift keeps a captioned tooltip up longer, so its second line can be read.
        DispatchQueue.main.asyncAfter(deadline: .now() + (tooltip.caption == nil ? 1.5 : 3)) {
            if tooltipText == tooltip.text {
                tooltipText = nil
                tooltipCaption = nil
            }
        }
    }

    /// Shakes the toggles and explains why the scope can't change.
    private func deny(_ text: String) {
        withAnimation(.default) {
            shakeAmount = 1
        }
        tooltipText = text
        tooltipCaption = nil
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
            shakeAmount = 0
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            tooltipText = nil
        }
    }

    @ViewBuilder
    private var tooltipOverlay: some View {
        if let text = tooltipText {
            VStack(alignment: .leading, spacing: 1) {
                Text(text)
                    .font(.system(size: 10, weight: .semibold))
                if let caption = tooltipCaption {
                    Text(verbatim: caption)
                        .font(.system(size: 9))
                        .opacity(0.85)
                }
            }
                .fixedSize()
                .foregroundColor(.white)
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .background(tooltipBackground)
                .cornerRadius(4)
                .offset(y: tooltipCaption == nil ? -22 : -32)
                .transition(.opacity)
                .animation(.easeInOut(duration: 0.2), value: tooltipText)
                .allowsHitTesting(false)
        }
    }

    private var tooltipBackground: Color {
        if tooltipText == NBLocalization.text("Premium Archive") {
            return Color(red: 0.851, green: 0.467, blue: 0.024) // #D97706 amber
        }
        return Color(white: 0.15).opacity(0.85)
    }
}

/// A shake animation effect for denied scope changes.
struct ShakeEffect: GeometryEffect {
    var amount: CGFloat

    var animatableData: CGFloat {
        get { amount }
        set { amount = newValue }
    }

    func effectValue(size: CGSize) -> ProjectionTransform {
        let offset = sin(amount * .pi * 4) * 4 * amount
        return ProjectionTransform(CGAffineTransform(translationX: offset, y: 0))
    }
}
