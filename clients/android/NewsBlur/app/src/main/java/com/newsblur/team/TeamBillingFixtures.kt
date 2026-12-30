package com.newsblur.team

import android.content.Context
import com.google.gson.GsonBuilder
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.google.gson.JsonPrimitive
import com.newsblur.BuildConfig
import java.io.File

/**
 * TeamBillingFixtures.kt: canned billing that shows, in a debug build only, the states of the team dialog's Billing tab
 * (TeamBillingTab.kt) and of a hand over that the local demo team can't reach without changing what it really holds:
 * a team Stripe bills with teammates who read, newer rates and an agreement ("paid"), last month being billed now
 * ("open"), a move to a plan of the owner's own waiting with nothing billed ("nothing"), last month not charged
 * ("failed"), a team whose plan ended ("ended"), and a teammate asked to take over a paid team or a comp
 * ("transfer_paid", "transfer_comp"). A debug build reads them while the app's own files hold team_billing_fixture,
 * written with adb run-as, which only a debug build allows; a release build never looks. GET /team/ still comes from
 * the server, and the fixture rewrites only its billing, status or hand over, with the rates the profile really sends
 * and the server's sentences in English (apps/team/client_billing.py). In fixture mode the dialog sends no change.
 */
object TeamBillingFixtures {
    private const val FILE = "team_billing_fixture"
    private const val FOLDERS_FILE = "team_folders_fixture"
    private const val FOLDERS_RECEIPTS = "receipts"
    private const val FOLDERS_READER = "reader"

    // TeamBillingFixtures.kt: the contract's example month (billing-p11), October 2027 on the UTC calendar.
    private const val OCTOBER_1 = 1822348800L
    private const val NOVEMBER_1 = 1825027200L

    fun state(context: Context): String? =
        if (BuildConfig.DEBUG) {
            File(context.filesDir, FILE)
                .takeIf { it.exists() }
                ?.readText()
                ?.trim()
                ?.takeIf { it.isNotEmpty() }
        } else {
            null
        }

    /**
     * The folders fixture, read like the billing one from the app's own files (team_folders_fixture), in a debug build
     * only. "receipts" shows the Folders tab's first folder with sites in read receipts, its first site muted by the
     * team's first manager, which the demo team's folders don't hold: a folder's "One for the team" row then lists
     * no reads and names the mute (TeamFolderRules.oneForTheTeam). "reader" shows the folders as a teammate who may not
     * change them sees them (can_edit false), while the demo team lets members edit. An empty file turns it off.
     */
    fun foldersState(context: Context): String? =
        if (BuildConfig.DEBUG) {
            File(context.filesDir, FOLDERS_FILE)
                .takeIf { it.exists() }
                ?.readText()
                ?.trim()
                ?.takeIf { it == FOLDERS_RECEIPTS || it == FOLDERS_READER }
        } else {
            null
        }

    /** GET /team/folders's answer with the folders fixture's state put in. */
    fun foldersAnswer(
        answer: TeamApi.Answer,
        state: String,
    ): TeamApi.Answer {
        val body = answer.body?.deepCopy() ?: return answer
        if (state == FOLDERS_READER) {
            body.addProperty("can_edit", false)
            return answer.copy(body = body)
        }
        if (state != FOLDERS_RECEIPTS) return answer
        val folders = body.getAsJsonArray("folders") ?: return answer
        val manager =
            body
                .getAsJsonArray("members")
                ?.mapNotNull { it as? JsonObject }
                ?.firstOrNull { it.get("role")?.asString == TeamDialogRules.ROLE_MANAGER } ?: return answer
        val folder =
            folders.mapNotNull { it as? JsonObject }.firstOrNull { folder ->
                folder.get("parent_id")?.isJsonNull == false && (folder.getAsJsonArray("sites")?.size() ?: 0) > 0
            } ?: return answer
        folder.addProperty("read_mode", TeamState.MODE_RECEIPTS)
        val site = folder.getAsJsonArray("sites")[0] as? JsonObject ?: return answer
        // TeamBillingFixtures.kt: muted_by as apps/team/folders.py sends it, the teammate who muted the site.
        site.addProperty("muted", true)
        site.add(
            "muted_by",
            JsonObject().apply {
                add("user_id", manager.get("user_id"))
                add("username", manager.get("username"))
                add("date", JsonNull.INSTANCE)
            },
        )
        return answer.copy(body = body)
    }

    /** GET /team/'s answer with the fixture's state put in, for the viewer the server answered for. */
    fun answer(
        answer: TeamApi.Answer,
        state: String,
        rates: TeamRates?,
        viewerId: Long?,
    ): TeamApi.Answer {
        val team = TeamPayload.from(answer.body) ?: return answer
        val changed = applied(team, state, rates ?: return answer, viewerId)
        val body =
            JsonObject().apply {
                addProperty("code", 1)
                add("team", GsonBuilder().serializeNulls().create().toJsonTree(changed))
            }
        return answer.copy(body = body)
    }

