package com.newsblur.relevance

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.relevance.RelevanceText.Part
import com.newsblur.relevance.RelevanceText.Phrase

/**
 * RelevanceWhy.kt: the rules of "Why it's here" (RelevanceWhySheet.kt), the sheet that says why a story sits in its
 * group of the relevance order, in the web's words and order (common/relevance_why.js). It opens from a story's menu,
 * the row's and the open story's alike, and asks GET /relevance/why once (apps/relevance/why.py explain), which
 * scores the story now with the profile that ranks its site for the person: their own, or the team's for a team site.
 *
 * The server gives reasons as data and these rules make each one's sentence: a press on the story, the training that
 * decided it, a press on a similar story that moved it, the stories it is similar to, the site's reading habits, an
 * interest it matches, a story not yet ready to compare, one AI matching hasn't checked yet, and nothing to go on. A
 * reason of a kind not known here is left out, so a newer server never breaks the sheet. A team's interest or training
 * the person may not see comes without its label or value, and is named only as the team's, learned on a folder.
 */
object RelevanceWhy {
    const val TEAM = "team"
    const val PERSONAL = "personal"

    // RelevanceWhy.kt: the server's word for a reason kind (apps/relevance/why.py KIND_*).
    const val KIND_PRESS = "press"
    const val KIND_TRAINING = "training"
    const val KIND_SIMILAR = "similar"
    const val KIND_PRESSED_SIMILAR = "pressed_similar"
    const val KIND_SITE = "site"
    const val KIND_INTEREST = "interest"
    const val KIND_WAITING = "waiting"
    const val KIND_INTERESTS_UNASKED = "interests_unasked"
    const val KIND_NOTHING = "nothing"

    enum class Icon { MORE, LESS, LIKE, DISLIKE, BOOKMARK, BOOK, WAITING, NEUTRAL }

    /** A story a reason names: its title, a link to it, its site, and what it was when its examples differ. */
    data class Example(
        val storyHash: String,
        val feedId: String?,
        val title: String,
        val link: String?,
        val siteTitle: String,
        val expired: Boolean,
        val tag: Phrase?,
    )

    /**
     * One reason as the sheet draws it. note is a line under it; facts are a site's habits; description an interest's
     * own words; editTraining offers the trainer (the first training a press overruled), interestsLink the Interests
     * tab (the first interest the person sees).
     */
    data class Line(
        val kind: String,
        val phrase: Phrase,
        val icon: Icon,
        @StringRes val note: Int? = null,
        val facts: List<Phrase> = emptyList(),
        val description: String? = null,
        val examples: List<Example> = emptyList(),
        val overruled: Boolean = false,
        val hidden: Boolean = false,
        val editTraining: Boolean = false,
        @StringRes val interestsLink: Int? = null,
    )

    /** Everything the sheet draws from an answer: the group, whose taste ranked the story, the reasons, the links' side. */
    data class Explained(
        val tier: Int,
        val team: Boolean,
        val teamName: String?,
        @StringRes val taste: Int,
        val lines: List<Line>,
        val scope: String,
        @StringRes val learned: Int,
    )

    /**
     * Whether a story's menu offers "Why it's here": for an account with relevance, on a story of a list that offers
     * Relevance, whatever order the list is in (relevance_why.js offers_why). Without the plan nothing is offered and
     * nothing is asked.
     */
    fun offersWhy(
        hasPlan: Boolean,
        listOffersRelevance: Boolean,
        storyHash: String?,
    ): Boolean = hasPlan && listOffersRelevance && !storyHash.isNullOrEmpty()

    /** The one request an opening sends. */
    fun request(storyHash: String): List<Pair<String, String>> = listOf("story_hash" to storyHash)

    private enum class Who { YOU, FORMER, TEAMMATE }

    private data class Presser(
        val who: Who,
        val username: String? = null,
    )

    // RelevanceWhy.kt: who made a press, from the viewer's side. A press on the person's own profile is always theirs.
    private fun presser(
        userId: Long?,
        username: String?,
        viewerId: Long?,
        team: Boolean,
    ): Presser {
        if (!team || userId == null || userId == viewerId) return Presser(Who.YOU)
        if (username.isNullOrEmpty()) return Presser(Who.FORMER)
        return Presser(Who.TEAMMATE, username)
    }

