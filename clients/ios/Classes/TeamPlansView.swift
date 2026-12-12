//
//  TeamPlansView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import StoreKit
import SwiftUI
import UIKit

/// TeamPlansView.swift: the team plans in the app. Team plans are bought and managed on the web only, so where the
/// app sold them it shows their rates and the line that they are managed on the web, with a button to it only where
/// this device's App Store storefront allows a link to a purchase outside the app (TeamStorefronts): the premium
/// screen's "For teams" row (PremiumView.swift), with both plans, their rates from the server, the web's feature lists
/// and what each card says to this account; and the team dialog's Billing tab, read only, for the team's owner. The
/// rules are TeamBilling.swift's.

// MARK: - Where they lead

@MainActor enum TeamPlansPresenter {
    /// The team dialog on a tab, from the premium screen, which closes first.
    static func openTeam(tab: TeamDialogTab) {
        guard let app = NewsBlurAppDelegate.shared, let premium = app.premiumNavigationController, premium.presentingViewController != nil else {
            TeamDialogPresenter.present(tab: tab)
            return
        }
        premium.dismiss(animated: true) { TeamDialogPresenter.present(tab: tab) }
    }

    /// The web page where team plans are bought and managed (team_plans_url), in the browser. Only a button the
    /// storefront allows calls it (TeamPlanRules.webPlans).
    static func openWeb(_ url: URL) {
        UIApplication.shared.open(url)
    }

    /// A page of the web on the server the app uses, such as a payment's invoice.
    static func openServerPage(_ path: String) {
        guard let server = NewsBlurAppDelegate.shared?.url, let url = URL(string: server + path) else { return }
        UIApplication.shared.open(url)
    }

    static func openStoreSubscriptions() {
        guard let url = URL(string: "https://apps.apple.com/account/subscriptions") else { return }
        UIApplication.shared.open(url)
    }
}

extension TeamPlanViewer {
    /// The signed in account, from the profile the feed list loaded.
    @MainActor static var current: TeamPlanViewer { TeamPlanViewer(profile: NewsBlurAppDelegate.shared?.dictUserProfile) }
}

// MARK: - The storefront

extension TeamStorefrontReader {
    /// This device's App Store storefront as StoreKit 2 reads it now, on the iPhone, the iPad and the Mac alike; nil
    /// when StoreKit can't say. A simulator build can stand a fixture in for it (TeamBillingFixtures.swift).
    static var app: TeamStorefrontReader {
        TeamBillingFixtures.storefront() ?? TeamStorefrontReader { await Storefront.current?.countryCode }
    }
}

/// TeamPlansView.swift: a team screen asks the storefront once, as it opens, and calls done on the main actor with
/// whether it allows the link out. The screen draws nothing where the button would be until then.
@MainActor enum TeamStorefrontQuestion {
    static func ask(_ reader: TeamStorefrontReader, done: @escaping @MainActor (Bool) -> Void) {
        Task { @MainActor in
            done(await reader.allowsLinkOut())
        }
    }
}

// MARK: - The plan of one's own in the App Store

/// How the plan of one's own this Apple Account pays for in the App Store stands, for the team row's notes.
enum TeamOwnStoreSubscription: Equatable {
    case renews
    case endsAtPeriod
}

/// TeamPlansView.swift asks StoreKit how the subscription to a plan of one's own stands. It only reads: the plans of
/// one's own are bought as they always were (PremiumManager.m).
enum TeamOwnStoreCheck {
    /// The App Store's products for the plans of one's own (PremiumManager.m), in one subscription group.
    static let ownProducts = ["newsblur_premium_auto_renew_36", "newsblur_premium_archive", "newsblur_premium_archive_extra",
                              "newsblur_premium_pro"]

    @MainActor static func ask(done: @escaping (TeamOwnStoreSubscription?) -> Void) {
        Task { @MainActor in
            guard let product = try? await Product.products(for: ownProducts).first(where: { $0.subscription != nil }),
                  let statuses = try? await product.subscription?.status else { return done(nil) }
            for status in statuses where status.state == .subscribed || status.state == .inGracePeriod {
                guard case let .verified(transaction) = status.transaction, ownProducts.contains(transaction.productID),
                      case let .verified(renewal) = status.renewalInfo else { continue }
                return done(renewal.willAutoRenew ? .renews : .endsAtPeriod)
            }
            done(nil)
        }
    }
}

