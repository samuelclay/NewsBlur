package com.newsblur.team

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.util.TimeZone

// Test_TeamActivityText.kt: every action the server logs reads as its own sentence in the team's Activity tab
// (TeamActivityText.kt, the web's reader_team.js activity_message), with every name filled in, and Undo is offered
// only on a bulk read whose undo record lasts, or on the team's AI reorganization the server says can be undone, to
// its owner and managers.
//
// The ways a team's AI reorganization in Activity can fail, listed before its code: an entry falls to the general line;
// an entry leaves a name out, for one's own, another's or a deleted account's; a count of 0 is said, a count of 1 is
// plural, or the changes come out of the web's order; Undo is offered on an entry the server doesn't say can be undone,
// or to a member; the request names the entry rather than its reorganization, or the wrong team, or is sent again after
// a lost answer; a reason something was left gets no sentence, or an unknown one is dropped; undo_until is read as local
// time; a refusal's message is lost, or no answer reads as a refusal; an undo's answer outlives a change of team or
// role.
class Test_TeamActivityText {
    private val members =
        listOf(
            TeamPayloadMember(23, "maya", "owner"),
            TeamPayloadMember(24, "devon", "manager"),
            TeamPayloadMember(5, "casey", "member"),
        )

    private fun entry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
        undoable: Boolean? = null,
        actorId: Long? = 23,
        undoUntil: String? = null,
    ) = TeamActivityEntry(
        1,
        action,
        actor,
        JsonParser.parseString(details).asJsonObject,
        "2026-12-01 08:00:00",
        undoable,
        actorId,
        undoUntil,
    )

    private fun team(role: String) = TeamPayload(id = 1, name = "Harbor Dispatch", status = "active", role = role, members = members)

    // Test_TeamActivityText.kt: a log as the Activity tab holds it, read for a team (TeamActivityLog.kt), and read again.
    private fun log(
        team: TeamPayload,
        vararg entries: TeamActivityEntry,
    ): TeamActivityLog = read(TeamActivityLog().afterTeam(team), *entries)

    private fun read(
        log: TeamActivityLog,
        vararg entries: TeamActivityEntry,
    ): TeamActivityLog {
        val reading = requireNotNull(log.begin(1))
        return reading.answered(reading.read, 1, TeamActivityPage(entries.toList()), null)
    }

    // Test_TeamActivityText.kt: maya's apply of reorganization 1143 as the server lists it while it can be undone, and once
    // it can't, and an undo of a reorganization by devon.
    private val applied =
        entry(
            TeamActivityText.REORGANIZED,
            """{"reorganization_id": 1143, "moved": 3}""",
            undoable = true,
            undoUntil = "2026-12-12 20:57:35.129915",
        )
    private val appliedUndone = entry(TeamActivityText.REORGANIZED, """{"reorganization_id": 1143, "moved": 3}""", undoable = false)

    private fun undoneOf(reorganizationId: Long) =
        entry(
            TeamActivityText.REORGANIZATION_UNDONE,
            """{"reorganization_id": $reorganizationId, "applied_by": {"user_id": 23, "username": "maya"}, "put_back": 12}""",
            actor = "devon",
            actorId = 24,
        )

    private fun said(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
        viewer: String = "owner",
        actorId: Long? = 23,
    ) = TeamStringsXml.sentence(TeamActivityText.sentence(entry(action, details, actor, actorId = actorId), members, viewer))

    // Test_TeamActivityText.kt: every action apps/team logs, each TeamActivity.log and Team._end_transfer call, as the
    // web's node/tests/team_dialog.test.js finds them. When the server logs a new action, add it here and give it a
    // sentence in TeamActivityText.kt.
    private val serverActions =
        listOf(
            "channel_added",
            "channel_broken",
            "channel_reconnected",
            "channel_removed",
            "channel_renamed",
            "channel_resumed",
            "channel_secret_rolled",
            "channel_test_sent",
            "comp_ended",
            "comp_started",
            "coverage_stale_days_changed",
            "domain_added",
            "domain_failing",
            "domain_removed",
            "domain_unverified",
            "domain_verified",
            "folder_assignees_changed",
            "folder_audience_changed",
            "folder_created",
            "folder_deleted",
            "folder_icon_changed",
            "folder_moved",
            "folder_read_mode_changed",
            "folder_renamed",
            "folders_reorganization_undone",
            "folders_reorganized",
            "invite_revoked",
            "invite_sent",
            "join_link_created",
            "join_link_revoked",
            "member_joined",
            "member_left",
            "member_removed",
            "members_edit_folders_changed",
            "moved_to_team",
            "notification_limits_changed",
            "notification_rule_changed",
            "notification_rule_created",
            "notification_rule_deleted",
            "notification_rule_optional",
            "notification_rule_required",
            "notification_test_sent",
            "ownership_transferred",
            "plan_changed",
            "relevance_reset",
            "require_sso_off",
            "require_sso_on",
            "role_changed",
            "scim_owner_kept",
            "scim_token_made",
            "scim_turned_off",
            "seat_limit_changed",
            "session_days_changed",
            "site_added",
            "site_moved",
            "site_muted",
            "site_removed",
            "site_renamed",
            "site_unmuted",
            "sites_marked_read",
            "sites_marked_unread",
            "sites_read_undone",
            "slack_connected",
            "slack_disconnected",
            "slack_reconnected",
            "slack_removed",
            "sso_check_failing",
            "sso_check_recovered",
            "sso_join_refused",
            "sso_joining_changed",
            "sso_linked",
            "sso_provider_removed",
            "sso_provider_saved",
            "staff_opened_closed_account",
            "staff_sent_closed_sites",
            "stories_marked_read",
            "team_activated",
            "team_created",
            "team_deactivated",
            "team_renamed",
            "transfer_cancelled",
            "transfer_declined",
            "transfer_expired",
            "transfer_requested",
        )

    @Test
    fun test_every_action_the_server_logs_reads_as_its_own_sentence_with_every_name_filled_in() {
        val details =
            """{"name": "Desk", "old_name": "Newsroom", "email": "casey@example.com", "role": "manager", "user_id": 5,
            "username": "casey", "plan": "team_enterprise", "seat_limit": 25, "old_seat_limit": 10, "seats": 25, "via": "email",
            "replaced": true, "feed_title": "Bayport Ledger", "folder_path": ["City Hall", "Budget"], "old_path": ["Courts"],
            "from_path": [], "audience": "chosen", "user_ids": [1, 5], "usernames": ["maya", "casey"], "icon_type": "emoji",
            "days": 14, "sites": 2, "stories": 3, "teammates": 3, "allowed": true, "undo_id": 40, "issuer_host": "idp.acme.example",
            "protocol": "saml", "join_on_sign_in": true, "reason": "seat_limit"}"""
        val fallback = said("not_an_action", details)
        for (action in serverActions) {
            val sentence = said(action, details)
            assertNotEquals("$action has no sentence of its own", fallback, sentence)
            assertFalse(action, sentence.contains("%") || sentence.contains("null"))
        }
    }

    @Test
    fun test_sentences_read_as_the_web_says_them() {
        assertEquals("maya made the folder Budget inside City Hall", said("folder_created", """{"folder_path": ["City Hall", "Budget"]}"""))
        assertEquals("maya moved the folder Courts to the team's top level folder", said("folder_moved", """{"folder_path": ["Courts"]}"""))
        assertEquals(
            "maya assigned devon, noor to Schools",
            said("folder_assignees_changed", """{"folder_path": ["Schools"], "usernames": ["devon", "noor"]}"""),
        )
        assertEquals(
            "maya muted Bayport Ledger for the team for 1 day",
            said("site_muted", """{"feed_title": "Bayport Ledger", "days": 1}"""),
        )
        assertEquals("maya muted a site for the team", said("site_muted"))
        assertEquals("maya made devon a manager", said("role_changed", """{"role": "manager", "user_id": 24}"""))
        assertEquals("maya removed a teammate", said("member_removed", """{"user_id": 99}"""))
        assertEquals("The request for casey to take over the team ran out", said("transfer_expired", """{"user_id": 5}""", actor = null))
        // Test_TeamActivityText.kt: the owner who changed the team's maximum size is named; staff, or someone who has
        // since left the team, are not.
        assertEquals(
            "maya raised the team's maximum size to 25",
            said("seat_limit_changed", """{"seat_limit": 25, "old_seat_limit": 10}"""),
        )
        assertEquals(
            "The team's maximum size was lowered to 8",
            said("seat_limit_changed", """{"seat_limit": 8, "old_seat_limit": 10}""", actor = null, actorId = null),
        )
        assertEquals(
            "The team's maximum size was raised to 25",
            said("seat_limit_changed", """{"seat_limit": 25, "old_seat_limit": 10}""", actor = "noor", actorId = 99),
        )
        assertEquals("maya marked 3 team sites as read", said("sites_marked_read", """{"sites": 3, "undo_id": 9}"""))
        assertEquals(
            "maya marked 3 stories in 2 team sites as read",
            said("stories_marked_read", """{"stories": 3, "sites": 2, "undo_id": 9}"""),
        )
        assertEquals("Someone left the team", said("member_left", actor = null))
        assertEquals("The team was changed", said("not_an_action", actor = null))
    }

    // Test_TeamActivityText.kt: single sign-on's entries (the contract's nine Activity tables), each in the web's words
    // from only the keys it carries. The ways they can fail: an entry falls to the general line; a variant the web tells
    // apart (again with or without an actor, a provider by protocol or with no host, a refused join by who is known,
    // joining on, off or unsaid, no limit or an unsaid limit) reads as another; a day is read in the wrong zone.
    @Test
    fun test_every_single_sign_on_entry_reads_as_the_webs_sentence_from_only_the_keys_it_carries() {
        val acme = """"domain_id": 4, "domain": "acme.example", "name": "acme.example""""
        assertEquals("maya added the domain acme.example", said("domain_added", "{$acme}"))
        assertEquals("maya verified acme.example", said("domain_verified", "{$acme}"))
        assertEquals("maya found acme.example's DNS record again", said("domain_verified", """{$acme, "again": true}"""))
        assertEquals("acme.example's DNS record was found again", said("domain_verified", """{$acme, "again": true}""", actor = null))
        assertEquals(
            "NewsBlur couldn't find acme.example's DNS record. The domain will lose its verification unless the record is back.",
            said("domain_failing", "{$acme}", actor = null),
        )
        assertEquals(
            "acme.example lost its verification after its DNS record was missing for 7 days",
            said("domain_unverified", """{$acme, "days": 7}""", actor = null),
        )
        assertEquals(
            "acme.example lost its verification after its DNS record went missing",
            said("domain_unverified", "{$acme}", actor = null),
        )
        assertEquals("maya removed the domain acme.example", said("domain_removed", """{$acme, "was_verified": true}"""))
        // Test_TeamActivityText.kt: 03:00 UTC on December 11 is December 10 in Los Angeles; read as local time, it would be
        // December 11.
        val zone = TimeZone.getDefault()
        try {
            TimeZone.setDefault(TimeZone.getTimeZone("America/Los_Angeles"))
            assertEquals(
                "NewsBlur couldn't find acme.example's DNS record. " +
                    "The domain loses its verification on December 10 unless the record is back.",
                said("domain_failing", """{$acme, "unverify_date": "2026-12-11T03:00:00Z"}""", actor = null),
            )
        } finally {
            TimeZone.setDefault(zone)
        }
        val host = """"issuer_host": "idp.acme.example""""
        assertEquals(
            "maya saved idp.acme.example as the team's OpenID Connect provider",
            said("sso_provider_saved", """{$host, "protocol": "oidc"}"""),
        )
        assertEquals(
            "maya saved idp.acme.example as the team's SAML provider",
            said("sso_provider_saved", """{$host, "protocol": "saml"}"""),
        )
        assertEquals(
            "maya saved idp.acme.example as the team's single sign-on provider",
            said("sso_provider_saved", """{$host, "protocol": "cas"}"""),
        )
        assertEquals(
            "maya saved the team's single sign-on provider",
            said("sso_provider_saved", """{"protocol": "oidc", "issuer_host": null}"""),
        )
        assertEquals("maya removed idp.acme.example, the team's single sign-on provider", said("sso_provider_removed", "{$host}"))
        assertEquals("maya removed the team's single sign-on provider", said("sso_provider_removed"))
        assertEquals(
            "NewsBlur couldn't check the single sign-on settings at idp.acme.example. Sign in keeps using the last settings that worked.",
            said("sso_check_failing", "{$host}", actor = null),
        )
        assertEquals(
            "NewsBlur couldn't check the single sign-on provider's settings. Sign in keeps using the last settings that worked.",
            said("sso_check_failing", actor = null),
        )
        assertEquals(
            "NewsBlur could check the single sign-on settings at idp.acme.example again",
            said("sso_check_recovered", "{$host}", actor = null),
        )
        assertEquals("NewsBlur could check the single sign-on provider's settings again", said("sso_check_recovered", actor = null))
        assertEquals("priya joined with single sign-on", said("member_joined", """{"role": "member", "via": "sso"}""", actor = "priya"))
        assertEquals(
            "priya joined with single sign-on",
            said("member_joined", """{"role": "member", "via": "sso", "earlier_seat": 4}""", actor = "priya"),
        )
        assertEquals("priya linked their account to single sign-on", said("sso_linked", "{$acme}", actor = "priya"))
        val full = """"reason": "seat_limit", $acme"""
        assertEquals("priya couldn't join because the team is full", said("sso_join_refused", "{$full}", actor = "priya"))
        assertEquals("Someone from acme.example couldn't join because the team is full", said("sso_join_refused", "{$full}", actor = null))
        assertEquals(
            "Someone couldn't join because the team is full",
            said("sso_join_refused", """{"reason": "seat_limit", "domain": null, "name": null}""", actor = null),
        )
        val off = """"reason": "joining_off", $acme"""
        assertEquals(
            "priya signed in with single sign-on but didn't join, since joining at first sign in is off",
            said("sso_join_refused", "{$off}", actor = "priya"),
        )
        assertEquals(
            "Someone from acme.example signed in with single sign-on but didn't join, since joining at first sign in is off",
            said("sso_join_refused", "{$off}", actor = null),
        )
        assertEquals(
            "Someone signed in with single sign-on but didn't join, since joining at first sign in is off",
            said("sso_join_refused", """{"reason": "joining_off"}""", actor = null),
        )
        assertEquals("maya let people join at first sign in", said("sso_joining_changed", """{"join_on_sign_in": true}"""))
        assertEquals("maya turned off joining at first sign in", said("sso_joining_changed", """{"join_on_sign_in": false}"""))
        assertEquals("maya changed who joins at first sign in", said("sso_joining_changed"))
        assertEquals("maya required single sign-on for 12 teammates", said("require_sso_on", """{"teammates": 12}"""))
        assertEquals("maya required single sign-on", said("require_sso_on"))
        assertEquals("maya stopped requiring single sign-on", said("require_sso_off", """{"teammates": 12}"""))
        assertEquals("maya made teammates sign in again after 30 days", said("session_days_changed", """{"old_days": null, "days": 30}"""))
        assertEquals(
            "maya stopped limiting how long teammates stay signed in",
            said("session_days_changed", """{"old_days": 30, "days": null}"""),
        )
        assertEquals("maya changed how long teammates stay signed in", said("session_days_changed", """{"old_days": 30}"""))
        assertEquals("maya turned on SCIM", said("scim_token_made", """{"replaced": false}"""))
        assertEquals("maya made a new SCIM token, and the old one stopped working", said("scim_token_made", """{"replaced": true}"""))
        assertEquals("maya turned off SCIM", said("scim_turned_off", """{"provider_removed": false}"""))
        assertEquals(
            "maya removed the single sign-on provider, which turned off SCIM",
            said("scim_turned_off", """{"provider_removed": true}"""),
        )
        assertEquals(
            "Your directory turned off maya, who owns the team and stays on it",
            said("scim_owner_kept", """{"user_id": 23}""", actor = null, actorId = null),
        )
        assertEquals(
            "Your directory turned off the owner, who owns the team and stays on it",
            said("scim_owner_kept", """{"user_id": null, "username": null}""", actor = null, actorId = null),
        )
        assertEquals(
            "NewsBlur staff sent casey the sites of their closed account",
            said("staff_sent_closed_sites", """{"user_id": 5, "username": "casey"}""", actor = "staff", actorId = 1),
        )
        assertEquals(
            "NewsBlur staff opened casey's closed account",
            said("staff_opened_closed_account", """{"user_id": 5, "username": "casey"}""", actor = "staff", actorId = 1),
        )
    }

    // Test_TeamActivityText.kt: a leave or a removal says the account was closed only when its entry carries
    // account_closed true (contract "Closed accounts", Activity); a removal by the team's directory names no actor.
    @Test
    fun test_a_removal_or_a_leave_says_the_account_was_closed_only_when_its_entry_says_so() {
        assertEquals(
            "maya removed casey and their account was closed",
            said("member_removed", """{"user_id": 5, "account_closed": true}"""),
        )
        assertEquals("maya removed casey", said("member_removed", """{"user_id": 5, "account_closed": false}"""))
        assertEquals("maya removed casey", said("member_removed", """{"user_id": 5, "username": "casey"}"""))
        assertEquals(
            "Your directory removed casey and their account was closed",
            said("member_removed", """{"user_id": 5, "username": "casey", "via": "scim", "account_closed": true}""", actor = null),
        )
        assertEquals(
            "Your directory removed casey",
            said("member_removed", """{"user_id": 5, "username": "casey", "via": "scim"}""", actor = null, actorId = null),
        )
        assertEquals(
            "Your directory removed a teammate",
            said("member_removed", """{"user_id": 99, "via": "scim"}""", actor = null, actorId = null),
        )
        assertEquals(
            "casey left the team and their account was closed",
            said("member_left", """{"account_closed": true}""", actor = "casey"),
        )
        assertEquals("casey left the team", said("member_left", """{"account_closed": false}""", actor = "casey"))
        assertEquals("casey left the team", said("member_left", actor = "casey"))
    }

    // Test_TeamActivityText.kt: a count of 1 reads as one and 0 as many, and an entry missing what its sentence names
    // (a domain entry without its name) reads as any unknown entry, never as raw keys, "null" or a placeholder.
    @Test
    fun test_a_count_of_one_reads_as_one_and_an_entry_missing_its_values_never_reads_keys_or_null() {
        assertEquals("maya required single sign-on for 1 teammate", said("require_sso_on", """{"teammates": 1}"""))
        assertEquals("maya required single sign-on for 0 teammates", said("require_sso_on", """{"teammates": 0}"""))
        assertEquals("maya made teammates sign in again after 1 day", said("session_days_changed", """{"old_days": null, "days": 1}"""))
        assertEquals(
            "acme.example lost its verification after its DNS record was missing for 1 day",
            said("domain_unverified", """{"name": "acme.example", "days": 1}""", actor = null),
        )
        assertEquals("maya changed the team", said("domain_added", """{"domain_id": 4, "domain": "acme.example"}"""))
        assertEquals("maya changed the team", said("domain_removed", """{"domain_id": 4, "name": null}"""))
        assertEquals("The team was changed", said("domain_verified", """{"domain_id": 4, "again": true}""", actor = null))
        assertEquals("The team was changed", said("domain_failing", """{"unverify_date": "2026-12-10T20:00:00Z"}""", actor = null))
        assertEquals("The team was changed", said("domain_unverified", """{"days": 7}""", actor = null))
        val actions =
            listOf(
                "domain_added", "domain_verified", "domain_failing", "domain_unverified", "domain_removed", "sso_provider_saved",
                "sso_provider_removed", "sso_check_failing", "sso_check_recovered", "sso_linked", "sso_join_refused",
                "sso_joining_changed", "require_sso_on", "require_sso_off", "session_days_changed", "scim_token_made",
                "scim_turned_off", "scim_owner_kept", "staff_sent_closed_sites", "staff_opened_closed_account",
            )
        val empty = """{"name": null, "issuer_host": null, "protocol": null, "days": null, "teammates": null, "username": null}"""
        for (action in actions) {
            for (details in listOf("{}", empty)) {
                for (actor in listOf("maya", null)) {
                    val sentence = said(action, details, actor = actor)
                    assertFalse("$action $details $actor: $sentence", Regex("null|%|_|\\{").containsMatchIn(sentence))
                }
            }
        }
    }

    // Test_TeamActivityText.kt: the team's notification rules, limits and tests (contract section 8, Activity entries),
    // and what the folder, site and reorganization entries add when rules went with them, each only when its key is
    // there. The ways they can fail: an entry falls to the general line; a deleted account is named, or reads "null";
    // a count of 1 is plural; a key the server didn't send is said; a day is read in the wrong zone.
    @Test
    fun test_each_notification_entry_reads_as_the_web_says_it_and_never_names_a_deleted_account() {
        val courts = """"folder_id": 31, "folder_path": ["Courts"], "rule_id": 12"""
        val wire = """"feed_id": 4512, "feed_title": "Courthouse Wire West", "rule_id": 15"""
        assertEquals(
            "maya turned on required notifications for every new story in Courts",
            said("notification_rule_created", """{$courts, "trigger": "every", "required": true}"""),
        )
        assertEquals("maya turned on notifications for Focus stories in Courts", said("notification_rule_created", """{$courts, "trigger": "focus"}"""))
        assertEquals("maya turned off the notifications for Courthouse Wire West", said("notification_rule_created", """{$wire, "trigger": "off"}"""))
        assertEquals(
            "maya changed the notifications for Courts to Focus stories",
            said("notification_rule_changed", """{$courts, "changes": {"trigger": ["every", "focus"], "phone": [false, true]}}"""),
        )
        assertEquals(
            "maya changed how the notifications for Courts are sent",
            said("notification_rule_changed", """{$courts, "changes": {"phone": [false, true], "email": [true, false]}}"""),
        )
        assertEquals(
            "maya changed who gets the notifications for Courts",
            said("notification_rule_changed", """{$courts, "changes": {"audience": ["everyone", "chosen"], "user_ids": [[], [9]]}}"""),
        )
        assertEquals(
            "maya changed how often the notifications for Courts are sent",
            said("notification_rule_changed", """{$courts, "changes": {"frequency": ["immediately", "hour_6"]}}"""),
        )
        assertEquals(
            "maya changed the notifications for Courts",
            said("notification_rule_changed", """{$courts, "changes": {"frequency": ["immediately", "hour_6"], "phone": [false, true]}}"""),
        )
        assertEquals("maya made the notifications for the team's top level folder required", said("notification_rule_required", """{"folder_id": 1, "folder_path": []}"""))
        // Test_TeamActivityText.kt: 03:00 UTC on November 29 is November 28 in Los Angeles.
        val zone = TimeZone.getDefault()
        TimeZone.setDefault(TimeZone.getTimeZone("America/Los_Angeles"))
        try {
            assertEquals(
                "maya made the notifications for Courts optional. devon had made them required on November 28.",
                said(
                    "notification_rule_optional",
                    """{$courts, "required_by": {"user_id": 24, "username": "devon"}, "required_date": "2026-11-29T03:00:00Z"}""",
                ),
            )
        } finally {
            TimeZone.setDefault(zone)
        }
        assertEquals(
            "maya removed the required notifications for Courts",
            said("notification_rule_deleted", """{$courts, "trigger": "every", "required": true, "required_by": null, "required_date": null}"""),
        )
        assertEquals("maya removed the notifications for Courts", said("notification_rule_deleted", """{$courts, "trigger": "every", "required": false}"""))
        assertEquals(
            "maya raised the team's notification limit to 30 team notifications an hour for each teammate",
            said("notification_limits_changed", """{"limits": {"notify_hourly_limit": {"old": 20, "new": 30, "default": false}}}"""),
        )
        assertEquals(
            "maya lowered the team's notification limit to 1 story per site per check for each teammate",
            said("notification_limits_changed", """{"limits": {"notify_fetch_limit": {"old": 3, "new": 1, "default": false}}}"""),
        )
        assertEquals(
            "maya put the team's notification limit back to the default of 60 channel posts an hour",
            said("notification_limits_changed", """{"limits": {"channel_hourly_limit": {"old": 90, "new": 60, "default": true}}}"""),
        )
        assertEquals(
            "maya changed the team's notification limits to 1 story per site per check for each teammate, 24 stories an hour sent at once from each rule",
            said(
                "notification_limits_changed",
                """{"limits": {"source_hourly_limit": {"old": 12, "new": 24, "default": false}, "notify_fetch_limit": {"old": 3, "new": 1, "default": false}}}""",
            ),
        )
        assertEquals("maya sent a test notification to everyone on the team", said("notification_test_sent", """{"test_id": 42, "everyone": true}"""))
        assertEquals(
            "maya sent a test notification to devon and casey",
            said("notification_test_sent", """{"test_id": 42, "everyone": false, "user_ids": [24, 5], "usernames": ["devon", "casey"]}"""),
        )
        assertEquals(
            "maya sent a test notification to teammates",
            said("notification_test_sent", """{"test_id": 42, "everyone": false, "user_ids": [], "usernames": []}"""),
        )
        assertEquals("Someone sent a test notification to everyone on the team", said("notification_test_sent", """{"everyone": true}""", actor = null))
        // Test_TeamActivityText.kt: what a folder, site or reorganization entry adds for the rules that went with it.
        assertEquals(
            "maya deleted the folder Budget and everything in it, including 1 notification rule",
            said("folder_deleted", """{"folder_path": ["City Hall", "Budget"], "rules": 1}"""),
        )
        assertEquals("maya deleted the folder Budget and everything in it", said("folder_deleted", """{"folder_path": ["City Hall", "Budget"]}"""))
        assertEquals(
            "maya removed Bayport Ledger from Budget. Its notification rule went with it, since no other team folder holds it.",
            said("site_removed", """{"feed_title": "Bayport Ledger", "folder_path": ["Budget"], "rules": 1}"""),
        )
        assertEquals("maya removed Bayport Ledger from Budget", said("site_removed", """{"feed_title": "Bayport Ledger", "folder_path": ["Budget"]}"""))
        assertEquals(
            "maya reorganized the team's folders with AI: 3 sites moved, 1 notification rule moved with its folder, 2 notification rules removed",
            said(TeamActivityText.REORGANIZED, """{"moved": 3, "rules_moved": 1, "rules_removed": 2}"""),
        )
        assertEquals(
            "devon undid maya's AI reorganization of the team's folders. " +
                "It removed 1 notification rule a teammate made since on a site it took out of the team's folders.",
            said(
                TeamActivityText.REORGANIZATION_UNDONE,
                """{"applied_by": {"user_id": 23, "username": "maya"}, "rules_removed": 1}""",
                actor = "devon",
                actorId = 24,
            ),
        )
    }

    // Test_TeamActivityText.kt: the team's channels and Slack workspaces (contract section 10, "Activity entries"), and
    // the rule entries whose channels changed, as iOS words them: each from only the keys it carries, names joined with
    // "and", the entry's own sentence ended before "They also post to", and never an address, even one sent by mistake.
    @Test
    fun test_each_channel_entry_reads_as_the_webs_sentence_from_only_the_keys_it_carries_never_an_address() {
        val wall = """"channel_id": 31, "name": "Newsroom wall", "kind": "webhook", "address": "https://hooks.example.com/abc""""
        val alerts = """"channel_id": 32, "name": "#courts-alerts", "kind": "slack", "workspace_id": 4"""
        val places =
            """"places": [{"rule_id": 12, "folder_id": 31, "folder_path": ["Courts"], "rule_deleted": false},
            {"rule_id": 15, "feed_id": 4512, "feed_title": "Transit", "rule_deleted": true}, {"rule_id": 16, "folder_id": 1, "folder_path": []}]"""
        val workspace = """"workspace_id": 4, "name": "Harbor Dispatch""""
        val lines =
            listOf(
                "maya added the webhook Newsroom wall" to said("channel_added", "{$wall}"),
                "maya added #courts-alerts in Slack" to said("channel_added", "{$alerts}"),
                "maya renamed the channel Newsroom wall to Wall" to said("channel_renamed", """{"channel_id": 31, "name": "Wall", "old_name": "Newsroom wall"}"""),
                "maya renamed the channel Wall" to said("channel_renamed", """{"channel_id": 31, "name": "Wall"}"""),
                "maya gave Newsroom wall a new address" to said("channel_reconnected", "{$wall}"),
                "maya made a new signing secret for Newsroom wall" to said("channel_secret_rolled", "{$wall}"),
                "maya sent a test post to #courts-alerts" to said("channel_test_sent", "{$alerts}"),
                "devon turned posts to Newsroom wall back on" to said("channel_resumed", "{$wall}", actor = "devon", actorId = 24),
                "maya removed the webhook Newsroom wall. Courts, Transit, and the team's top level folder stopped posting there, " +
                    "and the notifications for Transit went with it." to said("channel_removed", "{$wall, $places}"),
                "maya removed #courts-alerts in Slack. Courts stopped posting there." to
                    said("channel_removed", """{$alerts, "places": [{"rule_id": 12, "folder_id": 31, "folder_path": ["Courts"], "rule_deleted": false}]}"""),
                "maya removed the webhook Newsroom wall" to said("channel_removed", "{$wall, \"places\": []}"),
                "Posts to Newsroom wall were paused because its address answered that it is gone" to
                    said("channel_broken", """{$wall, "reason": "gone"}""", actor = null, actorId = null),
                "Posts to Newsroom wall were paused after every post to it failed for 3 days" to
                    said("channel_broken", """{$wall, "reason": "failing", "days": 3}""", actor = null, actorId = null),
                "Posts to Newsroom wall were paused after every post to it failed for 1 day" to
                    said("channel_broken", """{$wall, "reason": "failing", "days": 1}""", actor = null, actorId = null),
                "Posts to #courts-alerts were paused because NewsBlur was removed from the private channel in Slack" to
                    said("channel_broken", """{$alerts, "reason": "not_in_channel"}""", actor = null, actorId = null),
                "Posts to #courts-alerts were paused because Slack can't find the channel any more" to
                    said("channel_broken", """{$alerts, "reason": "missing"}""", actor = null, actorId = null),
                "Posts to #courts-alerts were paused because the channel was archived in Slack" to
                    said("channel_broken", """{$alerts, "reason": "archived"}""", actor = null, actorId = null),
                "Posts to #courts-alerts were paused because Slack doesn't let apps post there" to
                    said("channel_broken", """{$alerts, "reason": "restricted"}""", actor = null, actorId = null),
                "Posts to #courts-alerts were paused until someone reconnects Slack" to
                    said("channel_broken", """{$alerts, "reason": "missing_scope"}""", actor = null, actorId = null),
                "maya connected the Harbor Dispatch Slack" to said("slack_connected", "{$workspace}"),
                "devon reconnected the Harbor Dispatch Slack" to said("slack_reconnected", "{$workspace}", actor = "devon", actorId = 24),
                "maya disconnected the Harbor Dispatch Slack" to said("slack_disconnected", "{$workspace}"),
                "maya disconnected the Harbor Dispatch Slack and its channel #courts-alerts" to
                    said("slack_disconnected", """{$workspace, "channels": ["#courts-alerts"], "places": []}"""),
                "maya disconnected the Harbor Dispatch Slack and its channels #courts-alerts and #transit-desk. Courts, Transit, and the " +
                    "team's top level folder stopped posting there, and the notifications for Transit went with it." to
                    said("slack_disconnected", """{$workspace, "channels": ["#courts-alerts", "#transit-desk"], $places}"""),
                "NewsBlur was removed from the Harbor Dispatch Slack, so posts to #courts-alerts and #transit-desk were paused" to
                    said("slack_removed", """{$workspace, "channels": ["#courts-alerts", "#transit-desk"]}""", actor = null, actorId = null),
                "NewsBlur was removed from the Harbor Dispatch Slack" to said("slack_removed", "{$workspace}", actor = null, actorId = null),
            )
        for ((expected, actual) in lines) assertEquals(expected, actual)
        assertTrue(lines.none { (_, line) -> line.contains("example.com") })

        val courts = """"folder_id": 31, "folder_path": ["Courts"], "rule_id": 12"""
        assertEquals(
            "maya turned on notifications for Focus stories in Courts. They also post to Newsroom wall and #courts-alerts.",
            said("notification_rule_created", """{$courts, "trigger": "focus", "channel_ids": [31, 32], "channels_added": ["Newsroom wall", "#courts-alerts"]}"""),
        )
        assertEquals(
            "maya changed how the notifications for Courts are sent. They now also post to #courts-alerts. They no longer post to Newsroom wall.",
            said(
                "notification_rule_changed",
                """{$courts, "changes": {"channel_ids": [[31], [32]]}, "channels_added": ["#courts-alerts"], "channels_removed": ["Newsroom wall"]}""",
            ),
        )
        assertEquals(
            "maya changed the notifications for Courts to every new story",
            said("notification_rule_changed", """{$courts, "changes": {"trigger": ["focus", "every"]}}"""),
        )
    }

    @Test
    fun test_a_member_reads_what_an_undo_did_to_the_sites_they_see() {
        val details = """{"undo_id": 40, "kind": "read", "sites": 0, "left": 2}"""
        assertEquals(
            "devon undid a mark as read, but the 2 team sites you see were read again since, so they stayed read",
            said("sites_read_undone", details, actor = "devon", viewer = "member"),
        )
        assertEquals(
            "devon tried to undo a change to what was read, but every site had changed again since",
            said("sites_read_undone", details, actor = "devon", viewer = "owner"),
        )
        assertEquals(
            "devon undid marking MetaFilter as read",
            said("sites_read_undone", """{"feed_title": "MetaFilter", "kind": "read"}""", "devon"),
        )
    }

    @Test
    fun test_undo_is_offered_only_on_a_bulk_read_whose_record_lasts_and_asks_by_its_kind() {
        val read = entry("sites_marked_read", """{"undo_id": 36, "sites": 1}""", undoable = true)
        assertTrue(TeamActivityText.offersUndo(read))
        assertEquals(36L, TeamActivityText.undoId(read))
        assertFalse(TeamActivityText.offersUndo(entry("sites_marked_read", """{"undo_id": 36}""", undoable = false)))
        // Test_TeamActivityText.kt: the entry saying it was undone names the same record and offers nothing.
        assertNull(TeamActivityText.undoId(entry("sites_read_undone", """{"undo_id": 36}""", undoable = true)))
        assertEquals(
            "Undo this? Those stories are read again for everyone.",
            TeamStringsXml.string(TeamActivityText.undoQuestion(entry("sites_marked_unread", """{"undo_id": 3}"""))),
        )
        assertEquals(
            "Undo this? Those stories are unread again for everyone, except any read since.",
            TeamStringsXml.string(TeamActivityText.undoQuestion(read)),
        )
    }

    @Test
    fun test_a_teams_ai_reorganization_and_its_undo_each_read_as_a_sentence_of_their_own_naming_who_did_it_and_whose_it_was() {
        val reorganized = TeamActivityText.REORGANIZED
        val undone = TeamActivityText.REORGANIZATION_UNDONE
        val ones =
            """"moved": 1, "copied": 1, "folders_created": 1, "folders_changed": 1, "folders_merged": 1, "folders_removed": 1,
            "muted": 1, "unsubscribed": 1, "added": 1, "icons": 1"""
        val devon = """"made_by": {"user_id": 24, "username": "devon"}"""
        // Test_TeamActivityText.kt: every change the apply made, each in the web's order with its own plural form.
        assertEquals(
            "maya reorganized the team's folders with AI: 1 site moved, 1 site added to a second folder, 1 folder added, " +
                "1 folder renamed or moved, 1 folder merged into another, 1 empty folder removed, 1 dead site muted, " +
                "1 dead site no longer followed, 1 new site followed, 1 new folder icon",
            said(reorganized, """{"reorganization_id": 1143, $ones}"""),
        )
        assertEquals(
            "maya reorganized the team's folders with AI, from a proposal devon made: 2 sites moved, 2 sites added to a second " +
                "folder, 2 folders added, 2 folders renamed or moved, 2 folders merged into others, 2 empty folders removed, " +
                "2 dead sites muted, 2 dead sites no longer followed, 2 new sites followed, 2 new folder icons",
            said(reorganized, """{"reorganization_id": 1143, $devon, ${ones.replace(": 1", ": 2")}}"""),
        )
        // Test_TeamActivityText.kt: a proposal the applier made, or one by an account deleted since, names nobody else,
        // and a count of 0 says nothing.
        for (madeBy in listOf("""{"user_id": 23, "username": "maya"}""", "null")) {
            assertEquals(
                madeBy,
                "maya reorganized the team's folders with AI: 3 sites moved, 1 folder added, 2 new sites followed",
                said(reorganized, """{"made_by": $madeBy, "moved": 3, "copied": 0, "folders_created": 1, "added": 2, "icons": 0}"""),
            )
        }
        assertEquals(
            "maya applied an AI reorganization of the team's folders, and nothing changed",
            said(reorganized, """{"moved": 0, "made_by": {"user_id": 23, "username": "maya"}}"""),
        )
        assertEquals(
            "maya applied an AI reorganization of the team's folders that devon proposed, and nothing changed",
            said(reorganized, """{$devon}"""),
        )
        assertEquals(
            "Someone reorganized the team's folders with AI, from a proposal devon made: 1 site moved",
            said(reorganized, """{$devon, "moved": 1}""", actor = null, actorId = null),
        )
        // Test_TeamActivityText.kt: the names are the server's, in bold.
        val named = TeamActivityText.sentence(entry(reorganized, """{$devon, "moved": 1}"""), members, "owner")
        val boldNames =
            named.args
                .filterIsInstance<TeamActivityText.Arg.Text>()
                .filter { it.bold }
                .map { it.value }
        assertEquals(listOf("maya", "devon"), boldNames)
        // Test_TeamActivityText.kt: an undo of one's own apply, of another's, and of a deleted account's, each followed by
        // what it replaced and what it left, each a sentence of its own only when its count isn't 0.
        val maya = """"applied_by": {"user_id": 23, "username": "maya"}"""
        assertEquals(
            "maya undid the AI reorganization of the team's folders they had applied.",
            said(undone, """{"reorganization_id": 1143, $maya, "put_back": 12, "replaced": 0, "left": 0}"""),
        )
        assertEquals(
            "devon undid maya's AI reorganization of the team's folders. It replaced 1 change a teammate made since. " +
                "2 changes couldn't be put back.",
            said(undone, """{$maya, "put_back": 12, "replaced": 1, "left": 2}""", actor = "devon", actorId = 24),
        )
        assertEquals(
            "devon undid an AI reorganization of the team's folders. It replaced 3 changes teammates made since. " +
                "1 change couldn't be put back.",
            said(undone, """{"applied_by": null, "replaced": 3, "left": 1}""", actor = "devon", actorId = 24),
        )
        assertEquals(
            "devon undid maya's AI reorganization of the team's folders. 1 change couldn't be put back.",
            said(undone, """{$maya, "replaced": 0, "left": 1}""", actor = "devon", actorId = 24),
        )
    }

    @Test
    fun test_undo_of_the_teams_reorganization_is_offered_only_on_the_entry_the_server_says_can_be_undone_only_to_owners_and_managers() {
        val reorganized = TeamActivityText.REORGANIZED
        val undoable =
            entry(reorganized, """{"reorganization_id": 1143, "moved": 3}""", undoable = true, undoUntil = "2026-12-12 20:57:35.129915")
        val entries =
            listOf(
                undoable,
                entry(reorganized, """{"reorganization_id": 1142}""", undoable = false),
                entry(reorganized, """{"reorganization_id": 1141}"""),
                entry(reorganized, "{}", undoable = true),
                entry(TeamActivityText.REORGANIZATION_UNDONE, """{"reorganization_id": 1143}""", undoable = true),
            )
        // Test_TeamActivityText.kt: the owner and managers are offered it on that entry alone; a member never, whatever
        // an entry says.
        for (role in listOf("owner", "manager", "member")) {
            assertEquals(
                role,
                listOf(role != "member", false, false, false, false),
                entries.map { TeamActivityText.offersReorganizeUndo(it, team(role)) },
            )
        }
        // Test_TeamActivityText.kt: the bulk reads' own Undo is never offered on it.
        assertFalse(TeamActivityText.offersUndo(undoable))
        // Test_TeamActivityText.kt: its last day is undo_until read as UTC, wherever the phone is.
        val zone = TimeZone.getDefault()
        try {
            TimeZone.setDefault(TimeZone.getTimeZone("America/Los_Angeles"))
            assertEquals(Instant.parse("2026-12-12T20:57:35Z").toEpochMilli(), TeamActivityText.reorganizeUndoUntil(undoable))
        } finally {
            TimeZone.setDefault(zone)
        }
        assertNull(TeamActivityText.reorganizeUndoUntil(entries[1]))
    }

    @Test
    fun test_undo_of_the_teams_reorganization_asks_in_the_webs_words_and_says_what_came_of_it_or_the_servers_refusal() {
        assertEquals(
            "Undo this reorganization for everyone on Harbor Dispatch? The folders and sites it changed go back to how they " +
                "were before it, also where teammates changed them since.",
            TeamStringsXml.sentence(TeamActivityText.reorganizeUndoQuestion(team("manager"))),
        )
        // Test_TeamActivityText.kt: what an undo answered, a line for each count that isn't 0, and a folder that came back
        // under a numbered title, that title in bold.
        val answer =
            JsonParser
                .parseString(
                    """{"code": 1, "put_back": 18, "replaced": 2, "left": 1,
                    "left_items": [{"kind": "site", "feed_id": 9, "reason": "left_team"}],
                    "renamed": [{"folder_id": 4, "title": "Design (2)"}]}""",
                ).asJsonObject
        val undone = TeamReorganizeUndo.from(TeamApi.Answer(1, null, null, answer))
        val outcome = (undone as TeamReorganizeUndo.Undone).outcome
        val lines = TeamActivityText.reorganizeUndoLines(outcome)
        assertEquals(
            listOf(
                "18 folders and sites went back to how they were",
                "2 of them went back over changes teammates made since",
                "1 site wasn't put back, since the team stopped following it or it is gone",
                "A folder came back as “Design (2)”, since its old name is taken now.",
            ),
            lines.map(TeamStringsXml::sentence),
        )
        assertEquals(listOf(TeamActivityText.Arg.Text("Design (2)")), lines.last().args)
        // Test_TeamActivityText.kt: a refusal shows the server's sentence as it is; one without leaves the app's own,
        // and no answer at all is no refusal.
        val superseded = "The team's folders were reorganized again since, so only the newest reorganization can be undone."
        assertEquals(
            TeamReorganizeUndo.Refused(superseded),
            TeamReorganizeUndo.from(TeamApi.Answer(-1, "superseded", superseded, JsonParser.parseString("{}").asJsonObject)),
        )
        assertEquals(
            TeamReorganizeUndo.Refused(null),
            TeamReorganizeUndo.from(TeamApi.Answer(-1, "not_allowed", null, JsonParser.parseString("{}").asJsonObject)),
        )
        assertEquals(TeamReorganizeUndo.NoAnswer, TeamReorganizeUndo.from(TeamApi.Answer(null, null, null, null)))
        // Test_TeamActivityText.kt: the answer stays over the log while the team and role are the same, and goes with them.
        val log = TeamActivityLog().afterTeam(team("manager")).copy(reorganizeOutcome = outcome)
        assertEquals(outcome, log.afterTeam(team("manager")).reorganizeOutcome)
        assertNull(log.afterTeam(team("member")).reorganizeOutcome)
    }

    @Test
    fun test_what_an_undo_of_the_teams_reorganization_left_reads_a_sentence_for_each_reason_and_an_unknown_one_falls_to_a_general_line() {
        fun lines(body: String) =
            TeamActivityText
                .reorganizeUndoLines(TeamReorganizeOutcome.from(JsonParser.parseString(body).asJsonObject))
                .map(TeamStringsXml::sentence)

        val reasons = listOf("not_covered", "left_team", "folder_gone", "site_limit", "kept_for_teammates", "would_cycle")

        fun left(each: Int) =
            reasons.joinToString(", ") { reason ->
                (1..each).joinToString(", ") { """{"kind": "folder", "folder_id": $it, "reason": "$reason"}""" }
            }
        assertEquals(
            listOf(
                "1 stayed as it is, since its folder is shared with chosen teammates or read personally or with read receipts now",
                "1 site wasn't put back, since the team stopped following it or it is gone",
                "1 wasn't put back, since the folder it was in is gone",
                "1 site stays muted, since the team has no room to make it active again",
                "1 folder the reorganization made stays, since it holds what a teammate put there",
                "1 folder stays where it is, since the folder it was in is inside it now",
            ),
            lines("""{"put_back": 0, "replaced": 0, "left": 6, "left_items": [${left(1)}]}"""),
        )
        assertEquals(
            listOf(
                "2 stayed as they are, since their folders are shared with chosen teammates or read personally or with read receipts now",
                "2 sites weren't put back, since the team stopped following them or they are gone",
                "2 weren't put back, since the folders they were in are gone",
                "2 sites stay muted, since the team has no room to make them active again",
                "2 folders the reorganization made stay, since they hold what teammates put there",
                "2 folders stay where they are, since the folders they were in are inside them now",
            ),
            lines("""{"left": 12, "left_items": [${left(2)}]}"""),
        )
        // Test_TeamActivityText.kt: a reason the app doesn't know, and an item the list leaves out, are still counted.
        assertEquals(
            listOf("1 folder or site went back to how it was", "2 changes couldn't be undone"),
            lines("""{"put_back": 1, "replaced": 0, "left": 2, "left_items": [{"kind": "site", "feed_id": 3, "reason": "moved_on"}]}"""),
        )
        assertEquals(listOf("1 change couldn't be undone"), lines("""{"left": 1, "left_items": []}"""))
        assertEquals(emptyList<String>(), lines("{}"))
    }

    // Test_TeamActivityText.kt: the ways an answer to Undo of the team's reorganization can show wrongly, listed before
    // its code: an answer that comes after the team changed, or after the role changed to member, still shows its outcome,
    // a pill or a note; an answer for the same team and role, after a mere reload, is dropped; a lost answer followed by a
    // log that shows that reorganization undone keeps its note or doesn't read the feed list again; a lost answer
    // followed by a log that doesn't show it, a failed read, or an undo of another reorganization, clears the note or
    // takes Undo away; a refusal is cleared as if it were lost; after an undone answer the entry still offers Undo while
    // the read is out or after it fails; and a change of team or role no longer drops everything.

    @Test
    fun test_an_answer_to_undo_of_the_teams_reorganization_shows_nothing_once_the_team_or_the_role_changed_before_it_came() {
        val manager = team("manager")
        val asked = manager.id to manager.role
        val outcome = TeamReorganizeOutcome(putBack = 18)
        val refusal = "That change was already undone."
        val answers = listOf(TeamReorganizeUndo.Undone(outcome), TeamReorganizeUndo.Refused(refusal), TeamReorganizeUndo.NoAnswer)
        val sent = log(manager, applied).reorganizeSent(1143)
        // Test_TeamActivityText.kt: the team read again meanwhile for the same team and role: the answer is the log's.
        val reread = sent.afterTeam(manager)
        assertEquals(outcome, reread.reorganizeAnswered(asked, 1143, answers[0]).reorganizeOutcome)
        assertEquals(
            TeamReorganizeNote(1143, refusal, lost = false),
            reread.reorganizeAnswered(asked, 1143, answers[1]).reorganizeNote(1143),
        )
        // Test_TeamActivityText.kt: made a member, or on another team, before it came: nothing of any answer shows, and the
        // log is given back as it was.
        val otherTeam = TeamPayload(id = 2, name = "Bayport Desk", status = "active", role = "manager", members = members)
        for (now in listOf(team("member"), otherTeam)) {
            val changed = sent.afterTeam(now)
            for (answer in answers) {
                val after = changed.reorganizeAnswered(asked, 1143, answer)
                assertSame("${now.id} ${now.role} $answer", changed, after)
                assertNull(after.reorganizeOutcome)
                assertTrue(after.reorganizeNotes.isEmpty())
            }
        }
        // Test_TeamActivityText.kt: a change of team or role still drops all of it.
        val holding =
            reread
                .reorganizeAnswered(asked, 1143, answers[0])
                .copy(reorganizeNotes = mapOf(1143L to TeamReorganizeNote(1143, null, lost = true)), feedsToRead = true)
        val dropped = holding.afterTeam(team("member"))
        assertNull(dropped.reorganizeOutcome)
        assertTrue(dropped.reorganizeNotes.isEmpty())
        assertFalse(dropped.feedsToRead)
        assertTrue(dropped.entries.isEmpty())
    }

    @Test
    fun test_a_lost_answer_to_undo_of_the_teams_reorganization_goes_once_a_read_of_the_log_shows_that_reorganization_undone() {
        val manager = team("manager")
        val asked = manager.id to manager.role
        val lost = log(manager, applied).reorganizeSent(1143).reorganizeAnswered(asked, 1143, TeamReorganizeUndo.NoAnswer)
        val note = TeamReorganizeNote(1143, null, lost = true)
        assertEquals(note, lost.reorganizeNote(1143))
        // Test_TeamActivityText.kt: read again and not undone, the read failing, or showing an undo of another
        // reorganization: the note stays, Undo stays to be pressed, and the feed list isn't asked for.
        val reading = requireNotNull(lost.begin(1))
        for ((how, after) in listOf(
            "not undone" to read(lost, applied),
            "read failed" to reading.answered(reading.read, 1, null, "That didn't work. Please try again."),
            "another undone" to read(lost, undoneOf(1142), applied),
        )) {
            assertEquals(how, note, after.reorganizeNote(1143))
            assertFalse(how, after.feedsToRead)
            assertTrue(how, TeamActivityText.offersReorganizeUndo(after.entries.last(), manager))
        }
        // Test_TeamActivityText.kt: the read shows that reorganization undone: the note goes, and the feed list is to be
        // read again, once.
        val settled = read(lost, undoneOf(1143), appliedUndone)
        assertNull(settled.reorganizeNote(1143))
        assertTrue(settled.feedsToRead)
        assertFalse(settled.feedsRead().feedsToRead)
        // Test_TeamActivityText.kt: a refusal stays as the server said it, whatever the log shows.
        val refused =
            lost
                .reorganizeSent(1143)
                .reorganizeAnswered(asked, 1143, TeamReorganizeUndo.Refused("That change was already undone."))
        val stays = read(refused, undoneOf(1143), appliedUndone)
        assertEquals(TeamReorganizeNote(1143, "That change was already undone.", lost = false), stays.reorganizeNote(1143))
        assertFalse(stays.feedsToRead)
    }

    // Test_TeamActivityText.kt: and opening the Undo question, or opening and cancelling it, drops a lost answer's note,
    // so a read that shows the undo went through no longer settles it and the feed list is never read again; or the
    // question stays open after its answer.
    @Test
    fun test_opening_or_cancelling_the_undo_question_keeps_a_lost_answers_note_so_a_read_that_shows_the_undo_still_settles_it() {
        val manager = team("manager")
        val note = TeamReorganizeNote(1143, null, lost = true)
        val lost =
            log(manager, applied)
                .reorganizeAsked(1143)
                .reorganizeSent(1143)
                .reorganizeAnswered(manager.id to manager.role, 1143, TeamReorganizeUndo.NoAnswer)
        // Test_TeamActivityText.kt: the answer closed the question it was sent from.
        assertNull(lost.reorganizeAsking)
        val opened = lost.reorganizeAsked(1143)
        assertEquals(1143L, opened.reorganizeAsking)
        for ((how, asking) in listOf("opened" to opened, "opened and cancelled" to opened.reorganizeAskClosed())) {
            // Test_TeamActivityText.kt: the note stays, in the question while it is open and under the entry after, and a
            // read that shows that reorganization undone settles it and asks for the feed list.
            assertEquals(how, note, asking.reorganizeNote(1143))
            val settled = read(asking, undoneOf(1143), appliedUndone)
            assertNull(how, settled.reorganizeNote(1143))
            assertTrue(how, settled.feedsToRead)
        }
        assertNull(opened.reorganizeAskClosed().reorganizeAsking)
        // Test_TeamActivityText.kt: only sending another Undo drops it.
        assertNull(opened.reorganizeSent(1143).reorganizeNote(1143))
    }

    // Test_TeamActivityText.kt: and, while an Undo is out, a read shows a newer reorganization, applied since, whose
    // question is opened: the older Undo's answer closes that question, takes its note, or marks its entry; or sending
    // the newer Undo drops the older one's note.
    @Test
    fun test_an_answer_to_an_older_undo_closes_only_its_own_question_and_leaves_a_newer_reorganizations_as_they_are() {
        val manager = team("manager")
        val asked = manager.id to manager.role
        val newerApplied =
            entry(
                TeamActivityText.REORGANIZED,
                """{"reorganization_id": 1144, "moved": 2}""",
                undoable = true,
                undoUntil = "2026-12-13 09:00:00",
            )
        val answers =
            listOf(
                TeamReorganizeUndo.Undone(TeamReorganizeOutcome(putBack = 18)),
                TeamReorganizeUndo.Refused("The team's folders were reorganized again since."),
                TeamReorganizeUndo.NoAnswer,
            )
        // Test_TeamActivityText.kt: Undo of 1143 sent from its question; a read while it is out shows 1144, which can be
        // undone now, and its question is opened.
        val out = read(log(manager, applied).reorganizeAsked(1143).reorganizeSent(1143), newerApplied, appliedUndone)
        val newer = out.reorganizeAsked(1144)
        for (answer in answers) {
            val after = newer.reorganizeAnswered(asked, 1143, answer)
            assertEquals("$answer", 1144L, after.reorganizeAsking)
            assertTrue("$answer", TeamActivityText.offersReorganizeUndo(after.entries.first(), manager))
            // Test_TeamActivityText.kt: with its own question still open, the answer closes it.
            assertNull("$answer", out.reorganizeAnswered(asked, 1143, answer).reorganizeAsking)
        }
        // Test_TeamActivityText.kt: the newer Undo's lost answer keeps its note through every answer to the older one, and
        // the older one's lost answer keeps its note when the newer Undo is sent.
        val newerLost = newer.reorganizeSent(1144).reorganizeAnswered(asked, 1144, TeamReorganizeUndo.NoAnswer)
        for (answer in answers) {
            assertEquals(
                "$answer",
                TeamReorganizeNote(1144, null, lost = true),
                newerLost.reorganizeAnswered(asked, 1143, answer).reorganizeNote(1144),
            )
        }
        val olderLost = out.reorganizeAnswered(asked, 1143, TeamReorganizeUndo.NoAnswer)
        assertEquals(TeamReorganizeNote(1143, null, lost = true), olderLost.reorganizeAsked(1144).reorganizeSent(1144).reorganizeNote(1143))
    }

    // Test_TeamActivityText.kt: with two Undos whose answers were lost, a read that shows one went through settles that
    // one's note and leaves the other's, so the other can still be settled when a read shows it.
    @Test
    fun test_a_read_that_shows_one_of_two_lost_undos_went_through_settles_that_ones_note_and_leaves_the_others() {
        val manager = team("manager")
        val asked = manager.id to manager.role
        val newerApplied = entry(TeamActivityText.REORGANIZED, """{"reorganization_id": 1144, "moved": 2}""", undoable = true)
        val bothLost =
            log(manager, newerApplied, applied)
                .reorganizeSent(1143)
                .reorganizeAnswered(asked, 1143, TeamReorganizeUndo.NoAnswer)
                .reorganizeSent(1144)
                .reorganizeAnswered(asked, 1144, TeamReorganizeUndo.NoAnswer)
        assertEquals(setOf(1143L, 1144L), bothLost.reorganizeNotes.keys)
        // Test_TeamActivityText.kt: a read that shows only one of them undone, either one: its note goes, the other's stays,
        // and the feed list is to be read again.
        for ((confirmed, other) in listOf(1144L to 1143L, 1143L to 1144L)) {
            val settled = read(bothLost, undoneOf(confirmed), newerApplied, applied)
            assertNull("$confirmed", settled.reorganizeNote(confirmed))
            assertEquals("$confirmed", TeamReorganizeNote(other, null, lost = true), settled.reorganizeNote(other))
            assertTrue("$confirmed", settled.feedsToRead)
        }
        // Test_TeamActivityText.kt: a read that shows both settles both.
        assertTrue(read(bothLost, undoneOf(1144), undoneOf(1143), newerApplied, applied).reorganizeNotes.isEmpty())
    }

    @Test
    fun test_undo_of_the_teams_reorganization_is_no_longer_offered_once_its_answer_says_it_was_undone_before_the_log_is_read_again() {
        val manager = team("manager")
        val outcome = TeamReorganizeOutcome(putBack = 18)
        val undone =
            log(manager, applied)
                .reorganizeSent(1143)
                .reorganizeAnswered(manager.id to manager.role, 1143, TeamReorganizeUndo.Undone(outcome))
        assertFalse(TeamActivityText.offersReorganizeUndo(undone.entries.single(), manager))
        // Test_TeamActivityText.kt: while the log is read again, and after that read failed, the entry still shown offers
        // no Undo and no last day, and what the undo did stays over it.
        val reading = requireNotNull(undone.begin(1))
        assertFalse(TeamActivityText.offersReorganizeUndo(reading.entries.single(), manager))
        val failed = reading.answered(reading.read, 1, null, "That didn't work. Please try again.")
        assertFalse(TeamActivityText.offersReorganizeUndo(failed.entries.single(), manager))
        assertNull(TeamActivityText.reorganizeUndoUntil(failed.entries.single()))
        assertEquals(outcome, failed.reorganizeOutcome)
    }
}
