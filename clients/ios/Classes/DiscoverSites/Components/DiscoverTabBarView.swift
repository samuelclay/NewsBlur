//
//  DiscoverTabBarView.swift
//  NewsBlur
//
//  Created by Claude on 2026-03-05.
//  Copyright 2026 NewsBlur. All rights reserved.
//

import SwiftUI

// DiscoverTabBarView.swift lays horizontal source pills directly on the continuous Window Light
// canvas with no stark white header seam, while preserving a 44pt accessible tap height.
@available(iOS 15.0, *)
struct DiscoverTabBarView: View {
    @Binding var activeTab: DiscoverTab

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 7) {
                        ForEach(DiscoverTab.allCases) { tab in
                            tabCapsule(tab)
                                .id(tab)
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 3)
                }
                .onAppear {
                    // DiscoverTabBarView.swift restores the selected source after shortcuts and theme rebuilds.
                    proxy.scrollTo(activeTab, anchor: .center)
                }
                .onChange(of: activeTab) { newTab in
                    withAnimation {
                        proxy.scrollTo(newTab, anchor: .center)
                    }
                }
            }
            Rectangle()
                .fill(DiscoverColors.separator)
                .frame(height: 0.75)
        }
        .background(DiscoverColors.background)
    }

    private func tabCapsule(_ tab: DiscoverTab) -> some View {
        let isSelected = tab == activeTab
        return Button(action: { activeTab = tab }) {
            HStack(spacing: 5.5) {
                Image(systemName: tab.sfSymbol)
                    .font(.system(size: 12, weight: .semibold))
                Text(tab.label)
                    .font(.system(size: 13, weight: .semibold))
            }
            .padding(.horizontal, 12)
            .frame(height: 34)
            .background(
                Capsule()
                    .fill(isSelected ? DiscoverColors.accent : DiscoverColors.cardBackground)
                    .shadow(
                        color: isSelected ? DiscoverColors.primaryActionShadow : DiscoverColors.shadow,
                        radius: isSelected ? 4 : 2,
                        x: 0,
                        y: isSelected ? 2 : 1
                    )
            )
            .foregroundColor(isSelected ? .white : DiscoverColors.textSecondary)
            .overlay(
                Capsule()
                    .stroke(isSelected ? Color.clear : DiscoverColors.border, lineWidth: 0.75)
            )
            .frame(minHeight: WindowLightSheetMetrics.minTapSize)
            .contentShape(Rectangle())
        }
        .buttonStyle(WindowLightPressButtonStyle(pressedScale: 0.96))
        .accessibilityIdentifier("discover-tab-\(tab.rawValue)")
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}