    private fun choice(value: Int) = Part.Res(if (value > 0) R.string.relevance_more else R.string.relevance_less, bold = true)

    // ===== Press =====

    private fun pressLine(
        reason: JsonObject,
        viewerId: Long?,
        team: Boolean,
    ): Line {
        val value = int(reason, "value") ?: 0
        val by = presser(long(reason, "user_id"), str(reason, "username"), viewerId, team)
        val phrase =
            when (by.who) {
                Who.YOU -> RelevanceText.of(R.string.relevance_why_press_you, choice(value))
                Who.FORMER -> RelevanceText.of(R.string.relevance_why_press_former, choice(value))
                Who.TEAMMATE -> RelevanceText.of(R.string.relevance_why_press_teammate, Part.Text(by.username.orEmpty(), true), choice(value))
            }
        return Line(KIND_PRESS, phrase, if (value > 0) Icon.MORE else Icon.LESS)
    }

    // ===== Training =====

    // RelevanceWhy.kt: what was trained, as a noun phrase with the trained value (apps/relevance/why.py TRAINED_KINDS).
    private fun trainedWhat(reason: JsonObject): Phrase {
        val value = Part.Text(str(reason, "value").orEmpty(), bold = true)
        val regex = bool(reason, "regex")
        val text =
            when (str(reason, "trained")) {
                "title" -> if (regex) R.string.relevance_why_title_pattern else R.string.relevance_why_title_phrase
                "author" -> if (regex) R.string.relevance_why_author_pattern else R.string.relevance_why_author
                "tag" -> R.string.relevance_why_tag
                "text" -> if (regex) R.string.relevance_why_text_pattern else R.string.relevance_why_text_phrase
                "url" -> if (regex) R.string.relevance_why_url_pattern else R.string.relevance_why_url
                "ai_filter" -> R.string.relevance_why_ai_filter
                else -> R.string.relevance_why_rule
            }
        return RelevanceText.of(text, value)
    }

    /**
     * One reason a rule of the story's own training gives: like, dislike or hide. A rule kept on a team folder the
     * person doesn't see has no value and is named only as the team's training on a folder. Training a press overruled
     * (decided false) says the press decides; a story training would hide sits in the bottom group instead, which the
     * reason says.
     */
    private fun trainingLine(
        reason: JsonObject,
        team: Boolean,
    ): Line {
        val sign =
            when (str(reason, "sign")) {
                "like" -> "like"
                "hide" -> "hide"
                else -> "dislike"
            }
        val valueMissing = isNull(reason, "value")
        val hiddenFolder = team && valueMissing && str(reason, "scope") == "folder"
        val phrase =
            if (hiddenFolder) {
                RelevanceText.of(
                    when (sign) {
                        "like" -> R.string.relevance_why_team_folder_likes
                        "hide" -> R.string.relevance_why_team_folder_hides
                        else -> R.string.relevance_why_team_folder_dislikes
                    },
                )
            } else {
                val what = if (valueMissing) Part.Res(R.string.relevance_why_this_story) else Part.Nested(trainedWhat(reason))
                val text =
                    if (team) {
                        when (sign) {
                            "like" -> R.string.relevance_why_team_training_likes
                            "hide" -> R.string.relevance_why_team_training_hides
                            else -> R.string.relevance_why_team_training_dislikes
                        }
                    } else {
                        when (sign) {
                            "like" -> R.string.relevance_why_training_likes
                            "hide" -> R.string.relevance_why_training_hides
                            else -> R.string.relevance_why_training_dislikes
                        }
                    }
                RelevanceText.of(text, what)
            }
        val overruled = reason.has("decided") && !reason.get("decided").isJsonNull && !bool(reason, "decided")
        val note =
            when {
                overruled -> R.string.relevance_why_press_decides
                sign != "like" -> if (team) R.string.relevance_why_hidden_here_team else R.string.relevance_why_hidden_here
                else -> null
            }
        return Line(KIND_TRAINING, phrase, if (sign == "like") Icon.LIKE else Icon.DISLIKE, note = note, overruled = overruled)
    }

