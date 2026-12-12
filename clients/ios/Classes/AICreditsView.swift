//
//  AICreditsView.swift
//  NewsBlur
//
//  Created by Samuel Clay on 2026-10-27.
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import AuthenticationServices
import SwiftUI

// MARK: - Stripe browser

/// AICreditsView.swift opens Stripe in an in-app browser that closes itself on the newsblur-auth callback.
/// NewsBlurTests replace it so no test ever reaches Stripe.
@MainActor protocol UsageBillingBrowser: AnyObject {
    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool
}

/// The production browser, following the ASWebAuthenticationSession setup in OnboardingAccountViewController.swift.
@MainActor final class WebAuthenticationUsageBillingBrowser: NSObject, UsageBillingBrowser, ASWebAuthenticationPresentationContextProviding {
    var anchor: () -> UIWindow?
    private var session: ASWebAuthenticationSession?

    init(anchor: @escaping () -> UIWindow?) {
        self.anchor = anchor
    }

    func open(_ url: URL, callbackScheme: String, completion: @escaping (URL?, Error?) -> Void) -> Bool {
        let session = ASWebAuthenticationSession(url: url, callbackURLScheme: callbackScheme) { [weak self] callbackURL, error in
            Task { @MainActor in
                self?.session = nil
                completion(callbackURL, error)
            }
        }
        session.presentationContextProvider = self
        // AICreditsView.swift shares the browser's cookies so Stripe can offer saved payment details.
        session.prefersEphemeralWebBrowserSession = false
        self.session = session
        return session.start()
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        anchor() ?? ASPresentationAnchor()
    }
}

// MARK: - Model
// MARK: - Model

/// AICreditsView.swift's state: the month's usage credits, usage billing, its monthly limit and charges.
@MainActor final class AICreditsModel: ObservableObject {
    enum HistoryState: Equatable {
        case notSetUp
        case loading
        case loaded(UsageBillingHistory)
        case failed
    }

    struct Message: Equatable {
        let text: String
        let isError: Bool
    }

    @Published private(set) var credits: AICredits?
    @Published private(set) var loadFailed = false
    @Published private(set) var historyState: HistoryState = .notSetUp
    @Published var limitText = ""
    @Published private(set) var limitMessage: Message?
    @Published private(set) var isSavingLimit = false
    @Published private(set) var isOpeningStripe = false
    @Published private(set) var stripeMessage: Message?

    let api: AIClassifierAPI
    var browser: UsageBillingBrowser?
    var readCredits: () -> AICredits?
    /// Keeps a response's credit keys in the profile (AIClassifiers.swift AICreditsStore), so the trainer agrees.
    var storeCredits: ([String: Any]) -> Void
    /// Reloads /reader/feeds so NewsBlurAppDelegate.m's dictUserProfile carries the new billing flags.
    var refreshProfile: () -> Void
    /// Opens PremiumView.swift through NewsBlurAppDelegate.m showPremiumDialog.
    var openUpgrade: () -> Void
    /// Opens PremiumView.swift at Premium Archive through NewsBlurAppDelegate.m showPremiumDialogForArchive.
    var openArchiveUpgrade: () -> Void
    /// The region whose decimal separator the decimal pad types, such as the comma in German and French.
    let locale: Locale

    private var hasEditedLimit = false

