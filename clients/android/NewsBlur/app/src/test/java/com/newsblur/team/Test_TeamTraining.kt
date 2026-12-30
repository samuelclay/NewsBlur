package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.JsonPrimitive
import com.newsblur.domain.Classifier
import com.newsblur.domain.ClassifierScope
import com.newsblur.fragment.TrainerScopePicker
import com.newsblur.team.TeamRuleEditor.Place
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

// Test_TeamTraining.kt: what the trainer and the rule editor's Focus card say about a team's training (TeamTraining.kt),
// iOS's TeamTrainingTests.swift and the web's node/tests/team_training.test.js. Answers have the shapes of the
// notifications client contract, sections 8 and 11. The team is TeamFixture.kt's: maya (23) on Harbor Dispatch, whose
// shared site 84 is MakeUseOf; site 373 is her own.
//
// The ways it can fail, listed before its code (the brief, the iOS list): the team line shows on a site that is no
// team's, or is missing in the story's trainer (the same IntelTrainerSections.kt draws both); the caption shows on a
// private site or under another scope; the app asks for a site that is no team's, for an account on no team, or again in
// one opening; an answer for one site is used for another, or kept after the account changed; the Focus mark sits on a
// disliked rule, an all sites rule, or a site whose answer has no focus_rule; a name shows for a rule the answer didn't
// name, or reads "null"; a press and hold fires the rule's like or dislike; the Focus card glues kinds from parts, says
// "and 1 more", names more than five, or speaks for "Every new story"; nothing liked reads as blank; an older server's
// answer changes anything; the link shows on a folder's rule, or opens the wrong site.
class Test_TeamTraining {
    private val team = TeamFixture.team()

    private fun say(sentence: TeamActivityText.Sentence?): String? = sentence?.let(TeamStringsXml::sentence)

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private val focusAnswer =
        """{"code": 0, "team": true, "payload": {"titles": {"ferry": -1, "levy": 1}},
            "focus_rule": {"rule_id": 1, "place": {"kind": "folder", "folder_id": 2, "folder_path": ["City Hall"]}, "title": "Courts"}}"""

    private fun trainer(answer: String? = null): TeamTraining.TrainerTeam? =
        TeamTraining.TrainerTeam
            .of(team, "84", "MakeUseOf", TeamFixture.MAYA)
            ?.with(answer?.let { TeamTraining.Answer.from("84", json(it)) })

    private fun estimate(
        liked: String?,
        count: Int? = null,
        likedSites: String = "[]",
        limits: String = "[]",
    ): NotifyEstimate {
        val likedKeys =
            liked?.let {
                val sent = json("""{"liked": $it}""").getAsJsonArray("liked").size()
                """, "liked": $it, "liked_rule_count": ${count ?: sent}"""
            }
        return requireNotNull(
            NotifyEstimate.from(
                json(
                    """{"code": 1, "per_day": 2.0, "stories": 60, "days": 30, "approximate": false, "limited_by": $limits,
                    "site_count": 14, "sites": [], "liked_sites": $likedSites, "liked_site_count": 0${likedKeys.orEmpty()}}""",
                ),
            ),
        )
    }

    private fun rule(
        kind: String,
        value: String,
        regex: Boolean = false,
    ) = """{"kind": "$kind", "value": "$value", "is_regex": $regex}"""

    private fun said(
        answer: NotifyEstimate,
        trigger: String = "focus",
    ) = TeamRuleEditor.estimateSentences(answer, trigger, Locale.US).map(TeamStringsXml::sentence)

