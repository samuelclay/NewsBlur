package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.domain.Classifier
import com.newsblur.domain.ClassifierScope
import com.newsblur.team.TeamActivityText.Arg
import com.newsblur.team.TeamActivityText.Sentence
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/**
 * TeamTraining.kt: what the trainer (fragment/IntelTrainerSections.kt, fragment/AiClassifierSections.kt) and the rule
 * editor's Focus card (TeamRuleEditor.kt estimateSentences, TeamRuleEditorViews.kt) say about a team's training, iOS's
 * clients/ios/Classes/TeamTraining.swift without any drawing. Training on a team site or a team folder is the team's:
 * anyone on the team changes it, it is kept on the owner's account and it decides Focus and hidden stories for every
 * teammate. The trainer knows a team site from the feed list (TeamState.isTeamSite) and asks GET /classifier/<feed_id>
 * once an opening, only on a team site, for who set each rule (trained_by) and the Focus rule the site's liked training
 * sends (focus_rule), as section 11 of the notifications client contract gives them. An account on no team has no team
 * site, so it asks nothing and sees nothing new. Every sentence is a resource with its arguments.
 */
object TeamTraining {
    /** The estimate names at most this many liked rules (apps/team/notify_estimate.py LIKED_NAMED). */
    const val LIKED_NAMED = 5

    /** A person who set a team rule, as the contract writes one: {"user_id", "username"}. A person without a name is none. */
    data class Trainer(
        val userId: Long?,
        val username: String,
    ) {
        companion object {
            fun from(json: JsonElement?): Trainer? {
                val person = json as? JsonObject ?: return null
                val username = person.text("username")?.takeIf { it.isNotEmpty() } ?: return null
                return Trainer(person.number("user_id"), username)
            }
        }
    }

    /** The team notification rule whose Focus stories a team site's training decides (focus_rule), by its place's title. */
    data class FocusRule(
        val ruleId: Long?,
        val title: String,
    ) {
        companion object {
            fun from(json: JsonElement?): FocusRule? {
                val rule = json as? JsonObject ?: return null
                val title = rule.text("title")?.takeIf { it.isNotEmpty() } ?: return null
                return FocusRule(rule.number("rule_id"), title)
            }
        }
    }

    /**
     * GET /classifier/<feed_id> on a team site. Every key may be missing (an older server, a rule set before names were
     * kept, a site whose nearest rule isn't a Focus rule), and a missing key shows nothing.
     */
    class Answer(
        val feedId: String,
        val focusRule: FocusRule?,
        // TeamTraining.kt: who set each rule, by the classifiers payload's key ("titles", "title_regex", "authors", ...,
        // "feeds", and later "prompts" and "image_prompts") and then by the rule's value, as the payload keys its scores.
        private val trainedBy: Map<String, Map<String, Trainer>>,
    ) {
        fun trainer(
            key: String,
            value: String,
        ): Trainer? = trainedBy[key]?.get(value)

        companion object {
            fun from(
                feedId: String,
                body: JsonObject?,
            ): Answer {
                val trainedBy =
                    (body?.get("trained_by") as? JsonObject)?.entrySet().orEmpty().associate { (key, rules) ->
                        key to
                            (rules as? JsonObject)?.entrySet().orEmpty().mapNotNull { (value, person) ->
                                Trainer.from(person)?.let { value to it }
                            }.toMap()
                    }
                return Answer(feedId, FocusRule.from(body?.get("focus_rule")), trainedBy)
            }
        }
    }