    /// Stripe's webhook turns billing on server side, which can land after the checkout returns to the app, so
    /// AICreditsView.swift keeps showing billing as on and re-reads the profile a few times until it agrees.
    private var activationChecksRemaining = 0
    static let activationCheckLimit = 4
    var scheduleActivationCheck: (_ delay: TimeInterval, _ check: @escaping () -> Void) -> Void = { delay, check in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: check)
    }

    init(api: AIClassifierAPI? = nil, browser: UsageBillingBrowser? = nil,
         readCredits: (() -> AICredits?)? = nil,
         storeCredits: (([String: Any]) -> Void)? = nil,
         refreshProfile: (() -> Void)? = nil,
         openUpgrade: (() -> Void)? = nil,
         openArchiveUpgrade: (() -> Void)? = nil,
         locale: Locale = .current) {
        let readCredits = readCredits ?? { AICredits.current }
        self.api = api ?? AIClassifierAPI()
        self.browser = browser
        self.readCredits = readCredits
        self.storeCredits = storeCredits ?? { AICreditsStore.save($0) }
        self.refreshProfile = refreshProfile ?? { NewsBlurAppDelegate.shared?.reloadFeedsView(false) }
        self.openUpgrade = openUpgrade ?? { NewsBlurAppDelegate.shared?.showPremiumDialog() }
        self.openArchiveUpgrade = openArchiveUpgrade ?? { NewsBlurAppDelegate.shared?.showPremiumDialogForArchive() }
        self.locale = locale
        credits = readCredits()
        limitText = Self.limitString(credits?.monthlyLimit, locale: locale)
    }

    /// AICreditsView.swift shows the profile's credits right away, then asks the server for this moment's.
    func load() {
        apply(readCredits())
        fetchUsage()
        fetchHistory()
    }

    /// The feed list finished reloading, so the profile's credits may have changed.
    func profileDidRefresh() {
        let fresh = readCredits()
        if activationChecksRemaining > 0, fresh?.isUsageBilling != true {
            activationChecksRemaining -= 1
            scheduleActivationCheck(3) { [weak self] in self?.refreshProfile() }
            return
        }
        activationChecksRemaining = 0
        let wasBilling = credits?.isUsageBilling
        apply(fresh)
        if credits?.isUsageBilling != wasBilling { fetchHistory() }
    }

    func fetchUsage() {
        api.fetchUsage(feedId: nil) { [weak self] usage in
            guard let self else { return }
            guard let usage, let payload = usage.creditsPayload else {
                if self.credits == nil { self.loadFailed = true }
                return
            }
            self.loadFailed = false
            self.storeCredits(payload)
            let wasBilling = self.credits?.isUsageBilling
            self.apply(usage.credits)
            if self.credits?.isUsageBilling != wasBilling { self.fetchHistory() }
        }
    }

    func fetchHistory() {
        // AICreditsView.swift: a teammate's credits are the team owner's, whose invoices are the owner's own.
        guard credits?.isUsageBilling == true, credits?.isManagedByTeamOwner != true else {
            historyState = .notSetUp
            return
        }
        if case .loaded = historyState {} else { historyState = .loading }
        api.fetchUsageBillingHistory { [weak self] history in
            guard let self else { return }
            guard let history else {
                self.historyState = .failed
                return
            }
            self.historyState = .loaded(history)
            if let historyCredits = history.credits {
                if let payload = history.creditsPayload {
                    self.storeCredits(payload)
                }
                self.apply(historyCredits)
            }
        }
    }

    /// Shows fresh credits, keeping the last ones when a fetch failed, preserving per-feed X usage and a team's
    /// owner's teammates' shares when a lighter endpoint omits x_feeds.feeds and x_feeds.teammates, and keeping
    /// billing on while waiting for Stripe's webhook.
    private func apply(_ fresh: AICredits?) {
        guard var fresh else { return }
        if fresh.xFeeds.feeds.isEmpty, let existing = credits, !existing.xFeeds.feeds.isEmpty,
           fresh.xUsed == existing.xUsed {
            fresh.xFeeds.feeds = existing.xFeeds.feeds
        }
        if fresh.xFeeds.teammates.isEmpty, let existing = credits, !existing.xFeeds.teammates.isEmpty,
           fresh.xUsed == existing.xUsed {
            fresh.xFeeds.teammates = existing.xFeeds.teammates
        }
        if activationChecksRemaining > 0, !fresh.isUsageBilling {
            fresh = fresh.assumingUsageBilling
        }
        credits = fresh
        if !hasEditedLimit { limitText = Self.limitString(fresh.monthlyLimit, locale: locale) }
    }

    /// This month's paid usage billing charge, once the charges have loaded.
    var monthCharge: UsageBillingHistory.Invoice? {
        guard case .loaded(let history) = historyState else { return nil }
        return history.charge(inMonth: credits?.month)
    }

    // MARK: Monthly limit

    /// The limit is edited here while UsageBillingFeature.swift lets the app manage usage billing, with it on or
    /// before setting it up, so the very first month can be capped. Otherwise AICreditsView.swift shows it as text.
    var canEditLimit: Bool {
        guard UsageBillingFeature.isEnabled, let credits, !credits.isUnlimited, !credits.isManagedByTeamOwner else { return false }
        return credits.isUsageBilling || stripeAction == .setup
    }

    func editLimit(_ text: String) {
        let edited = Self.editableLimit(text, locale: locale)
        let changed = edited != limitText
        // Publishing an unchanged value still puts the field back when the filter dropped what was typed.
        limitText = edited
        guard changed else { return }
        hasEditedLimit = true
        limitMessage = nil
    }

    func saveLimit() {
        persistLimit(then: nil)
    }

    /// Saves the field's limit, then runs next once it saved.
    private func persistLimit(then next: (() -> Void)?) {
        guard canEditLimit, !isSavingLimit else { return }
        isSavingLimit = true
        limitMessage = nil
        api.saveUsageBillingLimit(Self.serverLimit(limitText, locale: locale)) { [weak self] result in
            guard let self else { return }
            self.isSavingLimit = false
            switch result {
            case .saved(let limit, let payload):
                self.hasEditedLimit = false
                if let payload, let fresh = AICredits(payload: payload) {
                    self.storeCredits(payload)
                    self.apply(fresh)
                } else {
                    self.credits?.monthlyLimit = limit
                }
                self.limitText = Self.limitString(limit, locale: self.locale)
                self.limitMessage = Message(text: Self.savedLimitText(limit), isError: false)
                next?()
            case .failed(let message):
                self.limitMessage = Message(text: message ?? NBLocalization.text("Couldn't save your monthly limit. Please try again."),
                                            isError: true)
            }
        }
    }

    static func savedLimitText(_ limit: Double?) -> String {
        guard let limit, limit > 0 else { return NBLocalization.text("Saved. No monthly limit.") }
        return String(format: NBLocalization.text("Saved. Classifiers and X feeds pause at %@ a month."), AICreditsFormat.money(limit))
    }

    /// The saved limit as the field shows it: plain digits with the region's decimal separator, so "10,5" in German.
    static func limitString(_ limit: Double?, locale: Locale) -> String {
        guard let limit, limit > 0 else { return "" }
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.minimumFractionDigits = 0
        formatter.maximumFractionDigits = 2
        formatter.usesGroupingSeparator = false
        let plain = formatter.string(from: NSNumber(value: limit)) ?? ""
        return plain.replacingOccurrences(of: ".", with: decimalSeparator(locale))
    }

    /// AICreditsView.swift keeps whole dollars and cents, like the web's number field. Both "." and the region's
    /// decimal separator start the cents, which show with the region's separator. Anything else, such as a grouping
    /// separator, is dropped, so a German "10,50" stays $10.50 instead of becoming $1,050.
    static func editableLimit(_ text: String, locale: Locale) -> String {
        let separator = decimalSeparator(locale)
        var dollars = ""
        var cents: String?
        for character in text {
            if character == "." || String(character) == separator {
                // The first separator starts the cents and any later one is dropped.
                if cents == nil { cents = "" }
            } else if let digit = asciiDigit(character) {
                if let typedCents = cents {
                    if typedCents.count < 2 { cents = typedCents + digit }
                } else if dollars.count < 6 {
                    dollars += digit
                }
            }
        }
        guard let cents else { return dollars }
        return dollars + separator + cents
    }

    /// The limit for apps/profile/views.py save_usage_billing_limit, which parses it with Python's Decimal and needs
    /// "10.50". A blank field clears the limit, and a lone separator sends "0" so the server rejects it instead.
    static func serverLimit(_ text: String, locale: Locale) -> String {
        let edited = editableLimit(text, locale: locale)
        guard let range = edited.range(of: decimalSeparator(locale)) else { return edited }
        let dollars = edited[..<range.lowerBound].isEmpty ? "0" : String(edited[..<range.lowerBound])
        let cents = edited[range.upperBound...]
        return cents.isEmpty ? dollars : "\(dollars).\(cents)"
    }

    private static func decimalSeparator(_ locale: Locale) -> String {
        locale.decimalSeparator ?? "."
    }

    /// A decimal digit in any script, such as the Arabic-Indic digits some decimal pads type, as an ASCII digit.
    private static func asciiDigit(_ character: Character) -> String? {
        guard character.unicodeScalars.count == 1, character.unicodeScalars.first?.properties.numericType == .decimal,
              let value = character.wholeNumberValue else { return nil }
        return String(value)
    }

    // MARK: Stripe

    /// Readers with usage billing manage it on Stripe, and readers on any plan (including Free, for X feeds) can
    /// set it up. Nothing opens Stripe while UsageBillingFeature.swift holds billing out of the release, or on a
    /// server that counts no credits.
    var stripeAction: UsageBillingStripeAction? {
        guard UsageBillingFeature.isEnabled, let credits, !credits.isUnlimited, !credits.isManagedByTeamOwner else { return nil }
        if credits.isUsageBilling { return .manage }
        guard credits.isBillingAvailable else { return nil }
        return .setup
    }

    /// Opens Stripe. A monthly limit typed before setting up usage billing is saved first, so the very first month
    /// is capped, as media/js/newsblur/reader/reader_ai_credits.js setup_usage_billing does.
    func openStripe() {
        guard let action = stripeAction, !isOpeningStripe, !isSavingLimit else { return }
        if action == .setup, hasEditedLimit {
            persistLimit { [weak self] in self?.startStripe(action) }
            return
        }
        startStripe(action)
    }

    private func startStripe(_ action: UsageBillingStripeAction) {
        guard !isOpeningStripe else { return }
        isOpeningStripe = true
        stripeMessage = nil
        api.startStripe(action) { [weak self] response in
            guard let self else { return }
            switch response {
            case .open(let url):
                let started = self.browser?.open(url, callbackScheme: UsageBillingCallback.scheme) { [weak self] callbackURL, error in
                    self?.finishStripe(callbackURL: callbackURL, error: error)
                } ?? false
                if !started {
                    self.isOpeningStripe = false
                    self.stripeMessage = Message(text: NBLocalization.text("Couldn't open billing. Please try again."), isError: true)
                }
            case .alreadyActive:
                self.isOpeningStripe = false
                self.refresh()
            case .failed(let message):
                self.isOpeningStripe = false
                self.stripeMessage = Message(text: message ?? NBLocalization.text("Couldn't open billing. Please try again."),
                                             isError: true)
            }
        }
    }

    func finishStripe(callbackURL: URL?, error: Error?) {
        isOpeningStripe = false
        guard let callbackURL, let callback = UsageBillingCallback(url: callbackURL) else {
            // Closing the browser early is a cancel, not an error, but the portal may still have changed things.
            if (error as? ASWebAuthenticationSessionError)?.code != .canceledLogin, error != nil {
                stripeMessage = Message(text: NBLocalization.text("Couldn't open billing. Please try again."), isError: true)
            }
            refresh()
            return
        }
        switch callback {
        case .setupComplete:
            activationChecksRemaining = Self.activationCheckLimit
            credits = credits?.assumingUsageBilling
        case .cancelled, .portalReturn:
            break
        }
        refresh()
    }

    private func refresh() {
        refreshProfile()
        fetchUsage()
        fetchHistory()
    }

    // MARK: Turning billing off

    @Published private(set) var isTurningOff = false

    /// Turning usage billing off is a Stripe action like the others, so it waits on UsageBillingFeature.swift too.
    var canTurnOffBilling: Bool {
        UsageBillingFeature.isEnabled && credits?.isUsageBilling == true && credits?.isManagedByTeamOwner != true
    }

    func turnOffUsageBilling() {
        guard canTurnOffBilling, !isTurningOff else { return }
        isTurningOff = true
        stripeMessage = nil
        api.cancelUsageBilling { [weak self] payload, refusal in
            guard let self else { return }
            self.isTurningOff = false
            guard let payload, let fresh = AICredits(payload: payload) else {
                self.stripeMessage = Message(text: refusal ?? NBLocalization.text("Couldn't turn off usage billing. Please try again."),
                                             isError: true)
                return
            }
            self.activationChecksRemaining = 0
            self.storeCredits(payload)
            self.apply(fresh)
            self.fetchHistory()
            self.refreshProfile()
        }
    }
}