    @Test
    fun test_a_team_sites_trainer_says_its_training_is_the_teams_and_no_other_site_does() {
        val shared = trainer()
        val decides = "can change it, and it decides Focus and hidden stories for everyone."
        assertEquals("Training on MakeUseOf is your team's. Anyone on Harbor Dispatch $decides", say(shared?.teamLine))
        assertEquals("Your own sites, not the team's", shared?.let { TeamStringsXml.string(it.allSitesCaption) })
        assertEquals(
            "Natural language classifiers here are the team's and spend the team's credits.",
            shared?.let { TeamStringsXml.string(it.aiLine) },
        )
        assertNull("no Focus line before the answer comes", shared?.focusLine)
        assertNull("a private site's trainer is unchanged", TeamTraining.TrainerTeam.of(team, "373", "Own", TeamFixture.MAYA))
        assertNull(TeamTraining.TrainerTeam.of(team, null, "", TeamFixture.MAYA))
        assertNull("an account on no team sees nothing new", TeamTraining.TrainerTeam.of(null, "84", "MakeUseOf", TeamFixture.MAYA))
        assertEquals("Training on MakeUseOf is your team's. Anyone on the team $decides", say(TeamTraining.teamLine("MakeUseOf", "")))
    }

    @Test
    fun test_all_sites_is_captioned_on_a_team_site_and_only_under_all_sites() {
        val caption = "Your own sites, not the team's"
        assertEquals(caption, TrainerScopePicker.caption(ClassifierScope.GLOBAL, caption))
        assertNull(TrainerScopePicker.caption(ClassifierScope.FOLDER, caption))
        assertNull(TrainerScopePicker.caption(ClassifierScope.FEED, caption))
        assertNull("a private site's All sites says what it always said", TrainerScopePicker.caption(ClassifierScope.GLOBAL, null))
    }

    private class Server {
        val asked = mutableListOf<String>()
        val answers = mutableListOf<CompletableDeferred<JsonObject?>>()

        suspend fun fetch(feedId: String): JsonObject? {
            asked += feedId
            val answer = CompletableDeferred<JsonObject?>()
            answers += answer
            return answer.await()
        }
    }

    @Test
    fun test_the_trainer_asks_a_sites_training_only_on_a_team_site_once_an_opening_and_for_this_account() =
        runTest {
            val server = Server()
            var account = 0L
            val asker = TeamTraining.Asker(server::fetch) { account }
            val arrived = mutableListOf<TeamTraining.Answer>()

            asker.prepare(null, "84", this) { arrived += it }
            asker.prepare(team, "373", this) { arrived += it }
            asker.prepare(team, null, this) { arrived += it }
            runCurrent()
            assertTrue("an account on no team, and a private site, ask nothing", server.asked.isEmpty())

            repeat(3) { asker.prepare(team, "84", this) { arrived += it } }
            runCurrent()
            assertEquals("redrawing in one opening asks once", listOf("84"), server.asked)
            server.answers[0].complete(json(focusAnswer))
            runCurrent()
            assertEquals("Courts", asker.answer?.focusRule?.title)
            assertEquals(1, arrived.size)

            asker.endOpening()
            asker.prepare(team, "84", this) { arrived += it }
            runCurrent()
            assertEquals("the next opening asks again", listOf("84", "84"), server.asked)
            asker.endOpening()
            server.answers[1].complete(json("""{"code": 0}"""))
            runCurrent()
            assertEquals("an answer for an opening that ended is dropped", "Courts", asker.answer?.focusRule?.title)

            asker.prepare(team, "84", this) { arrived += it }
            runCurrent()
            account += 1
            server.answers[2].complete(json("""{"code": 0}"""))
            runCurrent()
            assertEquals("an answer asked before the account changed is dropped", 1, arrived.size)

            asker.endOpening()
            asker.prepare(team, "84", this) { arrived += it }
            runCurrent()
            server.answers[3].complete(null)
            runCurrent()
            assertNull("a refusal or no answer shows nothing", asker.answer?.focusRule)
        }