// MARK: - The premium screen's row

/// The premium screen's colors, handed in from PremiumView.swift so the row reads as one of its cards in each theme.
struct TeamPlansPalette {
    let card: Color
    let secondary: Color
    let text: Color
    let detail: Color
    let border: Color
    let green: Color
}

enum TeamPlanLook {
    static let teamBlue = [Color(red: 0.16, green: 0.45, blue: 0.80), Color(red: 0.33, green: 0.60, blue: 0.92)]
    static let enterpriseNavy = [Color(red: 0.09, green: 0.18, blue: 0.40), Color(red: 0.20, green: 0.33, blue: 0.62)]

    static func gradient(_ plan: String) -> [Color] { plan == "team" ? teamBlue : enterpriseNavy }
}

/// The plans and what each says it has, as PREMIUM_TEAM.md "The upgrade dialog" words them (reader_premium_upgrade.js
/// team_plan_details). Every teammate carries Premium Pro, so the first card starts from Premium Pro.
enum TeamPlanFeatures {
    static func includes(_ plan: String) -> String {
        plan == "team" ? NBLocalization.text("Everything in Premium Pro, shared by the whole team, plus:") :
            NBLocalization.text("Everything in Premium Team, plus:")
    }

    static func features(_ plan: String) -> [String] {
        if plan == "team" {
            return [
                NBLocalization.text("Team folders that appear in every teammate's feed list"),
                NBLocalization.text("Add a site once and the whole team is following it"),
                NBLocalization.text("Shared read status, chosen folder by folder"),
                NBLocalization.text("See which teammates have read a story"),
                NBLocalization.text("Assign teammates to folders so every folder has an owner"),
                NBLocalization.text("Managers set notifications for the whole team"),
                NBLocalization.text("Check that every teammate's notifications are working"),
                NBLocalization.text("Send stories to Slack, Microsoft Teams or a webhook"),
                NBLocalization.text("Train a folder once for everybody"),
                NBLocalization.text("Sort team folders by relevance, one order taught by the whole team"),
                NBLocalization.text("One bill, with invoices"),
            ]
        }
        return [
            NBLocalization.text("Single sign-on with SAML or OIDC"),
            NBLocalization.text("Works with Okta, Microsoft Entra ID, Google Workspace and OneLogin"),
            NBLocalization.text("SCIM adds and removes teammates automatically"),
            NBLocalization.text("Verify your domain and coworkers join on signup"),
            NBLocalization.text("Require single sign-on for everyone on your domain"),
            NBLocalization.text("Single sign-on in the iOS and Android apps"),
            NBLocalization.text("Removing a teammate signs them out everywhere"),
            NBLocalization.text("White label reports, digests and public pages with your own branding"),
            NBLocalization.text("Audit log export, IP allow list and session limits"),
            NBLocalization.text("Data retention and full export"),
        ]
    }
}

/// The "For teams" row: a short header, a card for each plan with its rates, the line that team plans are managed on
/// the web for whoever has something to do there, with its button where the storefront allows it, and the note about a
/// plan of one's own the App Store bills.
struct TeamPlansSection: View {
    let viewer: TeamPlanViewer
    let palette: TeamPlansPalette
    /// The plan of its own this Apple Account pays for in the App Store, as StoreKit says.
    let ownSubscription: TeamOwnStoreSubscription?
    /// Whether this device's storefront allows the link to the web's team plans, asked as the premium screen opened;
    /// nil until it answers.
    let storefrontAllowsLinkOut: Bool?