extension AICredits {
    /// Credits as they'll be once Stripe's webhook turns usage billing on: classifiers paused for credits run again.
    var assumingUsageBilling: AICredits {
        var credits = self
        credits.isUsageBilling = true
        if credits.pauseReason == .credits || credits.pauseReason == .plan { credits.pauseReason = nil }
        return credits
    }
}

// MARK: - What the screen lists

/// AICreditsView.swift: a label and its amount, as a row of the rate card or of the month's breakdown.
struct AICreditsRow: Equatable {
    let label: String
    let value: String
}

/// AICreditsView.swift: what the screen's lists and sublabels say for a month, decided here so tests read them
/// without a view, as media/js/newsblur/reader/reader_ai_credits.js decides them for the web's Usage credits tab.
extension AICredits {
    /// The month card's sublabel: what spends these credits, naming Sort by relevance while its rows show
    /// (relevanceUsed, 0 included), as reader_ai_credits.js make_month_preference does. Every other month, and the
    /// card before the month loads, keeps the sentence the app had before Sort by relevance.
    static func monthDetailText(_ credits: AICredits?) -> String {
        guard credits?.relevanceUsed != nil else {
            return NBLocalization.text("Natural language classifiers and X feeds spend the same credits.")
        }
        return NBLocalization.text("Natural language classifiers, X feeds and Sort by relevance spend the same credits.")
    }

    /// The month's breakdown after X feeds: natural language classifiers, then Sort by relevance's AI matching while
    /// the month has a figure for it, 0 included. The classifiers row reads classifierUsed, which leaves matching out,
    /// so the rows add up to the month; a server without it sends aiUsed, the two together, under the classifiers.
    var breakdownRows: [AICreditsRow] {
        var rows = [AICreditsRow(label: NBLocalization.text("Natural language classifiers"),
                                 value: AICreditsFormat.creditsText(classifierUsed ?? aiUsed))]
        if let relevanceUsed {
            rows.append(AICreditsRow(label: NBLocalization.text("Sort by relevance"), value: AICreditsFormat.creditsText(relevanceUsed)))
        }
        return rows
    }

    /// The rate card's rows. A row shows only when the server sent its price, so an older server's month shows the
    /// rows it can fill. Sort by relevance's flat price follows the image classifier's while the month has a figure for
    /// it (relevanceUsed), as reader_ai_credits.js make_rates_preference does.
    @MainActor func rateRows(_ prices: Prices) -> [AICreditsRow] {
        var rows: [AICreditsRow] = []
        if xFeeds.enabled {
            if let post = prices.xPostCredits {
                rows.append(AICreditsRow(label: NBLocalization.text("X post"), value: AICreditsFormat.creditsText(post)))
            }
            if let media = prices.xMediaPostCredits {
                rows.append(AICreditsRow(label: NBLocalization.text("X post with photos or video"), value: AICreditsFormat.creditsText(media)))
            }
            if let quoted = prices.xQuotedPostCredits {
                rows.append(AICreditsRow(label: NBLocalization.text("Quoted post"),
                                         value: NBLocalization.plural("%2$@ more credits", count: AICreditsFormat.pluralCount(quoted),
                                                                      arguments: [AICreditsFormat.credits(quoted)])))
            }
        }
        if let stories = prices.textStoriesPerCredit {
            rows.append(AICreditsRow(label: NBLocalization.text("Text classifier"), value: AICreditsView.storiesPerCredit(stories)))
        }
        if let stories = prices.imageStoriesPerCredit {
            rows.append(AICreditsRow(label: NBLocalization.text("Image classifier"), value: AICreditsView.storiesPerCredit(stories)))
        }
        if relevanceUsed != nil, let stories = prices.relevanceStoriesPerCredit {
            rows.append(AICreditsRow(label: NBLocalization.text("Sort by relevance"), value: AICreditsView.storiesPerCredit(stories)))
        }
        return rows
    }

    /// The help line under the rate card while it prices Sort by relevance: its AI matching spends only the credits
    /// the plan includes and is never billed (apps/analyzer/ai_credits.py INCLUDED_ONLY_FEATURES), and it pauses for
    /// the month once the share of them the server sends is used, a sentence left out when the server doesn't send
    /// one. On a team, for a teammate (isManagedByTeamOwner) and for the team's owner (isTeamOwner, the profile's
    /// team_role), they are the team's plan's credits, as reader_ai_credits.js relevance_help_text says.
    func relevanceHelpText(_ prices: Prices, isTeamOwner: Bool) -> String? {
        guard relevanceUsed != nil, prices.relevanceStoriesPerCredit != nil else { return nil }
        let isTeam = isTeamCredits(isTeamOwner: isTeamOwner)
        guard let percent = prices.relevanceIncludedPercent else {
            return isTeam ?
                NBLocalization.text("Sort by relevance uses only the credits your team's plan includes and is never billed.") :
                NBLocalization.text("Sort by relevance uses only the credits your plan includes and is never billed.")
        }
        return String(format: isTeam ?
            NBLocalization.text("Sort by relevance uses only the credits your team's plan includes and is never billed. It pauses for the month once %@ of them are used.") :
            NBLocalization.text("Sort by relevance uses only the credits your plan includes and is never billed. It pauses for the month once %@ of them are used."),
            AICreditsFormat.percent(percent))
    }

    /// The note under the rate card's X rows while the server has X feeds. On a team, for a teammate and for the team's
    /// owner (isTeamCredits), it also says the team is charged once for a feed's posts, however many teammates follow
    /// it (utils/twitter_fetcher.py charge_x_feed_subscribers), as reader_ai_credits.js make_rates_preference says.
    func xFeedsNoteText(isTeamOwner: Bool) -> String? {
        guard xFeeds.enabled else { return nil }
        let note = NBLocalization.text("X feeds need usage billing on any plan. Checking an account that has nothing new is free, and replies and retweets are left out.")
        guard isTeamCredits(isTeamOwner: isTeamOwner) else { return note }
        return note + " " + NBLocalization.text("Your team pays once for each X feed's posts, however many teammates follow it.")
    }

