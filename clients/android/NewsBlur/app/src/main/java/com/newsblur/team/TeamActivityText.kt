package com.newsblur.team

import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R

/**
 * TeamActivityText.kt: one entry of the team's Activity log as a sentence in the reader's language, the web's
 * reader_team.js activity_message for every action the server logs (apps/team, TeamActivity.log and
 * Team._end_transfer). A sentence is a string or plural resource and its arguments in order (%1$s, %2$s...), the
 * names set in bold where TeamText.kt draws it. Changes staff make are NewsBlur staff's, whoever on staff made them. A
 * member's log counts only the sites they see (apps/team/reads.py as_seen_by_member).
 */
object TeamActivityText {
    sealed interface Arg {
        /** A name or other value as the server sent it. */
        data class Text(
            val value: String,
            val bold: Boolean = true,
        ) : Arg

        /** Words of the app's own, such as "a site" where the server sent no title. */
        data class Res(
            @StringRes val id: Int,
            val bold: Boolean = true,
        ) : Arg

        /** A count with its noun, such as "3 stories", inside a longer sentence. */
        data class Plural(
            @PluralsRes val id: Int,
            val quantity: Int,
        ) : Arg

        /** A number alone, written the way the reader's language writes numbers, such as the 3 in "the 3 teammates". */
        data class Number(
            val value: Int,
            val bold: Boolean = false,
        ) : Arg

        /** Usernames joined the way the reader's language joins a list, such as "maya, devon and priya". */
        data class Names(
            val names: List<String>,
            val bold: Boolean = true,
        ) : Arg

        /**
         * Counts with their words, joined the way the reader's language lists units, such as "3 sites moved, 1 folder
         * added" (the web's Intl.ListFormat of type unit, common/team_reorganize.js list_changes).
         */
        data class Units(
            val counts: List<Plural>,
        ) : Arg

        /**
         * A day as the reader's language writes a month and its day, in the reader's own zone, such as November 28
         * (reader_team.js notification_day), from a UTC moment in milliseconds.
         */
        data class Day(
            val millis: Long,
            val bold: Boolean = false,
        ) : Arg

        /**
         * Values of any kind joined the way the reader's language joins a list, such as "Courts, the team's top level
         * folder and 1 place you don't get" (TeamChannels.kt), where a name and the app's own words are listed together.
         */
        data class Joined(
            val items: List<Arg>,
            val bold: Boolean = true,
        ) : Arg

        /**
         * A whole sentence of the app's own said as one value of another, such as "#courts-alerts (Courts, Transit)" in
         * a list of a Slack workspace's channels (TeamChannelSlack.kt).
         */
        data class Said(
            val sentence: Sentence,
            val bold: Boolean = false,
        ) : Arg
    }

    /**
     * A string resource, or a plural resource with its quantity, and its arguments in order. following are whole
     * sentences said after it, each with its own resource and arguments, so a translator never sees a sentence glued
     * from parts. ended gives the sentence its full stop (team_activity_sentence_ended), for an Activity entry whose
     * own words end without one when sentences follow it ("They also post to...").
     */
    data class Sentence(
        @StringRes val text: Int = 0,
        @PluralsRes val plural: Int = 0,
        val quantity: Int = 0,
        val args: List<Arg> = emptyList(),
        val following: List<Sentence> = emptyList(),
        val ended: Boolean = false,
    )

    // TeamActivityText.kt: the team's AI reorganization of its folders and its undo (apps/team/reorganize.py ACTION and
    // UNDO_ACTION), which the server lists to the owner and managers only.
    const val REORGANIZED = "folders_reorganized"
    const val REORGANIZATION_UNDONE = "folders_reorganization_undone"

    // TeamActivityText.kt: an apply's counts, in the order the web lists them (common/team_reorganize.js CHANGE_COUNTS),
    // each with its words.
    private val REORGANIZE_CHANGES =
        listOf(
            "moved" to R.plurals.team_activity_reorganize_moved,
            "copied" to R.plurals.team_activity_reorganize_copied,
            "folders_created" to R.plurals.team_activity_reorganize_folders_created,
            "folders_changed" to R.plurals.team_activity_reorganize_folders_changed,
            "folders_merged" to R.plurals.team_activity_reorganize_folders_merged,
            "folders_removed" to R.plurals.team_activity_reorganize_folders_removed,
            "muted" to R.plurals.team_activity_reorganize_muted,
            "unsubscribed" to R.plurals.team_activity_reorganize_unsubscribed,
            "added" to R.plurals.team_activity_reorganize_added,
            "icons" to R.plurals.team_activity_reorganize_icons,
        )

    // TeamActivityText.kt: why an undo of the team's reorganization left something as it was (left_items in
    // apps/team/reorganize.py, common/team_reorganize.js UNDO_LEFT_REASONS), each with its sentence.
    private val REORGANIZE_LEFT_REASONS =
        listOf(
            "not_covered" to R.plurals.team_activity_reorganize_left_not_covered,
            "left_team" to R.plurals.team_activity_reorganize_left_left_team,
            "folder_gone" to R.plurals.team_activity_reorganize_left_folder_gone,
            "site_limit" to R.plurals.team_activity_reorganize_left_site_limit,
            "kept_for_teammates" to R.plurals.team_activity_reorganize_left_kept_for_teammates,
            "would_cycle" to R.plurals.team_activity_reorganize_left_would_cycle,
        )

    private val REORGANIZE_RULE_CHANGES =
        listOf(
            "rules_moved" to R.plurals.team_activity_reorganize_rules_moved,
            "rules_removed" to R.plurals.team_activity_reorganize_rules_removed,
        )

    // TeamActivityText.kt: the team's notification limits in the order the Notifications tab lists them
    // (apps/team/notify_rules.py LIMITS), each with its phrase at a number.
    private val NOTIFICATION_LIMITS =
        listOf(
            "notify_hourly_limit" to R.plurals.team_activity_notify_limit_notify_hourly,
            "notify_fetch_limit" to R.plurals.team_activity_notify_limit_notify_fetch,
            "source_hourly_limit" to R.plurals.team_activity_notify_limit_source_hourly,
            "channel_hourly_limit" to R.plurals.team_activity_notify_limit_channel_hourly,
            "channel_fetch_limit" to R.plurals.team_activity_notify_limit_channel_fetch,
        )

    /** The team's reorganization an entry's Undo would undo (details.reorganization_id), or null for any other entry. */
    fun reorganizationId(entry: TeamActivityEntry): Long? =
        if (entry.action == REORGANIZED) entry.details?.long("reorganization_id")?.takeIf { it > 0 } else null

    /**
     * Whether an entry offers Undo of the team's reorganization (reader_team.js reorganize_undo_offered): only while the
     * server says it can be undone, which it says of one entry at most, and only to the owner and managers, whatever an
     * entry says, since a member may never undo it.
     */
    fun offersReorganizeUndo(
        entry: TeamActivityEntry,
        team: TeamPayload,
    ): Boolean = reorganizationId(entry) != null && entry.undoable == true && TeamDialogRules.sections(team).fullActivity

    /**
     * Whether entries hold the undo of that reorganization (a folders_reorganization_undone entry whose
     * details.reorganization_id is it), which tells an Undo whose answer was lost that it went through.
     */
    fun showsReorganizationUndone(
        entries: List<TeamActivityEntry>,
        reorganizationId: Long,
    ): Boolean = entries.any { it.action == REORGANIZATION_UNDONE && it.details?.long("reorganization_id") == reorganizationId }

    /** The last moment that entry can be undone, from undo_until, an Activity date read as UTC; null when it has none. */
    fun reorganizeUndoUntil(entry: TeamActivityEntry): Long? = TeamDialogRules.parseDate(entry.undoUntil)

    /** What Undo of the team's reorganization asks first, in the web's two sentences (team_reorganize.js undo_question). */
    fun reorganizeUndoQuestion(team: TeamPayload): Sentence =
        Sentence(
            text = R.string.team_activity_reorganize_undo_question,
            args = listOf(Arg.Text(team.name, bold = false)),
            following = listOf(Sentence(text = R.string.team_activity_reorganize_undo_question_text)),
        )

