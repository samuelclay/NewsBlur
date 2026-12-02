//
//  TeamPlansView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamPlansView.swift: the team plans in the app. The premium screen's "For teams" row (PremiumView.swift), with both
/// plans, their App Store prices, the web's feature lists and what each card offers this account; the "More than 10
/// teammates?" form; and the team dialog's Billing tab. The rules are TeamBilling.swift's, buying is TeamPurchases.swift's.

// MARK: - Where they lead

@MainActor enum TeamPlansPresenter {
    private static var observer: NSObjectProtocol?
    private static var waitingSince: Date?

    /// A purchase the server applied: the profile it answered with becomes the account's, the feed list loads again, and
    /// a team the account now owns, newly started, renewed or taken over, opens in the team dialog, which asks for its
    /// name while it has the one it was bought with.
    static func applied(_ profile: NSDictionary, follow: TeamPurchaseFollow) {
        guard let app = NewsBlurAppDelegate.shared else { return }
        var merged = app.dictUserProfile ?? [:]
        for (key, value) in profile {
            guard let key = key as? String, !["code", "reason", "message"].contains(key) else { continue }
            merged[key] = value
        }
        app.dictUserProfile = merged
        app.updatePremiumTiers(fromProfile: merged)
        NotificationCenter.default.post(name: TeamPurchases.didApplyNotification, object: nil)
        if follow == .openTeam { openTeamOnceLoaded() }
        app.reloadFeedsView(false)
    }

    /// The team dialog opens once the feed list says the account is on the team, so the dialog and its menus have it.
    private static func openTeamOnceLoaded() {
        NewsBlurAppDelegate.shared?.premiumNavigationController?.dismiss(animated: true)
        if let observer { NotificationCenter.default.removeObserver(observer) }
        waitingSince = Date()
        observer = NotificationCenter.default.addObserver(forName: TeamFeedList.didUpdateNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated {
                guard TeamFeedList.shared.isOnTeam else { return }
                if let observer { NotificationCenter.default.removeObserver(observer) }
                observer = nil
                // TeamPlansView.swift: a feed list that takes longer than a minute opens nothing later on its own.
                guard let since = waitingSince, Date().timeIntervalSince(since) < 60 else { return }
                openTeam(tries: 10)
            }
        }
    }

    private static func openTeam(tries: Int) {
        guard TeamDialogPresenter.readerIsShowing else {
            if tries > 0 { DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { openTeam(tries: tries - 1) } }
            return
        }
        TeamDialogPresenter.present(tab: .members)
    }

    /// The team dialog on a tab, from the premium screen, which closes first.
    static func openTeam(tab: TeamDialogTab) {
        guard let app = NewsBlurAppDelegate.shared, let premium = app.premiumNavigationController, premium.presentingViewController != nil else {
            TeamDialogPresenter.present(tab: tab)
            return
        }
        premium.dismiss(animated: true) { TeamDialogPresenter.present(tab: tab) }
    }

    /// The premium screen at its team row, from the team dialog's Renew and Accept and pay.
    static func showPlans() {
        NewsBlurAppDelegate.shared?.showPremiumDialogForTeams()
    }

    /// A page of the web on the server the app uses: the team dialog's Billing tab, or the upgrade dialog's team row.
    static func openWeb(_ path: String) {
        guard let server = NewsBlurAppDelegate.shared?.url, let url = URL(string: server + path) else { return }
        UIApplication.shared.open(url)
    }

    static let webBillingPath = "/?next=team&team_tab=billing"
    static let webPlansPath = "/?next=premium&plan=teams"

    /// Apple's report a problem page, where a refund is asked for when the refund sheet can't be shown.
    static func openReportProblem() {
        guard let url = URL(string: "https://reportaproblem.apple.com") else { return }
        UIApplication.shared.open(url)
    }