    /// One row of the X feeds group, a site or a teammate's share, so both read their credits the same way, as
    /// reader_ai_credits.js make_x_usage_row draws them: the name, then whole credits or "Less than 1".
    static func xUsageRow(_ name: String, credits: Double) -> AICreditsRow {
        AICreditsRow(label: name, value: AICreditsFormat.credits(credits))
    }

    /// The X feeds group's sites, as the answer lists them.
    var xFeedRows: [AICreditsRow] {
        xFeeds.feeds.map { Self.xUsageRow($0.feedTitle, credits: $0.credits) }
    }

    /// The rows under "Your teammates' own X feeds": what each teammate's own X feeds cost the team this month, in the
    /// server's order (most first), without the feeds, which aren't named to the owner. A deleted account reads "A
    /// former teammate". Empty, so neither the heading nor a row is drawn, for a teammate (who is sent no list) and
    /// while there is no share, as reader_ai_credits.js make_x_teammates does.
    var xTeammateRows: [AICreditsRow] {
        guard !isManagedByTeamOwner else { return [] }
        return xFeeds.teammates.map {
            Self.xUsageRow($0.username ?? NBLocalization.text("A former teammate"), credits: $0.credits)
        }
    }
}

// MARK: - View

/// AICreditsView.swift: the month's usage credits, what they cost, and usage billing past the plan's, laid out like
/// the web's Usage credits tab (media/js/newsblur/reader/reader_ai_credits.js make_settings_panel). Opened from the
/// settings menu and the trainer through NewsBlurAppDelegate.m showAICreditsDialogStartingSetup.
struct AICreditsView: View {
    @ObservedObject var model: AICreditsModel
    var onDone: () -> Void
    var openURL: (URL) -> Void

    @State private var confirmsTurningOff = false
    @FocusState private var isLimitFocused: Bool