    // ===== Similar =====

    private data class Source(
        val kind: String?,
        val who: Who?,
        val username: String?,
    )

    // RelevanceWhy.kt: what made a story one of the profile's examples, and who, for a press on the team's.
    private fun exampleSource(
        example: JsonObject,
        viewerId: Long?,
        team: Boolean,
    ): Source {
        val kind = str(example, "example")
        if (kind == "more" || kind == "less") {
            val by = presser(long(example, "user_id"), str(example, "username"), viewerId, team)
            return Source(kind, by.who, by.username)
        }
        return Source(kind, null, null)
    }

    // RelevanceWhy.kt: the tag an example carries when the examples of one reason are of different kinds.
    private fun exampleTag(source: Source): Phrase? {
        if (source.kind == "more" || source.kind == "less") {
            val more = source.kind == "more"
            return when (source.who) {
                Who.YOU -> RelevanceText.of(if (more) R.string.relevance_you_said_more else R.string.relevance_you_said_less)
                Who.FORMER -> RelevanceText.of(if (more) R.string.relevance_former_said_more else R.string.relevance_former_said_less)
                else ->
                    RelevanceText.of(
                        if (more) R.string.relevance_teammate_said_more else R.string.relevance_teammate_said_less,
                        Part.Text(source.username.orEmpty()),
                    )
            }
        }
        val text =
            when (source.kind) {
                "save" -> R.string.relevance_tag_saved
                "share" -> R.string.relevance_tag_shared
                "read" -> R.string.relevance_tag_read
                "open" -> R.string.relevance_tag_opened
                "trained" -> R.string.relevance_tag_trained
                else -> return null
            }
        return RelevanceText.of(text)
    }

    // RelevanceWhy.kt: the sentence over a reason's examples when they are all of one kind and, for presses, by one
    // person, as native plurals of how many there are. Null for a kind not known here.
    private fun sourceHeading(
        source: Source,
        sign: Int,
        count: Int,
        team: Boolean,
    ): Phrase? {
        val plural =
            when (source.kind) {
                "more", "less" -> {
                    val more = source.kind == "more"
                    when (source.who) {
                        Who.YOU -> if (more) R.plurals.relevance_why_similar_you_more else R.plurals.relevance_why_similar_you_less
                        Who.FORMER -> if (more) R.plurals.relevance_why_similar_former_more else R.plurals.relevance_why_similar_former_less
                        else ->
                            return RelevanceText.plural(
                                if (more) R.plurals.relevance_why_similar_teammate_more else R.plurals.relevance_why_similar_teammate_less,
                                count,
                                Part.Text(source.username.orEmpty(), bold = true),
                            )
                    }
                }
                "save" -> if (team) R.plurals.relevance_why_similar_saved_team else R.plurals.relevance_why_similar_saved
                "share" -> if (team) R.plurals.relevance_why_similar_shared_team else R.plurals.relevance_why_similar_shared
                "read" -> if (team) R.plurals.relevance_why_similar_read_team else R.plurals.relevance_why_similar_read
                "open" -> if (team) R.plurals.relevance_why_similar_opened_team else R.plurals.relevance_why_similar_opened
                "trained" ->
                    if (sign > 0) {
                        if (team) R.plurals.relevance_why_similar_trained_likes_team else R.plurals.relevance_why_similar_trained_likes
                    } else {
                        if (team) R.plurals.relevance_why_similar_trained_dislikes_team else R.plurals.relevance_why_similar_trained_dislikes
                    }
                else -> return null
            }
        return RelevanceText.plural(plural, count)
    }

    private fun sourceIcon(kind: String?): Icon? =
        when (kind) {
            "more" -> Icon.MORE
            "less" -> Icon.LESS
            "save", "share" -> Icon.BOOKMARK
            "read", "open" -> Icon.BOOK
            else -> null
        }

