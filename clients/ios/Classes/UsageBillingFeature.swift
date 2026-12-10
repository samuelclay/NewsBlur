//
//  UsageBillingFeature.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// UsageBillingFeature.swift is the one switch for every way the iOS and Mac app opens usage billing on Stripe: the
/// usage credits screen's Set up and Update card buttons, its monthly limit field, its Turn off button and invoice
/// links (AICreditsView.swift), and the Keep classifiers running, Turn on usage billing and Change limit actions on
/// that screen and in the trainer (AIClassifiers.swift AICredits.description).
@objcMembers final class UsageBillingFeature: NSObject {
    /// Off for this release. Usage billing is paid on Stripe, and outside the US the App Store's rules don't let the
    /// app send readers to an external purchase. With it off, readers still see their usage credits, the forecast, why
    /// classifiers are paused and, when they turned usage billing on elsewhere, what it has cost and their limit, but
    /// nothing that opens Stripe or points them anywhere to pay. The billing code stays in place and stays tested, so
    /// turning this back on restores every entry point. NewsBlurTests turn it on to test the billing paths themselves.
    static var isEnabled = false
}