    /// The monthly limit field's scroll position, for the month's Change limit.
    private static let limitFieldID = "usage-billing-limit-field"

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 20) {
                        if let credits = model.credits, credits.isUnlimited {
                            section(title: NBLocalization.text("Usage credits")) {
                                bodyText(NBLocalization.text("Natural language classifiers and X feeds run without credits on this server."))
                            }
                        } else {
                            monthSection(proxy: proxy)
                            if let credits = model.credits, let prices = credits.prices {
                                ratesSection(credits, prices: prices)
                            }
                            if showsBillingSection, let credits = model.credits {
                                billingSection(credits)
                            }
                            if model.credits?.isUsageBilling == true, model.historyState != .notSetUp {
                                chargesSection
                            }
                        }
                    }
                    .padding(16)
                    .frame(maxWidth: 640)
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .background(AICreditsPalette.background.ignoresSafeArea())
        .onAppear { model.load() }
    }

    var header: some View {
        HStack {
            Button(NBLocalization.text("Done"), action: onDone)
                .foregroundColor(AICreditsPalette.link)
            Spacer()
            Text(NBLocalization.text("Usage credits"))
                .font(.headline)
                .foregroundColor(AICreditsPalette.text)
            Spacer()
            // AICreditsView.swift balances the Done button so the title stays centered.
            Button(NBLocalization.text("Done"), action: {}).hidden()
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(AICreditsPalette.headerBackground)
    }

    // MARK: This month

    func monthSection(proxy: ScrollViewProxy) -> some View {
        section(title: NBLocalization.text("This month"), detail: AICredits.monthDetailText(model.credits)) {
            if let credits = model.credits {
                monthContent(credits, proxy: proxy)
            } else if model.loadFailed {
                emptyText(NBLocalization.text("Couldn't load your credits."))
            } else {
                emptyText(NBLocalization.text("Loading..."))
            }
        }
    }

    func monthContent(_ credits: AICredits, proxy: ScrollViewProxy) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            AICreditsFigureView(figure: credits.figure, resetText: credits.resetText, explain: credits.figureExplainText,
                                typography: .screen)
                .accessibilityIdentifier("ai-credits-used")
            if let meter = AICreditsMeterLayout(credits: credits) {
                AICreditsMeterView(layout: meter, typography: .screen, isCompact: false)
            }
            // AICreditsView.swift: a teammate's month offers no billing action; the Usage billing section below says
            // the team's owner manages it (AICredits.teamOwnerText).
            let description = credits.description(offersBilling: UsageBillingFeature.isEnabled && !credits.isManagedByTeamOwner,
                                                  inScreen: true)
            if !description.isEmpty {
                AICreditsDescriptionView(description: description, tone: AICreditsMeterLayout.tone(of: credits),
                                         typography: .screen, isBusy: model.isOpeningStripe) { action in
                    perform(action, proxy: proxy)
                }
            }
            if credits.used > 0 || credits.isUsageBilling {
                breakdown(credits)
            }
            if let upgradeText = credits.upgradeText {
                // AICreditsView.swift offers a Premium reader Premium Archive's credits, as the trainer's credits row does.
                Button(action: model.openArchiveUpgrade) {
                    Text(upgradeText)
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundColor(AICreditsPalette.link)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("ai-credits-upgrade-archive")
            }
            if credits.status == .free {
                bodyText(credits.planLineText(offersBilling: UsageBillingFeature.isEnabled))
                    .accessibilityIdentifier("ai-credits-plan-line")
                primaryButton(NBLocalization.text("Upgrade"), identifier: "ai-credits-upgrade", action: model.openUpgrade)
            }
        }
    }

    /// The month's pause or warning action: usage billing starts Stripe checkout, and Change limit moves to the
    /// limit field, as the web tab's focus_limit does.
    func perform(_ action: AICreditsDescription.Action, proxy: ScrollViewProxy) {
        switch action {
        case .setUpBilling:
            model.openStripe()
        case .changeLimit:
            withAnimation { proxy.scrollTo(Self.limitFieldID, anchor: .center) }
            isLimitFocused = true
        }
    }

    /// X feeds, each X feed, then natural language classifiers and Sort by relevance (AICredits.breakdownRows), in
    /// credits.
    func breakdown(_ credits: AICredits) -> some View {
        let x = credits.xFeeds
        return VStack(alignment: .leading, spacing: 6) {
            Divider().padding(.bottom, 2)
            if x.used > 0 || credits.isUsageBilling {
                breakdownRow(NBLocalization.text("X feeds"), AICreditsFormat.creditsText(x.used))
                let siteRows = credits.xFeedRows
                if !siteRows.isEmpty {
                    xUsageList(siteRows)
                }
                // AICreditsView.swift: the team's owner reads each teammate's share under the sites (owner only).
                let teammateRows = credits.xTeammateRows
                if !teammateRows.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(NBLocalization.text("Your teammates' own X feeds"))
                            .font(.system(size: 13, weight: .semibold))
                            .foregroundColor(AICreditsPalette.muted)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.leading, 12)
                            .padding(.top, 2)
                        xUsageList(teammateRows)
                    }
                    .accessibilityIdentifier("ai-credits-x-teammates")
                }
            }
            ForEach(credits.breakdownRows, id: \.label) { row in
                breakdownRow(row.label, row.value)
            }
        }
        .accessibilityIdentifier("ai-credits-breakdown")
    }

    /// The X feeds group's sites, or a team's owner's teammates' shares, each as AICredits.xUsageRow reads it.
    func xUsageList(_ rows: [AICreditsRow]) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(row.label)
                        .lineLimit(1)
                    Spacer(minLength: 8)
                    Text(row.value)
                        .monospacedDigit()
                }
                .font(.system(size: 13))
                .foregroundColor(AICreditsPalette.muted)
            }
        }
        .padding(.leading, 12)
    }

    func breakdownRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(label)
                .font(.system(size: 14))
            Spacer(minLength: 8)
            Text(value)
                .font(.system(size: 14, weight: .semibold).monospacedDigit())
        }
        .foregroundColor(AICreditsPalette.ink)
        .accessibilityElement(children: .combine)
    }

    // MARK: What credits cost

    /// The rate card: what a credit is worth, then what each thing costs (AICredits.rateRows), with the help lines of
    /// X feeds and Sort by relevance under it.
    func ratesSection(_ credits: AICredits, prices: AICredits.Prices) -> some View {
        let rows = credits.rateRows(prices)
        // AICreditsView.swift: the payload doesn't say who owns a team, so the profile's team_role does.
        let isTeamOwner = AICredits.isSignedInTeamOwner()
        let xFeedsNote = credits.xFeedsNoteText(isTeamOwner: isTeamOwner)
        let relevanceHelp = credits.relevanceHelpText(prices, isTeamOwner: isTeamOwner)
        return section(title: NBLocalization.text("What credits cost"), detail: NBLocalization.text("Your plan's credits are used first.")) {
            VStack(alignment: .leading, spacing: 10) {
                Text(String(format: NBLocalization.text("1 credit = %1$@¢, so %2$@ credits = %3$@."),
                            AICreditsFormat.cents(prices.creditUSD),
                            NBLocalization.formattedCount(Int((1 / prices.creditUSD).rounded())),
                            AICreditsFormat.wholeMoney(1)))
                    .font(.system(size: 15, weight: .semibold).monospacedDigit())
                    .foregroundColor(AICreditsPalette.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("ai-credits-rate")
                if !rows.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                            if index > 0 { Divider() }
                            HStack(alignment: .firstTextBaseline, spacing: 8) {
                                Text(row.label)
                                    .font(.system(size: 14))
                                Spacer(minLength: 8)
                                Text(row.value)
                                    .font(.system(size: 14, weight: .semibold).monospacedDigit())
                                    .multilineTextAlignment(.trailing)
                            }
                            .foregroundColor(AICreditsPalette.ink)
                            .accessibilityElement(children: .combine)
                        }
                    }
                }
                if let xFeedsNote {
                    noteText(xFeedsNote)
                        .accessibilityIdentifier("ai-credits-x-note")
                }
                if let relevanceHelp {
                    noteText(relevanceHelp)
                        .accessibilityIdentifier("ai-credits-relevance-help")
                }
            }
        }
        .accessibilityIdentifier("ai-credits-rates")
    }

    static func storiesPerCredit(_ stories: Double) -> String {
        let count = Int(stories.rounded())
        return NBLocalization.plural("1 credit per %2$@ stories", count: count, arguments: [NBLocalization.formattedCount(count)])
    }

    // MARK: Usage billing

    /// Readers with usage billing always see what it costs. Setting it up only shows while the app can open Stripe,
    /// so with UsageBillingFeature.swift off nothing here points anywhere to pay.
    var showsBillingSection: Bool {
        guard let credits = model.credits, !credits.isUnlimited else { return false }
        return credits.isManagedByTeamOwner || credits.isUsageBilling || model.stripeAction == .setup
    }

    func billingSection(_ credits: AICredits) -> some View {
        section(title: NBLocalization.text("Usage billing"),
                status: credits.isUsageBilling ? NBLocalization.text("On") : NBLocalization.text("Off")) {
            VStack(alignment: .leading, spacing: 14) {
                if credits.isManagedByTeamOwner {
                    // AICreditsView.swift: one line in place of every billing control, as the web's credits tab has.
                    bodyText(AICredits.teamOwnerText)
                        .accessibilityIdentifier("usage-billing-team-owner")
                } else if credits.isUsageBilling {
                    billingOnContent(credits)
                } else {
                    billingSetupContent(credits)
                }
                if let message = model.stripeMessage {
                    messageText(message)
                }
            }
        }
    }

    func billingSetupContent(_ credits: AICredits) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            // The button leads the section: a reader who arrives from the trainer came to set it up.
            primaryButton(NBLocalization.text("Set up usage billing"), identifier: "usage-billing-stripe",
                          isBusy: model.isOpeningStripe || model.isSavingLimit, action: model.openStripe)
            bodyText(String(format: NBLocalization.text("Follow X accounts on any plan, and keep natural language classifiers running past your plan's credits, at %@¢ a credit."),
                            credits.creditCentsText))
            VStack(alignment: .leading, spacing: 6) {
                bullet(NBLocalization.text("You only pay for credits past the ones that come with your plan."))
                if let cadence = credits.chargeCadenceText {
                    bullet(cadence)
                }
                bullet(NBLocalization.text("Set a monthly limit, or turn usage billing off any time."))
            }
            if let cost = credits.forecastCostText {
                bodyText(cost)
            }
            if model.canEditLimit {
                limitSection
            }
        }
    }

    func billingOnContent(_ credits: AICredits) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 6) {
                bodyText(credits.billingOnText)
                if let charge = model.monthCharge, let date = charge.date {
                    bodyText(String(format: NBLocalization.text("%1$@ was charged to your card on %2$@."),
                                    AICreditsFormat.money(charge.amount), AICreditsFormat.day(date)))
                }
                if let waiting = credits.waitingText {
                    bodyText(waiting)
                } else if let cadence = credits.chargeCadenceText {
                    noteText(cadence)
                }
                if let pace = credits.paceWithLimitText {
                    noteText(pace)
                }
            }

            if model.canEditLimit {
                limitSection
            } else {
                HStack {
                    Text(NBLocalization.text("Monthly limit"))
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(AICreditsPalette.ink)
                    Spacer()
                    Text(credits.monthlyLimit.map { AICreditsFormat.money($0) } ?? NBLocalization.text("No limit"))
                        .font(.system(size: 14).monospacedDigit())
                        .foregroundColor(AICreditsPalette.muted)
                }
                .accessibilityElement(children: .combine)
            }

            if model.stripeAction == .manage {
                secondaryButton(NBLocalization.text("Update card on Stripe"), isBusy: model.isOpeningStripe, action: model.openStripe)
            }

            if model.canTurnOffBilling {
                VStack(alignment: .leading, spacing: 6) {
                    Button(action: { confirmsTurningOff = true }) {
                        HStack(spacing: 8) {
                            if model.isTurningOff { ProgressView() }
                            Text(NBLocalization.text("Turn off usage billing"))
                                .font(.system(size: 14, weight: .medium))
                        }
                        .foregroundColor(AICreditsPalette.errorText)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                    }
                    .buttonStyle(.plain)
                    .disabled(model.isTurningOff)
                    .accessibilityIdentifier("usage-billing-turn-off")
                    .confirmationDialog(NBLocalization.text("Turn off usage billing?"), isPresented: $confirmsTurningOff,
                                        titleVisibility: .visible) {
                        Button(NBLocalization.text("Turn off usage billing"), role: .destructive, action: model.turnOffUsageBilling)
                        Button(NBLocalization.text("Cancel"), role: .cancel) {}
                    } message: {
                        if let minimum = credits.minimumChargeText {
                            Text(String(format: NBLocalization.text("Turning this off pauses X feed updates and charges any unbilled balance of at least %@."),
                                        minimum))
                        }
                    }
                    if let minimum = credits.minimumChargeText {
                        noteText(String(format: NBLocalization.text("Turning this off pauses X feed updates and charges any unbilled balance of at least %@."),
                                        minimum))
                    }
                }
            }
        }
    }

    var limitSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(NBLocalization.text("Monthly limit"))
                .font(.system(size: 14, weight: .semibold))
                .foregroundColor(AICreditsPalette.ink)

            HStack(spacing: 6) {
                Text("$")
                    .font(.system(size: 15, weight: .medium))
                    .foregroundColor(AICreditsPalette.muted)
                TextField(NBLocalization.text("No limit"), text: Binding(get: { model.limitText }, set: { model.editLimit($0) }))
                    .keyboardType(.decimalPad)
                    .focused($isLimitFocused)
                    .font(.system(size: 15).monospacedDigit())
                    .padding(8)
                    .frame(maxWidth: 140)
                    .background(AICreditsPalette.fieldBackground)
                    .cornerRadius(6)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(AICreditsPalette.fieldBorder, lineWidth: 1))
                    .accessibilityIdentifier("usage-billing-limit")
                Spacer(minLength: 8)
                Button(action: model.saveLimit) {
                    Text(model.isSavingLimit ? NBLocalization.text("Saving...") : NBLocalization.text("Save limit"))
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(AICreditsPalette.ink)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(RoundedRectangle(cornerRadius: 6).fill(AICreditsPalette.track))
                }
                .buttonStyle(.plain)
                .disabled(model.isSavingLimit)
                .accessibilityIdentifier("usage-billing-save-limit")
            }

            noteText(NBLocalization.text("Classifiers and X feeds pause when usage billing reaches it. Leave empty for no limit."))

            if let message = model.limitMessage {
                messageText(message)
            }
        }
        .id(Self.limitFieldID)
    }

    // MARK: Charges

    var chargesSection: some View {
        section(title: NBLocalization.text("Usage billing charges")) {
            switch model.historyState {
            case .notSetUp, .loading:
                emptyText(NBLocalization.text("Loading..."))
            case .failed:
                emptyText(NBLocalization.text("Couldn't load your usage billing charges."))
            case .loaded(let history):
                if !history.hasInvoices {
                    emptyText(NBLocalization.text("No usage billing charges yet."))
                } else {
                    VStack(alignment: .leading, spacing: 0) {
                        if let upcoming = history.upcomingInvoice {
                            invoiceRow(upcoming)
                        }
                        ForEach(Array(history.invoices.enumerated()), id: \.offset) { index, invoice in
                            if index > 0 || history.upcomingInvoice != nil { Divider() }
                            invoiceRow(invoice)
                        }
                    }
                }
            }
        }
    }

    /// A charge's date, amount and the credits it paid for. A charge from before credits were cents has no credit
    /// count, so its Stripe line items show instead.
    func invoiceRow(_ invoice: UsageBillingHistory.Invoice) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text(invoice.date.map(AICreditsFormat.invoiceDay) ?? "")
                    .font(.system(size: 14, weight: .medium))
                    .foregroundColor(invoice.isUpcoming ? AICreditsPalette.muted : AICreditsPalette.ink)
                if invoice.isUpcoming {
                    Text(NBLocalization.text("Upcoming"))
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(AICreditsPalette.muted)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(AICreditsPalette.track))
                }
                Spacer(minLength: 8)
                Text(AICreditsFormat.money(invoice.amount))
                    .font(.system(size: 14, weight: .semibold).monospacedDigit())
                    .foregroundColor(AICreditsPalette.ink)
                // Stripe's invoice page can take a payment, so it's only linked while the app may open Stripe.
                if UsageBillingFeature.isEnabled, let url = invoice.hostedInvoiceURL {
                    Button(NBLocalization.text("Invoice")) { openURL(url) }
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundColor(AICreditsPalette.link)
                        .buttonStyle(.plain)
                }
            }
            if let credits = invoice.credits {
                Text(AICreditsFormat.creditsText(credits))
                    .font(.system(size: 12).monospacedDigit())
                    .foregroundColor(AICreditsPalette.muted)
            } else {
                ForEach(Array(invoice.lineItems.enumerated()), id: \.offset) { _, item in
                    HStack(spacing: 8) {
                        Text(item.description)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 8)
                        Text("\u{00D7}\(NBLocalization.formattedCount(item.quantity))")
                        Text(AICreditsFormat.money(item.amount))
                    }
                    .foregroundColor(AICreditsPalette.muted)
                    .font(.system(size: 12).monospacedDigit())
                    .padding(.leading, 12)
                }
            }
        }
        .padding(.vertical, 10)
    }

    // MARK: Pieces

    /// A titled card, with the web tab's sublabel under the title, or a short status such as On or Off beside it.
    func section<Content: View>(title: String, detail: String? = nil, status: String? = nil,
                                @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(title)
                    .font(.system(size: 13, weight: .semibold))
                    .textCase(.uppercase)
                    .foregroundColor(AICreditsPalette.muted)
                Spacer(minLength: 8)
                if let status {
                    Text(status)
                        .font(.system(size: 12, weight: .semibold))
                        .foregroundColor(AICreditsPalette.muted)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(AICreditsPalette.track))
                }
            }
            if let detail {
                Text(detail)
                    .font(.system(size: 13))
                    .foregroundColor(AICreditsPalette.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            VStack(alignment: .leading, spacing: 0) {
                content()
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 12).fill(AICreditsPalette.card))
        }
    }

    func bodyText(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 15).monospacedDigit())
            .foregroundColor(AICreditsPalette.ink)
            .fixedSize(horizontal: false, vertical: true)
    }

    func noteText(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 13).monospacedDigit())
            .foregroundColor(AICreditsPalette.muted)
            .fixedSize(horizontal: false, vertical: true)
    }

    func bullet(_ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(verbatim: "\u{2022}")
            Text(text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .font(.system(size: 14).monospacedDigit())
        .foregroundColor(AICreditsPalette.ink)
    }

    func primaryButton(_ title: String, identifier: String, isBusy: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if isBusy {
                    ProgressView().tint(.white)
                }
                Text(title)
                    .font(.system(size: 15, weight: .semibold))
            }
            .foregroundColor(.white)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
            .background(RoundedRectangle(cornerRadius: 8).fill(AICreditsPalette.green))
        }
        .buttonStyle(.plain)
        .disabled(isBusy)
        .accessibilityIdentifier(identifier)
    }

    func secondaryButton(_ title: String, isBusy: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if isBusy {
                    ProgressView()
                }
                Text(title)
                    .font(.system(size: 15, weight: .semibold))
            }
            .foregroundColor(AICreditsPalette.ink)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 11)
            .background(RoundedRectangle(cornerRadius: 8).fill(AICreditsPalette.track))
        }
        .buttonStyle(.plain)
        .disabled(isBusy)
        .accessibilityIdentifier("usage-billing-stripe")
    }

    func emptyText(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 14))
            .italic()
            .foregroundColor(AICreditsPalette.muted)
    }

    func messageText(_ message: AICreditsModel.Message) -> some View {
        Text(message.text)
            .font(.system(size: 13, weight: .medium))
            .foregroundColor(message.isError ? AICreditsPalette.errorText : AICreditsPalette.ok)
            .fixedSize(horizontal: false, vertical: true)
    }
}