    @Test
    fun test_the_focus_line_and_mark_come_only_from_a_focus_rule_and_the_mark_only_on_a_liked_rule_not_saved_for_all_sites() {
        val focus = trainer(focusAnswer)
        assertEquals("Liked training here sends the team's notifications: Courts sends Focus stories.", say(focus?.focusLine))
        assertEquals("Sends notifications for Courts", say(focus?.focusMark(1, ClassifierScope.FEED_SCOPE)))
        assertEquals("Sends notifications for Courts", say(focus?.focusMark(1, ClassifierScope.folder("Harbor Dispatch - City Hall"))))
        assertNull("a rule saved for all sites is the person's own", focus?.focusMark(1, ClassifierScope.GLOBAL_SCOPE))
        assertNull("a disliked rule", focus?.focusMark(-1, ClassifierScope.FEED_SCOPE))
        assertNull("a hidden rule", focus?.focusMark(-2, ClassifierScope.FEED_SCOPE))
        assertNull("a story's untrained author or tag", focus?.focusMark(null, ClassifierScope.FEED_SCOPE))

        val everyRule = trainer("""{"code": 0, "payload": {"titles": {"levy": 1}}}""")
        assertNull("an answer without focus_rule, or from an older server", everyRule?.focusLine)
        assertNull(everyRule?.focusMark(1, ClassifierScope.FEED_SCOPE))

        val otherSite = trainer()?.with(TeamTraining.Answer.from("113", json(focusAnswer)))
        assertNull("an answer asked for another site", otherSite?.focusLine)
        assertNull(otherSite?.focusMark(1, ClassifierScope.FEED_SCOPE))
    }

    @Test
    fun test_a_rule_says_who_set_it_only_when_the_answer_names_someone() {
        val named =
            trainer(
                """{"code": 0, "trained_by": {
                  "titles": {"ferry": {"user_id": 9, "username": "tomas"}, "levy": {"user_id": 23, "username": "maya"},
                             "gone": {"user_id": null, "username": null}, "blank": {"user_id": 5, "username": ""}},
                  "title_regex": {"^Harbor": {"user_id": 24, "username": "devon"}},
                  "feeds": {"84": {"user_id": 7, "username": "rosa"}},
                  "prompts": {"zoning decisions": {"user_id": 25, "username": "priya"}}}}""",
            )
        assertEquals("Set by tomas", say(named?.setBy(Classifier.TITLE, "ferry")))
        assertEquals("Set by devon", say(named?.setBy(Classifier.TITLE_REGEX, "^Harbor")))
        assertEquals("Set by rosa", say(named?.setBy(Classifier.FEED, "84")))
        val prompt = named?.setBy(Classifier.PROMPT, "zoning decisions")
        assertEquals("a natural language classifier, once the server names one", "Set by priya", say(prompt))
        assertEquals("Set by you", say(named?.setBy(Classifier.TITLE, "levy")))
        assertNull("never \"null\"", named?.setBy(Classifier.TITLE, "gone"))
        assertNull(named?.setBy(Classifier.TITLE, "blank"))
        assertNull("a rule the answer doesn't name", named?.setBy(Classifier.TITLE, "harbor"))
        assertNull("names are kept by kind", named?.setBy(Classifier.AUTHOR, "ferry"))
    }

    @Test
    fun test_a_press_and_hold_says_who_set_the_rule_and_never_also_taps_it() {
        var taps = 0
        val shown = mutableListOf<String>()
        val press = TeamTraining.RulePress(tap = { taps += 1 }, show = { shown += it })
        press.name = "Set by rosa"

        press.down()
        assertTrue("a named rule's hold is taken, so Android ends the press without a click", press.hold())
        press.up()
        press.tap()
        assertEquals(listOf("Set by rosa"), shown)
        assertEquals("a hold never also likes or dislikes the rule", 0, taps)

        press.down()
        press.up()
        press.tap()
        assertEquals("the next tap is a tap", 1, taps)

        assertTrue("TalkBack's hold says the name", press.hold())
        press.tap()
        assertEquals("and leaves TalkBack's next tap alone", 2, taps)

        press.name = null
        press.down()
        assertFalse("an unnamed rule's hold is not taken, as before", press.hold())
        press.up()
        press.tap()
        assertEquals("an unnamed rule says nothing", 2, shown.size)
        assertEquals(3, taps)
    }