    /**
     * The story is like stories the profile learned to want (sign 1) or not to want (-1), named by up to three of the
     * nearest. When they all came from one kind of signal, by one person for presses, the sentence says which;
     * otherwise it says which way and each example says what it was.
     */
    private fun similarLine(
        reason: JsonObject,
        viewerId: Long?,
        team: Boolean,
        feeds: JsonObject?,
        titleOf: (String) -> String?,
    ): Line {
        val examples = objects(reason, "examples")
        val sign = if ((int(reason, "sign") ?: 1) < 0) -1 else 1
        val sources = examples.map { exampleSource(it, viewerId, team) }
        val one = sources.isNotEmpty() && sources.all { it == sources[0] }
        val heading = if (one) sourceHeading(sources[0], sign, sources.size, team) else null
        val phrase =
            when {
                examples.isEmpty() ->
                    RelevanceText.of(
                        if (sign > 0) {
                            if (team) R.string.relevance_why_similar_more_team else R.string.relevance_why_similar_more
                        } else {
                            if (team) R.string.relevance_why_similar_less_team else R.string.relevance_why_similar_less
                        },
                    )
                heading != null -> heading
                else ->
                    RelevanceText.of(
                        if (sign > 0) {
                            if (team) R.string.relevance_why_similar_stories_more_team else R.string.relevance_why_similar_stories_more
                        } else {
                            if (team) R.string.relevance_why_similar_stories_less_team else R.string.relevance_why_similar_stories_less
                        },
                    )
            }
        val icon = (if (one) sourceIcon(sources[0].kind) else null) ?: if (sign > 0) Icon.MORE else Icon.LESS
        return Line(KIND_SIMILAR, phrase, icon, examples = exampleRows(examples, if (heading == null) sources else null, feeds, titleOf))
    }

    // RelevanceWhy.kt: the stories a reason names, each with its title, a link to it, its site, whether it is no longer
    // in the person's feeds and, given sources, the tag saying what each one was.
    private fun exampleRows(
        examples: List<JsonObject>,
        sources: List<Source>?,
        feeds: JsonObject?,
        titleOf: (String) -> String?,
    ): List<Example> =
        examples.mapIndexed { index, example ->
            val hash = str(example, "story_hash").orEmpty()
            val feedId = str(example, "story_feed_id") ?: hash.substringBefore(':').takeIf { it.isNotEmpty() }
            val permalink = str(example, "story_permalink").orEmpty()
            Example(
                storyHash = hash,
                feedId = feedId,
                title = str(example, "story_title").orEmpty(),
                link = permalink.takeIf { LINK.containsMatchIn(it) },
                siteTitle = siteTitle(feeds, feedId, titleOf),
                expired = bool(example, "expired"),
                tag = sources?.getOrNull(index)?.let(::exampleTag),
            )
        }

    // ===== A press moved it =====

    /**
     * The story moved because someone pressed More like this or Less like this on a similar story in a list in
     * relevance order, before relevance learned the press: up for More, down for Less. It names who pressed, the viewer
     * as "you", and the pressed stories; pressed by different people, each is tagged with who.
     */
    private fun pressedSimilarLine(
        reason: JsonObject,
        viewerId: Long?,
        team: Boolean,
        feeds: JsonObject?,
        titleOf: (String) -> String?,
    ): Line {
        val examples = objects(reason, "examples")
        val up = (int(reason, "sign") ?: 1) >= 0
        val sources = examples.map { exampleSource(it, viewerId, team) }
        val one = sources.isNotEmpty() && sources.all { it == sources[0] }
        val count = examples.size
        val phrase =
            when {
                count == 0 ->
                    RelevanceText.of(
                        if (team) {
                            if (up) R.string.relevance_why_moved_up_team else R.string.relevance_why_moved_down_team
                        } else {
                            if (up) R.string.relevance_why_moved_up else R.string.relevance_why_moved_down
                        },
                    )
                one && sources[0].who == Who.YOU ->
                    RelevanceText.plural(if (up) R.plurals.relevance_why_moved_up_you else R.plurals.relevance_why_moved_down_you, count)
                one && sources[0].who == Who.FORMER ->
                    RelevanceText.plural(if (up) R.plurals.relevance_why_moved_up_former else R.plurals.relevance_why_moved_down_former, count)
                one ->
                    RelevanceText.plural(
                        if (up) R.plurals.relevance_why_moved_up_teammate else R.plurals.relevance_why_moved_down_teammate,
                        count,
                        Part.Text(sources[0].username.orEmpty(), bold = true),
                    )
                else -> RelevanceText.of(if (up) R.string.relevance_why_moved_up_mixed else R.string.relevance_why_moved_down_mixed)
            }
        return Line(
            KIND_PRESSED_SIMILAR,
            phrase,
            if (up) Icon.MORE else Icon.LESS,
            examples = exampleRows(examples, if (one) null else sources, feeds, titleOf),
        )
    }

