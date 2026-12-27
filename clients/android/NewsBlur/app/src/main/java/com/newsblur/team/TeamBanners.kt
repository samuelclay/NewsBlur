package com.newsblur.team

import android.content.Context

/**
 * TeamBanners.kt: which banner a story list opens with, the web's team_banner_place
 * (media/js/newsblur/views/story_titles_view.js). A team folder's river gets one by how its sites are read for the
 * viewer, never promising more privacy than the least private site in it; a team site gets one by its own read mode,
 * naming the team folder it is in. Every other list, a folder of the person's own holding a team site included, gets
 * none: its team stories carry their own pills.
 */
object TeamBanners {
    /** A team folder's banner, or null when the folder is one of the person's own. path is its titles from the top. */
    fun forFolder(
        team: TeamState,
        path: List<String>,
        viewerId: Long?,
    ): TeamReadStatus.Banner? {
        val folder = team.folderAtPath(path) ?: return null
        val reading = TeamReadStatus.riverReading(folder, team.folders.values, team.subtreeFeeds(folder), team.sites, team.siteReaders)
        return TeamReadStatus.banner(false, folder, reading.mode, reading.people, reading.sharedSites, team, viewerId)
    }

    /** A team site's banner, or null for a site that isn't the team's. */
    fun forSite(
        team: TeamState,
        feedId: String,
        viewerId: Long?,
    ): TeamReadStatus.Banner? {
        val mode = team.siteMode(feedId) ?: return null
        // TeamBanners.kt: a site in two team folders is named by one read in the site's own mode, which is how the
        // viewer reads it, or else by the first.
        val holding = team.foldersHolding(feedId)
        val placedIn = holding.firstOrNull { it.readMode == mode } ?: holding.firstOrNull()
        val folder = placedIn ?: team.root ?: return null
        val people =
            when (mode) {
                TeamState.MODE_SHARED -> team.siteReaders[feedId].orEmpty().size
                TeamState.MODE_RECEIPTS -> team.siteReceivers[feedId].orEmpty().size
                else -> TeamReadStatus.audienceCount(folder, team.members)
            }
        return TeamReadStatus.banner(true, folder, mode, people, 0, team, viewerId)
    }

    /** What StoryViewAdapter.kt draws for the F4 quiet status bar, `?` explainer, and conditional alert strip. */
    data class Content(
        val title: String,
        val sentence: String,
        val assigned: String?,
        val assignees: List<TeamMember>,
        // TeamBanners.kt: a team folder's banner for someone who may edit the team's folders links to its settings in
        // the team dialog (TeamDialogActivity.kt), naming the folder by its id.
        val settingsFolder: TeamFolder? = null,
        // TeamBanners.kt: a team folder's banner says its notifications for every teammate (TeamRuleEditor.bannerLine).
        val notify: Notify? = null,
        // TeamBanners.kt: teammates reading this folder right now (Step 17 presence, null on personal folders).
        val presenceText: String? = null,
        // TeamBanners.kt: Step 18 schedule duty chip, shift-end handoff prompt, and pinned handoff note.
        val teamId: Long? = null,
        val folderId: Long? = null,
        val folderTitle: String? = null,
        val hasSchedule: Boolean = false,
        val dutyText: String? = null,
        val dutyFallback: Boolean = false,
        val shiftEndPromptText: String? = null,
        val handoffNote: TeamHandoffNote? = null,
        // TeamBanners.kt: F4 compact status bar identity + read mode + conditional schedule/rotation signals.
        val teamName: String = "",
        val compactMode: String = "",
        val scheduleGapNow: Boolean = false,
        val scheduleGapHours: Double = 0.0,
        val canHandItOn: Boolean = false,
        val eligibleForHandOn: List<TeamMember> = emptyList(),
    )

    /** Pure F4 Tier 2 decision: whether the conditional hairline alert strip appears and which signals populate it. */
    data class AlertSignals(
        val unackedMustReads: Int = 0,
        val hasScheduleGap: Boolean = false,
        val hasShiftEndPrompt: Boolean = false,
        val hasHandoffNote: Boolean = false,
        val hasRotationHandOn: Boolean = false,
        val hasPresence: Boolean = false,
        val rankedForTeam: Boolean = false,
    ) {
        val visible: Boolean
            get() =
                unackedMustReads > 0 ||
                    hasScheduleGap ||
                    hasShiftEndPrompt ||
                    hasHandoffNote ||
                    hasRotationHandOn ||
                    hasPresence ||
                    rankedForTeam
    }

    /** Decides whether the F4 conditional alert strip should show for this folder header. */
    fun evaluateAlerts(
        content: Content,
        unackedMustReads: Int = 0,
        rankedForTeam: Boolean = false,
    ): AlertSignals =
        AlertSignals(
            unackedMustReads = unackedMustReads.coerceAtLeast(0),
            hasScheduleGap = content.scheduleGapNow || content.scheduleGapHours > 0.0,
            hasShiftEndPrompt = !content.shiftEndPromptText.isNullOrBlank(),
            hasHandoffNote = content.handoffNote != null,
            hasRotationHandOn = content.canHandItOn,
            hasPresence = !content.presenceText.isNullOrBlank(),
            rankedForTeam = rankedForTeam,
        )