    /**
     * What a team site's trainer shows of the team, worked out without the views: the line under its question, the
     * Focus line, the caption of "All sites", the natural language classifiers' line, and each rule's Focus mark and
     * name. [of] gives null on a site that is no team's, where the trainer draws what it always drew.
     */
    class TrainerTeam private constructor(
        val feedId: String,
        val teamLine: Sentence,
        val answer: Answer?,
        private val viewerId: Long?,
    ) {
        /** The line under the team line while the site's nearest team rule is a Focus rule. */
        val focusLine: Sentence?
            get() {
                val rule = answer?.focusRule ?: return null
                return Sentence(text = R.string.team_training_focus_line, args = listOf(Arg.Text(rule.title, bold = false)))
            }

        /** "All sites" saves the person's own rule, which scores none of the team's sites, so its caption says so. */
        @StringRes
        val allSitesCaption: Int = R.string.team_training_all_sites_caption

        /** The natural language classifiers' section on a team site: whose classifiers they are and whose credits they spend. */
        @StringRes
        val aiLine: Int = R.string.team_training_ai_line

        /** The Focus mark's words for a rule with this score and scope, or null for no mark. */
        fun focusMark(
            score: Int?,
            scope: ClassifierScope,
        ): Sentence? {
            if (!marksRule(score, scope)) return null
            val rule = answer?.focusRule ?: return null
            return Sentence(text = R.string.team_training_focus_mark, args = listOf(Arg.Text(rule.title, bold = false)))
        }

        /** "Set by ..." for the rule of this classifier type and value, or null when the answer names no one. */
        fun setBy(
            type: Int,
            value: String,
        ): Sentence? {
            val key = payloadKey(type) ?: return null
            val trainer = answer?.trainer(key, value) ?: return null
            if (viewerId != null && trainer.userId == viewerId) return Sentence(text = R.string.team_training_set_by_you)
            return Sentence(text = R.string.team_training_set_by, args = listOf(Arg.Text(trainer.username, bold = false)))
        }

        /** The same site with an answer that came; an answer asked for another site is never shown on this one. */
        fun with(answer: Answer?): TrainerTeam = TrainerTeam(feedId, teamLine, answer?.takeIf { it.feedId == feedId }, viewerId)

        companion object {
            fun of(
                team: TeamState?,
                feedId: String?,
                siteTitle: String,
                viewerId: Long?,
            ): TrainerTeam? {
                if (feedId == null || team?.isTeamSite(feedId) != true) return null
                return TrainerTeam(feedId, teamLine(siteTitle, team.teamName), null, viewerId)
            }
        }
    }

    /**
     * Asks GET /classifier/<feed_id> once an opening of a team site's trainer and keeps the answer for that site. The
     * trainer makes one for each opening and prepares it whenever it draws; nothing is asked on any other site, so an
     * account on no team asks nothing. A refusal, a 404 or no answer leaves an answer with nothing to show, and an answer
     * that comes after the opening ended or after the account changed (TeamStateStore.generation) is dropped.
     */
    class Asker(
        private val fetch: suspend (feedId: String) -> JsonObject?,
        private val accountGeneration: () -> Long = TeamStateStore::generation,
    ) {
        var answer: Answer? = null
            private set
        private var asked: String? = null
        private var opening = 0

        fun prepare(
            team: TeamState?,
            feedId: String?,
            scope: CoroutineScope,
            arrived: (Answer) -> Unit,
        ) {
            if (feedId == null || team?.isTeamSite(feedId) != true || asked == feedId) return
            asked = feedId
            val opening = opening
            val account = accountGeneration()
            scope.launch {
                val body = fetch(feedId)
                if (opening != this@Asker.opening || asked != feedId || account != accountGeneration()) return@launch
                val answer = Answer.from(feedId, body)
                this@Asker.answer = answer
                arrived(answer)
            }
        }

        /** The trainer went away: its next opening asks again, and an answer still on its way is dropped. */
        fun endOpening() {
            asked = null
            opening += 1
        }
    }

    /**
     * A rule's tap and its press and hold, kept apart. A press and hold on a rule the answer names shows who set it and
     * is taken (true), so Android's View ends that press without a click (View.performLongClickInternal); and a tap
     * that still came at the end of a held press is dropped, so a hold never also likes or dislikes the rule. On a rule
     * with no name a hold is not taken and the press behaves as it always did. TrainerCapsuleView.kt calls [down] and
     * [up] from its touches, [hold] from its long click and [tap] from its click.
     */
    class RulePress(
        private val tap: () -> Unit,
        private val show: (String) -> Unit,
    ) {
        // TeamTraining.kt: "Set by rosa" for the rule shown, or null when nobody is named.
        var name: String? = null
        private var touching = false
        private var held = false

        fun down() {
            touching = true
            held = false
        }

        fun up() {
            touching = false
        }

        fun hold(): Boolean {
            val name = name ?: return false
            // A hold from TalkBack has no touch to end in a tap, so it leaves the next tap alone.
            held = touching
            show(name)
            return true
        }

        fun tap() {
            if (held) {
                held = false
                return
            }
            tap.invoke()
        }
    }

    // ===============
    // = The trainer =
    // ===============

    /** The line under a team site's trainer question, which the owner reads too: their training there is the team's. */
    fun teamLine(
        site: String,
        team: String,
    ): Sentence =
        if (team.isBlank()) {
            Sentence(text = R.string.team_training_line_unnamed, args = listOf(Arg.Text(site, bold = false)))
        } else {
            Sentence(text = R.string.team_training_line, args = listOf(Arg.Text(site, bold = false), Arg.Text(team, bold = false)))
        }