    private var webPlans: TeamWebPlans { TeamPlanRules.webPlans(viewer.plansURL, storefrontAllows: storefrontAllowsLinkOut) }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    Image(systemName: "person.3.fill")
                        .foregroundColor(TeamPlanLook.teamBlue[0])
                        .accessibilityHidden(true)
                    Text(NBLocalization.text("For teams"))
                        .font(.system(size: 20, weight: .bold))
                        .foregroundColor(palette.text)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isHeader)
                Text(verbatim: TeamPlanText.header)
                    .font(.system(size: 14))
                    .foregroundColor(palette.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 4)

            ForEach(TeamPlans.all, id: \.self) { plan in
                TeamPlanCardView(card: TeamPlanRules.card(plan, viewer: viewer), viewer: viewer, palette: palette)
            }

            if TeamPlanRules.offersWeb(viewer), webPlans != .asking {
                web
            }

            if let note = TeamPlanText.ownPlanNote(viewer, ownSubscription: ownSubscription) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(verbatim: note)
                        .font(.system(size: 14))
                        .foregroundColor(palette.text)
                        .fixedSize(horizontal: false, vertical: true)
                    Button(NBLocalization.text("Open App Store subscriptions")) { TeamPlansPresenter.openStoreSubscriptions() }
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(palette.green)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14)
                .background(RoundedRectangle(cornerRadius: 12).fill(palette.secondary))
                .accessibilityElement(children: .contain)
            }
        }
    }

    /// Where the buy buttons were: the line that team plans are managed on the web, and the button that opens
    /// team_plans_url in the browser where the storefront allows it.
    private var web: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(verbatim: TeamPlanText.managedOnWeb)
                .font(.system(size: 16, weight: .semibold))
                .foregroundColor(palette.text)
                .fixedSize(horizontal: false, vertical: true)
                .teamDrawn(TeamPlanText.managedOnWeb)
            if case let .button(url) = webPlans {
                Button { TeamPlansPresenter.openWeb(url) } label: {
                    HStack(spacing: 8) {
                        Text(verbatim: TeamPlanText.openOnWeb).font(.system(size: 17, weight: .bold))
                        Image(systemName: "arrow.up.forward.square").font(.system(size: 15, weight: .semibold)).accessibilityHidden(true)
                    }
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 14)
                    .background(LinearGradient(colors: TeamPlanLook.teamBlue, startPoint: .leading, endPoint: .trailing))
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("team-plans-web")
                .teamDrawn(TeamPlanText.openOnWeb, isButton: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(RoundedRectangle(cornerRadius: 12).fill(palette.secondary))
        .accessibilityElement(children: .contain)
    }
}

/// One team plan's card: its name and rates, what it has, and what it says to this account.
struct TeamPlanCardView: View {
    let card: TeamPlanCard
    let viewer: TeamPlanViewer
    let palette: TeamPlansPalette

    private var name: String { TeamDialogText.planName(card.plan) }

    var body: some View {
        VStack(spacing: 0) {
            header
            VStack(alignment: .leading, spacing: 10) {
                Text(verbatim: TeamPlanFeatures.includes(card.plan))
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(palette.text)
                ForEach(TeamPlanFeatures.features(card.plan), id: \.self) { feature in
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Image(systemName: "checkmark")
                            .font(.system(size: 13, weight: .bold))
                            .foregroundColor(TeamPlanLook.teamBlue[0])
                            .accessibilityHidden(true)
                        Text(verbatim: feature)
                            .font(.system(size: 15))
                            .foregroundColor(palette.text)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(20)
            .background(palette.card)
            if TeamPlanText.status(card) != nil || TeamPlanText.note(card, viewer: viewer) != nil {
                actions
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(20)
                    .background(palette.secondary)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .shadow(color: Color.black.opacity(0.08), radius: 8, x: 0, y: 2)
        .accessibilityIdentifier("team-plan-card-\(card.plan)")
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(verbatim: name)
                .font(.system(size: 20, weight: .bold))
                .fixedSize(horizontal: false, vertical: true)
            if let rates = TeamPlanRules.rates(card.plan, viewer: viewer) {
                Text(verbatim: String(format: NBLocalization.text("%@ per month"), rates.base))
                    .font(.system(size: 17, weight: .semibold))
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Image(systemName: "person.3.fill").font(.system(size: 11)).accessibilityHidden(true)
                    Text(verbatim: TeamPlanText.teammateRate(rates.teammate))
                        .font(.system(size: 13, weight: .medium))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.2)))
                .accessibilityElement(children: .combine)
            }
        }
        .foregroundColor(.white)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
        .background(LinearGradient(colors: TeamPlanLook.gradient(card.plan), startPoint: .leading, endPoint: .trailing))
    }

