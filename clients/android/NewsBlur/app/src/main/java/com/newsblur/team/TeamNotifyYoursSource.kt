package com.newsblur.team

import com.google.gson.JsonObject
import com.newsblur.domain.Feed
import com.newsblur.team.TeamNotifyYours.Control
import com.newsblur.team.TeamNotifyYours.OwnCheckup
import com.newsblur.team.TeamNotifyYours.OwnSaved
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * TeamNotifyYoursSource.kt: a teammate's own team notifications while their Notifications screen is open
 * (viewModel/NotificationsViewModel.kt), the web's assetmodel.js save_team_notify_choice and
 * views/team_notify_checkup_view.js, and iOS's TeamNotifyYoursModel. A choice is shown at once and sent at once, one at
 * a time across every rule, so a later answer always holds the earlier choice; a refusal shows its words under its
 * block and the control goes back; the answer is laid on the app's feeds, so every site a folder's rule reaches shows
 * it. A team site's own setting saves with own=1 and only the last save out for a site is laid. "Your checkup" is read
 * once each time the screen opens, never for an account on no team.
 */
class TeamNotifyYoursSource(
    private val scope: CoroutineScope,
    private val host: Host,
) {
    /** What the source needs from the screen. */
    interface Host {
        /** The team the person holds a seat on, or null on no team, which asks nothing. */
        fun teamId(): Long?

        fun viewerId(): Long?

        suspend fun send(request: TeamRequests.Request): TeamApi.Answer

        /** Lays an answer's notifications_by_feed on the app's feeds and reads them again (TeamNotifyYours.layOnFeeds). */
        suspend fun lay(map: JsonObject)

        fun changed()
    }

    /** A choice not taken: the server's words, or null for "That change could not be saved". */
    data class ChoiceError(
        val message: String?,
    )

    /** A choice sent and not yet answered, by rule, as it leaves the rule: shown at once on every site the rule reaches. */
    val pending = mutableMapOf<Long, NotifyEntry>()
    val errors = mutableMapOf<Long, ChoiceError>()

    /** The rule whose block shows "Saved" for a moment. */
    var saved: Long? = null
        private set
    private var choiceOut = false

    /** An entry as its block shows it: with the choice still out, else as the app's feeds have it. */
    fun shown(entry: NotifyEntry): NotifyEntry = pending[entry.ruleId] ?: entry

    fun saving(ruleId: Long): Boolean = ruleId in pending

    /**
     * A press on a block's switch or chip. Nothing is sent for a required rule, for a press that changes nothing, or
     * while another choice is out. True when the choice went out.
     */
    fun press(
        entry: NotifyEntry,
        control: Control,
    ): Boolean {
        if (choiceOut) return false
        val teamId = host.teamId() ?: return false
        val change = TeamNotifyYours.choiceChange(entry, control) ?: return false
        choiceOut = true
        pending[entry.ruleId] = TeamNotifyYours.choiceApplied(entry, change)
        errors.remove(entry.ruleId)
        saved = null
        host.changed()
        scope.launch {
            val answer = host.send(TeamNotifyYours.choiceRequest(teamId, entry.ruleId, change))
            if (answer.ok) {
                (answer.body?.get("notifications_by_feed") as? JsonObject)?.let { host.lay(it) }
                TeamNotifySummary.forget()
                saved = entry.ruleId
            } else {
                errors[entry.ruleId] = ChoiceError(answer.message?.takeIf { answer.code != null && it.isNotBlank() })
            }
            pending.remove(entry.ruleId)
            choiceOut = false
            host.changed()
            if (saved == entry.ruleId) {
                delay(TeamNotifyYours.SAVED_MILLIS)
                if (saved == entry.ruleId) {
                    saved = null
                    host.changed()
                }
            }
        }
        return true
    }

    // ===== The own setting on a team site =====

    // TeamNotifyYoursSource.kt: the row's feed while a save of it is out, by site, so a redraw keeps showing it; and
    // which save is the last out, by site.
    private val ownShown = mutableMapOf<String, Feed>()
    private val ownSaves = mutableMapOf<String, Int>()

    /** A refused or lost own save, for the screen to say once: the server's words, or null for the connection line. */
    data class Notice(
        val message: String?,
    )

    private var notice: Notice? = null

    fun takeNotice(): Notice? = notice.also { notice = null }

    /** The feed a site's own row shows: one whose save is out, else its own setting (TeamNotifyYours.ownFeed). */
    fun ownRow(feed: Feed): Feed = feed.feedId?.let { ownShown[it] } ?: TeamNotifyYours.ownFeed(feed)

    /**
     * The own row of a team site changed: its channels, its filter (filterOnly), or How often (chosenFrequency). It saves
     * at once with own=1, except a filter chosen while no channel is on, which waits for a channel, as it sends nothing
     * the server keeps. False for a site that is no team's, which saves as before (FeedUtils.updateFeedNotifications).
     */
    fun ownChanged(
        row: Feed,
        chosenFrequency: String?,
        filterOnly: Boolean,
    ): Boolean {
        if (!TeamNotifyYours.isTeamSite(row)) return false
        val feedId = row.feedId ?: return true
        ownShown[feedId] = row
        if (filterOnly && row.notificationTypes.isNullOrEmpty()) return true
        val save = (ownSaves[feedId] ?: 0) + 1
        ownSaves[feedId] = save
        val request = TeamNotifyYours.ownRequest(feedId, row.notificationTypes.orEmpty().toList(), row.notificationFilter, chosenFrequency)
        scope.launch {
            val answer = host.send(request)
            if (ownSaves[feedId] != save) return@launch
            when (val outcome = TeamNotifyYours.ownSaved(answer)) {
                is OwnSaved.Laid -> host.lay(outcome.map)
                is OwnSaved.Refused -> notice = Notice(outcome.message)
                OwnSaved.Failed -> notice = Notice(null)
            }
            if (ownSaves[feedId] == save) ownShown.remove(feedId)
            host.changed()
        }
        return true
    }

    // ===== Your checkup =====

    var checkup: OwnCheckup = OwnCheckup.Hidden
        private set
    private var checkupJob: Job? = null

    /** The screen opened: "Your checkup" is asked for once, with own=1. Nothing is asked for an account on no team. */
    fun screenOpened() {
        val teamId = host.teamId() ?: return
        checkupJob?.cancel()
        checkup = OwnCheckup.Loading
        host.changed()
        checkupJob =
            scope.launch {
                val answer = host.send(TeamNotifyYours.ownCheckupRequest(teamId))
                checkup = TeamNotifyYours.ownCheckup(answer, host.viewerId())
                host.changed()
            }
    }

    // ===== Reading together notice choices (Step 17 Q7) + Schedules and alerts & weekly report (Step 18 Q11/Q12/Q14) =====

    var noticeChoices: TeamNoticeChoices = TeamNoticeChoices.DEFAULTS
        private set
    var noticeChoicesSaving: Boolean = false
        private set
    var noticeChoicesSaved: Boolean = false
        private set
    var noticeChoicesError: String? = null
        private set

    var scheduleNoticeChoices: TeamScheduleNoticeChoices = TeamScheduleNoticeChoices.DEFAULTS
        private set
    var scheduleNoticeChoicesSaving: Boolean = false
        private set
    var scheduleNoticeChoicesSaved: Boolean = false
        private set
    var scheduleNoticeChoicesError: String? = null
        private set

    var coverageReportEnabled: Boolean? = null
        private set
    var coverageReportSaving: Boolean = false
        private set
    var coverageReportSaved: Boolean = false
        private set
    var coverageReportError: String? = null
        private set

    // ===== Personal quiet hours (Step 19, TeamNotifyYoursViews.kt) =====
    var quietHours: TeamQuietHoursPayload? = null
        private set
    var quietHoursSaving: Boolean = false
        private set
    var quietHoursSaved: Boolean = false
        private set
    var quietHoursError: String? = null
        private set

    private var noticeChoicesLoaded = false
    private var quietHoursLoaded = false

    fun loadNoticeChoicesIfNeeded() {
        if (noticeChoicesLoaded || host.teamId() == null) return
        noticeChoicesLoaded = true
        scope.launch {
            val answer = host.send(TeamRequests.Request("/team/notices/choices", emptyList(), post = false))
            if (answer.ok) {
                val body = answer.body
                var updated = false
                (body?.get("choices") as? JsonObject)?.let {
                    noticeChoices = TeamNoticeChoices.fromJson(it)
                    updated = true
                }
                (body?.get("schedule_choices") as? JsonObject)?.let {
                    scheduleNoticeChoices = TeamScheduleNoticeChoices.fromJson(it)
                    updated = true
                }
                body?.get("coverage_report")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.let {
                    coverageReportEnabled = it.asBoolean
                    updated = true
                }
                if (updated) host.changed()
            }
        }
    }

    fun toggleNoticeChoice(channel: String) {
        if (noticeChoicesSaving || host.teamId() == null) return
        val prev = noticeChoices
        val next =
            when (channel) {
                "phone" -> prev.copy(phone = !prev.phone)
                "browser" -> prev.copy(browser = !prev.browser)
                "email" -> prev.copy(email = !prev.email)
                else -> return
            }
        noticeChoices = next
        noticeChoicesSaving = true
        noticeChoicesSaved = false
        noticeChoicesError = null
        host.changed()
        scope.launch {
            val answer =
                host.send(
                    TeamRequests.Request(
                        path = "/team/notices/choices",
                        params =
                            listOf(
                                "phone" to if (next.phone) "1" else "0",
                                "browser" to if (next.browser) "1" else "0",
                                "email" to if (next.email) "1" else "0",
                            ),
                        post = true,
                    ),
                )
            noticeChoicesSaving = false
            if (answer.ok) {
                (answer.body?.get("choices") as? JsonObject)?.let { noticeChoices = TeamNoticeChoices.fromJson(it) }
                noticeChoicesSaved = true
                host.changed()
                delay(TeamNotifyYours.SAVED_MILLIS)
                noticeChoicesSaved = false
                host.changed()
            } else {
                noticeChoices = prev
                noticeChoicesError = answer.message?.takeIf { it.isNotBlank() }
                host.changed()
            }
        }
    }

    fun toggleScheduleNoticeChoice(channel: String) {
        if (scheduleNoticeChoicesSaving || host.teamId() == null) return
        val prev = scheduleNoticeChoices
        val next =
            when (channel) {
                "phone" -> prev.copy(phone = !prev.phone)
                "browser" -> prev.copy(browser = !prev.browser)
                "email" -> prev.copy(email = !prev.email)
                else -> return
            }
        scheduleNoticeChoices = next
        scheduleNoticeChoicesSaving = true
        scheduleNoticeChoicesSaved = false
        scheduleNoticeChoicesError = null
        host.changed()
        scope.launch {
            val answer = host.send(TeamScheduleRequests.saveScheduleNoticeChoices(next))
            scheduleNoticeChoicesSaving = false
            if (answer.ok) {
                (answer.body?.get("schedule_choices") as? JsonObject)?.let {
                    scheduleNoticeChoices = TeamScheduleNoticeChoices.fromJson(it)
                }
                scheduleNoticeChoicesSaved = true
                host.changed()
                delay(TeamNotifyYours.SAVED_MILLIS)
                scheduleNoticeChoicesSaved = false
                host.changed()
            } else {
                scheduleNoticeChoices = prev
                scheduleNoticeChoicesError = answer.message?.takeIf { it.isNotBlank() }
                host.changed()
            }
        }
    }

    fun toggleCoverageReport(enabled: Boolean) {
        val teamId = host.teamId() ?: return
        if (coverageReportSaving) return
        val prev = coverageReportEnabled
        coverageReportEnabled = enabled
        coverageReportSaving = true
        coverageReportSaved = false
        coverageReportError = null
        host.changed()
        scope.launch {
            val answer = host.send(TeamScheduleRequests.coverageReport(teamId, enabled))
            coverageReportSaving = false
            if (answer.ok) {
                answer.body?.get("coverage_report")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.let {
                    coverageReportEnabled = it.asBoolean
                }
                coverageReportSaved = true
                host.changed()
                delay(TeamNotifyYours.SAVED_MILLIS)
                coverageReportSaved = false
                host.changed()
            } else {
                coverageReportEnabled = prev
                coverageReportError = answer.message?.takeIf { it.isNotBlank() }
                host.changed()
            }
        }
    }

    /** TeamNotifyYoursSource.kt: loads team + personal quiet hours once when "From your team" renders. */
    fun loadPersonalQuietHoursIfNeeded() {
        val teamId = host.teamId() ?: return
        if (quietHoursLoaded) return
        quietHoursLoaded = true
        scope.launch {
            val answer = host.send(TeamAlertRequests.getQuietHours(teamId))
            if (answer.ok) {
                TeamQuietHoursPayload.from(answer.body)?.let {
                    quietHours = it
                    host.changed()
                }
            }
        }
    }

    /** TeamNotifyYoursSource.kt: saves or clears this teammate's personal quiet hours (POST /team/quiet_hours/personal). */
    fun savePersonalQuietHours(
        startMinute: Int?,
        endMinute: Int?,
        timezone: String?,
    ) {
        val teamId = host.teamId() ?: return
        if (quietHoursSaving) return
        quietHoursSaving = true
        quietHoursSaved = false
        quietHoursError = null
        host.changed()
        scope.launch {
            val answer = host.send(TeamAlertRequests.savePersonalQuietHours(teamId, startMinute, endMinute, timezone))
            quietHoursSaving = false
            if (answer.ok) {
                TeamQuietHoursPayload.from(answer.body)?.let { quietHours = it }
                quietHoursSaved = true
                host.changed()
                delay(TeamNotifyYours.SAVED_MILLIS)
                quietHoursSaved = false
                host.changed()
            } else {
                quietHoursError = answer.message?.takeIf { it.isNotBlank() }
                host.changed()
            }
        }
    }
}