    @Test
    fun test_the_focus_card_names_five_liked_rules_in_one_sentence_counts_the_rest_and_comes_before_the_limits() {
        val six =
            listOf(
                rule("prompt", "zoning decisions"),
                rule("tag", "zoning"),
                rule("author", "Ana Ruiz"),
                rule("title", "port expansion"),
                rule("title", "^Budget", regex = true),
                rule("url", "harbor"),
            ).joinToString(prefix = "[", postfix = "]")
        val lines = said(estimate(six, count = 8, limits = """[{"limit": "frequency", "value": "hour_1"}]"""))
        val named =
            "the natural language classifier “zoning decisions”, the tag zoning, the author Ana Ruiz, " +
                "“port expansion” in the title, and the title pattern “^Budget”"
        assertEquals("Liked here: $named, and 3 more.", lines[1])
        val hourly = requireNotNull(TeamRuleEditor.limitSentence(NotifyEstimateLimit("frequency", JsonPrimitive("hour_1"))))
        assertEquals("the liked rules come before the limits", TeamStringsXml.sentence(hourly), lines.last())
        assertEquals("Liked here: $named, and one more.", said(estimate(six, count = 6)).last())
        assertEquals(
            "Liked here: the tag zoning and the author Ana Ruiz.",
            said(estimate("[${rule("tag", "zoning")}, ${rule("author", "Ana Ruiz")}]")).last(),
        )
    }

    @Test
    fun test_every_kind_of_liked_rule_has_its_own_words() {
        val words =
            listOf(
                Triple("title", false, "“port expansion” in the title"),
                Triple("author", false, "the author port expansion"),
                Triple("tag", false, "the tag port expansion"),
                Triple("text", false, "“port expansion” in the text"),
                Triple("url", false, "“port expansion” in the address"),
                Triple("prompt", false, "the natural language classifier “port expansion”"),
                Triple("image_prompt", false, "the natural language image classifier “port expansion”"),
                Triple("title", true, "the title pattern “port expansion”"),
                Triple("author", true, "the author pattern “port expansion”"),
                Triple("text", true, "the text pattern “port expansion”"),
                Triple("url", true, "the address pattern “port expansion”"),
            )
        for ((kind, regex, phrase) in words) {
            assertEquals(phrase, say(TeamTraining.likedPhrase(TeamTraining.LikedRule(kind, "port expansion", regex))))
        }
        assertNull("a kind this app doesn't know", TeamTraining.likedPhrase(TeamTraining.LikedRule("feed", "port expansion")))
    }

    @Test
    fun test_nothing_liked_says_so_and_a_site_liked_as_a_whole_is_not_nothing() {
        assertEquals(
            "The team's training likes nothing here yet, so this rule sends nothing until someone trains it.",
            said(estimate("[]")).last(),
        )
        val wholeSite = said(estimate("[]", likedSites = """[{"feed_id": 84, "feed_title": "MakeUseOf", "stories": 30, "per_day": 1.0}]"""))
        assertEquals("Every story from MakeUseOf is in Focus, since the team likes the whole site.", wholeSite.last())
    }

    @Test
    fun test_an_older_servers_answer_and_an_every_rules_answer_read_as_before_with_no_link() {
        val site = Place(2, feedId = 84, title = "MakeUseOf")
        val older = estimate(null)
        val before = said(older)
        assertEquals("the number a day alone, as before", 1, before.size)
        assertFalse(before.any { it.contains("Liked here") || it.contains("likes nothing") })
        val olderFocus = TeamRuleEditorSource.Estimate(key = "focus:immediately", trigger = "focus", answer = older)
        assertNull(TeamTraining.trainingLink(site, "focus", olderFocus))

        val every = said(estimate("[${rule("tag", "zoning")}]"), trigger = "every")
        assertEquals("\"Every new story\" says nothing of liked rules", before, every)
    }

    @Test
    fun test_the_link_opens_the_rules_site_trainer_and_shows_on_no_folders_rule() {
        val focus = TeamRuleEditorSource.Estimate(key = "focus:immediately", trigger = "focus", answer = estimate("[]"))
        val site = Place(2, feedId = 84, title = "MakeUseOf")
        val folder = Place(2, title = "City Hall")
        assertEquals(84L, TeamTraining.trainingLink(site, "focus", focus))
        assertNull("the app has no trainer for a folder", TeamTraining.trainingLink(folder, "focus", focus))
        assertNull("only under \"Only Focus stories\"", TeamTraining.trainingLink(site, "every", focus))
    }
}