    @ViewBuilder private var actions: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let note = TeamPlanText.note(card, viewer: viewer) {
                Text(verbatim: note)
                    .font(.system(size: 15))
                    .foregroundColor(palette.text)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let status = TeamPlanText.status(card) {
                HStack(alignment: .top, spacing: 12) {
                    Image(systemName: [.current, .teammate].contains(card.kind) ? "checkmark.seal.fill" : "info.circle")
                        .font(.system(size: 24))
                        .foregroundColor(TeamPlanLook.teamBlue[0])
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(verbatim: status.title)
                            .font(.system(size: 16, weight: .semibold))
                            .foregroundColor(palette.text)
                            .fixedSize(horizontal: false, vertical: true)
                        if let detail = status.detail {
                            Text(verbatim: detail)
                                .font(.system(size: 14))
                                .foregroundColor(palette.detail)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                if let button = status.button, let tab = card.teamTab {
                    Button { TeamPlansPresenter.openTeam(tab: tab) } label: {
                        Text(verbatim: button)
                            .font(.system(size: 15, weight: .semibold))
                            .foregroundColor(.white)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 12)
                            .background(RoundedRectangle(cornerRadius: 12).fill(palette.detail))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("team-plan-open-\(card.plan)")
                }
            }
        }
    }
}

// MARK: - What the team plans block draws

/// TeamPlansView.swift: words a team screen draws, as it draws them: every TeamButton's title (TeamDialogView.swift),
/// and in the team plans block the line that team plans are managed on the web and the premium screen's button that
/// opens them. Nothing in the app reads them. NewsBlurTests (TeamDrawn in TeamDialogTests.swift) reads them to check
/// what each place draws for each storefront. A hosted view's accessibility elements would say the same, but SwiftUI
/// builds those only on a device where app accessibility is on, and a simulator booted for one test run has it off.
struct TeamDrawnText: Equatable {
    let text: String
    let isButton: Bool
}

struct TeamDrawnTexts: PreferenceKey {
    static let defaultValue: [TeamDrawnText] = []

    static func reduce(value: inout [TeamDrawnText], nextValue: () -> [TeamDrawnText]) {
        value.append(contentsOf: nextValue())
    }
}

extension View {
    /// Says what this view draws (TeamDrawnTexts), adding to whatever the views inside it say.
    func teamDrawn(_ text: String, isButton: Bool = false) -> some View {
        transformPreference(TeamDrawnTexts.self) { $0.append(TeamDrawnText(text: text, isButton: isButton)) }
    }
}

// MARK: - The team dialog

/// TeamPlansView.swift: in the team dialog, where it sold a plan, the line that team plans are managed on the web and,
/// where the storefront allows it, the button that opens team_plans_url in the browser (TeamPlanRules.webPlans).
/// Nothing is drawn while the storefront hasn't answered.
struct TeamWebPlansLink: View {
    let plans: TeamWebPlans
    var style: TeamButton.Style = .primary

    var body: some View {
        if plans != .asking {
            VStack(alignment: .leading, spacing: 8) {
                Text(verbatim: TeamPlanText.managedOnWeb)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .teamDrawn(TeamPlanText.managedOnWeb)
                if case let .button(url) = plans {
                    TeamButton(title: TeamPlanText.openOnWeb, style: style) { TeamPlansPresenter.openWeb(url) }
                        .accessibilityIdentifier("team-plans-web")
                }
            }
        }
    }
}

/// The Billing tab, the owner's alone and read only (reader_team.js make_billing_tab): the plan and its rates this
/// month, the last payment, the end of the period paid for, a switch waiting for it, newer rates to come, who agreed
/// to the rates; the teammates who read this month with what each costs, and last month's bill; and the team's
/// maximum size with the most a month can cost at it. A comp shows that it is free and none of the money. Everything
/// is changed on the web.
struct TeamBillingTabView: View {
    let team: TeamDialogTeam
    let tab: TeamBillingTab
    /// The line that team plans are managed on the web, with its button where the storefront allows it.
    let webPlans: TeamWebPlans