    /** Paragraphs shown inside the `?` explainer dialog for a team folder or site header. */
    fun explainerParagraphs(content: Content): List<String> =
        listOfNotNull(
            content.sentence.takeIf { it.isNotBlank() },
            content.assigned?.takeIf { it.isNotBlank() },
            content.dutyText?.takeIf { it.isNotBlank() },
        )

    /** What a team folder's notifications line is read for: the team, the folder and the folders holding it, nearest first. */
    data class Notify(
        val teamId: Long,
        val folderId: Long,
        val folderIds: List<Long>,
        val title: String,
    )

    /** The notifications line's place for a team folder with an id, or null. */
    fun notifyFor(
        team: TeamState,
        folderPath: List<String>,
    ): Notify? {
        val folder = team.folderAtPath(folderPath) ?: return null
        val folderId = folder.id ?: return null
        val chain = (folderPath.size downTo 1).mapNotNull { team.folderAtPath(folderPath.take(it))?.id }.distinct()
        return Notify(team.teamId, folderId, chain, folder.title)
    }

    fun content(
        context: Context,
        team: TeamState,
        banner: TeamReadStatus.Banner,
        folderPath: List<String>? = null,
        viewerId: Long? = null,
    ): Content {
        val text = TeamText(context)
        val folder = folderPath?.let { team.folderAtPath(it) }?.takeIf { team.canEdit && it.id != null }
        val targetFolder = folderPath?.let { team.folderAtPath(it) }
        val presenceIds =
            targetFolder?.let {
                TeamStoryRules.presenceForFolder(
                    folderId = it.id,
                    presence = TeamStateStore.presence(),
                    viewerId = viewerId,
                    readMode = it.readMode,
                )
            }.orEmpty()
        val handoffNote = targetFolder?.id?.let { TeamStateStore.handoffForFolder(it) }
        val dutyText =
            if (targetFolder?.schedule != null) {
                val names = targetFolder.onDuty.mapNotNull { team.member(it)?.username }
                when {
                    names.isNotEmpty() -> context.getString(com.newsblur.R.string.team_schedule_on_duty_now, names.joinToString(", "))
                    targetFolder.scheduleFallback -> context.getString(com.newsblur.R.string.team_schedule_on_duty_fallback)
                    else -> context.getString(com.newsblur.R.string.team_schedule_on_duty_none)
                }
            } else {
                null
            }
        val shiftPrompt =
            targetFolder?.let {
                TeamScheduleRules.shiftEndPrompt(it, viewerId, System.currentTimeMillis() / 1000L, handoffNote)
            }
        val shiftPromptText =
            shiftPrompt?.let {
                if (it.minutesLeft > 1) {
                    context.getString(com.newsblur.R.string.team_handoff_shift_ending, it.minutesLeft)
                } else {
                    context.getString(com.newsblur.R.string.team_handoff_shift_ending_soon)
                }
            }
        val scheduleGapNow = targetFolder?.schedule != null && targetFolder.onDuty.isEmpty()
        val scheduleGapHours =
            if (targetFolder?.schedule != null && targetFolder.schedule.kind == "timetable") {
                TeamScheduleRules.buildDaysGrid(targetFolder.schedule.shifts) { uid ->
                    team.member(uid)?.username ?: "#$uid"
                }.gapHours
            } else {
                0.0
            }
        val canHandItOn =
            targetFolder?.schedule?.kind == "rotation" &&
                (team.canEdit || (viewerId != null && viewerId in targetFolder.onDuty))
        val eligibleForHandOn =
            if (canHandItOn) {
                val aud = targetFolder?.audience
                if (aud == null) team.members else team.members.filter { it.userId in aud }
            } else {
                emptyList()
            }
        return Content(
            title = text.bannerTitle(banner.title),
            sentence = text.bannerSentence(banner.sentence),
            assigned = text.bannerAssigned(banner.assigned),
            assignees = banner.assigneeIds.mapNotNull { team.member(it) },
            settingsFolder = folder,
            notify = folderPath?.let { notifyFor(team, it) },
            presenceText = presenceIds.takeIf { it.isNotEmpty() }?.let { TeamStoryRules.presenceLineText(it, team.members, strings = TeamStoryStrings.from(context)) },
            teamId = team.teamId,
            folderId = targetFolder?.id,
            folderTitle = targetFolder?.title,
            hasSchedule = targetFolder?.schedule != null,
            dutyText = dutyText,
            dutyFallback = targetFolder?.scheduleFallback == true && targetFolder.onDuty.isEmpty(),
            shiftEndPromptText = shiftPromptText,
            handoffNote = handoffNote,
            teamName = banner.title.team,
            compactMode = text.compactReadMode(banner.sentence),
            scheduleGapNow = scheduleGapNow,
            scheduleGapHours = scheduleGapHours,
            canHandItOn = canHandItOn,
            eligibleForHandOn = eligibleForHandOn,
        )
    }
}