    // ===== Sites =====

    /**
     * The habits behind a site's affinity, as short facts (apps/relevance/habits.py site_facts): how much of its recent
     * stories were read, as a share once there are enough to count (measured) and as a count before; how many were
     * read for a while, saved and shared; and the site's own training. Shared with the learned screen's Sites tab.
     */
    fun siteFacts(facts: JsonObject): List<Phrase> {
        val parts = mutableListOf<Phrase>()
        val stories = int(facts, "stories") ?: 0
        val read = int(facts, "read") ?: 0
        if (stories > 0 && bool(facts, "measured")) {
            parts += RelevanceText.of(R.string.relevance_fact_read_share, Part.Percent(read.toDouble() / stories))
        } else if (stories > 0) {
            parts += RelevanceText.plural(R.plurals.relevance_fact_read_count, stories, Part.Number(read), Part.Number(stories))
        }
        (int(facts, "long_reads") ?: 0).takeIf { it > 0 }?.let {
            parts += RelevanceText.plural(R.plurals.relevance_fact_long_reads, it, Part.Number(it))
        }
        (int(facts, "saves") ?: 0).takeIf { it > 0 }?.let { parts += RelevanceText.plural(R.plurals.relevance_fact_saves, it, Part.Number(it)) }
        (int(facts, "shares") ?: 0).takeIf { it > 0 }?.let { parts += RelevanceText.plural(R.plurals.relevance_fact_shares, it, Part.Number(it)) }
        val trained = int(facts, "trained") ?: 0
        if (trained > 0) parts += RelevanceText.of(R.string.relevance_fact_trained_like)
        if (trained < 0) parts += RelevanceText.of(R.string.relevance_fact_trained_dislike)
        return parts
    }

    /**
     * The site's reading habits moved the story: up when the person, or the team, reads most of its stories, down when
     * they read few. When the share read isn't what moved it, the sentence says only which way the habits rank the site.
     */
    private fun siteLine(
        reason: JsonObject,
        team: Boolean,
        feeds: JsonObject?,
        titleOf: (String) -> String?,
    ): Line {
        val direction = int(reason, "direction") ?: if ((double(reason, "affinity") ?: 0.0) > 0) 1 else -1
        val up = direction > 0
        val stories = int(reason, "stories") ?: 0
        val read = int(reason, "read") ?: 0
        val measured = bool(reason, "measured") && stories > 0
        val most = measured && read * 2 >= stories
        val few = measured && read * 2 < stories
        val title = siteTitle(feeds, str(reason, "feed_id"), titleOf)
        val site = if (title.isEmpty()) Part.Res(R.string.relevance_why_this_site, bold = true) else Part.Text(title, bold = true)
        val text =
            when {
                up && most -> if (team) R.string.relevance_why_site_most_team else R.string.relevance_why_site_most
                !up && few -> if (team) R.string.relevance_why_site_few_team else R.string.relevance_why_site_few
                up -> if (team) R.string.relevance_why_site_up_team else R.string.relevance_why_site_up
                else -> if (team) R.string.relevance_why_site_down_team else R.string.relevance_why_site_down
            }
        return Line(KIND_SITE, RelevanceText.of(text, site), Icon.BOOK, facts = siteFacts(reason))
    }