    var body: some View {
        TeamGroup(title: NBLocalization.text("Plan")) {
            TeamRow(title: NBLocalization.text("Plan")) { TeamValue(title: tab.planLine.title, detail: tab.planLine.detail) }
            if tab.ended {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Bring it back"),
                        text: NBLocalization.text("Paying for the plan again brings the team straight back, with everyone on it.")) {
                    TeamWebPlansLink(plans: webPlans)
                }
            }
            if let lastPayment = tab.lastPayment {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Last payment")) {
                    TeamValue(title: lastPayment.title, detail: nil)
                    if let invoicePath = tab.invoicePath {
                        TeamButton(title: NBLocalization.text("Invoice"), style: .plain) { TeamPlansPresenter.openServerPage(invoicePath) }
                    }
                }
            }
            if let paidThrough = tab.paidThrough {
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Paid through")) { TeamValue(title: paidThrough, detail: nil) }
            }
            row(NBLocalization.text("Coming up"), tab.comingUp)
            row(NBLocalization.text("New rates"), tab.newRates)
            row(NBLocalization.text("Rates agreed"), tab.agreed)
        }
        .accessibilityIdentifier("team-billing-plan")
        if tab.month != nil || tab.lastMonth != nil {
            TeamGroup(title: NBLocalization.text("Teammates who read")) {
                if let month = tab.month {
                    TeamRow(title: month.title, text: NBLocalization.text("This month, so far")) {
                        if let sentence = month.sentence {
                            Text(verbatim: sentence)
                                .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        ForEach(month.readers) { reader in readerRow(reader) }
                        if let total = month.total { totalRow(total) }
                    }
                }
                if let lastMonth = tab.lastMonth {
                    if tab.month != nil { TeamRowDivider() }
                    TeamRow(title: tab.lastMonthTitle ?? "", text: NBLocalization.text("Last month")) {
                        TeamValue(title: lastMonth.title, detail: lastMonth.detail)
                    }
                }
            }
            .accessibilityIdentifier("team-billing-readers")
        }
        TeamGroup(title: NBLocalization.text("Team size")) {
            TeamRow(title: NBLocalization.text("Maximum team size"),
                    text: NBLocalization.text("The most people who may be on the team, you included. Invites past it are refused until you raise it.")) {
                TeamValue(title: tab.maximumSize.title, detail: tab.maximumSize.detail)
                if let most = tab.mostAMonth {
                    Text(verbatim: most)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        if !tab.ended {
            TeamWebPlansLink(plans: webPlans)
                .padding(.horizontal, 4)
        }
    }

    @ViewBuilder private func row(_ title: String, _ line: TeamBillingLine?) -> some View {
        if let line {
            TeamRowDivider()
            TeamRow(title: title) { TeamValue(title: line.title, detail: line.detail) }
        }
    }

    private func readerRow(_ reader: TeamBillingReaderLine) -> some View {
        let member = team.members.first { $0.userId == reader.id }
        return HStack(spacing: 10) {
            TeamAvatar(username: reader.name, photoURL: member?.photoURL)
            VStack(alignment: .leading, spacing: 1) {
                Text(verbatim: reader.name)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                Text(verbatim: reader.detail)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                    .foregroundColor(TeamSheetLook.detail)
            }
            Spacer(minLength: 8)
            if let amount = reader.amount {
                Text(verbatim: amount)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func totalRow(_ total: TeamBillingLine) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            VStack(alignment: .leading, spacing: 1) {
                Text(NBLocalization.text("So far"))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
                if let detail = total.detail {
                    Text(verbatim: detail)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                        .foregroundColor(TeamSheetLook.detail)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 8)
            Text(verbatim: total.title)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                .foregroundColor(TeamSheetLook.text)
        }
        .padding(.top, 6)
        .overlay(alignment: .top) { Rectangle().fill(TeamSheetLook.separator).frame(height: 0.5) }
        .accessibilityElement(children: .combine)
    }
}