// MARK: - The month, shared with the trainer

/// The fonts of the month's figure, meter captions and description: full size on AICreditsView.swift, compact in the
/// trainer's credits row (TrainerAIPromptSection.swift).
struct AICreditsTypography {
    let number: Font
    let sentence: Font
    let body: Font
    let title: Font
    let caption: Font

    static let screen = AICreditsTypography(number: .system(size: 26, weight: .semibold).monospacedDigit(),
                                            sentence: .system(size: 15, weight: .semibold).monospacedDigit(),
                                            body: .system(size: 15).monospacedDigit(),
                                            title: .system(size: 15, weight: .semibold),
                                            caption: .system(size: 12).monospacedDigit())
}

/// The month's figure: the credits used, set large inside their sentence, when they reset, and who pays for them.
struct AICreditsFigureView: View {
    let figure: AICreditsEmphasis
    let resetText: String?
    let explain: String?
    let typography: AICreditsTypography
    /// The trainer's figure opens the credits screen, so it ends in a chevron.
    var showsChevron = false

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text(sentence)
                    .foregroundColor(AICreditsPalette.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let resetText {
                    Text(resetText)
                        .font(typography.caption)
                        .foregroundColor(AICreditsPalette.muted)
                        .lineLimit(1)
                        .fixedSize()
                }
                if showsChevron {
                    Image(systemName: "chevron.forward")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(AICreditsPalette.muted)
                }
            }
            .accessibilityElement(children: .combine)
            if let explain {
                Text(explain)
                    .font(typography.body)
                    .foregroundColor(AICreditsPalette.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("ai-credits-explain")
            }
        }
    }

    /// The sentence in its own font with the number larger, as one run of text so it wraps like a sentence.
    var sentence: AttributedString {
        var before = AttributedString(figure.before)
        before.font = typography.sentence
        var number = AttributedString(figure.emphasized)
        number.font = typography.number
        var after = AttributedString(figure.after)
        after.font = typography.sentence
        return before + number + after
    }
}