    // ===== Interests =====

    /**
     * The story matches one of the profile's interests, as AI matching answered, one line for each in the server's
     * order: More names the interest, Less says it is wanted less of, with its description under it. On the team's a
     * learned interest the person doesn't see has no label, and is named only as the team's, learned on a folder.
     */
    private fun interestLine(
        reason: JsonObject,
        team: Boolean,
    ): Line {
        val more = (int(reason, "direction") ?: 1) >= 0
        val hidden = isNull(reason, "label")
        val phrase =
            if (hidden) {
                RelevanceText.of(
                    if (team) {
                        if (more) R.string.relevance_why_interest_hidden_more_team else R.string.relevance_why_interest_hidden_less_team
                    } else {
                        if (more) R.string.relevance_why_interest_hidden_more else R.string.relevance_why_interest_hidden_less
                    },
                )
            } else {
                val label = Part.Text(str(reason, "label").orEmpty(), bold = true)
                RelevanceText.of(
                    if (team) {
                        if (more) R.string.relevance_why_interest_more_team else R.string.relevance_why_interest_less_team
                    } else {
                        if (more) R.string.relevance_why_interest_more else R.string.relevance_why_interest_less
                    },
                    label,
                )
            }
        return Line(
            KIND_INTEREST,
            phrase,
            if (more) Icon.MORE else Icon.LESS,
            description = if (hidden) null else str(reason, "description")?.takeIf { it.isNotBlank() },
            hidden = hidden,
        )
    }

    // ===== Waiting, nothing =====

    private fun nothingLine(
        reason: JsonObject,
        team: Boolean,
    ): Line {
        val text =
            when (str(reason, "cause")) {
                "nothing_learned" -> if (team) R.string.relevance_why_nothing_learned_team else R.string.relevance_why_nothing_learned
                "no_embedding" -> R.string.relevance_why_no_embedding
                "no_habits" -> if (team) R.string.relevance_why_no_habits_team else R.string.relevance_why_no_habits
                "no_interest_match" -> if (team) R.string.relevance_why_no_interest_match_team else R.string.relevance_why_no_interest_match
                else -> R.string.relevance_why_nothing_other
            }
        return Line(KIND_NOTHING, RelevanceText.of(text), Icon.NEUTRAL)
    }

    /**
     * One line for each reason, in the server's order, the one that decided the story first. A reason of a kind not
     * known here is left out. The first training a press overruled offers Edit training, and the first interest the
     * person sees offers the way to the Interests tab.
     */
    fun reasonLines(
        answer: JsonObject,
        viewerId: Long?,
        titleOf: (String) -> String?,
    ): List<Line> {
        val team = scopeOf(answer) == TEAM
        val feeds = answer.get("feeds") as? JsonObject
        var offered = false
        var linked = false
        return objects(answer, "reasons").mapNotNull { reason ->
            val line =
                when (str(reason, "kind")) {
                    KIND_PRESS -> pressLine(reason, viewerId, team)
                    KIND_TRAINING -> trainingLine(reason, team)
                    KIND_SIMILAR -> similarLine(reason, viewerId, team, feeds, titleOf)
                    KIND_PRESSED_SIMILAR -> pressedSimilarLine(reason, viewerId, team, feeds, titleOf)
                    KIND_SITE -> siteLine(reason, team, feeds, titleOf)
                    KIND_INTEREST -> interestLine(reason, team)
                    KIND_WAITING -> Line(KIND_WAITING, RelevanceText.of(R.string.relevance_why_waiting), Icon.WAITING)
                    KIND_INTERESTS_UNASKED ->
                        Line(
                            KIND_INTERESTS_UNASKED,
                            RelevanceText.of(if (team) R.string.relevance_why_unasked_team else R.string.relevance_why_unasked),
                            Icon.WAITING,
                        )
                    KIND_NOTHING -> nothingLine(reason, team)
                    else -> null
                } ?: return@mapNotNull null
            val editTraining = line.overruled && !offered
            if (editTraining) offered = true
            val link = line.kind == KIND_INTEREST && !line.hidden && !linked
            if (link) linked = true
            line.copy(
                editTraining = editTraining,
                interestsLink = if (link) (if (team) R.string.relevance_why_edit_interests_team else R.string.relevance_why_edit_interests) else null,
            )
        }
    }