    private fun applied(
        team: TeamPayload,
        state: String,
        rates: TeamRates,
        viewerId: Long?,
    ): TeamPayload {
        val rate = rates[team.plan] ?: return team
        val base = rate.baseCents ?: return team
        val teammate = rate.teammateCents ?: return team
        val size = team.seatLimit ?: return team
        if (state.startsWith("transfer")) {
            if (team.role == TeamDialogRules.ROLE_OWNER) return team
            val viewer = team.members.firstOrNull { it.userId == viewerId } ?: return team
            val comp = state == "transfer_comp"
            return team.copy(
                transfer =
                    TeamTransfer(
                        pendingOwnerId = viewer.userId,
                        pendingOwner = viewer.username,
                        expireDate = "2027-10-22 12:00:00",
                        isPendingOwner = true,
                        plan = team.plan,
                        currency = rates.currency,
                        baseCents = if (comp) 0L else base,
                        teammateCents = if (comp) 0L else teammate,
                        rateVersion = if (comp) JsonNull.INSTANCE else JsonPrimitive(rates.version ?: 1),
                        seatLimit = size,
                        message =
                            if (comp) {
                                "The team's plan is free, so there's nothing to pay."
                            } else {
                                "${rate.message} The team keeps its maximum size of $size people."
                            },
                    ),
            )
        }
        if (team.role != TeamDialogRules.ROLE_OWNER) return team
        val readers =
            team.members
                .filter { it.role != TeamDialogRules.ROLE_OWNER }
                .take(2)
                .mapIndexed { index, member ->
                    // TeamBillingFixtures.kt: the first read all month; the second joined on the 10th, so its share is
                    // the part of the month it held a place for.
                    TeamBillingReader(
                        member.userId,
                        member.username,
                        OCTOBER_1 + (4 + 7 * index) * 86400L,
                        if (index == 0) teammate else teammate * 22 / 31,
                    )
                }
        val soFar = readers.sumOf { it.cents }
        val rounded = soFar / 100 * 100
        val paid =
            TeamBilling(
                currency = rates.currency,
                provider = TeamPlans.PROVIDER_STRIPE,
                comped = false,
                month = "2027-10",
                paidThrough = NOVEMBER_1,
                lastPayment = TeamLastPayment(34627, OCTOBER_1 + 3600, base + 200),
                rates = rates,
                mostAMonthMessage =
                    "At its maximum size of $size people, the team costs at most " +
                        "${dollars(base + (size - 1).toLong() * teammate)} a month.",
                activeTeammates = readers,
                teammatesSoFarCents = soFar,
                teammatesSoFarRoundedCents = rounded,
                soFarMessage =
                    "So far this month, ${readers.size} teammates have read a story: ${dollars(rounded)} " +
                        "if they stay on the team until the month ends.",
                lastMonth =
                    TeamLastMonth(
                        "2027-09",
                        "billed",
                        1,
                        200,
                        200,
                        OCTOBER_1 + 300,
                        "In September, 1 teammate read a story, and $2 was billed for them.",
                    ),
                agreed = TeamAgreed(team.owner?.username, 1821441600, team.plan, rates.version, size),
                nextRates =
                    TeamNextRates(
                        "2028-01",
                        1830297600,
                        "From January 1, 2028, your team's plan costs ${dollars(base + 600)} a month, plus ${dollars(teammate + 100)} " +
                            "for each other teammate who reads a story that month.",
                    ),
            )
        val billing =
            when (state) {
                "open" ->
                    paid.copy(
                        lastMonth =
                            TeamLastMonth(
                                "2027-09",
                                "open",
                                1,
                                1000,
                                0,
                                null,
                                "In September, 1 teammate read a story, and $10 for them is being billed now.",
                            ),
                    )
                "nothing" ->
                    paid.copy(
                        pendingPlan = "pro",
                        activeTeammates = emptyList(),
                        teammatesSoFarCents = 0,
                        teammatesSoFarRoundedCents = 0,
                        soFarMessage = "So far this month, no teammate has read a story.",
                        lastMonth =
                            TeamLastMonth(
                                "2027-09",
                                "billed_nothing",
                                0,
                                0,
                                0,
                                null,
                                "No teammate read a story in September, so nothing is billed for teammates.",
                            ),
                        nextRates = null,
                    )
                "failed" ->
                    paid.copy(
                        lastMonth =
                            TeamLastMonth(
                                "2027-09",
                                "failed",
                                1,
                                400,
                                0,
                                null,
                                "In September, 1 teammate read a story, which came to $4. " +
                                    "It wasn't charged, and NewsBlur will settle it with you.",
                            ),
                    )
                "ended" ->
                    paid.copy(
                        activeTeammates = emptyList(),
                        teammatesSoFarCents = 0,
                        teammatesSoFarRoundedCents = 0,
                        soFarMessage = null,
                        nextRates = null,
                    )
                else -> paid
            }
        return team.copy(billing = billing, status = if (state == "ended") "inactive" else team.status)
    }

    // TeamBillingFixtures.kt: money as the server's English sentences write it, "$49" or "$10.25".
    private fun dollars(cents: Long): String = if (cents % 100 == 0L) "$${cents / 100}" else "$%d.%02d".format(cents / 100, cents % 100)
}