    static func openStoreSubscriptions() {
        guard let url = URL(string: "https://apps.apple.com/account/subscriptions") else { return }
        UIApplication.shared.open(url)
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
/// team_plan_details). Every seat carries Premium Pro, so the first card starts from Premium Pro.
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

/// The "For teams" row: a short header, a card for each plan, the line for more than 10 teammates, and for a teammate
/// who still pays for a plan of their own in the App Store, the note on cancelling it.
struct TeamPlansSection: View {
    @ObservedObject var purchases: TeamPurchases
    let viewer: TeamPlanViewer
    let palette: TeamPlansPalette
    /// The plan of its own this Apple Account pays for in the App Store, as StoreKit says.
    let ownSubscription: TeamOwnStoreSubscription?
    @State private var contactOpen = false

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
                Text(NBLocalization.text("Up to 10 NewsBlur accounts on one bill. Everyone keeps their own account with their own sites, and every teammate gets Premium Pro."))
                    .font(.system(size: 14))
                    .foregroundColor(palette.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 4)

            if !purchases.waiting.isEmpty {
                notice(TeamPurchaseNotice(plan: nil, kind: .info, text: TeamPurchaseRules.waitingText)) {
                    Button(NBLocalization.text("Try again")) { purchases.retryWaiting() }
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(palette.green)
                }
            }
            if let notice = purchases.notice, notice.plan == nil {
                self.notice(notice) { TeamRefundOffer(purchases: purchases, notice: notice, color: palette.green) }
            }

            ForEach(TeamPlanProducts.plans, id: \.self) { plan in
                TeamPlanCardView(purchases: purchases, card: TeamPlanRules.card(plan, viewer: viewer), viewer: viewer,
                                 palette: palette, ownSubscription: ownSubscription)
            }

            Button { contactOpen = true } label: {
                Text(contactLine)
                    .font(.system(size: 15))
                    .foregroundColor(palette.text)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("team-plans-contact")

            if viewer.teamPlan != nil, viewer.teamRole != "owner", ownSubscription == .renews {
                notice(TeamPurchaseNotice(plan: nil, kind: .info,
                                          text: NBLocalization.text("The team covers Premium Pro, so you can cancel your App Store subscription to NewsBlur. NewsBlur can't cancel it for you."))) {
                    Button(NBLocalization.text("Open App Store subscriptions")) { TeamPlansPresenter.openStoreSubscriptions() }
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(palette.green)
                }
            }
        }
        .sheet(isPresented: $contactOpen) {
            TeamContactSheet(model: TeamContactModel(requests: AppTeamRequests())) { contactOpen = false }
        }
    }

    /// "More than 10 teammates? Get in touch.", one sentence with its link in the reader's language, the link in green.
    private var contactLine: AttributedString {
        let link = NBLocalization.text("Get in touch.")
        var line = AttributedString(String(format: NBLocalization.text("More than 10 teammates? %@"), link))
        if let range = line.range(of: link) {
            line[range].foregroundColor = palette.green
            line[range].font = .system(size: 15, weight: .semibold)
        }
        return line
    }

    private func notice<Extra: View>(_ notice: TeamPurchaseNotice, @ViewBuilder extra: () -> Extra) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: notice.text)
                .font(.system(size: 14))
                .foregroundColor(notice.kind == .error ? TeamSheetLook.refusal : palette.text)
                .fixedSize(horizontal: false, vertical: true)
            extra()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(RoundedRectangle(cornerRadius: 12).fill(palette.secondary))
        .accessibilityElement(children: .contain)
    }
}

/// One team plan's card.
struct TeamPlanCardView: View {
    @ObservedObject var purchases: TeamPurchases
    let card: TeamPlanCard
    let viewer: TeamPlanViewer
    let palette: TeamPlansPalette
    let ownSubscription: TeamOwnStoreSubscription?