    private fun scopeOf(answer: JsonObject): String =
        if ((answer.get("ranked_by") as? JsonObject)?.let { str(it, "scope") } == TEAM) TEAM else PERSONAL

    /** Everything the sheet draws from an answer: the group, whose taste ranked it, the reasons and the links' side. */
    fun explained(
        answer: JsonObject,
        viewerId: Long?,
        titleOf: (String) -> String?,
    ): Explained {
        val team = scopeOf(answer) == TEAM
        val tier = int(answer, "tier")?.takeIf { it in RelevanceRules.TIERS } ?: 0
        return Explained(
            tier = tier,
            team = team,
            teamName = if (team) (answer.get("ranked_by") as? JsonObject)?.let { str(it, "team_name") } else null,
            taste = if (team) R.string.relevance_why_taste_team else R.string.relevance_why_taste,
            lines = reasonLines(answer, viewerId, titleOf),
            scope = if (team) TEAM else PERSONAL,
            learned = if (team) R.string.relevance_learned_title_team else R.string.relevance_learned_title,
        )
    }

    /** What the sheet says when the server refuses, which asking again wouldn't change, or when no answer came. */
    data class Refusal(
        val message: String?,
        @StringRes val text: Int,
        val retry: Boolean,
    )

    fun refusal(
        code: Int?,
        reason: String?,
        message: String?,
    ): Refusal {
        if (code != null && code < 0) {
            val known =
                when (reason) {
                    "not_allowed" -> R.string.relevance_not_allowed
                    "invalid" -> R.string.relevance_why_invalid
                    "not_readable" -> R.string.relevance_why_not_readable
                    "not_found" -> R.string.relevance_why_not_found
                    else -> R.string.relevance_why_unknown
                }
            return Refusal(message?.takeIf { it.isNotBlank() }, known, retry = false)
        }
        return Refusal(null, R.string.relevance_why_no_answer, retry = true)
    }

    // ===== Reading the answer =====

    private val LINK = Regex("^https?://", RegexOption.IGNORE_CASE)

    private fun siteTitle(
        feeds: JsonObject?,
        feedId: String?,
        titleOf: (String) -> String?,
    ): String {
        if (feedId == null) return ""
        val listed = (feeds?.get(feedId) as? JsonObject)?.let { str(it, "feed_title") }?.takeIf { it.isNotEmpty() }
        return listed ?: titleOf(feedId).orEmpty()
    }

    internal fun objects(
        obj: JsonObject,
        key: String,
    ): List<JsonObject> = (obj.get(key) as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

    private fun primitive(
        obj: JsonObject,
        key: String,
    ): JsonElement? = obj.get(key)?.takeIf { it.isJsonPrimitive }

    internal fun str(
        obj: JsonObject,
        key: String,
    ): String? = primitive(obj, key)?.asString

    internal fun int(
        obj: JsonObject,
        key: String,
    ): Int? = primitive(obj, key)?.takeIf { it.asJsonPrimitive.isNumber }?.asNumber?.toInt()

    internal fun long(
        obj: JsonObject,
        key: String,
    ): Long? = primitive(obj, key)?.takeIf { it.asJsonPrimitive.isNumber }?.asNumber?.toLong()

    internal fun double(
        obj: JsonObject,
        key: String,
    ): Double? = primitive(obj, key)?.takeIf { it.asJsonPrimitive.isNumber }?.asDouble

    internal fun bool(
        obj: JsonObject,
        key: String,
    ): Boolean {
        val value = primitive(obj, key)?.asJsonPrimitive ?: return false
        return when {
            value.isBoolean -> value.asBoolean
            value.isNumber -> value.asInt != 0
            else -> false
        }
    }

    internal fun isNull(
        obj: JsonObject,
        key: String,
    ): Boolean = obj.get(key)?.isJsonNull != false
}