    /**
     * What an undo of the team's reorganization answered, a line for each count that isn't 0 (team_reorganize.js
     * undo_lines): how much went back, how much of that went back over a teammate's later change, what was left for each
     * reason, and what was left for a reason the app doesn't know; then each folder that came back under a numbered
     * title, its title in bold.
     */
    fun reorganizeUndoLines(outcome: TeamReorganizeOutcome): List<Sentence> {
        val lines = mutableListOf<Sentence>()

        fun count(
            @PluralsRes id: Int,
            count: Int,
        ) {
            if (count > 0) lines += Sentence(plural = id, quantity = count, args = listOf(Arg.Number(count)))
        }
        count(R.plurals.team_activity_reorganize_put_back, outcome.putBack)
        count(R.plurals.team_activity_reorganize_put_back_replaced, outcome.replaced)
        var known = 0
        for ((reason, id) in REORGANIZE_LEFT_REASONS) {
            val left = outcome.leftFor[reason] ?: 0
            known += left
            count(id, left)
        }
        count(R.plurals.team_activity_reorganize_left_other, outcome.left - known)
        for (title in outcome.renamed) lines += Sentence(text = R.string.team_activity_reorganize_renamed, args = listOf(Arg.Text(title)))
        return lines
    }

    // TeamActivityText.kt: the bulk reads that can be undone from Activity (apps/team/reads.py UNDOABLE_ACTIONS).
    val UNDOABLE_ACTIONS = setOf("sites_marked_read", "sites_marked_unread", "stories_marked_read")

    /** Whether an entry offers Undo: a bulk read whose undo record lasts (team_read_status.js activity_offers_undo). */
    fun offersUndo(entry: TeamActivityEntry): Boolean = undoId(entry) != null && entry.undoable == true

    /** The undo record of a bulk read entry, or null for any other entry. */
    fun undoId(entry: TeamActivityEntry): Long? =
        if (entry.action in UNDOABLE_ACTIONS) entry.details?.long("undo_id")?.takeIf { it > 0 } else null

    /** What Activity asks before it undoes a bulk read (reader_team.js activity_undo_question). */
    @StringRes
    fun undoQuestion(entry: TeamActivityEntry): Int =
        if (entry.action ==
            "sites_marked_unread"
        ) {
            R.string.team_activity_undo_question_unread
        } else {
            R.string.team_activity_undo_question_read
        }