/// The budget meter (AIClassifiers.swift AICreditsMeterLayout) and its captions, which say in words what the bar
/// draws, so VoiceOver reads the captions and skips the bar.
struct AICreditsMeterView: View {
    let layout: AICreditsMeterLayout
    let typography: AICreditsTypography
    let isCompact: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: isCompact ? 4 : 6) {
            AICreditsMeterBar(layout: layout)
                .frame(height: isCompact ? 8 : 12)
                .accessibilityHidden(true)
            HStack(alignment: .firstTextBaseline, spacing: 12) {
                if let planCaption = layout.planCaption {
                    HStack(spacing: 5) {
                        swatch(AICreditsPalette.plan)
                        Text(planCaption)
                    }
                    .lineLimit(1)
                    .fixedSize()
                }
                Spacer(minLength: 0)
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    if layout.budgetCaptionHasSwatch {
                        swatch(AICreditsPalette.tone(layout.tone))
                    }
                    Text(budgetCaption)
                        .multilineTextAlignment(.trailing)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .font(typography.caption)
            .foregroundColor(AICreditsPalette.muted)
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("ai-credits-meter")
        }
    }

    /// The billed dollars stand out in the ink color, as the web caption's bold amount does.
    var budgetCaption: AttributedString {
        let caption = layout.budgetCaption
        var amount = AttributedString(caption.emphasized)
        amount.foregroundColor = AICreditsPalette.ink
        amount.inlinePresentationIntent = .stronglyEmphasized
        return AttributedString(caption.before) + amount + AttributedString(caption.after)
    }

    func swatch(_ color: Color) -> some View {
        RoundedRectangle(cornerRadius: 2)
            .fill(color)
            .frame(width: 7, height: 7)
    }
}

/// The meter's bar: the plan's stretch, then usage billing's, each filled to what's used with the pace's forecast
/// striped past it. Without a monthly limit the billing stretch fades out instead of ending.
struct AICreditsMeterBar: View {
    let layout: AICreditsMeterLayout

    private static let gap: CGFloat = 3
    private static let minimumZoneWidth: CGFloat = 10

    var body: some View {
        GeometryReader { geometry in
            let zones = [layout.plan.map { ($0, true) }, layout.billing.map { ($0, false) }].compactMap { $0 }
            let available = geometry.size.width - Self.gap * CGFloat(max(0, zones.count - 1))
            HStack(spacing: Self.gap) {
                ForEach(Array(zones.enumerated()), id: \.offset) { index, entry in
                    zoneView(entry.0, isPlan: entry.1, isFirst: index == 0, isLast: index == zones.count - 1,
                             height: geometry.size.height)
                        .frame(width: max(Self.minimumZoneWidth, available * entry.0.share))
                }
            }
            .frame(width: geometry.size.width, alignment: .leading)
            // AICreditsView.swift draws the bar from the left and mirrors it whole for Arabic and Hebrew.
            .environment(\.layoutDirection, .leftToRight)
            .scaleEffect(x: NBLocalization.isRightToLeft ? -1 : 1, y: 1)
        }
    }

    func zoneView(_ zone: AICreditsMeterLayout.Zone, isPlan: Bool, isFirst: Bool, isLast: Bool, height: CGFloat) -> some View {
        let fades = isLast && layout.mode == .open
        let shape = UnevenRoundedRectangle(topLeadingRadius: isFirst ? 6 : 3, bottomLeadingRadius: isFirst ? 6 : 3,
                                           bottomTrailingRadius: fades ? 0 : (isLast ? 6 : 3),
                                           topTrailingRadius: fades ? 0 : (isLast ? 6 : 3))
        // The plan's credits are a quiet slate once usage billing carries on past them. Alone, running out pauses
        // classifiers, so the plan's fill takes the warning colors.
        let color = isPlan && layout.mode != .quota ? AICreditsPalette.plan : AICreditsPalette.tone(layout.tone)
        return GeometryReader { geometry in
            ZStack(alignment: .leading) {
                AICreditsPalette.track
                if let forecast = zone.forecast, forecast > 0 {
                    AICreditsStripes(color: color)
                        .opacity(0.4)
                        .frame(width: geometry.size.width * forecast)
                }
                if zone.fill > 0 {
                    color.frame(width: geometry.size.width * zone.fill)
                }
            }
        }
        .clipShape(shape)
        .mask {
            if fades {
                LinearGradient(stops: [.init(color: .black, location: 0.62), .init(color: .clear, location: 1)],
                               startPoint: .leading, endPoint: .trailing)
            } else {
                Rectangle()
            }
        }
    }
}

/// The forecast's stripes, two points on and three off at 45 degrees: a projection and not a fact.
struct AICreditsStripes: View {
    let color: Color

    var body: some View {
        Canvas { context, size in
            let step = 5 * CGFloat(2).squareRoot()
            var path = Path()
            var x = -size.height
            while x < size.width + size.height {
                path.move(to: CGPoint(x: x, y: size.height))
                path.addLine(to: CGPoint(x: x + size.height, y: 0))
                x += step
            }
            context.stroke(path, with: .color(color), lineWidth: 2)
        }
    }
}

