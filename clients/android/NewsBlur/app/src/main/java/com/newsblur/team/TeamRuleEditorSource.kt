package com.newsblur.team

import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.team.TeamActivityText.Sentence
import com.newsblur.team.TeamRuleEditor.Fields
import com.newsblur.team.TeamRuleEditor.Place
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * TeamRuleEditorSource.kt: the rule editor's saving, the web's reader_team.js save_place_rule, remove_place_rule and
 * want_rule_estimate. Each change sends the place and only the field changed; the control shows the change while it is
 * out, one change at a time for a place; a refusal puts back what was saved with the server's words under the row that
 * sent it. The answer is the listing, which the Notifications tab (TeamNotifySource.kt) draws from and reads again for
 * who the rule reaches, and its notifications_by_feed is laid on the app's feeds. Anyone holding a seat changes the
 * rules of the folders they get: no role is checked here, as the server checks none.
 */
class TeamRuleEditorSource(
    private val scope: CoroutineScope,
    private val host: Host,
) {
    /** What the editor needs from the dialog. */
    interface Host {
        fun teamId(): Long?

        suspend fun send(request: TeamRequests.Request): TeamApi.Answer

        fun refusal(answer: TeamApi.Answer): String

        fun changed()

        /** The Notifications tab's listing and checkup (TeamNotifySource.kt), and the Folders tab's folders. */
        fun listing(): NotifyListing?

        fun checkup(): NotifyCheckup?

        fun folders(): TeamFolderListing?

        /** The team's channels the Notifications tab read (TeamNotifySource.channels), null while the server gave none. */
        fun channels(): TeamChannelList? = null

        /** A rule change went out, then answered with the listing, or null when refused (TeamNotifySource.kt). */
        fun ruleChangeSent()

        fun ruleChangeAnswered(listing: NotifyListing?)

        /** Reads the listing and the checkup again. */
        fun readRules()

        /** The pill's words for a change: saved, removed, or none after a refusal. */
        fun showStatus(text: Int?)

        /** Lays an answer's notifications_by_feed on the app's feeds. */
        fun takeFeedNotifications(map: JsonObject)

        /** A rule changed or went, so what the story list's banners keep of the rules goes (TeamNotifySummary). */
        fun rulesChanged()
    }

    /** A refusal under a row: the server's own words, or the app's (text) for one refused before sending. */
    data class Refusal(
        val row: String,
        val message: String? = null,
        val text: Int = 0,
    )

    data class Confirming(
        val key: String,
        // TeamRuleEditorSource.kt: asked from the foot's "Remove these team notifications", not from a Notify card.
        val fromFoot: Boolean,
    )

    data class Estimate(
        val loading: Boolean = false,
        val asked: String? = null,
        val key: String? = null,
        val trigger: String? = null,
        val answer: NotifyEstimate? = null,
    )

    /** The estimate's line: its sentences, or counting with none yet, and whether it is for what shows now. */
    data class EstimateLine(
        val sentences: List<Sentence>,
        val current: Boolean,
    )

    val busy = mutableSetOf<String>()
    val pending = mutableMapOf<String, Fields>()
    val removing = mutableSetOf<String>()
    val refusals = mutableMapOf<String, Refusal>()

    // TeamRuleEditorSource.kt: Step 19 rule active-hours editor drafts kept across redraws by place key.
    data class ActiveScheduleDraft(
        val enabled: Boolean,
        val days: Int,
        val startText: String,
        val endText: String,
        val timezone: String,
    )

    val activeDrafts = mutableMapOf<String, ActiveScheduleDraft>()

    // TeamRuleEditorSource.kt: places showing "Chosen teammates" before anyone is chosen, which saves nothing yet.
    val chosenDrafts = mutableSetOf<String>()
    var confirming: Confirming? = null
        private set
    val estimates = mutableMapOf<String, Estimate>()
    val notes = mutableMapOf<Long, TeamRuleEditor.MadeOptionalNote>()

    // ===== What a place shows =====

    /** The place's own rule. A site's shows only while a team folder holds the site. */
    fun savedRule(place: Place): NotifyRule? {
        val rules = host.listing()?.rules ?: return null
        val feedId = place.feedId ?: return TeamRuleEditor.ruleFor(rules, place.folderId)
        if (!TeamRuleEditor.sitePlaced(feedId, host.folders())) return null
        return TeamRuleEditor.siteRule(rules, feedId)
    }

    /** The rule covering the place from above: for a site, the nearest of its folder's; for a folder, the folders holding it. */
    fun ruleAbove(place: Place): NotifyRule? {
        val rules = host.listing()?.rules ?: return null
        val chain = TeamRuleEditor.chain(host.folders(), place.folderId)
        return TeamRuleEditor.nearestRule(rules, if (place.isSite) chain else chain.drop(1))
    }

    /** The rule as the editor shows it, null for a place with none (or whose removal is out). */
    fun shown(place: Place): TeamRuleEditor.Shown? {
        if (place.key in removing) return null
        val saved = savedRule(place)
        val change = pending[place.key]
        if (saved == null && change == null) return null
        var shown = TeamRuleEditor.Shown.of(saved).applying(change ?: Fields())
        if (place.key in chosenDrafts && shown.audience != "chosen") shown = shown.copy(audience = "chosen", userIds = emptyList())
        return shown
    }

    fun refusal(
        place: Place,
        row: String,
    ): Refusal? = refusals[place.key]?.takeIf { it.row == row }

    fun isBusy(place: Place): Boolean = place.key in busy

    // ===== Picking =====

    fun pickTrigger(
        place: Place,
        value: String,
    ) {
        if (place.key in busy) return
        when (val pick = TeamRuleEditor.triggerPick(savedRule(place), value, place.isSite, ruleAbove(place) != null, host.checkup())) {
            TeamRuleEditor.Pick.None -> Unit
            is TeamRuleEditor.Pick.Save -> save(place, pick.fields, "trigger")
            TeamRuleEditor.Pick.Remove -> remove(place, "trigger")
            TeamRuleEditor.Pick.Confirm -> {
                refusals.remove(place.key)
                confirming = Confirming(place.key, fromFoot = false)
                host.changed()
            }
        }
    }

    /** Everyone and assigned save at once. Chosen waits, its chips showing, until someone is chosen. */
    fun pickAudience(
        place: Place,
        value: String,
    ) {
        val rule = savedRule(place) ?: return
        if (place.key in busy) return
        refusals.remove(place.key)
        if (value == "chosen") {
            if (rule.audience != "chosen") chosenDrafts += place.key
            host.changed()
            return
        }
        chosenDrafts -= place.key
        if (rule.audience == value) {
            host.changed()
            return
        }
        save(place, Fields(audience = value), "audience")
    }

    /**
     * A chip of "Chosen teammates". The first one chosen saves the chosen audience with them; the last one cleared is
     * refused here, since the server refuses chosen with nobody.
     */
    fun togglePerson(
        place: Place,
        userId: Long,
    ) {
        val saved = savedRule(place) ?: return
        val shown = shown(place) ?: return
        if (shown.audience != "chosen" || place.key in busy) return
        val current = shown.userIds
        val userIds = if (userId in current) current - userId else (current + userId).sorted()
        if (userIds.isEmpty()) {
            if (saved.audience == "chosen") refusals[place.key] = Refusal("audience", text = R.string.team_rule_keep_one)
            host.changed()
            return
        }
        save(place, if (saved.audience == "chosen") Fields(userIds = userIds) else Fields(audience = "chosen", userIds = userIds), "audience")
    }

    fun toggleChannel(
        place: Place,
        channel: String,
    ) {
        val rule = savedRule(place) ?: return
        val fields =
            when (channel) {
                TeamNotifyRules.PHONE -> Fields(phone = !rule.phone)
                TeamNotifyRules.BROWSER -> Fields(browser = !rule.browser)
                TeamNotifyRules.EMAIL -> Fields(email = !rule.email)
                else -> return
            }
        save(place, fields, "channels")
    }

    /**
     * A chip of "Also post to": the rule's whole channel list with that channel turned on or off goes out, so a
     * refusal shows under "Also post to" (row "post") and the chips go back to what was saved.
     */
    fun toggleChannelPost(
        place: Place,
        channelId: Long,
    ) {
        val rule = savedRule(place) ?: return
        if (place.key in busy) return
        val ids = TeamChannelRules.toggledChannelIds(rule.channelIds.orEmpty(), rule.postsTo, host.channels(), channelId)
        save(place, Fields(channelIds = ids), "post")
    }

    /** What "Also post to" draws for a place, null for no row (TeamChannelRules.postRow). */
    fun postChips(place: Place): List<TeamChannelChip>? {
        val shown = shown(place) ?: return null
        return TeamChannelRules.postRow(shown.channelIds, savedRule(place)?.postsTo.orEmpty(), host.channels())
    }

    fun pickRequired(
        place: Place,
        required: Boolean,
    ) {
        val rule = savedRule(place) ?: return
        if (rule.required != required) save(place, Fields(required = required), "required")
    }

    fun pickFrequency(
        place: Place,
        frequency: String,
    ) {
        val rule = savedRule(place) ?: return
        if ((rule.frequency ?: "immediately") != frequency) save(place, Fields(frequency = frequency), "frequency")
    }

    fun pickEscalate(
        place: Place,
        minutes: Int?,
    ) {
        val rule = savedRule(place) ?: return
        if (rule.escalateMinutes == minutes) return
        val fields = if (minutes == null) Fields(clearEscalate = true) else Fields(escalateMinutes = minutes)
        save(place, fields, "escalate")
    }

    /** TeamRuleEditorSource.kt: returns the active-hours draft for place, seeded from the saved schedule or defaults. */
    fun activeScheduleDraft(
        place: Place,
        shown: TeamRuleEditor.Shown,
        defaultTimezone: String,
    ): ActiveScheduleDraft =
        activeDrafts.getOrPut(place.key) {
            val existing = shown.activeSchedule
            if (existing != null) {
                ActiveScheduleDraft(
                    enabled = true,
                    days = existing.days,
                    startText = TeamAlertRules.formatMinute(existing.startMinute),
                    endText = TeamAlertRules.formatMinute(existing.endMinute),
                    timezone = existing.timezone,
                )
            } else {
                ActiveScheduleDraft(
                    enabled = false,
                    days = TeamAlertRules.WEEKDAYS_MASK,
                    startText = "09:00",
                    endText = "17:00",
                    timezone = defaultTimezone,
                )
            }
        }

    fun updateActiveDraft(
        place: Place,
        draft: ActiveScheduleDraft,
        redraw: Boolean = true,
    ) {
        activeDrafts[place.key] = draft
        if (refusals[place.key]?.row == "active_hours") refusals.remove(place.key)
        if (redraw) host.changed()
    }

    /** TeamRuleEditorSource.kt: saves or clears a rule's active-hours schedule (Step 19). */
    fun saveActiveSchedule(
        place: Place,
        schedule: TeamActiveSchedule?,
    ) {
        val rule = savedRule(place) ?: return
        if (place.key in busy) return
        if (schedule == null) {
            activeDrafts.remove(place.key)
            if (rule.activeSchedule != null) {
                save(place, Fields(clearActiveSchedule = true), "active_hours")
            } else {
                host.changed()
            }
            return
        }
        val check = TeamAlertRules.validateActiveSchedule(schedule)
        if (!check.ok && check.error != null) {
            refusals[place.key] = Refusal("active_hours", text = check.error.messageRes)
            host.changed()
            return
        }
        save(place, Fields(activeSchedule = schedule), "active_hours")
    }

    fun askRemove(place: Place) {
        if (savedRule(place) == null || place.key in busy) return
        refusals.remove(place.key)
        confirming = Confirming(place.key, fromFoot = true)
        host.changed()
    }

    fun cancelRemove() {
        confirming = null
        host.changed()
    }

    fun confirmRemove(place: Place) {
        val asked = confirming?.takeIf { it.key == place.key } ?: return
        remove(place, if (asked.fromFoot) "remove" else "trigger")
    }

    // ===== Sending =====

    fun save(
        place: Place,
        fields: Fields,
        row: String,
    ) {
        val key = place.key
        val teamId = host.teamId() ?: return
        if (key in busy) return
        val rule = savedRule(place)
        val request = TeamRuleEditor.ruleRequest(teamId, place, rule, fields) ?: return
        // TeamRuleEditorSource.kt: the answer to making a rule optional no longer says who had made it required, so
        // what it said is kept for this dialog's provenance line.
        val madeOptional = rule?.takeIf { it.required && fields.required == false }?.let { TeamRuleEditor.MadeOptionalNote(it.requiredBy, it.requiredDate) }
        if (confirming?.key == key) confirming = null
        pending[key] = fields
        refusals.remove(key)
        busy += key
        host.ruleChangeSent()
        host.changed()
        scope.launch {
            val answer = host.send(request)
            busy -= key
            pending.remove(key)
            val listing = NotifyListing.from(answer.body)?.takeIf { answer.ok }
            if (listing == null) {
                refusals[key] = Refusal(row, message = host.refusal(answer))
                host.ruleChangeAnswered(null)
                host.showStatus(null)
                host.changed()
                return@launch
            }
            val ruleId = answer.body?.get("rule_id")?.takeIf { it.isJsonPrimitive }?.asLong ?: rule?.ruleId
            if (ruleId != null) {
                if (madeOptional != null) {
                    notes[ruleId] = madeOptional.copy(changedDate = listing.rules.orEmpty().firstOrNull { it.ruleId == ruleId }?.changedDate)
                }
                if (fields.required == true) notes.remove(ruleId)
            }
            if (fields.userIds != null) chosenDrafts -= key
            if (fields.activeSchedule != null || fields.clearActiveSchedule) activeDrafts.remove(key)
            ruleSaved(answer.body, listing)
            host.showStatus(R.string.team_saved)
            host.changed()
        }
    }

    /** Removes a place's rule, with its chosen teammates and everyone's choices on it. Nobody's own notifications change. */
    fun remove(
        place: Place,
        row: String,
    ) {
        val key = place.key
        val teamId = host.teamId() ?: return
        val rule = savedRule(place) ?: return
        if (key in busy) return
        removing += key
        busy += key
        refusals.remove(key)
        host.ruleChangeSent()
        host.changed()
        scope.launch {
            val answer = host.send(TeamRuleEditor.deleteRequest(teamId, rule.ruleId))
            busy -= key
            removing -= key
            val listing = NotifyListing.from(answer.body)?.takeIf { answer.ok }
            if (listing == null) {
                refusals[key] = Refusal(row, message = host.refusal(answer))
                host.ruleChangeAnswered(null)
                host.showStatus(null)
                host.changed()
                return@launch
            }
            if (confirming?.key == key) confirming = null
            notes.remove(rule.ruleId)
            chosenDrafts -= key
            ruleSaved(answer.body, listing)
            host.showStatus(R.string.team_rule_removed)
            host.changed()
        }
    }

    private fun ruleSaved(
        body: JsonObject?,
        listing: NotifyListing,
    ) {
        host.ruleChangeAnswered(listing)
        body?.get("notifications_by_feed")?.takeIf { it.isJsonObject }?.let { host.takeFeedNotifications(it.asJsonObject) }
        host.rulesChanged()
    }

    /**
     * A folder deleted, or a site taken out of a folder or moved, in this dialog may have taken rules with it: what the
     * banners keep goes, and the rules are read again. A site's own rule leaves the editor at once (savedRule).
     */
    fun placesChanged() {
        host.rulesChanged()
        if (host.listing() != null) host.readRules()
    }

    /** The team or the viewer's role changed: everything kept for the rules before goes. */
    fun teamChanged() {
        busy.clear()
        pending.clear()
        removing.clear()
        refusals.clear()
        chosenDrafts.clear()
        activeDrafts.clear()
        confirming = null
        estimates.clear()
        notes.clear()
    }

    // ===== The estimate =====

    /**
     * Asks for the estimate of the trigger and "how often" the place shows, saved or not: one request at a time for a
     * place, and none again for what it already asked. An answer for what no longer shows is kept, and what shows then
     * is asked for. Off and "Same as" send nothing, so they ask nothing.
     */
    fun wantEstimate(place: Place) {
        val teamId = host.teamId() ?: return
        val shown = shown(place)?.takeIf { it.sends } ?: return
        val key = place.key
        val wanted = shown.estimateKey
        val estimate = estimates[key] ?: Estimate()
        if (estimate.loading || estimate.asked == wanted) return
        estimates[key] = estimate.copy(loading = true, asked = wanted)
        scope.launch {
            val answer = host.send(TeamRuleEditor.estimateRequest(teamId, place, shown.trigger, shown.frequency, shown.audience))
            val answered = estimates[key] ?: Estimate()
            estimates[key] =
                answered.copy(
                    loading = false,
                    key = wanted,
                    trigger = shown.trigger,
                    answer = NotifyEstimate.from(answer.body)?.takeIf { answer.ok },
                )
            wantEstimate(place)
            host.changed()
        }
    }

    /**
     * The estimate's line for what the place shows: its sentences, or that it is counting, and whether it is for what
     * shows now (a line for something else is drawn dimmed, keeping its height). null when no line shows: Off, "Same
     * as", or an answer that never came.
     */
    fun estimateLine(
        place: Place,
        locale: Locale,
    ): EstimateLine? {
        val shown = shown(place)?.takeIf { it.sends } ?: return null
        val estimate = estimates[place.key]
        val wanted = shown.estimateKey
        if (estimate != null && !estimate.loading && estimate.key == wanted && estimate.answer == null) return null
        val sentences = estimate?.answer?.let { TeamRuleEditor.estimateSentences(it, estimate.trigger ?: shown.trigger, locale) }.orEmpty()
        val current = estimate?.answer != null && estimate.key == wanted && !estimate.loading
        return EstimateLine(sentences.ifEmpty { listOf(Sentence(text = R.string.team_rule_counting)) }, current)
    }
}