    private var name: String { TeamDialogText.planName(card.plan) }
    private var product: TeamStoreProduct? { purchases.product(card.plan) }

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
            actions
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(20)
                .background(palette.secondary)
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
            if let product {
                Text(verbatim: String(format: NBLocalization.text("%@ per month"), product.displayPrice))
                    .font(.system(size: 15, weight: .semibold))
            }
            HStack(spacing: 6) {
                Image(systemName: "person.3.fill").font(.system(size: 11)).accessibilityHidden(true)
                Text(NBLocalization.text("Up to 10 teammates")).font(.system(size: 13, weight: .medium))
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(Color.white.opacity(0.2)))
        }
        .foregroundColor(.white)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
        .background(LinearGradient(colors: TeamPlanLook.gradient(card.plan), startPoint: .leading, endPoint: .trailing))
    }

    @ViewBuilder private var actions: some View {
        VStack(alignment: .leading, spacing: 10) {
            if card.buys {
                buying
            } else {
                status
            }
            if let notice = purchases.notice, notice.plan == card.plan {
                Text(verbatim: notice.text)
                    .font(.system(size: 14))
                    .foregroundColor(notice.kind == .error ? TeamSheetLook.refusal : palette.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.updatesFrequently)
                TeamRefundOffer(purchases: purchases, notice: notice, color: palette.green)
            }
        }
    }

    @ViewBuilder private var buying: some View {
        switch purchases.catalog {
        case .idle, .loading:
            Text(NBLocalization.text("Loading..."))
                .font(.system(size: 15, weight: .medium))
                .foregroundColor(palette.detail)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 14)
        case .unreachable:
            unavailable(TeamPlanText.unreachable, retry: true)
        case .unavailable, .loaded:
            if let product {
                buyButton(product)
                if let note = TeamPlanText.buyNote(card, viewer: viewer, storePrice: product.displayPrice) {
                    noteText(note)
                }
                if ownSubscription != nil, card.kind != .switchUp, card.kind != .switchDown {
                    noteText(NBLocalization.text("Your subscription will be prorated"))
                }
            } else {
                unavailable(TeamPlanText.unavailable, retry: false)
            }
        }
    }

    private func buyButton(_ product: TeamStoreProduct) -> some View {
        let busy = purchases.buying == card.plan
        let blocked = purchases.buying != nil || !purchases.waiting.isEmpty
        let title: String
        if busy, purchases.stage == .confirming {
            title = NBLocalization.text("Confirming your purchase...")
        } else if busy {
            title = NBLocalization.text("Opening the App Store...")
        } else {
            title = TeamPlanText.buyTitle(card)
        }
        return Button { purchases.buy(card.plan) } label: {
            HStack(spacing: 8) {
                if busy { ProgressView().tint(.white) }
                Text(verbatim: title).font(.system(size: 17, weight: .bold))
            }
            .foregroundColor(.white)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 14)
            .background(LinearGradient(colors: TeamPlanLook.gradient(card.plan), startPoint: .leading, endPoint: .trailing))
            .clipShape(RoundedRectangle(cornerRadius: 14))
        }
        .buttonStyle(.plain)
        .disabled(blocked)
        .opacity(blocked && !busy ? 0.6 : 1)
        .accessibilityIdentifier("team-plan-buy-\(card.plan)")
    }

    private func unavailable(_ text: String, retry: Bool) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            noteText(text)
            HStack(spacing: 16) {
                if retry {
                    Button(NBLocalization.text("Try again")) { purchases.retryProducts() }
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(palette.green)
                }
                Button(NBLocalization.text("Open on the web")) { TeamPlansPresenter.openWeb(TeamPlansPresenter.webPlansPath) }
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(palette.green)
                    .accessibilityIdentifier("team-plan-web-\(card.plan)")
            }
        }
    }

    @ViewBuilder private var status: some View {
        let status = TeamPlanText.status(card)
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
                    noteText(detail)
                }
            }
        }
        if let button = status.button {
            Button { TeamPlansPresenter.openTeam(tab: card.kind == .takeOverComped ? .members : .billing) } label: {
                Text(verbatim: button)
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 12)
                    .background(RoundedRectangle(cornerRadius: 12).fill(palette.detail))
            }
            .buttonStyle(.plain)
        }
    }

    private func noteText(_ text: String) -> some View {
        Text(verbatim: text)
            .font(.system(size: 14))
            .foregroundColor(palette.detail)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Under a purchase the server refused for good that paid for nothing: who refunds it, and Apple's refund request.
struct TeamRefundOffer: View {
    @ObservedObject var purchases: TeamPurchases
    let notice: TeamPurchaseNotice
    let color: Color

    var body: some View {
        if let transactionId = notice.refundTransaction {
            VStack(alignment: .leading, spacing: 6) {
                Text(verbatim: TeamPurchaseRules.refundText)
                    .font(.system(size: 14))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
                Button(NBLocalization.text("Request a refund")) { purchases.requestRefund(transactionId) }
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(color)
                    .accessibilityIdentifier("team-plan-refund")
            }
        }
    }
}

// MARK: - More than 10 teammates

/// "More than 10 teammates? Get in touch" for any account (apps/team/views.py contact), checked with the server's own
/// limits before it is sent (TeamDialogRules.moreSeatsProblem).
@MainActor final class TeamContactModel: ObservableObject {
    @Published var name = ""
    @Published var seats = ""
    @Published var note = ""
    @Published private(set) var sending = false
    @Published private(set) var error: String?
    @Published private(set) var sent: String?

    let requests: TeamRequesting

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func send() {
        guard !sending, sent == nil else { return }
        if let problem = TeamDialogRules.moreSeatsProblem(teamName: name, seats: seats, note: note) {
            error = problem
            return
        }
        sending = true
        error = nil
        let fields = ["team_name": name.trimmingCharacters(in: .whitespacesAndNewlines),
                      "seats": seats.trimmingCharacters(in: .whitespaces),
                      "note": note.trimmingCharacters(in: .whitespacesAndNewlines)]
        requests.post("/team/contact", fields) { [weak self] response in
            guard let self else { return }
            self.sending = false
            switch TeamDialogRules.answer(response) {
            case let .refused(message):
                self.error = message
            case .done:
                self.sent = ((response as? [String: Any])?["message"] as? String).flatMap { $0.isEmpty ? nil : $0 } ??
                    NBLocalization.text("Sent")
            }
        }
    }
}

struct TeamContactSheet: View {
    @StateObject var model: TeamContactModel
    let close: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    TeamGroup(title: NBLocalization.text("More than 10 teammates?")) {
                        TeamRow(title: NBLocalization.text("Get in touch"),
                                text: NBLocalization.text("Say how many seats you need and you'll get a reply by email.")) {
                            if let sent = model.sent {
                                Text(verbatim: sent)
                                    .font(TeamSheetLook.font("WhitneySSm-Book", 15, .body))
                                    .foregroundColor(TeamSheetLook.text)
                                    .fixedSize(horizontal: false, vertical: true)
                            } else {
                                VStack(alignment: .leading, spacing: 8) {
                                    TeamFieldLabel(text: NBLocalization.text("Team name"))
                                    TextField(NBLocalization.text("Team name"), text: $model.name).teamField()
                                    TeamFieldLabel(text: NBLocalization.text("Seats wanted"))
                                    TextField(NBLocalization.text("Seats wanted"), text: $model.seats)
                                        .keyboardType(.numberPad)
                                        .teamField()
                                        .frame(maxWidth: 160)
                                    TeamFieldLabel(text: NBLocalization.text("Note, if you like"))
                                    TeamTextEditor(text: $model.note, placeholder: "", height: 90)
                                    TeamButton(title: model.sending ? NBLocalization.text("Sending...") : NBLocalization.text("Send"),
                                               style: .primary, disabled: model.sending) { model.send() }
                                        .accessibilityIdentifier("team-contact-send")
                                    TeamErrorText(text: model.error)
                                }
                            }
                        }
                    }
                }
                .padding(20)
            }
            .scrollDismissesKeyboard(.immediately)
            .background(TeamSheetLook.background.ignoresSafeArea())
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(model.sent == nil ? NBLocalization.text("Cancel") : NBLocalization.text("Close"), action: close)
                        .foregroundColor(TeamSheetLook.accent)
                }
            }
        }
        .preferredColorScheme(ThemeManager.shared.isDarkTheme ? .dark : .light)
    }
}