/// The month's pause or warning in the meter's color, its lines, and its one action with a note beside it.
struct AICreditsDescriptionView: View {
    let description: AICreditsDescription
    let tone: AICreditsMeterLayout.Tone
    let typography: AICreditsTypography
    var isBusy = false
    let perform: (AICreditsDescription.Action) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            if let title = description.title {
                Text(title)
                    .font(typography.title)
                    .foregroundColor(AICreditsPalette.tone(tone))
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("ai-credits-paused")
            }
            ForEach(Array(description.lines.enumerated()), id: \.offset) { _, line in
                Text(line)
                    .font(typography.body)
                    .foregroundColor(AICreditsPalette.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let action = description.action, let label = description.actionLabel {
                VStack(alignment: .leading, spacing: 4) {
                    Button { perform(action) } label: {
                        HStack(spacing: 6) {
                            if isBusy, action == .setUpBilling { ProgressView().tint(.white) }
                            Text(label)
                                .font(typography.title)
                        }
                        .foregroundColor(action == .setUpBilling ? .white : AICreditsPalette.ink)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(RoundedRectangle(cornerRadius: 6)
                            .fill(action == .setUpBilling ? AICreditsPalette.green : AICreditsPalette.track))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("ai-credits-action")
                    if let note = description.actionNote {
                        Text(note)
                            .font(typography.caption)
                            .foregroundColor(AICreditsPalette.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(.top, 6)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

extension AICreditsMeterLayout {
    /// The month's tone without a meter, for a plan whose description shows on its own.
    static func tone(of credits: AICredits) -> Tone {
        credits.isPaused ? .out : (credits.isWarning ? .warning : .ok)
    }
}

/// AICreditsView.swift's colors for the Light, Warm, Gray and Dark themes. The meter's colors follow
/// media/css/reader/ai_credits.css, whose light values serve Warm and dark values serve Gray.
enum AICreditsPalette {
    static var background: Color { Color.themed([0xF0F2ED, 0xF3E2CB, 0x2C2C2E, 0x111111]) }
    static var headerBackground: Color { Color.themed([0xE3E6E0, 0xF3E2CB, 0x333333, 0x222222]) }
    static var card: Color { Color.themed([0xFFFFFF, 0xFAF5ED, 0x3A3A3C, 0x222222]) }
    static var text: Color { Color.themed([0x1C1C1E, 0x3C3226, 0xF2F2F7, 0xF2F2F7]) }
    static var link: Color { Color.themed([0x2F6FB3, 0x8A5A1E, 0x8CC4FF, 0x8CC4FF]) }
    static var green: Color { Color.themed([0x5F9B4C, 0x5F9B4C, 0x4E8A3E, 0x4E8A3E]) }
    static var errorText: Color { Color.themed([0xC62828, 0xB0352B, 0xFFA3A5, 0xFFA3A5]) }
    static var fieldBackground: Color { Color.themed([0xFFFFFF, 0xFFFBF5, 0x2C2C2E, 0x1C1C1E]) }
    static var fieldBorder: Color { Color.themed([0xC7C7CC, 0xD4C8B8, 0x555555, 0x444444]) }

    /// Running, running low and paused, for the meter's fill, its swatch and the pause's title.
    static var ok: Color { Color.themed([0x34912E, 0x34912E, 0x4CAF46, 0x4CAF46]) }
    static var warn: Color { Color.themed([0xC98A0B, 0xB07A0A, 0xE0A33A, 0xE0A33A]) }
    static var out: Color { Color.themed([0xA90103, 0xA90103, 0xE0605C, 0xE0605C]) }
    /// The plan's stretch of the meter once usage billing carries on past it.
    static var plan: Color { Color.themed([0x8FA3B8, 0xB09A80, 0x7C93AB, 0x7C93AB]) }
    static var track: Color { Color.themed([0xE6E7E2, 0xE8DED0, 0x4A4A4C, 0x3A3E40]) }
    static var ink: Color { Color.themed([0x3F4446, 0x3C3226, 0xE2E2E4, 0xD9DADB]) }
    static var muted: Color { Color.themed([0x8E8F88, 0x8B7B6B, 0xA3A5A6, 0x8F9293]) }

    static func tone(_ tone: AICreditsMeterLayout.Tone) -> Color {
        switch tone {
        case .ok: return ok
        case .warning: return warn
        case .out: return out
        }
    }
}

// MARK: - Controller

/// AICreditsView.swift's controller, presented as a sheet by NewsBlurAppDelegate.m showAICreditsDialogStartingSetup.
@objc final class AICreditsViewController: UIViewController {
    let model: AICreditsModel
    /// The trainer's Keep classifiers running and Turn on usage billing go straight on to Stripe checkout.
    private let startsSetup: Bool
    private var didStartSetup = false
    private var feedsObserver: NSObjectProtocol?

    init(model: AICreditsModel? = nil, startingSetup: Bool = false) {
        self.model = model ?? UsageCreditsFixtures.model()
        startsSetup = startingSetup
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) {
        model = AICreditsModel()
        startsSetup = false
        super.init(coder: coder)
    }

    deinit {
        if let feedsObserver { NotificationCenter.default.removeObserver(feedsObserver) }
    }

    /// FeedsObjCViewController.m lists Usage credits in the settings menu for plans that include them, readers
    /// with usage billing, and (while UsageBillingFeature.swift is on) Free accounts when X usage billing is available.
    @objc static func showsMenuItem(userProfile: [AnyHashable: Any]?) -> Bool {
        guard let credits = AICredits(profile: userProfile), !credits.isUnlimited else { return false }
        return credits.included > 0 || credits.isUsageBilling || (UsageBillingFeature.isEnabled && credits.isBillingAvailable && credits.xFeeds.enabled)
    }

    /// A sheet ready to present, sized like the Premium screen in NewsBlurAppDelegate.m.
    @objc static func makePresentable(startingSetup: Bool) -> UIViewController {
        let controller = AICreditsViewController(startingSetup: startingSetup)
        controller.modalPresentationStyle = .pageSheet
        if let sheet = controller.sheetPresentationController {
            sheet.detents = [.large()]
            sheet.prefersGrabberVisible = true
            sheet.preferredCornerRadius = 12
        }
        return controller
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        if model.browser == nil {
            model.browser = WebAuthenticationUsageBillingBrowser { [weak self] in self?.view.window }
        }
        let hosting = UIHostingController(rootView: AICreditsView(
            model: model,
            onDone: { [weak self] in self?.dismiss(animated: true) },
            openURL: { UIApplication.shared.open($0) }
        ))
        addChild(hosting)
        hosting.view.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(hosting.view)
        NSLayoutConstraint.activate([
            hosting.view.topAnchor.constraint(equalTo: view.topAnchor),
            hosting.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            hosting.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            hosting.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])
        hosting.didMove(toParent: self)
        view.backgroundColor = UIColor(AICreditsPalette.background)

        // FeedsObjCViewController.m posts this after /reader/feeds refreshes dictUserProfile.
        feedsObserver = NotificationCenter.default.addObserver(forName: Notification.Name("FinishedLoadingFeedsNotification"),
                                                               object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.model.profileDidRefresh() }
        }
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        // ASWebAuthenticationSession needs this sheet on screen to present over it.
        guard startsSetup, !didStartSetup else { return }
        didStartSetup = true
        if model.stripeAction == .setup { model.openStripe() }
    }
}