    fun sentence(
        entry: TeamActivityEntry,
        members: List<TeamPayloadMember>,
        viewerRole: String,
    ): Sentence {
        val details = entry.details ?: JsonObject()
        val actor: Arg = entry.actor?.takeIf { it.isNotBlank() }?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_someone)
        val path = details.strings("folder_path")
        val parentPath = path.dropLast(1)
        val folder = folderArg(path)
        val site: Arg = details.string("feed_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_site)
        val named = named(details, members)
        val teammate: Arg = named?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_teammate)
        val plan = Arg.Res(TeamDialogRules.planName(details.string("plan")))

        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        return when (entry.action) {
            "folder_created" ->
                if (parentPath.isNotEmpty()) {
                    text(R.string.team_activity_folder_created_inside, actor, folder, folderArg(parentPath))
                } else {
                    text(R.string.team_activity_folder_created, actor, folder)
                }
            "folder_renamed" -> text(R.string.team_activity_folder_renamed, actor, folderArg(details.strings("old_path")), folder)
            "folder_moved" ->
                if (parentPath.isNotEmpty()) {
                    text(R.string.team_activity_folder_moved_into, actor, folder, folderArg(parentPath))
                } else {
                    text(R.string.team_activity_folder_moved_top, actor, folder)
                }
            // TeamActivityText.kt: rules counts the notification rules that went with the folder: its own, those of the
            // folders inside it, and those of its sites no other team folder holds (apps/team/folder_edits.py).
            "folder_deleted" ->
                details.int("rules")?.takeIf { it > 0 }?.let { rules ->
                    plural(R.plurals.team_activity_folder_deleted_rules, rules, actor, folder, Arg.Number(rules))
                } ?: text(R.string.team_activity_folder_deleted, actor, folder)
            "folder_audience_changed" ->
                if (details.string("audience") == "chosen") {
                    text(
                        R.string.team_activity_folder_shared_with,
                        actor,
                        folder,
                        Arg.Text(details.strings("usernames").joinToString(", ")),
                    )
                } else {
                    text(R.string.team_activity_folder_shared_everyone, actor, folder)
                }
            "folder_assignees_changed" -> {
                val usernames = details.strings("usernames")
                if (usernames.isNotEmpty()) {
                    text(R.string.team_activity_folder_assigned, actor, folder, Arg.Text(usernames.joinToString(", ")))
                } else {
                    text(R.string.team_activity_folder_unassigned, actor, folder)
                }
            }
            "folder_icon_changed" ->
                if (details.string("icon_type") == "none") {
                    text(R.string.team_activity_folder_icon_removed, actor, folder)
                } else {
                    text(R.string.team_activity_folder_icon_changed, actor, folder)
                }
            "folder_read_mode_changed" ->
                when (details.string("read_mode")) {
                    "receipts" -> text(R.string.team_activity_folder_mode_receipts, actor, folder)
                    "personal" -> text(R.string.team_activity_folder_mode_personal, actor, folder)
                    else -> text(R.string.team_activity_folder_mode_shared, actor, folder)
                }
            "site_added" -> text(R.string.team_activity_site_added, actor, site, folder)
            // TeamActivityText.kt: rules is set when the site's notification rule went with it, out of the last team
            // folder that held it (apps/team/sites.py remove_site_rules).
            "site_removed" ->
                if ((details.int("rules") ?: 0) > 0) {
                    text(R.string.team_activity_site_removed_rule, actor, site, folder)
                } else {
                    text(R.string.team_activity_site_removed, actor, site, folder)
                }
            "site_moved" -> text(R.string.team_activity_site_moved, actor, site, folderArg(details.strings("from_path")), folder)
            "site_muted" -> {
                val days = details.int("days")
                if (days != null && days > 0) {
                    plural(R.plurals.team_activity_site_muted_days, days, actor, site, Arg.Text(days.toString(), bold = false))
                } else {
                    text(R.string.team_activity_site_muted, actor, site)
                }
            }
            "site_unmuted" -> text(R.string.team_activity_site_unmuted, actor, site)
            "site_renamed" ->
                details.string("title")?.let { text(R.string.team_activity_site_renamed_to, actor, site, Arg.Text(it)) }
                    ?: text(R.string.team_activity_site_renamed, actor, site)
            "moved_to_team" ->
                when {
                    details.string("kind") == "site" -> text(R.string.team_activity_moved_site_to_team, actor, site, folder)
                    details.bool("joined") -> text(R.string.team_activity_moved_folder_into, actor, folder)
                    else -> text(R.string.team_activity_moved_folder_to_team, actor, folder)
                }
            "team_created" -> text(R.string.team_activity_team_created, actor, Arg.Text(details.string("name").orEmpty()), plan)
            "team_renamed" ->
                text(
                    R.string.team_activity_team_renamed,
                    actor,
                    Arg.Text(details.string("old_name").orEmpty()),
                    Arg.Text(details.string("name").orEmpty()),
                )
            "invite_sent" ->
                text(
                    if (details.string("role") ==
                        TeamDialogRules.ROLE_MANAGER
                    ) {
                        R.string.team_activity_invited_manager
                    } else {
                        R.string.team_activity_invited_member
                    },
                    actor,
                    Arg.Text(details.string("email").orEmpty()),
                )
            "invite_revoked" -> text(R.string.team_activity_invite_revoked, actor, Arg.Text(details.string("email").orEmpty()))
            "join_link_created" ->
                text(
                    if (details.bool("replaced")) R.string.team_activity_join_link_replaced else R.string.team_activity_join_link_created,
                    actor,
                )
            "join_link_revoked" -> text(R.string.team_activity_join_link_revoked, actor)
            "member_joined" ->
                when {
                    details.string("via") == "link" -> text(R.string.team_activity_joined_link, actor)
                    // TeamActivityText.kt: a first sign in through the team's provider (apps/team/sso_people.py).
                    details.string("via") == "sso" -> text(R.string.team_activity_joined_sso, actor)
                    details.string("role") == TeamDialogRules.ROLE_MANAGER -> text(R.string.team_activity_joined_email_manager, actor)
                    else -> text(R.string.team_activity_joined_email, actor)
                }
            // TeamActivityText.kt: a leave or a removal that closed an account the team's single sign-on made says so
            // (apps/team/sso_accounts.py adds account_closed: true, and leaves it out otherwise).
            "member_left" ->
                if (details.bool("account_closed")) {
                    text(R.string.team_activity_member_left_closed, actor)
                } else {
                    text(R.string.team_activity_member_left, actor)
                }
            // TeamActivityText.kt: a seat the team's directory ended is logged with no actor and via scim (apps/team/scim.py).
            "member_removed" ->
                when {
                    details.string("via") == "scim" && details.bool("account_closed") ->
                        text(R.string.team_activity_directory_removed_closed, teammate)
                    details.string("via") == "scim" -> text(R.string.team_activity_directory_removed, teammate)
                    details.bool("account_closed") -> text(R.string.team_activity_member_removed_closed, actor, teammate)
                    else -> text(R.string.team_activity_member_removed, actor, teammate)
                }
            "role_changed" ->
                text(
                    if (details.string("role") ==
                        TeamDialogRules.ROLE_MANAGER
                    ) {
                        R.string.team_activity_made_manager
                    } else {
                        R.string.team_activity_made_member
                    },
                    actor,
                    teammate,
                )
            "transfer_requested" -> text(R.string.team_activity_transfer_requested, actor, teammate)
            "transfer_cancelled" ->
                if (named != null) {
                    text(R.string.team_activity_transfer_cancelled_named, actor, Arg.Text(named))
                } else {
                    text(R.string.team_activity_transfer_cancelled, actor)
                }
            "transfer_declined" -> text(R.string.team_activity_transfer_declined, actor)
            "transfer_expired" ->
                if (named !=
                    null
                ) {
                    text(R.string.team_activity_transfer_expired_named, Arg.Text(named))
                } else {
                    text(R.string.team_activity_transfer_expired)
                }
            "ownership_transferred" -> text(R.string.team_activity_ownership_transferred, actor, teammate)
            // TeamActivityText.kt: the team's owner sets its maximum size, and so can staff (apps/team/models.py
            // Team.set_seat_limit). Someone on the team is named; staff, or an owner who has since left, are not
            // (reader_team.js).
            "seat_limit_changed" -> {
                val limit = details.int("seat_limit") ?: 0
                val lowered = limit < (details.int("old_seat_limit") ?: 0)
                val size = Arg.Text(limit.toString(), bold = false)
                val byTeammate = entry.actor != null && members.any { it.userId == entry.actorId }
                when {
                    byTeammate && lowered -> text(R.string.team_activity_size_lowered_by, actor, size)
                    byTeammate -> text(R.string.team_activity_size_raised_by, actor, size)
                    lowered -> text(R.string.team_activity_size_lowered, size)
                    else -> text(R.string.team_activity_size_raised, size)
                }
            }
            "plan_changed" -> text(R.string.team_activity_plan_changed, plan)
            "comp_started" -> text(R.string.team_activity_comp_started, plan)
            "comp_ended" -> text(R.string.team_activity_comp_ended)
            // TeamActivityText.kt: staff helping someone whose account the team's single sign-on closed
            // (apps/team/sso_recovery.py staff_send_closed_sites and staff_open_closed_account), naming the account alone.
            "staff_sent_closed_sites" -> text(R.string.team_activity_staff_sent_closed_sites, teammate)
            "staff_opened_closed_account" -> text(R.string.team_activity_staff_opened_closed_account, teammate)
            "team_deactivated" -> text(R.string.team_activity_team_deactivated)
            "team_activated" -> text(R.string.team_activity_team_activated)
            "sites_marked_read" ->
                if (details.string("feed_title") != null) {
                    text(R.string.team_activity_marked_site_read, actor, site)
                } else {
                    val sites = details.int("sites") ?: 0
                    plural(R.plurals.team_activity_marked_sites_read, sites, actor, Arg.Text(sites.toString(), bold = false))
                }
            "sites_marked_unread" ->
                if (details.string("feed_title") != null) {
                    text(R.string.team_activity_marked_site_unread, actor, site)
                } else {
                    val sites = details.int("sites") ?: 0
                    plural(R.plurals.team_activity_marked_sites_unread, sites, actor, Arg.Text(sites.toString(), bold = false))
                }
            "stories_marked_read" -> {
                val stories = details.int("stories") ?: 0
                val sites = details.int("sites") ?: 0
                when {
                    details.string("feed_title") != null ->
                        plural(
                            R.plurals.team_activity_marked_stories_in_site,
                            stories,
                            actor,
                            site,
                            Arg.Text(stories.toString(), bold = false),
                        )
                    sites > 0 ->
                        text(
                            R.string.team_activity_marked_stories_in_sites,
                            actor,
                            Arg.Plural(R.plurals.team_activity_story_count, stories),
                            Arg.Plural(R.plurals.team_activity_site_count, sites),
                        )
                    else -> text(R.string.team_activity_marked_chosen_stories, actor)
                }
            }
            "sites_read_undone" -> undone(details, actor, site, viewerRole)
            "coverage_stale_days_changed" -> {
                val days = details.int("days")
                if (days != null && days > 0) {
                    plural(R.plurals.team_activity_coverage_days, days, actor, Arg.Text(days.toString(), bold = false))
                } else {
                    text(R.string.team_activity_coverage_changed, actor)
                }
            }
            "relevance_reset" -> text(R.string.team_activity_relevance_reset, actor)
            "members_edit_folders_changed" ->
                text(
                    if (details.bool("allowed")) R.string.team_activity_members_edit_on else R.string.team_activity_members_edit_off,
                    actor,
                )
            REORGANIZED -> reorganized(entry, details, actor)
            REORGANIZATION_UNDONE -> reorganizationUndone(entry, details, actor)
            "notification_rule_created",
            "notification_rule_changed",
            "notification_rule_required",
            "notification_rule_optional",
            "notification_rule_deleted",
            -> notificationRule(entry.action, details, actor)
            "notification_limits_changed" -> notificationLimits(details, actor)
            "channel_added",
            "channel_renamed",
            "channel_reconnected",
            "channel_secret_rolled",
            "channel_test_sent",
            "channel_resumed",
            "channel_removed",
            "channel_broken",
            "slack_connected",
            "slack_reconnected",
            "slack_disconnected",
            "slack_removed",
            -> channelEntry(entry.action, details, actor)
            // TeamActivityText.kt: a test sent to teammates (apps/team/notify_test_send.py), with the usernames it went
            // to, anyone skipped at their limit left out; an entry naming nobody says teammates.
            "notification_test_sent" -> {
                val usernames = details.strings("usernames")
                when {
                    details.bool("everyone") -> text(R.string.team_activity_notify_test_everyone, actor)
                    usernames.isNotEmpty() -> text(R.string.team_activity_notify_test_people, actor, Arg.Names(usernames))
                    else -> text(R.string.team_activity_notify_test_teammates, actor)
                }
            }
            in SINGLE_SIGN_ON -> singleSignOn(entry, details, actor, named) ?: unknown(entry, actor)
            in DIGESTS_AND_REPORTS -> digestsAndReports(entry, details, actor) ?: unknown(entry, actor)
            in SOURCES -> sources(entry, details, actor) ?: unknown(entry, actor)
            in SEARCH_AND_AI -> searchAndAi(entry, details, actor) ?: unknown(entry, actor)
            in ADMIN_AND_SECURITY -> adminAndSecurity(entry, details, actor) ?: unknown(entry, actor)
            in BILLING_INVOICES -> billingInvoices(entry, details, actor) ?: unknown(entry, actor)
            in INTEGRATIONS -> integrations(entry, details, actor) ?: unknown(entry, actor)
            else -> unknown(entry, actor)
        }
    }

    // TeamActivityText.kt: what an entry reads as when the app doesn't know its action, or a single sign-on entry lacks
    // what its sentence names (a domain entry with no name): who changed the team, or that it changed.
    private fun unknown(
        entry: TeamActivityEntry,
        actor: Arg,
    ): Sentence =
        if (entry.actor.isNullOrBlank()) {
            Sentence(text = R.string.team_activity_changed_unnamed)
        } else {
            Sentence(text = R.string.team_activity_changed, args = listOf(actor))
        }

    // TeamActivityText.kt: the single sign-on actions the server logs (the contract's Activity tables:
    // apps/team/sso_domains.py, sso_connection.py, sso_people.py, sso_require.py, sso_sessions.py and scim.py).
    private val SINGLE_SIGN_ON =
        setOf(
            "domain_added",
            "domain_verified",
            "domain_failing",
            "domain_unverified",
            "domain_removed",
            "sso_provider_saved",
            "sso_provider_removed",
            "sso_check_failing",
            "sso_check_recovered",
            "sso_linked",
            "sso_join_refused",
            "sso_joining_changed",
            "require_sso_on",
            "require_sso_off",
            "session_days_changed",
            "scim_token_made",
            "scim_turned_off",
            "scim_owner_kept",
            "story_must_read",
            "story_must_read_cleared",
            "schedule_changed",
            "schedule_removed",
            "rotation_turned",
            "time_off_started",
            "time_off_ended",
            "folder_unread_alerted",
            "quiet_hours_changed",
            "alert_settings_changed",
            "broken_feed_alerted",
            "keyword_alert_created",
            "keyword_alert_changed",
            "keyword_alert_deleted",
        )

    /**
     * A single sign-on entry in the web's words (reader_team.js activity_message), or null for a domain entry without
     * its domain's name, which reads as any unknown entry. A domain is named as a person reads it (details.name) and the
     * provider by its issuer's host, never an address, a client id or anything of a secret. The daily checks, the
     * directory and someone with no account yet have no actor. An entry missing a value still reads as a whole sentence.
     */
    private fun singleSignOn(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
        named: String?,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        val hasActor = !entry.actor.isNullOrBlank()
        val domain: Arg? = details.string("name")?.let { Arg.Text(it) }
        val host: Arg? = details.string("issuer_host")?.let { Arg.Text(it, bold = false) }
        return when (entry.action) {
            "domain_added" -> domain?.let { text(R.string.team_activity_domain_added, actor, it) }
            "domain_verified" ->
                domain?.let {
                    when {
                        !details.bool("again") -> text(R.string.team_activity_domain_verified, actor, it)
                        hasActor -> text(R.string.team_activity_domain_found_again_by, actor, it)
                        else -> text(R.string.team_activity_domain_found_again, it)
                    }
                }
            "domain_failing" ->
                domain?.let {
                    TeamDialogRules.parseDate(details.string("unverify_date"))?.let { day ->
                        text(R.string.team_activity_domain_failing_on, it, Arg.Day(day))
                    } ?: text(R.string.team_activity_domain_failing, it)
                }
            "domain_unverified" ->
                domain?.let {
                    details.int("days")?.takeIf { days -> days > 0 }?.let { days ->
                        plural(R.plurals.team_activity_domain_unverified_days, days, it, Arg.Number(days))
                    } ?: text(R.string.team_activity_domain_unverified, it)
                }
            "domain_removed" -> domain?.let { text(R.string.team_activity_domain_removed, actor, it) }
            "sso_provider_saved" -> {
                val protocol = TeamSecurityRules.protocolName(details.string("protocol").orEmpty())
                when {
                    host == null -> text(R.string.team_activity_sso_provider_saved, actor)
                    protocol.isEmpty() -> text(R.string.team_activity_sso_provider_saved_host, actor, host)
                    else -> text(R.string.team_activity_sso_provider_saved_protocol, actor, host, Arg.Text(protocol, bold = false))
                }
            }
            "sso_provider_removed" ->
                host?.let { text(R.string.team_activity_sso_provider_removed_host, actor, it) }
                    ?: text(R.string.team_activity_sso_provider_removed, actor)
            "sso_check_failing" ->
                host?.let { text(R.string.team_activity_sso_check_failing_host, it) } ?: text(R.string.team_activity_sso_check_failing)
            "sso_check_recovered" ->
                host?.let { text(R.string.team_activity_sso_check_recovered_host, it) } ?: text(R.string.team_activity_sso_check_recovered)
            "sso_linked" -> text(R.string.team_activity_sso_linked, actor)
            // TeamActivityText.kt: the person is the actor once they have an account; someone with none yet is named by
            // their email's domain alone, or not at all.
            "sso_join_refused" -> {
                val off = details.string("reason") == "joining_off"
                when {
                    hasActor -> text(if (off) R.string.team_activity_sso_join_off else R.string.team_activity_sso_join_full, actor)
                    domain != null ->
                        text(if (off) R.string.team_activity_sso_join_off_domain else R.string.team_activity_sso_join_full_domain, domain)
                    else -> text(if (off) R.string.team_activity_sso_join_off_someone else R.string.team_activity_sso_join_full_someone)
                }
            }
            "sso_joining_changed" ->
                when (details.get("join_on_sign_in")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean) {
                    true -> text(R.string.team_activity_sso_joining_on, actor)
                    false -> text(R.string.team_activity_sso_joining_off, actor)
                    null -> text(R.string.team_activity_sso_joining_changed, actor)
                }
            // TeamActivityText.kt: how many teammates Require single sign-on covered when it was turned on, 0 included.
            "require_sso_on" ->
                details.int("teammates")?.takeIf { it >= 0 }?.let { teammates ->
                    plural(R.plurals.team_activity_require_sso_on_count, teammates, actor, Arg.Number(teammates))
                } ?: text(R.string.team_activity_require_sso_on, actor)
            "require_sso_off" -> text(R.string.team_activity_require_sso_off, actor)
            // TeamActivityText.kt: the days after the change, null being no limit; an entry without the value says only
            // that it changed.
            "session_days_changed" -> {
                val days = details.int("days")
                when {
                    days != null && days > 0 -> plural(R.plurals.team_activity_session_days, days, actor, Arg.Number(days))
                    details.get("days")?.isJsonNull == true -> text(R.string.team_activity_session_days_none, actor)
                    else -> text(R.string.team_activity_session_days_changed, actor)
                }
            }
            "scim_token_made" ->
                text(if (details.bool("replaced")) R.string.team_activity_scim_token_replaced else R.string.team_activity_scim_on, actor)
            "scim_turned_off" ->
                if (details.bool("provider_removed")) {
                    text(R.string.team_activity_scim_off_provider_removed, actor)
                } else {
                    text(R.string.team_activity_scim_off, actor)
                }
            // TeamActivityText.kt: the directory turned off the team's owner, whose seat SCIM never ends (no actor).
            "scim_owner_kept" ->
                text(R.string.team_activity_scim_owner_kept, named?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_the_owner))
            // TeamActivityText.kt: must-read flags on team stories (apps/team/story_state.py).
            "story_must_read" ->
                details.string("story_title")?.let { text(R.string.team_activity_story_must_read, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_story_must_read_generic, actor)
            "story_must_read_cleared" ->
                details.string("story_title")?.let { text(R.string.team_activity_story_must_read_cleared, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_story_must_read_cleared_generic, actor)
            // TeamActivityText.kt: Step 18 Coverage and schedules activity entries.
            "schedule_changed" ->
                text(R.string.team_activity_schedule_changed, actor, folderArg(details.strings("folder_path")))
            "schedule_removed" ->
                text(R.string.team_activity_schedule_removed, actor, folderArg(details.strings("folder_path")))
            "rotation_turned" -> {
                val target = details.string("to_username") ?: named
                if (target != null) {
                    text(R.string.team_activity_rotation_turned, actor, folderArg(details.strings("folder_path")), Arg.Text(target))
                } else {
                    text(R.string.team_activity_rotation_turned_generic, actor, folderArg(details.strings("folder_path")))
                }
            }
            "time_off_started" ->
                if (named != null && named != entry.actor) {
                    text(R.string.team_activity_time_off_started, actor, Arg.Text(named))
                } else {
                    text(R.string.team_activity_time_off_started_self, actor)
                }
            "time_off_ended" ->
                if (named != null && named != entry.actor) {
                    text(R.string.team_activity_time_off_ended, actor, Arg.Text(named))
                } else {
                    text(R.string.team_activity_time_off_ended_self, actor)
                }
            "folder_unread_alerted" ->
                text(R.string.team_activity_folder_unread_alerted, folderArg(details.strings("folder_path")))
            "quiet_hours_changed" ->
                if (details.bool("enabled") == true) {
                    text(R.string.team_activity_quiet_hours_updated, actor)
                } else {
                    text(R.string.team_activity_quiet_hours_off, actor)
                }
            "alert_settings_changed" ->
                text(R.string.team_activity_alert_settings_changed, actor)
            "broken_feed_alerted" -> {
                val feedTitle = details.string("feed_title")
                val feedArg = if (feedTitle != null) Arg.Text(feedTitle) else Arg.Res(R.string.team_activity_a_site)
                if (details.string("reason") == "silent") {
                    text(R.string.team_activity_broken_feed_silent, feedArg)
                } else {
                    text(R.string.team_activity_broken_feed_failing, feedArg)
                }
            }
            "keyword_alert_created" -> {
                val name = details.string("name") ?: ""
                val res =
                    if (details.bool("is_spike") == true) {
                        R.string.team_activity_spike_alert_created
                    } else {
                        R.string.team_activity_keyword_alert_created
                    }
                text(res, actor, Arg.Text(name))
            }
            "keyword_alert_changed" -> {
                val name = details.string("name") ?: ""
                val res =
                    if (details.bool("is_spike") == true) {
                        R.string.team_activity_spike_alert_changed
                    } else {
                        R.string.team_activity_keyword_alert_changed
                    }
                text(res, actor, Arg.Text(name))
            }
            "keyword_alert_deleted" ->
                text(R.string.team_activity_keyword_alert_deleted, actor, Arg.Text(details.string("name") ?: ""))
            else -> null
        }
    }

    // TeamActivityText.kt: Step 20 Digests and reports activity entries
    // (apps/team/branding.py, digests.py, team_briefing.py, publishing.py, views.py).
    private val DIGESTS_AND_REPORTS =
        setOf(
            "branding_changed",
            "digest_created",
            "digest_changed",
            "digest_deleted",
            "digest_sent",
            "briefing_settings_changed",
            "folder_publish_changed",
        )

    private fun digestsAndReports(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        val digestName: Arg = details.string("name")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_untitled)
        val publishFolder: Arg =
            details.string("folder_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_folder)
        return when (entry.action) {
            "branding_changed" ->
                if (details.bool("white_label")) {
                    text(R.string.team_activity_branding_changed_white_label, actor)
                } else {
                    text(R.string.team_activity_branding_changed, actor)
                }
            "digest_created" -> text(R.string.team_activity_digest_created, actor, digestName)
            "digest_changed" -> text(R.string.team_activity_digest_changed, actor, digestName)
            "digest_deleted" -> text(R.string.team_activity_digest_deleted, actor, digestName)
            "digest_sent" -> text(R.string.team_activity_digest_sent, actor, digestName)
            "briefing_settings_changed" ->
                if (details.bool("enabled")) {
                    text(R.string.team_activity_briefing_settings_updated, actor)
                } else {
                    text(R.string.team_activity_briefing_settings_off, actor)
                }
            "folder_publish_changed" -> text(R.string.team_activity_folder_publish_changed, actor, publishFolder)
            else -> null
        }
    }

    // TeamActivityText.kt: Step 21 Sources activity entries
    // (apps/team/library.py, newsletters.py, page_watchers.py, imports.py, starter_folders.py, media_sources.py).
    private val SOURCES =
        setOf(
            "library_site_added",
            "library_site_removed",
            "site_suggested",
            "site_suggestion_approved",
            "site_suggestion_dismissed",
            "newsletter_address_changed",
            "newsletter_address_rotated",
            "page_watcher_created",
            "page_watcher_changed",
            "page_watcher_deleted",
            "google_alerts_imported",
            "team_opml_imported",
            "starter_folder_installed",
            "media_source_added",
            "story_transcribed",
        )

    private fun sources(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        val siteTitle: Arg = details.string("title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_site)
        val suggestedTitle: Arg =
            details.string("title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_suggested_site)
        val watcherName: Arg = details.string("name")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_page)
        val starterFolder: Arg =
            details.string("folder_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_starter_fallback)
        val mediaTitle: Arg =
            details.string("feed_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_media_source)
        val storyTitle: Arg =
            details.string("story_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_story)

        return when (entry.action) {
            "library_site_added" -> text(R.string.team_activity_library_site_added, actor, siteTitle)
            "library_site_removed" -> text(R.string.team_activity_library_site_removed, actor, siteTitle)
            "site_suggested" -> text(R.string.team_activity_site_suggested, actor, siteTitle)
            "site_suggestion_approved" -> text(R.string.team_activity_site_suggestion_approved, actor, suggestedTitle)
            "site_suggestion_dismissed" -> text(R.string.team_activity_site_suggestion_dismissed, actor, siteTitle)
            "newsletter_address_changed" -> {
                val turnedOff =
                    details.get("enabled")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == false
                text(
                    if (turnedOff) {
                        R.string.team_activity_newsletter_address_off
                    } else {
                        R.string.team_activity_newsletter_address_updated
                    },
                    actor,
                )
            }
            "newsletter_address_rotated" -> text(R.string.team_activity_newsletter_address_rotated, actor)
            "page_watcher_created" -> text(R.string.team_activity_page_watcher_created, actor, watcherName)
            "page_watcher_changed" -> text(R.string.team_activity_page_watcher_changed, actor, watcherName)
            "page_watcher_deleted" -> text(R.string.team_activity_page_watcher_deleted, actor, watcherName)
            "google_alerts_imported" -> {
                val count = details.int("added_count") ?: 0
                plural(R.plurals.team_activity_google_alerts_imported, count, actor, Arg.Number(count))
            }
            "team_opml_imported" -> {
                val count = details.int("feeds_added") ?: 0
                plural(R.plurals.team_activity_team_opml_imported, count, actor, Arg.Number(count))
            }
            "starter_folder_installed" -> text(R.string.team_activity_starter_folder_installed, actor, starterFolder)
            "media_source_added" -> text(R.string.team_activity_media_source_added, actor, mediaTitle)
            "story_transcribed" -> text(R.string.team_activity_story_transcribed, actor, storyTitle)
            else -> null
        }
    }

    // TeamActivityText.kt: Step 22 Search and AI activity entries
    // (apps/team/prompt_filters.py, folder_ask.py, search_trackers.py, ai_keys.py).
    private val SEARCH_AND_AI =
        setOf(
            "ai_prompt_filter_saved",
            "ai_prompt_filter_deleted",
            "team_folder_asked",
            "story_translated",
            "saved_search_created",
            "saved_search_changed",
            "saved_search_deleted",
            "entity_tracker_created",
            "entity_tracker_changed",
            "entity_tracker_deleted",
            "ai_key_saved",
            "ai_key_removed",
        )

    private fun searchAndAi(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        val promptFolder: Arg =
            details.string("folder_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_team_folder)
        val askFolder: Arg =
            details.string("folder_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_the_team)
        val storyTitle: Arg =
            details.string("story_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_story)
        val language: Arg =
            (details.string("target_language_name") ?: details.string("target_language"))?.let { Arg.Text(it) }
                ?: Arg.Res(R.string.team_activity_another_language)
        val savedSearchName: Arg =
            details.string("name")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_untitled)
        val entityName: Arg =
            details.string("name")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_an_entity)
        val provider: Arg =
            (details.string("provider_name") ?: details.string("provider"))?.let { Arg.Text(it) }
                ?: Arg.Res(R.string.team_activity_ai_provider_fallback)

        return when (entry.action) {
            "ai_prompt_filter_saved" ->
                text(
                    if (details.string("classifier_type") == "hidden") {
                        R.string.team_activity_ai_prompt_filter_hide
                    } else {
                        R.string.team_activity_ai_prompt_filter_focus
                    },
                    actor,
                    promptFolder,
                )
            "ai_prompt_filter_deleted" -> text(R.string.team_activity_ai_prompt_filter_deleted, actor, promptFolder)
            "team_folder_asked" -> text(R.string.team_activity_team_folder_asked, actor, askFolder)
            "story_translated" -> text(R.string.team_activity_story_translated, actor, storyTitle, language)
            "saved_search_created" -> text(R.string.team_activity_saved_search_created, actor, savedSearchName)
            "saved_search_changed" -> text(R.string.team_activity_saved_search_changed, actor, savedSearchName)
            "saved_search_deleted" -> text(R.string.team_activity_saved_search_deleted, actor, savedSearchName)
            "entity_tracker_created" -> text(R.string.team_activity_entity_tracker_created, actor, entityName)
            "entity_tracker_changed" -> text(R.string.team_activity_entity_tracker_changed, actor, entityName)
            "entity_tracker_deleted" -> text(R.string.team_activity_entity_tracker_deleted, actor, entityName)
            "ai_key_saved" -> text(R.string.team_activity_ai_key_saved, actor, provider)
            "ai_key_removed" -> text(R.string.team_activity_ai_key_removed, actor, provider)
            else -> null
        }
    }

    // TeamActivityText.kt: Step 23 Admin and security activity entries
    // (apps/team/groups_workspaces.py, auth_security.py, compliance.py).
    private val ADMIN_AND_SECURITY =
        setOf(
            "group_created",
            "group_changed",
            "group_deleted",
            "idp_groups_synced",
            "workspace_created",
            "workspace_changed",
            "workspace_deleted",
            "social_signin_changed",
            "two_factor_policy_changed",
            "siem_stream_changed",
            "ip_allowlist_changed",
            "retention_policy_changed",
            "full_team_exported",
        )

    private fun adminAndSecurity(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        val itemName: Arg = details.string("name")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_untitled)

        return when (entry.action) {
            "group_created" -> text(R.string.team_activity_group_created, actor, itemName)
            "group_changed" -> text(R.string.team_activity_group_changed, actor, itemName)
            "group_deleted" -> text(R.string.team_activity_group_deleted, actor, itemName)
            "idp_groups_synced" -> {
                val count = details.int("synced_count") ?: 0
                plural(R.plurals.team_activity_idp_groups_synced, count, actor, Arg.Number(count))
            }
            "workspace_created" -> text(R.string.team_activity_workspace_created, actor, itemName)
            "workspace_changed" -> text(R.string.team_activity_workspace_changed, actor, itemName)
            "workspace_deleted" -> text(R.string.team_activity_workspace_deleted, actor, itemName)
            "social_signin_changed" -> {
                val provider = details.string("provider")
                if (provider != null) {
                    val display = details.string("provider_name") ?: provider
                    text(R.string.team_activity_social_signin_enabled, actor, Arg.Text(display))
                } else {
                    text(R.string.team_activity_social_signin_off, actor)
                }
            }
            "two_factor_policy_changed" ->
                text(
                    if (details.bool("required")) {
                        R.string.team_activity_two_factor_policy_on
                    } else {
                        R.string.team_activity_two_factor_policy_off
                    },
                    actor,
                )
            "siem_stream_changed" -> {
                val turnedOff =
                    details.get("enabled")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == false
                text(
                    if (turnedOff) {
                        R.string.team_activity_siem_stream_off
                    } else {
                        R.string.team_activity_siem_stream_updated
                    },
                    actor,
                )
            }
            "ip_allowlist_changed" -> {
                val count = details.int("count") ?: 0
                if (count > 0) {
                    plural(R.plurals.team_activity_ip_allowlist_updated, count, actor, Arg.Number(count))
                } else {
                    text(R.string.team_activity_ip_allowlist_cleared, actor)
                }
            }
            "retention_policy_changed" -> {
                val days = details.int("retention_days")
                if (days != null && days > 0) {
                    text(R.string.team_activity_retention_policy_days, actor, Arg.Text(days.toString(), bold = false))
                } else {
                    text(R.string.team_activity_retention_policy_forever, actor)
                }
            }
            "full_team_exported" -> text(R.string.team_activity_full_team_exported, actor)
            else -> null
        }
    }

    // TeamActivityText.kt: Step 24 More billing activity entries (apps/team/billing_invoices.py).
    private val BILLING_INVOICES =
        setOf(
            "billing_profile_changed",
            "tax_id_added",
            "tax_id_removed",
            "purchase_order_created",
            "purchase_order_voided",
        )

    private fun billingInvoices(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        return when (entry.action) {
            "billing_profile_changed" ->
                text(
                    if (details.string("method") == "invoice") {
                        R.string.team_activity_billing_profile_invoice
                    } else {
                        R.string.team_activity_billing_profile_changed
                    },
                    actor,
                )
            "tax_id_added" ->
                details.string("label")?.let { text(R.string.team_activity_tax_id_added_label, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_tax_id_added, actor)
            "tax_id_removed" ->
                details.string("label")?.let { text(R.string.team_activity_tax_id_removed_label, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_tax_id_removed, actor)
            "purchase_order_created" ->
                details.string("invoice_number")?.let { text(R.string.team_activity_po_created_number, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_po_created, actor)
            "purchase_order_voided" ->
                details.string("invoice_number")?.let { text(R.string.team_activity_po_voided_number, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_po_voided, actor)
            else -> null
        }
    }

    // TeamActivityText.kt: Step 25 Integrations activity entries (apps/team/api_keys.py, connectors.py, calendar_feed.py).
    private val INTEGRATIONS =
        setOf(
            "api_key_created",
            "api_key_revoked",
            "connector_saved",
            "connector_deleted",
            "story_pushed",
            "automation_hook_created",
            "automation_hook_deleted",
            "calendar_token_rotated",
        )

    private fun integrations(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence? {
        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        val providerText = details.string("provider_label") ?: details.string("provider") ?: ""
        val platform: Arg =
            details.string("platform")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_automation_platform_fallback)

        return when (entry.action) {
            "api_key_created" ->
                details.string("name")?.let { text(R.string.team_activity_api_key_created_named, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_api_key_created, actor)
            "api_key_revoked" ->
                details.string("name")?.let { text(R.string.team_activity_api_key_revoked_named, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_api_key_revoked, actor)
            "connector_saved" ->
                details.string("name")?.let {
                    text(R.string.team_activity_connector_saved_named, actor, Arg.Text(providerText), Arg.Text(it))
                } ?: text(R.string.team_activity_connector_saved, actor)
            "connector_deleted" ->
                details.string("name")?.let {
                    text(R.string.team_activity_connector_deleted_named, actor, Arg.Text(providerText), Arg.Text(it))
                } ?: text(R.string.team_activity_connector_deleted, actor)
            "story_pushed" ->
                details.string("connector_name")?.let { text(R.string.team_activity_story_pushed_named, actor, Arg.Text(it)) }
                    ?: text(R.string.team_activity_story_pushed, actor)
            "automation_hook_created" -> text(R.string.team_activity_automation_hook_created, actor, platform)
            "automation_hook_deleted" -> text(R.string.team_activity_automation_hook_deleted, actor, platform)
            "calendar_token_rotated" -> text(R.string.team_activity_calendar_token_rotated, actor)
            else -> null
        }
    }

    // TeamActivityText.kt: an undo of a bulk read (apps/team/reads.py sites_read_undone), by the kind it undid.
    private fun undone(
        details: JsonObject,
        actor: Arg,
        site: Arg,
        viewerRole: String,
    ): Sentence {
        val kind = details.string("kind")
        val unread = kind == "unread_days"
        val stories = kind == "read_stories"
        val sites = details.int("sites") ?: 0
        val left = details.int("left") ?: 0
        return when {
            details.string("feed_title") != null ->
                Sentence(
                    text =
                        when {
                            unread -> R.string.team_activity_undid_site_unread
                            stories -> R.string.team_activity_undid_site_stories
                            else -> R.string.team_activity_undid_site_read
                        },
                    args = listOf(actor, site),
                )
            sites > 0 ->
                Sentence(
                    plural =
                        when {
                            unread -> R.plurals.team_activity_undid_sites_unread
                            stories -> R.plurals.team_activity_undid_sites_stories
                            else -> R.plurals.team_activity_undid_sites_read
                        },
                    quantity = sites,
                    args = listOf(actor, Arg.Text(sites.toString(), bold = false)),
                )
            // TeamActivityText.kt: for a member, sites and left count only the sites they see, so an undo that put back
            // only sites they don't see says what it did to theirs: nothing, since each had changed again since.
            viewerRole == TeamDialogRules.ROLE_MEMBER && left > 0 ->
                Sentence(
                    plural = if (unread) R.plurals.team_activity_undid_member_unread else R.plurals.team_activity_undid_member_read,
                    quantity = left,
                    args = listOf(actor, Arg.Text(left.toString(), bold = false)),
                )
            else -> Sentence(text = R.string.team_activity_undid_nothing, args = listOf(actor))
        }
    }

    // TeamActivityText.kt: an apply of the team's reorganization (reader_team.js activity_message): what it changed, from
    // its counts that aren't 0 in the web's order, and whose proposal it was when someone other than the applier made
    // it. made_by is null for an account deleted since, which names nobody.
    private fun reorganized(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        // TeamActivityText.kt: and, after the web's counts, the notification rules it moved to the folder a merged folder
        // went into or removed with a folder or site that left (apps/team/reorganize.py), which only this entry counts.
        val changes =
            (REORGANIZE_CHANGES + REORGANIZE_RULE_CHANGES).mapNotNull { (key, id) ->
                details.int(key)?.takeIf { it > 0 }?.let { Arg.Plural(id, it) }
            }
        val madeBy = details.obj("made_by")
        val maker = madeBy?.string("username")?.takeIf { madeBy.long("user_id") != entry.actorId }
        return when {
            changes.isEmpty() && maker != null ->
                Sentence(text = R.string.team_activity_reorganized_nothing_from, args = listOf(actor, Arg.Text(maker)))
            changes.isEmpty() -> Sentence(text = R.string.team_activity_reorganized_nothing, args = listOf(actor))
            maker != null ->
                Sentence(text = R.string.team_activity_reorganized_from, args = listOf(actor, Arg.Text(maker), Arg.Units(changes)))
            else -> Sentence(text = R.string.team_activity_reorganized, args = listOf(actor, Arg.Units(changes)))
        }
    }

    // TeamActivityText.kt: an undo of the team's reorganization: whose apply it undid, the undoer's own, someone else's,
    // or an account deleted since (applied_by null), then, each a sentence of its own and only when its count isn't 0,
    // how many changes teammates made since it replaced and how many it couldn't put back.
    private fun reorganizationUndone(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val appliedBy = details.obj("applied_by")
        val own = appliedBy != null && appliedBy.long("user_id") == entry.actorId
        val applier = appliedBy?.string("username")
        val following =
            listOfNotNull(
                details.int("replaced")?.takeIf { it > 0 }?.let {
                    Sentence(plural = R.plurals.team_activity_reorganization_replaced, quantity = it, args = listOf(Arg.Number(it)))
                },
                details.int("left")?.takeIf { it > 0 }?.let {
                    Sentence(plural = R.plurals.team_activity_reorganization_left, quantity = it, args = listOf(Arg.Number(it)))
                },
                // TeamActivityText.kt: the notification rules teammates made since on sites the reorganization had
                // added, which went with those sites out of the team's folders (apps/team/reorganize.py _end_added).
                details.int("rules_removed")?.takeIf { it > 0 }?.let {
                    Sentence(plural = R.plurals.team_activity_reorganization_rules_removed, quantity = it, args = listOf(Arg.Number(it)))
                },
            )
        return when {
            own -> Sentence(text = R.string.team_activity_reorganization_undone_own, args = listOf(actor), following = following)
            applier != null ->
                Sentence(
                    text = R.string.team_activity_reorganization_undone_other,
                    args = listOf(actor, Arg.Text(applier)),
                    following = following,
                )
            else -> Sentence(text = R.string.team_activity_reorganization_undone_unnamed, args = listOf(actor), following = following)
        }
    }

    // TeamActivityText.kt: the place of a notification rule an entry names (apps/team/notify_edits.py _place_details): a
    // team site by its title, or a team folder by its own title.
    private fun notificationPlace(details: JsonObject): Arg =
        if (details.long("feed_id") != null) {
            details.string("feed_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_site)
        } else {
            folderArg(details.strings("folder_path"))
        }

    // TeamActivityText.kt: a change to the team's notification rules (apps/team/notify_edits.py), as the web's
    // reader_team.js activity_message says it. Making a rule optional, or removing one that was required, keeps who had
    // made it required and when, null for an account deleted since, which names nobody.
    private fun notificationRule(
        action: String,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val place = notificationPlace(details)

        fun text(
            @StringRes id: Int,
            vararg more: Arg,
        ) = Sentence(text = id, args = listOf(actor, place) + more)

        // TeamActivityText.kt: the names of the team channels a new rule posts to, or a change added and took away
        // (apps/team/notify_edits.py channels_added, channels_removed), each a sentence after the entry's own, which
        // then ends with its full stop. Never an address.
        fun channels(
            sentence: Sentence,
            vararg said: Pair<String, Int>,
        ): Sentence {
            val following =
                said.mapNotNull { (key, id) ->
                    details.strings(key).takeIf { it.isNotEmpty() }?.let { Sentence(text = id, args = listOf(Arg.Names(it))) }
                }
            return if (following.isEmpty()) sentence else sentence.copy(following = following, ended = true)
        }
        return when (action) {
            "notification_rule_created" ->
                channels(notificationRuleCreated(details) { id -> text(id) }, "channels_added" to R.string.team_activity_notify_also_post)
            // TeamActivityText.kt: changes holds [before, after] of each setting that changed, apart from required,
            // which is an entry of its own; channel_ids is among them when the rule's team channels changed.
            "notification_rule_changed" -> {
                val changes = details.obj("changes")
                val changed = changes?.keySet().orEmpty()
                val trigger = (changes?.get("trigger") as? JsonArray)?.takeIf { it.size() > 1 }?.get(1)?.takeIf { it.isJsonPrimitive }?.asString

                fun only(fields: Set<String>) = changed.isNotEmpty() && fields.containsAll(changed)
                val sentence =
                    when {
                        trigger == "off" -> text(R.string.team_activity_notify_created_off)
                        trigger == "every" -> text(R.string.team_activity_notify_changed_every)
                        trigger == "focus" -> text(R.string.team_activity_notify_changed_focus)
                        only(setOf("phone", "browser", "email", "channel_ids")) -> text(R.string.team_activity_notify_changed_channels)
                        only(setOf("audience", "user_ids")) -> text(R.string.team_activity_notify_changed_audience)
                        only(setOf("frequency")) -> text(R.string.team_activity_notify_changed_frequency)
                        else -> text(R.string.team_activity_notify_changed)
                    }
                channels(
                    sentence,
                    "channels_added" to R.string.team_activity_notify_now_also_post,
                    "channels_removed" to R.string.team_activity_notify_no_longer_post,
                )
            }
            "notification_rule_required" -> text(R.string.team_activity_notify_required)
            else -> {
                val optional = action == "notification_rule_optional"
                val requiredBy = details.obj("required_by")?.string("username")?.let { Arg.Text(it) }
                val requiredOn = TeamDialogRules.parseDate(details.string("required_date"))?.let { Arg.Day(it) }
                when {
                    !optional && !details.bool("required") -> text(R.string.team_activity_notify_deleted)
                    requiredBy != null && requiredOn != null ->
                        text(
                            if (optional) R.string.team_activity_notify_optional_by_on else R.string.team_activity_notify_deleted_required_by_on,
                            requiredBy,
                            requiredOn,
                        )
                    requiredBy != null ->
                        text(
                            if (optional) R.string.team_activity_notify_optional_by else R.string.team_activity_notify_deleted_required_by,
                            requiredBy,
                        )
                    else -> text(if (optional) R.string.team_activity_notify_optional else R.string.team_activity_notify_deleted_required)
                }
            }
        }
    }

    // TeamActivityText.kt: a new rule's entry by its trigger, and whether it was made required.
    private fun notificationRuleCreated(
        details: JsonObject,
        text: (Int) -> Sentence,
    ): Sentence =
        when (details.string("trigger")) {
            "off" -> text(R.string.team_activity_notify_created_off)
            "every" ->
                text(
                    if (details.bool("required")) {
                        R.string.team_activity_notify_created_every_required
                    } else {
                        R.string.team_activity_notify_created_every
                    },
                )
            "focus" ->
                text(
                    if (details.bool("required")) {
                        R.string.team_activity_notify_created_focus_required
                    } else {
                        R.string.team_activity_notify_created_focus
                    },
                )
            else -> text(R.string.team_activity_notify_set)
        }

    // TeamActivityText.kt: a team channel or Slack workspace entry (contract section 10, "Activity entries";
    // apps/team/channel_edits.py, channel_posts.py, slack_edits.py), each named by its name and kind and never by an
    // address. Entries NewsBlur makes itself (a channel paused, Slack removing NewsBlur) have no actor. An entry
    // missing its name still reads as a sentence.
    private fun channelEntry(
        action: String,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val name = details.string("name")
        val channel: Arg = name?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_channel)
        val workspace: Arg = name?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_the_teams)
        val slack = details.string("kind") == "slack"

        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        // TeamActivityText.kt: a Slack channel's words, or a webhook's.
        fun kind(
            @StringRes slackId: Int,
            @StringRes webhookId: Int,
        ) = if (slack) slackId else webhookId

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        // TeamActivityText.kt: each place whose rule posted to a removed channel, and those whose rule went with it,
        // since it sent to nobody and posted nowhere else.
        val places = (details.get("places") as? JsonArray)?.mapNotNull { it.takeIf { place -> place.isJsonObject }?.asJsonObject }.orEmpty()
        val stopped = Arg.Joined(places.map(::notificationPlace))
        val went = Arg.Joined(places.filter { it.bool("rule_deleted") }.map(::notificationPlace))
        return when (action) {
            "channel_added" ->
                text(kind(R.string.team_activity_channel_added_slack, R.string.team_activity_channel_added_webhook), actor, channel)
            "channel_renamed" ->
                details.string("old_name")?.let { text(R.string.team_activity_channel_renamed, actor, Arg.Text(it), channel) }
                    ?: text(R.string.team_activity_channel_renamed_unnamed, actor, channel)
            "channel_reconnected" -> text(R.string.team_activity_channel_reconnected, actor, channel)
            "channel_secret_rolled" -> text(R.string.team_activity_channel_secret_rolled, actor, channel)
            "channel_test_sent" -> text(R.string.team_activity_channel_test_sent, actor, channel)
            "channel_resumed" -> text(R.string.team_activity_channel_resumed, actor, channel)
            "channel_removed" ->
                when {
                    went.items.isNotEmpty() ->
                        text(
                            kind(R.string.team_activity_channel_removed_slack_went, R.string.team_activity_channel_removed_webhook_went),
                            actor,
                            channel,
                            stopped,
                            went,
                        )
                    stopped.items.isNotEmpty() ->
                        text(
                            kind(
                                R.string.team_activity_channel_removed_slack_stopped,
                                R.string.team_activity_channel_removed_webhook_stopped,
                            ),
                            actor,
                            channel,
                            stopped,
                        )
                    else -> {
                        val removed = kind(R.string.team_activity_channel_removed_slack, R.string.team_activity_channel_removed_webhook)
                        text(removed, actor, channel)
                    }
                }
            "channel_broken" ->
                when (details.string("reason")) {
                    "gone" -> text(R.string.team_activity_channel_broken_gone, channel)
                    "not_in_channel" -> text(R.string.team_activity_channel_broken_not_in_channel, channel)
                    "missing" -> text(R.string.team_activity_channel_broken_missing, channel)
                    "archived" -> text(R.string.team_activity_channel_broken_archived, channel)
                    "restricted" -> text(R.string.team_activity_channel_broken_restricted, channel)
                    "missing_scope" -> text(R.string.team_activity_channel_broken_missing_scope, channel)
                    // TeamActivityText.kt: failing, or a reason the server adds later, reads as posts that failed for days.
                    else -> {
                        val days = maxOf(1, details.int("days") ?: 3)
                        plural(R.plurals.team_activity_channel_broken_failing, days, Arg.Number(days), channel)
                    }
                }
            "slack_connected" -> text(R.string.team_activity_slack_connected, actor, workspace)
            "slack_reconnected" -> text(R.string.team_activity_slack_reconnected, actor, workspace)
            "slack_disconnected" -> {
                val channels = details.strings("channels")
                if (channels.isEmpty()) return text(R.string.team_activity_slack_disconnected, actor, workspace)
                val size = channels.size
                val count = Arg.Number(size)
                val named = Arg.Names(channels)
                when {
                    went.items.isNotEmpty() ->
                        plural(R.plurals.team_activity_slack_disconnected_went, size, count, actor, workspace, named, stopped, went)
                    stopped.items.isNotEmpty() ->
                        plural(R.plurals.team_activity_slack_disconnected_stopped, size, count, actor, workspace, named, stopped)
                    else -> plural(R.plurals.team_activity_slack_disconnected_channels, size, count, actor, workspace, named)
                }
            }
            else -> {
                val channels = details.strings("channels")
                if (channels.isEmpty()) {
                    text(R.string.team_activity_slack_removed, workspace)
                } else {
                    text(R.string.team_activity_slack_removed_paused, workspace, Arg.Names(channels))
                }
            }
        }
    }

    // TeamActivityText.kt: the owner's change of the team's notification limits (apps/team/notify_edits.py set_limits):
    // each limit changed, with the number in force before and after and whether it went back to NewsBlur's default.
    private fun notificationLimits(
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val limits = details.obj("limits")
        val changed =
            NOTIFICATION_LIMITS.mapNotNull { (column, phrase) ->
                val change = limits?.obj(column) ?: return@mapNotNull null
                val new = change.int("new") ?: return@mapNotNull null
                Triple(change, Arg.Plural(phrase, new), new)
            }
        if (changed.size > 1) {
            return Sentence(text = R.string.team_activity_notify_limits_changed_to, args = listOf(actor, Arg.Units(changed.map { it.second })))
        }
        val (change, phrase, new) = changed.firstOrNull() ?: return Sentence(text = R.string.team_activity_notify_limits_changed, args = listOf(actor))
        val old = change.int("old")
        val id =
            when {
                change.bool("default") -> R.string.team_activity_notify_limit_default
                old != null && new < old -> R.string.team_activity_notify_limit_lowered
                else -> R.string.team_activity_notify_limit_raised
            }
        return Sentence(text = id, args = listOf(actor, phrase))
    }

    // TeamActivityText.kt: a team folder is logged by its titles below the team's top level folder
    // (apps/team/folder_edits.py) and named by its own title.
    private fun folderArg(path: List<String>): Arg = path.lastOrNull()?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_top_folder)

    private fun named(
        details: JsonObject,
        members: List<TeamPayloadMember>,
    ): String? {
        details.string("username")?.let { return it }
        val userId = details.long("user_id") ?: return null
        return members.firstOrNull { it.userId == userId }?.username
    }

    private fun JsonObject.string(key: String): String? = get(key)?.takeIf { it.isJsonPrimitive }?.asString?.takeIf { it.isNotEmpty() }

    private fun JsonObject.int(key: String): Int? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

    private fun JsonObject.long(key: String): Long? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

    private fun JsonObject.obj(key: String): JsonObject? = get(key)?.takeIf { it.isJsonObject }?.asJsonObject

    private fun JsonObject.bool(key: String): Boolean =
        get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == true

    private fun JsonObject.strings(key: String): List<String> =
        (get(key) as? JsonArray)?.mapNotNull { element -> element.takeIf { it.isJsonPrimitive }?.asString } ?: emptyList()
}