    /** Only a liked rule puts stories in Focus, so only a liked one is marked; never one saved for all sites, which scores no team site. */
    fun marksRule(
        score: Int?,
        scope: ClassifierScope,
    ): Boolean = (score ?: 0) > 0 && scope.scope != ClassifierScope.GLOBAL

    /** The classifiers payload's key for a classifier type, which is also how trained_by is keyed. */
    fun payloadKey(type: Int): String? =
        when (type) {
            Classifier.TITLE -> "titles"
            Classifier.TITLE_REGEX -> "title_regex"
            Classifier.AUTHOR -> "authors"
            Classifier.AUTHOR_REGEX -> "author_regex"
            Classifier.TAG -> "tags"
            Classifier.TEXT -> "texts"
            Classifier.TEXT_REGEX -> "text_regex"
            Classifier.URL -> "urls"
            Classifier.URL_REGEX -> "url_regex"
            Classifier.FEED -> "feeds"
            Classifier.PROMPT -> "prompts"
            Classifier.IMAGE_PROMPT -> "image_prompts"
            else -> null
        }

    // ==================
    // = The Focus card =
    // ==================

    /** One of the team's liked rules the estimate names under "Only Focus stories" (GET /team/notifications/estimate's liked). */
    data class LikedRule(
        @SerializedName("kind") val kind: String? = null,
        @SerializedName("value") val value: String? = null,
        @SerializedName("is_regex") val isRegex: Boolean = false,
    )

    /** One liked rule of the estimate, worded by its kind, or null for a kind this app doesn't know. */
    fun likedPhrase(rule: LikedRule): Sentence? {
        val value = rule.value?.takeIf { it.isNotEmpty() } ?: return null
        val text =
            if (rule.isRegex) {
                when (rule.kind) {
                    "title" -> R.string.team_training_liked_title_pattern
                    "author" -> R.string.team_training_liked_author_pattern
                    "text" -> R.string.team_training_liked_text_pattern
                    "url" -> R.string.team_training_liked_url_pattern
                    else -> return null
                }
            } else {
                when (rule.kind) {
                    "title" -> R.string.team_training_liked_title
                    "author" -> R.string.team_training_liked_author
                    "tag" -> R.string.team_training_liked_tag
                    "text" -> R.string.team_training_liked_text
                    "url" -> R.string.team_training_liked_url
                    "prompt" -> R.string.team_training_liked_prompt
                    "image_prompt" -> R.string.team_training_liked_image_prompt
                    else -> return null
                }
            }
        return Sentence(text = text, args = listOf(Arg.Text(value, bold = false)))
    }

    /**
     * What the team's training likes where an "Only Focus stories" rule is made, said after the liked sites and before
     * the estimate's limits: up to five liked rules in one sentence, the rest counted. "Every new story", and an answer
     * from a server that sends no liked, say nothing here.
     */
    fun likedSentences(
        answer: NotifyEstimate,
        trigger: String,
    ): List<Sentence> {
        if (trigger != TeamRuleEditor.FOCUS) return emptyList()
        val liked = answer.liked ?: return emptyList()
        val phrases = liked.take(LIKED_NAMED).mapNotNull(::likedPhrase)
        if (phrases.isEmpty()) {
            if (liked.isNotEmpty() || answer.likedSites.orEmpty().isNotEmpty()) return emptyList()
            return listOf(Sentence(text = R.string.team_training_liked_nothing))
        }
        val rules = Arg.Joined(phrases.map { Arg.Said(it) }, bold = false)
        val more = maxOf(answer.likedRuleCount, liked.size) - phrases.size
        if (more > 0) {
            return listOf(Sentence(plural = R.plurals.team_training_liked_more, quantity = more, args = listOf(rules, Arg.Number(more))))
        }
        return listOf(Sentence(text = R.string.team_training_liked, args = listOf(rules)))
    }

    /**
     * The site whose trainer "Change the team's training" opens beside an "Only Focus stories" estimate from a server that
     * names liked rules. The app has no trainer for a folder, so a folder's rule offers no link.
     */
    fun trainingLink(
        place: TeamRuleEditor.Place,
        shownTrigger: String?,
        estimate: TeamRuleEditorSource.Estimate?,
    ): Long? {
        val feedId = place.feedId ?: return null
        if (shownTrigger != TeamRuleEditor.FOCUS || estimate?.trigger != TeamRuleEditor.FOCUS || estimate.answer?.liked == null) return null
        return feedId
    }

    private fun JsonObject.text(key: String): String? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

    private fun JsonObject.number(key: String): Long? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
}