// MARK: - The team dialog's Billing tab

/// The Billing tab (reader_team.js make_billing_tab). The owner sees the plan and its price, who bills it and where it
/// is changed, the end of the paid period and whether the App Store renews it, a switch down waiting for that day, and
/// a switch between the two team plans where the App Store sells them; a team whose plan ended is renewed from the
/// premium screen. Everyone else sees who owns the team and its plan, with nothing that would be refused.
struct TeamBillingTabView: View {
    @ObservedObject var dialog: TeamDialogModel
    @ObservedObject var purchases: TeamPurchases
    let team: TeamDialogTeam
    @State private var renewal: TeamStoreRenewal?

    private var tab: TeamBillingTab { TeamBillingRules.tab(team) }

    var body: some View {
        let tab = self.tab
        let planName = TeamDialogText.planName(tab.plan)
        TeamGroup(title: NBLocalization.text("Plan")) {
            if tab.kind == .teammate {
                TeamRow(title: NBLocalization.text("Plan")) { TeamValue(title: planName, detail: TeamBillingText.teammateLine(tab)) }
            } else if tab.ended {
                TeamRow(title: NBLocalization.text("Plan")) { TeamValue(title: planName, detail: TeamBillingText.endedLine(tab)) }
                TeamRowDivider()
                TeamRow(title: NBLocalization.text("Bring it back"),
                        text: NBLocalization.text("Paying for the plan again brings the team straight back, with everyone on it.")) {
                    TeamButton(title: NBLocalization.text("Renew the plan"), style: .primary) { TeamPlansPresenter.showPlans() }
                        .accessibilityIdentifier("team-billing-renew")
                }
            } else {
                TeamRow(title: NBLocalization.text("Plan")) {
                    TeamValue(title: planName, detail: TeamBillingText.price(tab, storePrice: purchases.product(tab.plan)?.displayPrice))
                }
                if tab.provider != "comp" {
                    TeamRowDivider()
                    TeamRow(title: NBLocalization.text("Payment")) {
                        TeamValue(title: TeamBillingText.providerName(tab.provider), detail: TeamBillingText.providerDetail(tab.provider))
                        if tab.actions.contains(.manageInStore) {
                            TeamButton(title: NBLocalization.text("Manage Subscription"), style: .secondary) {
                                TeamPlansPresenter.openStoreSubscriptions()
                            }
                        }
                        if tab.actions.contains(.manageOnWeb) {
                            TeamButton(title: NBLocalization.text("Open billing on the web"), style: .secondary) {
                                TeamPlansPresenter.openWeb(TeamPlansPresenter.webBillingPath)
                            }
                            .accessibilityIdentifier("team-billing-web")
                        }
                    }
                    if let paidThrough = tab.paidThrough {
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Paid through")) {
                            TeamValue(title: TeamDialogDates.day(paidThrough),
                                      detail: tab.provider == "app_store" ? TeamBillingText.renewal(renewal) : nil)
                        }
                    }
                    if let pending = TeamBillingText.pending(tab) {
                        TeamRowDivider()
                        TeamRow(title: NBLocalization.text("Coming up")) { TeamValue(title: pending.title, detail: pending.detail) }
                    }
                    ForEach(switches(tab), id: \.self) { plan in
                        TeamRowDivider()
                        switchRow(tab, to: plan)
                    }
                }
            }
        }
        .onAppear {
            guard tab.provider == "app_store", !tab.ended else { return }
            purchases.loadProducts()
            purchases.renewal { renewal = $0 }
        }
    }

    private func switches(_ tab: TeamBillingTab) -> [String] {
        tab.actions.compactMap { action in
            if case let .switchInStore(plan) = action { return plan }
            return nil
        }
    }

    private func switchRow(_ tab: TeamBillingTab, to plan: String) -> some View {
        let busy = purchases.buying == plan
        return TeamRow(title: NBLocalization.text("Change plan"),
                       text: TeamBillingText.switchNote(from: tab.plan, to: plan, paidThrough: tab.paidThrough)) {
            if purchases.product(plan) != nil {
                TeamButton(title: busy ? NBLocalization.text("Opening the App Store...") :
                               String(format: NBLocalization.text("Switch to %@"), TeamDialogText.planName(plan)),
                           style: .primary, disabled: purchases.buying != nil || !purchases.waiting.isEmpty) { purchases.buy(plan) }
            } else if purchases.catalog == .loading || purchases.catalog == .idle {
                ProgressView()
            } else {
                Text(verbatim: TeamPlanText.unavailable)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.detail)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !purchases.waiting.isEmpty {
                Text(verbatim: TeamPurchaseRules.waitingText)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)
                    .fixedSize(horizontal: false, vertical: true)
                TeamButton(title: NBLocalization.text("Try again"), style: .plain) { purchases.retryWaiting() }
            }
            if let notice = purchases.notice, notice.plan == plan || notice.plan == nil {
                TeamErrorText(text: notice.kind == .error ? notice.text : nil)
                TeamRefundOffer(purchases: purchases, notice: notice, color: TeamSheetLook.accent)
                if notice.kind == .info {
                    Text(verbatim: notice.text)
                        .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                        .foregroundColor(TeamSheetLook.text)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}
