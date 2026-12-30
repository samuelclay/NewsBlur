package com.newsblur.team

import android.content.ClipData
import android.content.ClipDescription
import android.os.PersistableBundle
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.domain.ValueMultimap
import com.newsblur.team.TeamSecurityRules.Copy
import com.newsblur.team.TeamSecurityRules.FileRead
import com.newsblur.team.TeamSecurityRules.Line
import com.newsblur.team.TeamSecurityRules.SamlForm
import com.newsblur.team.TeamSecurityRules.SamlSave
import io.mockk.Runs
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import io.mockk.verify
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.InputStream
import java.util.Locale
import java.util.TimeZone

// Test_TeamSecurity.kt: the team dialog's Security tab, first half (TeamSecurityRules.kt, TeamSecuritySource.kt), iOS's
// TeamSecurityTests.swift and the web's node/tests/team_security.test.js.
//
// The ways it can fail, listed before its code (iOS's list and the brief): a member, or an account on no team, gets the
// tab or asks GET /team/sso; a manager sees a control that changes anything, the record's value or Try it; on Premium
// Team the card is missing, the switch shows for a manager, or the groups under it work; the client secret stays in its
// field after Save, is kept in the drafts a rotation saves, is sent blank, or stays after a refusal, Cancel, leaving the
// tab or a read that ends the owner's changes; a metadata file over 1 MB is read whole or sent; a domain's record or
// Copy gives another domain's strings, or anything but the exact strings; an older answer is drawn over a newer one; a
// read that crossed a change is drawn, or no read follows it; a refusal is replaced by the app's own words or shows on
// another control; verify_too_soon lets Verify on before retry_date; a read without a key, with null, an unknown state or
// the next piece's keys crashes or draws "null"; a count reads "1 domains"; a rotation loses a typed field; a SAML save
// sends another way's fields, or an attribute without a name; choosing the chosen protocol sends; the test's reads go on
// after the tab is left or past 10 minutes, or stop before a newer test; an error stays after a good save; Remove sends
// before it asks. Either flavour differing is covered by running these in both.
class Test_TeamSecurity {
    private val la = TimeZone.getTimeZone("America/Los_Angeles")
    private val now = requireNotNull(TeamDialogRules.parseDate("2026-12-11T15:00:00Z"))

    private fun fmt() = TeamSecurityRules.Formats(la, Locale.US, now, "MMM d", "MMM d, yyyy")

    private fun say(line: Line): String = line.server ?: TeamStringsXml.sentence(requireNotNull(line.ours))

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun answerOf(text: String): TeamApi.Answer {
        val body = json(text)
        return TeamApi.Answer(body.get("code")?.asInt, body.get("reason")?.asString, body.get("message")?.asString, body)
    }

    // ===== Reads shaped as the contract gives them =====

    private fun domain(
        id: Long,
        name: String,
        state: String = "waiting",
        value: String? = "newsblur-verification=made-up-$id",
        verified: String? = null,
    ) = """{"domain_id": $id, "domain": "$name", "name": "$name", "state": "$state", "record_name": "_newsblur.$name",
        "record_value": ${value?.let { "\"$it\"" } ?: "null"}, "verified_date": ${verified?.let { "\"$it\"" } ?: "null"},
        "failing_since": null, "unverify_date": null}"""

    private fun oidc(
        saved: Boolean = false,
        test: String = """{"state": "not_tried", "date": null}""",
        testUrl: String? = "https://www.newsblur.example/sso/start/k3j9?purpose=test",
    ) = """{"protocol": "oidc", "newsblur_details": {"redirect_uri": "https://www.newsblur.example/sso/oidc/callback"},
        "saved": $saved, "issuer": ${quoted("https://acme.okta.example", saved)}, "issuer_host": ${quoted("acme.okta.example", saved)},
        "client_id": ${quoted("made-up-client", saved)}, "client_secret_saved": $saved, "client_secret_hint": ${quoted("8f2c", saved)},
        "test": $test, "test_url": ${quoted(testUrl, saved)}}"""

    private fun quoted(
        value: String?,
        given: Boolean = true,
    ) = if (given && value != null) "\"$value\"" else "null"

    private fun read(
        domains: List<String> = emptyList(),
        provider: String = "null",
        canChange: Boolean = true,
        plan: String = "team_enterprise",
        refusal: String? = null,
        limit: Int = 20,
        scim: String = "null",
        policy: String = "",
    ) = """{"code": 1, "team_id": 12, "plan": "$plan", "enterprise_refusal": ${refusal?.let {
        """{"reason": "enterprise_only", "message": "$it"}"""
    } ?: "null"}, "can_change": $canChange, "domains": [${domains.joinToString(",")}], "domains_limit": $limit,
        "client_secrets_available": true, "provider": $provider, "scim": $scim$policy}"""

    private fun parsed(text: String) = requireNotNull(TeamSecurityRules.read(json(text)))

    // ===== The source, with a dialog that answers each request when the test says =====

    private class Field : TeamSecretText {
        override var text = ""
    }

    /** The SCIM token's view as the dialog draws it: its text, nothing else. */
    private class TokenText : TeamTokenField {
        var text = ""

        override fun show(token: String) {
            text = token
        }

        override fun value(): String? = text.takeIf { it.isNotEmpty() }

        override fun clear() {
            text = ""
        }
    }

    private inner class Harness(
        scope: TestScope,
    ) {
        val sent = mutableListOf<Pair<TeamRequests.Request, CompletableDeferred<TeamApi.Answer>>>()
        var clock = now
        val copied = mutableListOf<String>()
        val copiedSecrets = mutableListOf<String>()
        var secure = false
        val opened = mutableListOf<String>()
        val field = Field()
        val token = TokenText()
        val memory = TeamSecurityMemory()
        val host =
            object : TeamSecuritySource.Host {
                override suspend fun send(request: TeamRequests.Request): TeamApi.Answer =
                    CompletableDeferred<TeamApi.Answer>().also { sent += request to it }.await()

                override fun refusal(answer: TeamApi.Answer): String = answer.message ?: "That didn't work. Please try again."

                override fun changed() {}

                override fun showStatus(text: Int?) {}

                override fun now(): Long = clock

                override fun copy(value: String) {
                    copied += value
                }

                override fun copySecret(value: String) {
                    copiedSecrets += value
                }

                override fun secure(on: Boolean) {
                    secure = on
                }

                override fun openBrowser(url: String): Boolean = opened.add(url)

                override fun pickFile() {}

                override fun openBilling() {}
            }
        // Test_TeamSecurity.kt: the source runs in the test's background scope, on its clock, so a request a test leaves
        // unanswered ends with the test.
        val source =
            TeamSecuritySource(scope.backgroundScope, host, TeamSecretInput().apply { field = this@Harness.field }, memory, token)

        val posts get() = sent.filter { it.first.post }

        fun param(
            request: TeamRequests.Request,
            key: String,
        ): String? = request.params.firstOrNull { it.first == key }?.second

        /** Answers the request at index (the last by default) and lets what follows run. */
        fun TestScope.answer(
            text: String?,
            index: Int = sent.lastIndex,
        ) {
            sent[index].second.complete(text?.let(::answerOf) ?: TeamApi.Answer(null, null, null, null))
            runCurrent()
        }

        fun TestScope.open(
            role: String,
            first: String,
        ) {
            source.show(12, role)
            runCurrent()
            answer(first)
        }
    }

    // ===== Who sees the tab, and in which mode =====

    @Test
    fun test_every_teammate_gets_the_tab_and_only_a_shown_tab_asks() =
        runTest {
            assertTrue(TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "owner")))
            assertTrue(TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "manager")))
            assertTrue("Every teammate has the Security tab", TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "member")))
            assertFalse(TeamSecurityRules.visible(null))
            val h = Harness(this)
            h.source.load()
            runCurrent()
            assertTrue("A tab never shown asks nothing", h.sent.isEmpty())
            h.source.show(12, "owner")
            runCurrent()
            assertEquals("/team/sso", h.sent.single().first.path)
            assertFalse(h.sent.single().first.post)
            assertEquals("12", h.param(h.sent.single().first, "team_id"))
        }

    @Test
    fun test_a_manager_sees_no_change_control_no_record_and_no_try_it() =
        runTest {
            val text = read(listOf(domain(1, "acme.example", value = null)), oidc(saved = true), canChange = false)
            val manager = TeamSecurityRules.mode(parsed(text), "manager")
            assertFalse(manager.changes)
            assertFalse(manager.controls)
            assertTrue(manager.readOnlyLine)
            val row = TeamSecurityRules.domainRow(parsed(text).domains[0], manager.changes, fmt())
            assertFalse(row.verify || row.remove || row.record)
            val provider = parsed(text).provider
            assertFalse("A manager gets no form", TeamSecurityRules.formShown(provider, manager, editing = true))
            assertNull("A manager gets no Try it", TeamSecurityRules.testAddress(provider, manager))
            val h = Harness(this)
            with(h) { open("manager", text) }
            h.source.domainDraft = "new.example"
            h.source.addDomain()
            h.source.verify(1)
            h.source.choose("saml")
            h.source.askRemoveProvider()
            h.source.saveOidc()
            runCurrent()
            assertTrue("A manager sends no change", h.posts.isEmpty())
        }

    @Test
    fun test_premium_team_shows_the_card_with_the_switch_for_every_teammate_and_nothing_works() =
        runTest {
            val text =
                read(
                    listOf(domain(1, "acme.example")),
                    oidc(),
                    canChange = false,
                    plan = "team",
                    refusal = "Single sign-on is part of Premium Team Enterprise.",
                )
            val owner = TeamSecurityRules.mode(parsed(text), "owner")
            assertTrue(owner.card && owner.switchPlan && owner.disabled && owner.controls)
            assertFalse("The preview changes nothing", owner.changes)
            val member = TeamSecurityRules.mode(parsed(text), "member")
            assertTrue(member.card)
            assertTrue("Every teammate gets the plan switch", member.switchPlan)
            val h = Harness(this)
            with(h) { open("owner", text) }
            h.source.domainDraft = "new.example"
            h.source.addDomain()
            h.source.verify(1)
            h.source.choose("saml")
            runCurrent()
            assertTrue("Nothing under the card sends", h.posts.isEmpty())
            val ended = TeamSecurityRules.mode(parsed(read(canChange = false, refusal = "This team's plan has ended.")), "owner")
            assertEquals(TeamSecurityRules.Kind.ENDED, ended.kind)
            assertEquals("This team's plan has ended.", ended.notice)
            assertFalse(ended.changes || ended.card)
        }

    // ===== The client secret =====

    @Test
    fun test_the_secret_is_emptied_as_the_save_goes_out_and_after_each_way_out_of_the_form() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(provider = oidc())) }
            h.source.issuer = "https://acme.okta.example"
            h.source.clientId = "made-up-client"
            h.field.text = "made-up-s3cret"
            h.source.saveOidc()
            runCurrent()
            assertEquals("The field is emptied as the save goes out", "", h.field.text)
            val save = h.posts.single().first
            assertEquals("/team/sso/oidc", save.path)
            assertEquals("made-up-s3cret", h.param(save, "client_secret"))
            h.field.text = "typed-while-out"
            with(h) { answer("""{"code": -1, "reason": "unreachable", "message": "We couldn't reach that address."}""") }
            assertEquals("A refusal empties the field again", "", h.field.text)
            assertEquals("We couldn't reach that address.", h.source.errors["oidc"])
            h.field.text = "typed-again"
            h.source.tabLeft()
            assertEquals("Leaving the tab empties the field", "", h.field.text)
            h.field.text = "typed-before-choosing"
            h.source.choose("saml")
            runCurrent()
            with(h) { answer(read(provider = """{"protocol": "saml", "saved": false, "test": null}""")) }
            assertEquals("A protocol chosen empties the field", "", h.field.text)
        }

    @Test
    fun test_a_blank_secret_is_never_sent() =
        runTest {
            val params = TeamSecurityRules.oidcParams(" https://acme.okta.example ", "made-up-client", "   ")
            assertNull(params.toMap()["client_secret"])
            assertEquals("https://acme.okta.example", params.toMap()["issuer"])
            assertNull(TeamSecurityRules.oidcParams("https://acme.okta.example", "made-up-client", "").toMap()["client_secret"])
            assertEquals("made-up", TeamSecurityRules.oidcParams("https://a.example", "c", "made-up").toMap()["client_secret"])
        }

    @Test
    fun test_a_rotation_keeps_every_typed_field_but_never_the_secret() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(provider = oidc())) }
            h.source.domainDraft = "half.exam"
            h.source.issuer = "https://acme.okta.example"
            h.source.clientId = "made-up-client"
            h.source.saml =
                SamlForm(way = "hand", entityId = "made-up-entity", certificate = "MADEUPCERT", subject = "attribute", attribute = "uid")
            h.field.text = "made-up-s3cret"
            val saved = h.source.saved()
            assertFalse("The secret is never saved", saved.values.any { "s3cret" in it })
            val again = Harness(this)
            again.source.restore(saved)
            assertEquals("half.exam", again.source.domainDraft)
            assertEquals("https://acme.okta.example", again.source.issuer)
            assertEquals("made-up-client", again.source.clientId)
            assertEquals(h.source.saml, again.source.saml)
            assertEquals("The screen made again has an empty secret field", "", again.field.text)
            again.source.show(12, "owner")
            runCurrent()
            assertEquals("The same team keeps what was typed when it is read", "half.exam", again.source.domainDraft)
        }

    @Test
    fun test_a_read_that_ends_the_owners_changes_lets_go_of_everything_typed() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(listOf(domain(1, "acme.example")), oidc())) }
            h.source.toggleRecord(1)
            h.source.domainDraft = "new.example"
            h.source.issuer = "https://acme.okta.example"
            h.field.text = "made-up-s3cret"
            h.source.load()
            runCurrent()
            with(h) { answer(read(listOf(domain(1, "acme.example")), oidc(), canChange = false, refusal = "This team's plan has ended.")) }
            assertEquals("", h.field.text)
            assertEquals("", h.source.domainDraft)
            assertEquals("", h.source.issuer)
            assertTrue(h.source.openRecords.isEmpty())
        }

    // ===== Files, Copy and what each save sends =====

    @Test
    fun test_a_metadata_file_over_one_megabyte_is_never_read_whole_or_sent() =
        runTest {
            val max = TeamSecurityRules.MAX_METADATA_BYTES
            var opened = 0
            val known = TeamSecurityRules.readMetadataFile("big.xml", max + 1L) { ByteArrayInputStream(ByteArray(1)).also { opened++ } }
            assertEquals(FileRead.TooLarge, known)
            assertEquals("A file known to be too large is never opened", 0, opened)
            var read = 0
            val counting =
                object : InputStream() {
                    var left = max + 50_000

                    override fun read(): Int = if (left-- > 0) 1.also { read++ } else -1

                    override fun read(
                        b: ByteArray,
                        off: Int,
                        len: Int,
                    ): Int {
                        if (left <= 0) return -1
                        val count = minOf(len, left, 4096)
                        left -= count
                        read += count
                        return count
                    }
                }
            assertEquals(FileRead.TooLarge, TeamSecurityRules.readMetadataFile("unknown.xml", null) { counting })
            assertTrue("At most one byte past the limit is read, not $read", read <= max + 1)
            val fits = TeamSecurityRules.readMetadataFile("idp.xml", null) { ByteArrayInputStream(ByteArray(max)) }
            assertEquals(max, (fits as FileRead.File).file.bytes.size)
            val h = Harness(this)
            with(h) { open("owner", read(provider = """{"protocol": "saml", "saved": false, "test": null}""")) }
            h.source.saml = SamlForm(way = "file")
            h.source.fileChosen(FileRead.TooLarge)
            assertEquals(R.string.team_security_file_too_large, h.source.samlRefusal)
            assertNull(h.source.file)
            val big = TeamSecurityRules.MetadataFile("big.xml", ByteArray(max + 1))
            assertEquals(SamlSave.Refused(R.string.team_security_file_too_large), TeamSecurityRules.samlSave(SamlForm(way = "file"), big))
        }

    @Test
    fun test_copy_copies_exactly_what_the_server_sent_for_its_own_domain() =
        runTest {
            val pattern = "^https:\\\\/\\\\/www\\\\.newsblur\\\\.example\\\\/sso\\\\/saml\\\\/k3j9\\\\/acs$"
            val saml = """{"protocol": "saml", "saved": false, "test": null, "newsblur_details": {"acs_url_pattern": "$pattern"}}"""
            val text = read(listOf(domain(1, "acme.example"), domain(2, "bücher.example")), saml)
            val read = parsed(text)
            assertEquals("_newsblur.bücher.example", TeamSecurityRules.copyValue(read, Copy.RecordName(2)))
            assertEquals("newsblur-verification=made-up-2", TeamSecurityRules.copyValue(read, Copy.RecordValue(2)))
            assertEquals("newsblur-verification=made-up-1", TeamSecurityRules.copyValue(read, Copy.RecordValue(1)))
            val copied = TeamSecurityRules.copyValue(read, Copy.Detail("acs_url_pattern"))
            assertEquals("The pattern keeps its backslashes", "^https:\\/\\/www\\.newsblur\\.example\\/sso\\/saml\\/k3j9\\/acs$", copied)
            val h = Harness(this)
            with(h) { open("owner", text) }
            h.source.copy(Copy.RecordValue(2))
            assertEquals(listOf("newsblur-verification=made-up-2"), h.copied)
        }

    @Test
    fun test_a_saml_save_sends_only_the_way_chosen_and_an_attribute_needs_a_name() =
        runTest {
            val typed =
                SamlForm(url = " https://idp.example/metadata ", xml = "<made-up/>", entityId = "made-up-entity", certificate = "MADEUP")
            val url = TeamSecurityRules.samlSave(typed, null) as SamlSave.Send
            assertEquals(listOf("metadata_url" to "https://idp.example/metadata", "subject_source" to "nameid"), url.params)
            val hand = TeamSecurityRules.samlSave(typed.copy(way = "hand"), null) as SamlSave.Send
            assertEquals(setOf("entity_id", "sign_in_url", "certificate", "subject_source"), hand.params.map { it.first }.toSet())
            val file = TeamSecurityRules.MetadataFile("idp.xml", "<made-up/>".toByteArray())
            val upload = TeamSecurityRules.samlSave(typed.copy(way = "file"), file) as SamlSave.Send
            assertEquals(listOf("subject_source" to "nameid"), upload.params)
            assertEquals("metadata_file", upload.upload?.field)
            val pasted = TeamSecurityRules.samlSave(typed.copy(way = "file"), null) as SamlSave.Send
            assertEquals(listOf("metadata_xml" to "<made-up/>", "subject_source" to "nameid"), pasted.params)
            val named = TeamSecurityRules.samlSave(typed.copy(subject = "attribute", attribute = " uid "), null) as SamlSave.Send
            assertEquals("attribute:uid", named.params.toMap()["subject_source"])
            val h = Harness(this)
            with(h) { open("owner", read(provider = """{"protocol": "saml", "saved": false, "test": null}""")) }
            h.source.saml = typed.copy(subject = "attribute", attribute = "  ")
            h.source.saveSaml()
            runCurrent()
            assertTrue("An attribute without a name is never sent", h.posts.isEmpty())
            assertEquals(R.string.team_security_attribute_missing, h.source.samlRefusal)
        }

    @Test
    fun test_choosing_a_protocol_sends_only_a_real_change() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(provider = oidc())) }
            h.source.choose("oidc")
            runCurrent()
            assertTrue("The chosen protocol sends nothing", h.posts.isEmpty())
            h.source.choose("saml")
            runCurrent()
            assertEquals("saml", h.param(h.posts.single().first, "protocol"))
            val saved = parsed(read(provider = oidc(true))).provider
            assertFalse("The other is off while a provider is saved", TeamSecurityRules.protocolChoosable(saved, "saml"))
        }

    // ===== Order: only the newest answer is drawn =====

    @Test
    fun test_an_older_answer_is_never_drawn_over_a_newer_one() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(listOf(domain(1, "acme.example"), domain(2, "harbor.example")))) }
            h.source.verify(1)
            h.source.askRemoveDomain(2)
            h.source.confirmQuestion()
            runCurrent()
            val verify = h.sent.indexOfFirst { it.first.path == "/team/sso/domains/verify" }
            val remove = h.sent.indexOfFirst { it.first.path == "/team/sso/domains/remove" }
            with(h) { answer(read(listOf(domain(1, "acme.example"))), remove) }
            with(h) { answer(read(listOf(domain(1, "acme.example", "verified"), domain(2, "harbor.example"))), verify) }
            assertEquals("The removal, the newer change, stays drawn", listOf(1L), h.source.read?.domains?.map { it.id })
            assertEquals("Changes that overlapped are followed by one read", "/team/sso", h.sent.last().first.path)
            with(h) { answer(read(listOf(domain(1, "acme.example", "verified")))) }
            assertEquals(listOf("verified"), h.source.read?.domains?.map { it.state })
        }

    @Test
    fun test_a_read_that_crosses_a_change_is_not_drawn_and_the_tab_reads_once_more() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(listOf(domain(1, "acme.example")))) }
            h.source.domainDraft = "harbor.example"
            h.source.addDomain()
            h.source.load()
            runCurrent()
            val add = h.sent.indexOfFirst { it.first.path == "/team/sso/domains/add" }
            val crossing = h.sent.lastIndex
            val added = read(listOf(domain(1, "acme.example"), domain(2, "harbor.example")))
            with(h) { answer(added.replace("\"code\": 1,", "\"code\": 1, \"domain_id\": 2,"), add) }
            with(h) { answer(read(listOf(domain(1, "acme.example"))), crossing) }
            assertEquals("The read sent during the add isn't drawn over its answer", listOf(1L, 2L), h.source.read?.domains?.map { it.id })
            assertEquals("The new domain's record stays open", setOf(2L), h.source.openRecords)
            assertEquals("One more read goes out", 4, h.sent.size)
            with(h) { answer(read(listOf(domain(1, "acme.example", "verified"), domain(2, "harbor.example")))) }
            assertEquals("The read made after the add is drawn", listOf("verified", "waiting"), h.source.read?.domains?.map { it.state })
            assertEquals("And nothing more is read", 4, h.sent.size)
        }

    // ===== Refusals, verify_too_soon, errors after a good save =====

    @Test
    fun test_a_refusal_shows_the_servers_sentence_on_its_domain_and_verify_too_soon_waits_for_its_date() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(listOf(domain(1, "acme.example"), domain(2, "harbor.example")))) }
            h.source.verify(2)
            runCurrent()
            val retry = "2026-12-11T15:00:10Z"
            val soon = "Wait a few seconds before checking again."
            with(h) { answer("""{"code": -1, "reason": "verify_too_soon", "message": "$soon", "retry_date": "$retry"}""") }
            assertEquals("Wait a few seconds before checking again.", h.source.errors["verify:2"])
            assertNull("The refusal shows on that domain only", h.source.errors["verify:1"])
            assertFalse(h.source.verifyOpen(2))
            assertTrue(h.source.verifyOpen(1))
            val before = h.posts.size
            h.source.verify(2)
            runCurrent()
            assertEquals("Verify sends nothing before its retry date", before, h.posts.size)
            h.clock = now + 10_000
            assertTrue(h.source.verifyOpen(2))
        }

    @Test
    fun test_an_error_does_not_stay_after_a_good_save_and_a_good_add_opens_its_record() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read()) }
            h.source.domainDraft = "gmail.com"
            h.source.addDomain()
            runCurrent()
            val public = "gmail.com is a public email provider, so it can't belong to a team."
            with(h) { answer("""{"code": -1, "reason": "public_domain", "message": "$public"}""") }
            assertEquals("The server's sentence, as sent", public, h.source.errors["add"])
            assertEquals("What was typed stays to be fixed", "gmail.com", h.source.domainDraft)
            h.source.domainDraft = "acme.example"
            h.source.addDomain()
            runCurrent()
            with(h) { answer(read(listOf(domain(7, "acme.example"))).replace("\"code\": 1,", "\"code\": 1, \"domain_id\": 7,")) }
            assertNull("The refusal goes with the good add", h.source.errors["add"])
            assertEquals(setOf(7L), h.source.openRecords)
            assertEquals("", h.source.domainDraft)
        }

    @Test
    fun test_remove_asks_first_and_names_scim_only_when_it_is_on() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", read(listOf(domain(1, "acme.example")), oidc(true))) }
            h.source.askRemoveDomain(1)
            h.source.askRemoveProvider()
            runCurrent()
            assertTrue("Asking sends nothing", h.posts.isEmpty())
            h.source.cancelQuestion()
            assertNull(h.source.question)
            assertEquals(listOf(R.string.team_security_remove_provider_question), TeamSecurityRules.removeProviderQuestion(h.source.read))
            val scim = parsed(read(provider = oidc(true), scim = """{"on": true}"""))
            assertEquals(R.string.team_security_scim_off_too, TeamSecurityRules.removeProviderQuestion(scim).last())
            h.source.askRemoveDomain(1)
            h.source.confirmQuestion()
            runCurrent()
            assertEquals("/team/sso/domains/remove", h.posts.single().first.path)
            assertFalse("A removal goes out once", h.posts.single().first.retry)
        }

    // ===== What a read says =====

    @Test
    fun test_a_read_without_keys_or_with_null_draws_what_it_knows_and_never_null() =
        runTest {
            val text =
                """{"code": 1, "plan": "team_enterprise", "can_change": true, "domains": [
                {"domain_id": 3, "domain": "xn--bcher-kva.example", "name": null, "state": "something_new", "verified_date": null},
                {"domain_id": 4, "domain": "acme.example", "name": "acme.example", "state": "failing", "failing_since": null}],
                "provider": {"protocol": "oidc", "saved": true, "issuer": "https://acme.okta.example", "issuer_host": null,
                "discovery_refreshed_date": null,
                "test": {"state": "worked", "date": "2026-12-10T12:00:00Z", "email": null, "email_note": null}},
                "joining": {"join_on_sign_in": true}, "require_sso": {"on": false}, "session_length": null,
                "scim": {"on": true, "token_hint": null}}"""
            val read = parsed(text)
            assertTrue("A missing key means secrets can be saved", read.clientSecretsAvailable)
            assertNull(read.domainsLimit)
            assertEquals("xn--bcher-kva.example", read.domains[0].name)
            assertEquals("waiting", read.domains[0].state)
            val lines =
                read.domains.flatMap { TeamSecurityRules.domainRow(it, true, fmt()).lines } +
                    TeamSecurityRules.providerLines(read.provider, fmt()) + TeamSecurityRules.testLines(read.provider, fmt())
            val said = lines.map(::say)
            assertTrue(said.toString(), said.none { "null" in it })
            assertTrue(said.contains("https://acme.okta.example (OpenID Connect)."))
            assertTrue(said.contains("Worked on Dec 10."))
            assertNull("A read without domains is a failed read", TeamSecurityRules.read(json("""{"code": 1, "plan": "team"}""")))
        }

    @Test
    fun test_the_limit_reads_one_domain_and_many_domains() {
        val one = parsed(read(listOf(domain(1, "acme.example")), limit = 1))
        assertTrue(TeamSecurityRules.domainsFull(one))
        assertEquals("A team can add up to 1 domain.", TeamStringsXml.sentence(TeamSecurityRules.limitLine(one)))
        val twenty = parsed(read(limit = 20))
        assertFalse(TeamSecurityRules.domainsFull(twenty))
        assertEquals("A team can add up to 20 domains.", TeamStringsXml.sentence(TeamSecurityRules.limitLine(twenty)))
    }

    // ===== The test sign in =====

    @Test
    fun test_try_it_reads_every_five_seconds_until_a_newer_test_and_stops_when_left_or_after_ten_minutes() =
        runTest {
            val older = """{"state": "failed", "date": "2026-12-10T12:00:00Z", "message": "Your provider said no."}"""
            val newer = """{"state": "worked", "date": "2026-12-11T15:00:30Z", "email": "maya@acme.example"}"""
            val h = Harness(this)
            with(h) { open("owner", read(provider = oidc(true, older))) }
            assertEquals(
                listOf("Didn't work on Dec 10: Your provider said no."),
                TeamSecurityRules.testLines(h.source.read?.provider, fmt()).map(::say),
            )
            h.source.tryTest()
            assertEquals(listOf("https://www.newsblur.example/sso/start/k3j9?purpose=test"), h.opened)
            advanceTimeBy(5_001)
            assertEquals("/team/sso", h.sent.last().first.path)
            with(h) { answer(read(provider = oidc(true, older))) }
            advanceTimeBy(5_001)
            assertEquals(3, h.sent.size)
            with(h) { answer(read(provider = oidc(true, newer))) }
            advanceTimeBy(20_000)
            assertEquals("A newer test ends the reads", 3, h.sent.size)
            assertEquals("Worked on Dec 11 for maya@acme.example.", say(TeamSecurityRules.testLines(h.source.read?.provider, fmt())[0]))
            h.source.tryTest()
            h.source.tabLeft()
            advanceTimeBy(20_000)
            assertEquals("Leaving the tab stops the reads", 3, h.sent.size)
            h.source.show(12, "owner")
            runCurrent()
            h.clock = now + TeamSecurityRules.TEST_WATCH_MILLIS + 1
            with(h) { answer(read(provider = oidc(true, newer))) }
            advanceTimeBy(20_000)
            assertEquals("Ten minutes end the reads", 4, h.sent.size)
            assertNull(h.source.watch)
            val http = parsed(read(provider = oidc(true, testUrl = "http://www.newsblur.example/sso/start/k3j9")))
            assertNull("Only an https address opens", TeamSecurityRules.testAddress(http.provider, TeamSecurityRules.mode(http, "owner")))
        }

    // ===== The second half: Joining, Require single sign-on, Sessions, Provisioning (TeamSecurityPolicy.kt) =====
    //
    // The ways it can fail, listed before its code (iOS's TeamSecurityTests.swift, the brief and Android's own): a manager
    // sees a control, an amount, Require's details or anything about SCIM; turning Joining or Require on sends before the
    // question is answered, or turning Joining off asks; Require's On can be pressed while can_turn_on is false; a refusal
    // leaves a switch showing the refused choice; an amount is worked out by the app; no limit is sent as a missing days, or
    // a number outside the range is sent; "Make a token" asks, or "Make a new token" and "Turn off" don't; the token is
    // anywhere but its sheet (the kept read, the answer after it is taken, saved state), outlives one of its events, comes
    // back in a dialog made again, or leaves the window secure after it goes; Copy copies it changed or unmarked; an older
    // answer is drawn over a newer one; a read without these keys, with null or with odd values crashes, guesses or says
    // "null"; a count reads "1 teammates"; SCIM on without its token's date or hint reads a sentence with a gap; a SCIM help
    // shows a SAML detail or closes with a read.

    private val costs =
        "Each one who reads a story in a month adds $9 to that month, for the part of the month they were on the team. " +
            "Your team's maximum size is 10, so a month costs at most $160."
    private val letJoin = "Let people join at first sign in? Each new teammate who reads adds $9 a month. A month costs at most $160."
    private val requireOn = "Require single sign-on for 12 teammates? From now on they sign in only through your provider."
    private val requireOff = "Stop requiring single sign-on? Teammates can sign in with their passwords again."
    private val caution =
        "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. " +
            "Try signing in to check it."
    private val base = "https://www.newsblur.example/scim/v2"
    private val made = "made-up-scim-token-1031"

    private fun joining(
        on: Boolean,
        owner: Boolean = true,
    ) = """"joining": {"join_on_sign_in": $on, "seat_limit": 10, "comped": false, "currency": "usd",
        "teammate_cents": ${if (owner) 900 else null}, "most_a_month_cents": ${if (owner) 16000 else null},
        "message": ${quoted(costs, owner)}, "confirm_message": ${quoted(letJoin, owner)}}"""

    private fun require(
        on: Boolean,
        canTurnOn: Boolean = !on,
        reasons: String = "[]",
        covered: Int = 12,
        unlinked: Int = 4,
        cautious: Boolean = false,
    ) = """"require_sso": {"on": $on, "since": ${quoted("2026-12-05T15:00:00Z", on)},
        "by": ${if (on) """{"user_id": 1, "username": "maya"}""" else "null"}, "covered": $covered, "unlinked": $unlinked,
        "can_turn_on": $canTurnOn, "reasons": $reasons, "needs_test": $cautious, "needs_test_message": ${quoted(caution, cautious)},
        "confirm_message": "$requireOn", "off_confirm_message": "$requireOff"}"""

    // Test_TeamSecurity.kt: can_change stays true beside a refusal, so the refusal alone must turn the field off.
    private fun sessions(
        days: Int?,
        refused: Boolean = false,
    ) = """"session_length": {"days": $days, "min_days": 1, "max_days": 365, "can_change": true,
        "hint": "Teammates sign in again after this long, on the web and in the apps. This includes you.",
        "refusal": ${if (refused) """{"reason": "no_connection", "message": "Choose your provider first."}""" else "null"}}"""

    private fun scimJson(
        on: Boolean,
        people: Int = 0,
        signedIn: Int = 0,
        refused: Boolean = false,
        hint: String = "1030",
    ) = """{"on": $on, "token_hint": ${quoted(hint, on)}, "token_date": ${quoted("2026-12-05T18:04:11Z", on)},
        "token_by": ${if (on) """{"user_id": 13, "username": "maya"}""" else "null"}, "last_request_date": null,
        "base_url": "$base", "people": $people, "signed_in": $signedIn, "can_change": ${!refused},
        "refusal": ${if (refused) """{"reason": "provider_not_saved", "message": "Save your provider's settings first."}""" else "null"}}"""

    /** An Enterprise owner's whole read with the second half's keys. */
    private fun policyRead(
        joiningOn: Boolean = false,
        requireText: String = require(false),
        days: Int? = 30,
        refusedDays: Boolean = false,
        scim: String = scimJson(false),
        canChange: Boolean = true,
        refusal: String? = null,
    ) = read(
        listOf(domain(1, "acme.example", "verified")),
        oidc(true),
        canChange = canChange,
        refusal = refusal,
        scim = scim,
        policy = ", ${joining(joiningOn)}, $requireText, ${sessions(days, refusedDays)}",
    )

    /** The token's answer: the whole read with SCIM on, and the token beside it. */
    private fun tokenAnswer(
        token: String = made,
        hint: String = "1030",
    ) = policyRead(scim = scimJson(true, hint = hint)).replace("\"code\": 1,", "\"code\": 1, \"scim_token\": \"$token\",")

    /** Makes a token (asking first when SCIM is on) and answers it with the token's answer. */
    private fun TestScope.makeToken(
        h: Harness,
        token: String = made,
    ) {
        h.source.makeToken()
        h.source.confirmQuestion()
        runCurrent()
        with(h) { answer(tokenAnswer(token)) }
    }

    private fun gone(h: Harness) = h.token.text.isEmpty() && !h.source.tokenShown

    @Test
    fun test_a_manager_reads_the_second_half_with_no_control_no_amount_and_no_scim() =
        runTest {
            // Test_TeamSecurity.kt: the read carries the owner's amounts and details, as a server that slipped would; a
            // manager is still shown none of them.
            val text =
                read(
                    listOf(domain(1, "acme.example", "verified", value = null)),
                    oidc(true),
                    canChange = false,
                    policy = ", ${joining(true)}, ${require(true)}, ${sessions(30)}",
                )
            val read = parsed(text)
            val manager = TeamSecurityRules.mode(read, "manager")
            assertFalse(manager.controls)
            val joining = TeamSecurityPolicy.joiningView(requireNotNull(read.joining), owner = false, pending = null, teamName = "Harbor")
            assertEquals("No amount, only the maximum size", listOf("Your team's maximum size is 10."), joining.lines.map(::say))
            assertFalse(joining.changeSize)
            val require = TeamSecurityPolicy.requireView(requireNotNull(read.requireSso), owner = false, pending = null, formats = fmt())
            assertTrue("A manager reads only whether it is on", require.on && require.lines.isEmpty() && require.reasons.isEmpty())
            assertFalse(TeamSecurityPolicy.daysOpen(requireNotNull(read.sessions), manager, busy = false))
            assertEquals("Teammates are signed out after 30 days.", say(TeamSecurityPolicy.sessionLine(read.sessions?.days)))
            val withScim = parsed(text.replace("\"scim\": null", "\"scim\": ${scimJson(true)}"))
            assertTrue("Flat-team principle: SCIM shows whenever the server sends scim", TeamSecurityPolicy.scimShown(withScim, "member"))
            assertFalse("No SCIM payload means no Provisioning group", TeamSecurityPolicy.scimShown(read, "member"))
            val h = Harness(this)
            with(h) { open("manager", text) }
            h.source.switchJoining(false)
            h.source.switchRequire(false)
            h.source.daysDraft = "5"
            h.source.saveDays()
            h.source.makeToken()
            h.source.askScimOff()
            runCurrent()
            assertTrue("A manager sends no change", h.posts.isEmpty())
            assertNull("and is asked nothing", h.source.question)
        }

    @Test
    fun test_joining_asks_before_turning_on_and_turns_off_at_once() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(joiningOn = false)) }
            h.source.switchJoining(true)
            runCurrent()
            assertTrue("On asks first", h.posts.isEmpty())
            assertEquals(TeamSecuritySource.Question.JoiningOn, h.source.question)
            h.source.confirmQuestion()
            runCurrent()
            val on = h.posts.single().first
            assertEquals("/team/sso/joining", on.path)
            assertEquals("true", h.param(on, "join_on_sign_in"))
            assertEquals("The question stays while its change is out", TeamSecuritySource.Question.JoiningOn, h.source.question)
            with(h) { answer(policyRead(joiningOn = true)) }
            assertNull(h.source.question)
            h.source.switchJoining(false)
            runCurrent()
            assertNull("Off asks nothing", h.source.question)
            assertEquals(2, h.posts.size)
            assertEquals("false", h.param(h.posts.last().first, "join_on_sign_in"))
        }

    @Test
    fun test_a_refused_joining_puts_the_switch_back_and_keeps_its_question_with_the_refusal() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(joiningOn = false)) }
            h.source.switchJoining(true)
            h.source.confirmQuestion()
            runCurrent()
            val joining = requireNotNull(h.source.read?.joining)
            val shown = TeamSecurityPolicy.joiningView(joining, true, h.source.pendingJoining, "H")
            assertTrue("It shows the choice while it is out", shown.on)
            val refusal = "Choose your provider before changing who joins."
            with(h) { answer("""{"code": -1, "reason": "no_connection", "message": "$refusal"}""") }
            assertFalse("A refusal puts the switch back", TeamSecurityPolicy.joiningView(joining, true, h.source.pendingJoining, "H").on)
            assertEquals(TeamSecuritySource.Question.JoiningOn, h.source.question)
            assertEquals("The server's sentence, as sent", refusal, h.source.errors["joining"])
        }

    @Test
    fun test_require_cant_be_turned_on_while_the_server_says_not_yet_and_its_reasons_keep_their_order() =
        runTest {
            val reasons =
                """[{"reason": "provider_not_saved", "message": "Save your provider's settings first."},
                {"reason": "no_verified_domain", "message": "Verify a domain first."}]"""
            val h = Harness(this)
            with(h) { open("owner", policyRead(requireText = require(false, canTurnOn = false, reasons = reasons))) }
            val require = requireNotNull(h.source.read?.requireSso)
            val view = TeamSecurityPolicy.requireView(require, owner = true, pending = null, formats = fmt())
            assertEquals(listOf("Save your provider's settings first.", "Verify a domain first."), view.reasons.map(::say))
            assertFalse(TeamSecurityPolicy.requireOpen(require, view, true, h.source.mode, busy = false))
            h.source.switchRequire(true)
            runCurrent()
            assertNull("On can't be pressed", h.source.question)
            assertTrue(h.posts.isEmpty())
        }

    @Test
    fun test_require_asks_in_the_servers_words_before_turning_on_and_off() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead()) }
            h.source.switchRequire(true)
            runCurrent()
            assertTrue(h.posts.isEmpty())
            assertEquals(TeamSecuritySource.Question.RequireOn, h.source.question)
            h.source.confirmQuestion()
            runCurrent()
            assertEquals("true", h.param(h.posts.single().first, "on"))
            with(h) { answer(policyRead(requireText = require(true))) }
            h.source.switchRequire(false)
            runCurrent()
            assertEquals("Turning it off asks first too", 1, h.posts.size)
            assertEquals(TeamSecuritySource.Question.RequireOff, h.source.question)
            h.source.confirmQuestion()
            runCurrent()
            assertEquals("/team/sso/require", h.posts.last().first.path)
            assertEquals("false", h.param(h.posts.last().first, "on"))
            val unworded = Harness(this)
            with(unworded) { open("owner", policyRead(requireText = require(true).replace("\"$requireOff\"", "null"))) }
            unworded.source.switchRequire(false)
            runCurrent()
            assertNull("Without the server's question nothing is asked in words of the app's own", unworded.source.question)
            assertTrue(unworded.posts.isEmpty())
        }

    @Test
    fun test_counts_of_one_read_as_one_and_the_owner_reads_requires_details() {
        val one = requireNotNull(parsed(policyRead(requireText = require(true, covered = 1, unlinked = 1, cautious = true))).requireSso)
        assertEquals(
            listOf(
                "On since Dec 5, turned on by maya.",
                "It covers 1 teammate.",
                "1 of them hasn't signed in through this provider yet.",
                caution,
            ),
            TeamSecurityPolicy.requireView(one, owner = true, pending = null, formats = fmt()).lines.map(::say),
        )
        val many = requireNotNull(parsed(policyRead(requireText = require(true))).requireSso)
        assertEquals(
            listOf("It covers 12 teammates.", "4 of them haven't signed in through this provider yet."),
            TeamSecurityPolicy.requireView(many, owner = true, pending = null, formats = fmt()).lines.drop(1).map(::say),
        )
        assertEquals("Teammates are signed out after 1 day.", say(TeamSecurityPolicy.sessionLine(1)))
        assertEquals("Teammates stay signed in until they sign out.", say(TeamSecurityPolicy.sessionLine(null)))
        val person = requireNotNull(TeamSecurityPolicy.scim(json(scimJson(true, people = 1))))
        assertEquals("1 person from your directory, 0 signed in.", TeamSecurityPolicy.scimPeople(person)?.let(::say))
        val people = requireNotNull(TeamSecurityPolicy.scim(json(scimJson(true, people = 14, signedIn = 9))))
        assertEquals("14 people from your directory, 9 signed in.", TeamSecurityPolicy.scimPeople(people)?.let(::say))
        assertNull("Nobody yet, no line", TeamSecurityPolicy.scimPeople(requireNotNull(TeamSecurityPolicy.scim(json(scimJson(true))))))
        val words = { count: Int -> TeamStringsXml.plural(R.plurals.team_security_days, count, TeamSecurityPolicy.DAYS_MARKER) }
        assertEquals("" to " day", TeamSecurityPolicy.daysWords("1", words))
        assertEquals("" to " days", TeamSecurityPolicy.daysWords("30", words))
        assertEquals("" to " days", TeamSecurityPolicy.daysWords("", words))
    }

    @Test
    fun test_a_session_length_outside_the_range_is_never_sent_and_other_digits_are_sent_as_digits() =
        runTest {
            val range = "Type a whole number of days from 1 to 365, or leave it empty for no limit."
            listOf("400", "0", "-3", "1.5", "ten", "3 0").forEach { typed ->
                val choice = TeamSecurityPolicy.sessionDays(typed, 1, 365)
                assertEquals("\"$typed\" is refused in the server's words", range, (choice as? DaysChoiceRefused)?.let { say(it) })
            }
            assertEquals(TeamSecurityPolicy.DaysChoice.Send("45"), TeamSecurityPolicy.sessionDays(" ٤٥ ", 1, 365))
            assertEquals(TeamSecurityPolicy.DaysChoice.Send("7"), TeamSecurityPolicy.sessionDays("۷", 1, 365))
            assertEquals(TeamSecurityPolicy.DaysChoice.Send("365"), TeamSecurityPolicy.sessionDays("365", 1, 365))
            val h = Harness(this)
            with(h) { open("owner", policyRead(days = 30)) }
            h.source.daysDraft = "400"
            h.source.saveDays()
            runCurrent()
            assertTrue("Out of range is never sent", h.posts.isEmpty())
            assertEquals(range, h.source.daysRefusal?.let(TeamStringsXml::sentence))
            assertEquals("What was typed stays", "400", h.source.daysShown)
            h.source.daysDraft = "45"
            h.source.saveDays()
            runCurrent()
            assertEquals("45", h.param(h.posts.single().first, "days"))
            assertNull(h.source.daysRefusal)
        }

    @Test
    fun test_no_limit_is_sent_as_an_empty_days_and_the_request_body_carries_it() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(days = 30)) }
            h.source.daysDraft = ""
            h.source.saveDays()
            runCurrent()
            val save = h.posts.single().first
            assertEquals("/team/sso/session_days", save.path)
            assertEquals("No limit is an empty days, never left out", "", h.param(save, "days"))
            // Test_TeamSecurity.kt: the form body the network client posts (NetworkClientImpl.post) keeps the empty value.
            val values = ValueMultimap().apply { save.params.forEach { (key, value) -> put(key, value) } }
            val body = values.asFormEncodedRequestBody() as FormBody
            assertTrue((0 until body.size).any { body.name(it) == "days" && body.value(it) == "" })
            with(h) { answer(policyRead(days = null)) }
            assertEquals("", h.source.daysShown)
            h.source.saveDays()
            runCurrent()
            assertEquals("What is saved sends nothing", 1, h.posts.size)
        }

    @Test
    fun test_the_servers_session_refusal_turns_the_field_off_and_a_refused_save_keeps_what_was_typed() =
        runTest {
            val refused = parsed(policyRead(refusedDays = true))
            val mode = TeamSecurityRules.mode(refused, "owner")
            assertFalse(TeamSecurityPolicy.daysOpen(requireNotNull(refused.sessions), mode, busy = false))
            val blocked = Harness(this)
            with(blocked) { open("owner", policyRead(refusedDays = true)) }
            blocked.source.daysDraft = "45"
            blocked.source.saveDays()
            runCurrent()
            assertTrue("A field the server refuses sends nothing", blocked.posts.isEmpty())
            val h = Harness(this)
            with(h) { open("owner", policyRead()) }
            h.source.daysDraft = "45"
            h.source.saveDays()
            runCurrent()
            val refusal = "Choose your provider before setting how long teammates stay signed in."
            with(h) { answer("""{"code": -1, "reason": "no_connection", "message": "$refusal"}""") }
            assertEquals(refusal, h.source.errors["session_days"])
            assertEquals("45", h.source.daysShown)
        }

    @Test
    fun test_make_a_token_sends_at_once_and_make_a_new_token_and_turn_off_ask_first() =
        runTest {
            val off = Harness(this)
            with(off) { open("owner", policyRead(scim = scimJson(false))) }
            off.source.makeToken()
            runCurrent()
            assertNull("The first token asks nothing", off.source.question)
            assertEquals("/team/sso/scim_token", off.posts.single().first.path)
            val h = Harness(this)
            with(h) { open("owner", policyRead(scim = scimJson(true))) }
            h.source.makeToken()
            runCurrent()
            assertTrue("A new token asks first", h.posts.isEmpty())
            assertEquals(TeamSecuritySource.Question.ScimNew, h.source.question)
            h.source.cancelQuestion()
            h.source.askScimOff()
            runCurrent()
            assertTrue("Turn off asks first", h.posts.isEmpty())
            h.source.confirmQuestion()
            runCurrent()
            assertEquals("/team/sso/scim_off", h.posts.single().first.path)
            val blocked = Harness(this)
            with(blocked) { open("owner", policyRead(scim = scimJson(false, refused = true))) }
            blocked.source.makeToken()
            runCurrent()
            assertTrue("No token before the provider is saved", blocked.posts.isEmpty())
        }

    @Test
    fun test_a_tokens_answer_draws_the_token_in_its_sheet_alone_and_copy_copies_it_exactly_marked_sensitive() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead()) }
            h.source.makeToken()
            runCurrent()
            val answer = answerOf(tokenAnswer())
            h.sent.last().second.complete(answer)
            runCurrent()
            assertEquals("The token is in its sheet's field", made, h.token.text)
            assertTrue(h.source.tokenShown)
            assertFalse("The read the tab keeps holds no token", h.source.read.toString().contains(made))
            assertNull("The answer's body lets it go", answer.body?.get("scim_token"))
            h.source.copyToken()
            assertEquals("Copy copies it exactly, marked sensitive", listOf(made), h.copiedSecrets)
            assertTrue("never through the plain copy", h.copied.isEmpty())
            h.source.copy(Copy.ScimBaseUrl)
            assertEquals(listOf(base), h.copied)
        }

    @Test
    fun test_the_token_goes_with_each_event_that_closes_its_sheet() =
        runTest {
            val on = policyRead(scim = scimJson(true))
            val h = Harness(this)
            with(h) { open("owner", on) }
            makeToken(h)
            assertEquals(made, h.token.text)
            h.source.doneToken()
            assertTrue("Done", gone(h))
            makeToken(h)
            assertTrue(h.source.stepBack())
            assertTrue("Back", gone(h))
            makeToken(h)
            h.source.tabLeft()
            assertTrue("Leaving the tab", gone(h))
            h.source.show(12, "owner")
            runCurrent()
            with(h) { answer(on) }
            makeToken(h)
            h.source.dialogGone()
            assertTrue("The dialog going", gone(h))
            makeToken(h)
            h.source.load()
            runCurrent()
            with(h) { answer(on) }
            assertEquals("A read with SCIM on keeps it", made, h.token.text)
            makeToken(h, "made-up-scim-token-1032")
            assertEquals("A new token takes its place", "made-up-scim-token-1032", h.token.text)
            h.source.load()
            runCurrent()
            with(h) { answer(policyRead(scim = scimJson(false))) }
            assertTrue("A kept read with SCIM off", gone(h))
            makeToken(h)
            h.source.load()
            runCurrent()
            with(h) { answer(policyRead(scim = "null")) }
            assertTrue("A kept read without scim", gone(h))
            h.source.load()
            runCurrent()
            with(h) { answer(on) }
            makeToken(h)
            h.source.load()
            runCurrent()
            with(h) { answer(policyRead(scim = scimJson(true), canChange = false, refusal = "This team's plan has ended.")) }
            assertTrue("A kept read whose plan ended", gone(h))
            val other = Harness(this)
            with(other) { open("owner", on) }
            makeToken(other)
            other.source.show(13, "owner")
            assertTrue("Another team", gone(other))
            val late = Harness(this)
            with(late) { open("owner", on) }
            late.source.makeToken()
            late.source.confirmQuestion()
            runCurrent()
            late.source.tabLeft()
            with(late) { answer(tokenAnswer()) }
            assertTrue("A token answered after the tab was left is never held", gone(late))
        }

    @Test
    fun test_a_dialog_made_again_never_shows_the_token_or_its_sheet() =
        runTest {
            val on = policyRead(scim = scimJson(true))
            val h = Harness(this)
            with(h) { open("owner", on) }
            makeToken(h)
            h.source.daysDraft = "45"
            val saved = h.source.saved()
            assertFalse("Saved state never holds the token", saved.values.any { made in it })
            assertEquals("but keeps what was typed", "45", saved[TeamSecuritySource.SAVED_DAYS])
            h.source.dialogGone()
            val again = Harness(this)
            again.source.restore(saved)
            again.source.show(12, "owner")
            runCurrent()
            with(again) { answer(on) }
            assertFalse("The dialog made again has no sheet", again.source.tokenShown)
            assertEquals("", again.token.text)
            assertFalse(again.secure)
            assertEquals("45", again.source.daysShown)
        }

    @Test
    fun test_the_window_is_kept_out_of_screenshots_only_while_the_token_shows() =
        runTest {
            val on = policyRead(scim = scimJson(true))
            val h = Harness(this)
            with(h) { open("owner", on) }
            assertFalse(h.secure)
            makeToken(h)
            assertTrue("Secure while the token shows", h.secure)
            h.source.doneToken()
            assertFalse("Done lets the window be seen again", h.secure)
            makeToken(h)
            h.source.load()
            runCurrent()
            with(h) { answer(policyRead(scim = scimJson(false))) }
            assertFalse("A read that closes the sheet", h.secure)
            makeToken(h)
            h.source.tabLeft()
            assertFalse("Leaving the tab", h.secure)
        }

    // ===== A new token made and not shown =====
    //
    // The ways it can fail, listed before its code (iOS's TeamSecurityTests.swift and the web's team_security.test.js have
    // the same list, and Android's own): the notice shows when the token was shown; it is missing when the token's answer
    // came after the tab was left, or once the reader could no longer change things; the dropped token is held anywhere
    // once the notice is set; the notice stays after a new token is shown, SCIM is turned off, or a kept read says SCIM is
    // off or ends the owner's changes; leaving the tab and coming back loses it; a refused request shows it in place of the
    // refusal's own sentence; a dialog made again while a token request was out sets no notice when the token's hint
    // changed, or sets one when it didn't; the saved state carries the token.

    private val tokenMissed =
        "A new token was made but wasn't shown, and the one before it has stopped working. Make a new token to copy one."

    /** SCIM on with the token the server made in place of the one before (scimJson's 1030). */
    private val remade = policyRead(scim = scimJson(true, hint = "1031"))

    /** What the token's row says where it shows a refusal, as TeamSecurityPolicyViews.kt draws it. */
    private fun notices(h: Harness): List<String> =
        TeamSecurityPolicy.tokenNotices(requireNotNull(h.source.read?.scim), h.source.tokenMissed).map(::say)

    /** Nothing in the source, its read or its saved state holds the token, and its field is empty. */
    private fun heldNowhere(
        h: Harness,
        token: String,
    ) = gone(h) && !h.source.read.toString().contains(token) && h.source.saved().values.none { token in it }

    /**
     * The owner confirms "Make a new token" and leaves the tab while it is out; the server makes it and answers; the owner
     * comes back to Security, which reads again.
     */
    private fun TestScope.tokenAnsweredAway(h: Harness) {
        with(h) { open("owner", policyRead(scim = scimJson(true))) }
        h.source.makeToken()
        h.source.confirmQuestion()
        runCurrent()
        h.source.tabLeft()
        with(h) { answer(tokenAnswer(hint = "1031")) }
        assertTrue("The token answered away is dropped", heldNowhere(h, made))
        h.source.show(12, "owner")
        runCurrent()
        with(h) { answer(remade) }
    }

    @Test
    fun test_a_token_answered_after_the_tab_was_left_is_dropped_and_its_row_says_one_was_made() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(scim = scimJson(true))) }
            makeToken(h)
            assertTrue(h.source.tokenShown)
            assertFalse("A token shown leaves no notice", tokenMissed in notices(h))
            h.source.doneToken()
            assertFalse("nor once Done lets it go", tokenMissed in notices(h))

            val away = Harness(this)
            tokenAnsweredAway(away)
            assertTrue("The field is empty and nothing holds the token", heldNowhere(away, made))
            assertFalse(away.secure)
            assertEquals(listOf(tokenMissed), notices(away))
            away.source.tabLeft()
            away.source.show(12, "owner")
            runCurrent()
            with(away) { answer(remade) }
            assertEquals("Leaving the tab and coming back keeps it", listOf(tokenMissed), notices(away))
        }

    @Test
    fun test_a_token_answered_once_the_reader_cant_change_things_is_never_held_and_its_row_says_so() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(scim = scimJson(false))) }
            h.source.makeToken()
            runCurrent()
            val token = h.sent.lastIndex
            h.source.daysDraft = "45"
            h.source.saveDays()
            runCurrent()
            assertEquals(listOf("/team/sso/scim_token", "/team/sso/session_days"), h.posts.map { it.first.path })
            // Test_TeamSecurity.kt: the server makes the token, then finds the plan ended; the session length's answer,
            // which says so, comes before the token's.
            with(h) {
                answer(policyRead(days = 45, scim = scimJson(true, hint = "1031"), canChange = false, refusal = "This team's plan has ended."))
                answer(tokenAnswer(hint = "1031"), index = token)
            }
            assertTrue(heldNowhere(h, made))
            assertFalse(h.secure)
            // The read made once both are in finds the plan going again, with the token the server made.
            assertFalse(h.sent.last().first.post)
            with(h) { answer(remade) }
            assertEquals(listOf(tokenMissed), notices(h))
        }

    @Test
    fun test_the_notice_goes_with_a_new_token_scim_turned_off_or_a_kept_read_that_ends_it() =
        runTest {
            val replaced = Harness(this)
            tokenAnsweredAway(replaced)
            makeToken(replaced, "made-up-scim-token-1032")
            assertTrue(replaced.source.tokenShown)
            replaced.source.doneToken()
            assertEquals("A new token shown", emptyList<String>(), notices(replaced))

            // Test_TeamSecurity.kt: a session length saved while "Turn off" is out is answered first, from before SCIM went
            // off, so it is "Turn off"'s own answer that ends the notice.
            val turnedOff = Harness(this)
            tokenAnsweredAway(turnedOff)
            turnedOff.source.askScimOff()
            turnedOff.source.confirmQuestion()
            runCurrent()
            val off = turnedOff.sent.lastIndex
            assertEquals("/team/sso/scim_off", turnedOff.sent[off].first.path)
            turnedOff.source.daysDraft = "45"
            turnedOff.source.saveDays()
            runCurrent()
            with(turnedOff) { answer(policyRead(days = 45, scim = scimJson(true, hint = "1031"))) }
            assertEquals(listOf(tokenMissed), notices(turnedOff))
            with(turnedOff) { answer(policyRead(scim = scimJson(false)), index = off) }
            assertEquals("SCIM turned off", emptyList<String>(), notices(turnedOff))

            val scimOff = Harness(this)
            tokenAnsweredAway(scimOff)
            scimOff.source.load()
            runCurrent()
            with(scimOff) { answer(policyRead(scim = scimJson(false))) }
            assertEquals("A kept read with SCIM off", emptyList<String>(), notices(scimOff))

            val ended = Harness(this)
            tokenAnsweredAway(ended)
            ended.source.load()
            runCurrent()
            with(ended) { answer(policyRead(scim = scimJson(true, hint = "1031"), canChange = false, refusal = "This team's plan has ended.")) }
            ended.source.load()
            runCurrent()
            with(ended) { answer(remade) }
            assertEquals("A kept read whose plan ended, which a later read with the plan going doesn't undo", emptyList<String>(), notices(ended))
        }

    @Test
    fun test_a_refused_token_request_shows_its_own_sentence_and_no_notice() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(scim = scimJson(true))) }
            h.source.makeToken()
            h.source.confirmQuestion()
            runCurrent()
            h.source.tabLeft()
            with(h) { answer("""{"code": -1, "reason": "provider_not_saved", "message": "Save your provider's settings first."}""") }
            h.source.show(12, "owner")
            runCurrent()
            with(h) { answer(policyRead(scim = scimJson(true))) }
            assertEquals("Save your provider's settings first.", h.source.errors[TeamSecurityRules.Change.ScimToken.key])
            assertEquals(emptyList<String>(), notices(h))
        }

    @Test
    fun test_a_dialog_made_again_while_a_token_request_was_out_says_one_was_made_only_when_the_hint_changed() =
        runTest {
            // Test_TeamSecurity.kt: the owner sends a token request from SCIM as read (shown is the hint its row showed),
            // and the device turns while it is out. The dialog made again never hears its answer; it reads the tab.
            fun madeAgain(
                before: String,
                shown: String,
                after: String,
            ): Harness {
                val h = Harness(this)
                with(h) { open("owner", policyRead(scim = before)) }
                h.source.makeToken()
                h.source.confirmQuestion()
                runCurrent()
                assertEquals("/team/sso/scim_token", h.sent.last().first.path)
                val saved = h.source.saved()
                assertEquals("Saved state holds the hint the tab showed", shown, saved[TeamSecuritySource.SAVED_TOKEN_BEFORE])
                assertFalse("and never the token", saved.values.any { made in it })
                h.source.dialogGone()
                val again = Harness(this)
                again.source.restore(saved)
                again.source.show(12, "owner")
                runCurrent()
                with(again) { answer(policyRead(scim = after)) }
                return again
            }
            val changed = madeAgain(scimJson(true), "1030", scimJson(true, hint = "1031"))
            assertEquals("Another hint: a new token was made", listOf(tokenMissed), notices(changed))
            assertTrue(heldNowhere(changed, made))
            val first = madeAgain(scimJson(false), "", scimJson(true, hint = "1031"))
            assertEquals("SCIM was off and is on: the first token was made", listOf(tokenMissed), notices(first))
            val same = madeAgain(scimJson(true), "1030", scimJson(true))
            assertEquals("The same hint: nothing was made", emptyList<String>(), notices(same))
            assertNull("and nothing is waited for once a read is kept", same.source.saved()[TeamSecuritySource.SAVED_TOKEN_BEFORE])
            val stillOff = madeAgain(scimJson(false), "", scimJson(false))
            assertEquals("SCIM still off: nothing was made", emptyList<String>(), notices(stillOff))
        }

    /** SCIM as the tab showed it when a token request went out, SCIM as the next read finds it, and whether the notice shows. */
    private data class HintCase(
        val name: String,
        val before: String,
        val after: String,
        val notice: Boolean,
    )

    /** "Make a new token" (or with SCIM off "Make a token") from SCIM as given, answered with answer (null: no answer). */
    private fun TestScope.tokenRequestAnswered(
        h: Harness,
        scim: String,
        answer: String?,
    ) {
        with(h) { open("owner", policyRead(scim = scim)) }
        h.source.makeToken()
        h.source.confirmQuestion()
        runCurrent()
        assertEquals("/team/sso/scim_token", h.sent.last().first.path)
        with(h) { answer(answer) }
    }

    @Test
    fun test_a_token_request_with_no_answer_is_decided_by_the_next_read() =
        runTest {
            val cases =
                listOf(
                    HintCase("another hint", scimJson(true), scimJson(true, hint = "1031"), notice = true),
                    HintCase("the same hint", scimJson(true), scimJson(true), notice = false),
                    HintCase("SCIM was off and is on", scimJson(false), scimJson(true, hint = "1031"), notice = true),
                    HintCase("SCIM still off", scimJson(false), scimJson(false), notice = false),
                )
            for (case in cases) {
                val h = Harness(this)
                tokenRequestAnswered(h, case.before, null)
                assertEquals(case.name, "That didn't work. Please try again.", h.source.errors[TeamSecurityRules.Change.ScimToken.key])
                assertEquals("${case.name}: nothing is said before the read", emptyList<String>(), notices(h))
                h.source.load()
                runCurrent()
                with(h) { answer(policyRead(scim = case.after)) }
                assertEquals(case.name, if (case.notice) listOf(tokenMissed) else emptyList(), notices(h))
            }
        }

    @Test
    fun test_the_hint_remembered_after_no_answer_is_let_go_once_compared() =
        runTest {
            val h = Harness(this)
            tokenRequestAnswered(h, scimJson(true), null)
            h.source.load()
            runCurrent()
            with(h) { answer(policyRead(scim = scimJson(true))) }
            assertNull("Saved state carries nothing once compared", h.source.saved()[TeamSecuritySource.SAVED_TOKEN_BEFORE])
            // Test_TeamSecurity.kt: a token made after that, in another window, is not one this dialog made and missed.
            h.source.load()
            runCurrent()
            with(h) { answer(remade) }
            assertEquals(emptyList<String>(), notices(h))
        }

    @Test
    fun test_a_refused_token_request_remembers_no_hint() =
        runTest {
            val h = Harness(this)
            tokenRequestAnswered(h, scimJson(true), """{"code": -1, "reason": "provider_not_saved", "message": "Save your provider's settings first."}""")
            assertEquals("Save your provider's settings first.", h.source.errors[TeamSecurityRules.Change.ScimToken.key])
            assertNull(h.source.saved()[TeamSecuritySource.SAVED_TOKEN_BEFORE])
            // Test_TeamSecurity.kt: a token made meanwhile in another window, not by this request.
            h.source.load()
            runCurrent()
            with(h) { answer(remade) }
            assertEquals(emptyList<String>(), notices(h))
        }

    @Test
    fun test_the_notice_comes_back_after_each_recreation_and_saved_state_never_holds_the_token() =
        runTest {
            var dialog = Harness(this)
            tokenAnsweredAway(dialog)
            assertEquals(listOf(tokenMissed), notices(dialog))
            for (turn in 1..2) {
                val saved = dialog.source.saved()
                assertEquals("Turn $turn: saved state holds the hint from before the token", "1030", saved[TeamSecuritySource.SAVED_TOKEN_BEFORE])
                assertFalse("Turn $turn: and never the token", saved.values.any { made in it })
                dialog.source.dialogGone()
                val again = Harness(this)
                again.source.restore(saved)
                again.source.show(12, "owner")
                runCurrent()
                with(again) { answer(remade) }
                assertEquals("Turn $turn: the notice comes back", listOf(tokenMissed), notices(again))
                dialog = again
            }
            makeToken(dialog, "made-up-scim-token-1032")
            dialog.source.doneToken()
            assertEquals("A new token shown", emptyList<String>(), notices(dialog))
            assertNull("and saved state stops carrying the hint", dialog.source.saved()[TeamSecuritySource.SAVED_TOKEN_BEFORE])
        }

    @Test
    fun test_an_older_answer_is_never_drawn_over_a_newer_one_for_these_groups() =
        runTest {
            val h = Harness(this)
            with(h) { open("owner", policyRead(joiningOn = true, days = 30)) }
            h.source.load()
            runCurrent()
            val crossing = h.sent.lastIndex
            h.source.switchJoining(false)
            h.source.daysDraft = "45"
            h.source.saveDays()
            runCurrent()
            val joining = h.sent.indexOfFirst { it.first.path == "/team/sso/joining" }
            val days = h.sent.indexOfFirst { it.first.path == "/team/sso/session_days" }
            with(h) { answer(policyRead(joiningOn = true, days = 7), crossing) }
            assertEquals("A read that crossed the changes isn't drawn", 30, h.source.read?.sessions?.days)
            with(h) { answer(policyRead(joiningOn = false, days = 45), days) }
            with(h) { answer(policyRead(joiningOn = false, days = 30), joining) }
            assertEquals("The older change's answer isn't drawn over the newer one's", 45, h.source.read?.sessions?.days)
            assertEquals("Changes that overlapped are followed by one read", "/team/sso", h.sent.last().first.path)
            with(h) { answer(policyRead(joiningOn = false, days = 45)) }
            assertEquals(false, h.source.read?.joining?.on)
        }

    @Test
    fun test_a_read_without_these_keys_or_with_null_leaves_them_out_and_never_says_null() {
        val bare = parsed(read())
        assertTrue(bare.joining == null && bare.requireSso == null && bare.sessions == null && bare.scim == null)
        val nulls = parsed(read(policy = """, "joining": null, "require_sso": null, "session_length": null"""))
        assertTrue(nulls.joining == null && nulls.requireSso == null && nulls.sessions == null)
        val odd =
            parsed(
                read(
                    scim = """{"on": "yes"}""",
                    policy = """, "joining": {"seat_limit": 10}, "require_sso": {"on": 1}, "session_length": {"days": 1.5}""",
                ),
            )
        assertNull("A missing switch draws nothing rather than a guess", odd.joining)
        assertTrue(odd.requireSso == null && odd.sessions == null && odd.scim == null)
        assertNull(parsed(read(policy = """, "session_length": {"days": 0}""")).sessions)
        assertNull("A missing days isn't no limit", parsed(read(policy = """, "session_length": {"min_days": 1}""")).sessions)
        val sparse =
            parsed(
                read(
                    scim = """{"on": true}""",
                    policy = """, "joining": {"join_on_sign_in": true, "seat_limit": null},
                    "require_sso": {"on": true, "reasons": null, "covered": null}, "session_length": {"days": null, "min_days": null}""",
                ),
            )
        val joining = requireNotNull(sparse.joining)
        val require = requireNotNull(sparse.requireSso)
        val sessions = requireNotNull(sparse.sessions)
        val scim = requireNotNull(sparse.scim)
        assertNull(sessions.days)
        assertFalse("No range, no field", sessions.canChange)
        val lines =
            TeamSecurityPolicy.joiningView(joining, true, null, "Harbor").lines +
                TeamSecurityPolicy.requireView(require, true, null, fmt()).lines +
                TeamSecurityPolicy.sessionLine(sessions.days) +
                TeamSecurityPolicy.scimLines(scim, now, fmt()) + listOfNotNull(TeamSecurityPolicy.scimPeople(scim))
        val said = lines.map(::say)
        assertEquals(listOf("Teammates stay signed in until they sign out.", "On.", "Not used yet."), said)
        assertTrue(said.none { "null" in it })
    }

    @Test
    fun test_scim_on_without_its_tokens_date_or_hint_says_only_on_and_with_both_says_the_whole_line() {
        fun lines(text: String) = TeamSecurityPolicy.scimLines(requireNotNull(TeamSecurityPolicy.scim(json(text))), now, fmt()).map(::say)
        val date = "\"token_date\": \"2026-12-05T18:04:11Z\""
        assertEquals(listOf("On.", "Not used yet."), lines("""{"on": true}"""))
        assertEquals("A date without a hint", "On.", lines("""{"on": true, $date, "token_hint": ""}""")[0])
        assertEquals("A hint without a date", "On.", lines("""{"on": true, "token_hint": "1030"}""")[0])
        val by = "\"token_by\": {\"user_id\": 13, \"username\": \"maya\"}"
        assertEquals(
            listOf("On. Token made Dec 5 by maya, ends in 1030.", "Last used 3 minutes ago."),
            lines("""{"on": true, $date, "token_hint": "1030", $by, "last_request_date": "2026-12-11T14:57:00Z"}"""),
        )
        assertEquals("On. Token made Dec 5, ends in 1030.", lines("""{"on": true, $date, "token_hint": "1030"}""")[0])
        assertEquals(listOf("Off."), lines("""{"on": false}"""))
    }

    @Test
    fun test_each_scim_help_has_the_base_url_to_paste_and_stays_open_with_an_openid_connect_provider() =
        runTest {
            val text = policyRead(scim = scimJson(false))
            val h = Harness(this)
            with(h) { open("owner", text) }
            TeamSecurityPolicy.SCIM_HELP.forEach { name ->
                val help = requireNotNull(TeamSecurityPolicy.scimHelp(name))
                assertEquals(listOf("base_url"), help.fields.map { it.second })
                assertEquals(base, TeamSecurityPolicy.scimHelpValue(h.source.read, help.fields.single().second))
                val email = help.metadata.map(::say).any { "userName must be their work email" in it }
                assertTrue("$name says the identifier is the work email", email)
            }
            assertNull("A SCIM help has no SAML detail", TeamSecurityPolicy.scimHelpValue(h.source.read, "acs_url"))
            h.source.openHelp("scim_okta")
            assertEquals("scim_okta", h.source.help)
            h.source.load()
            runCurrent()
            with(h) { answer(text) }
            assertEquals("A read keeps the SCIM help open with an OpenID Connect provider", "scim_okta", h.source.help)
            val manager = Harness(this)
            with(manager) { open("manager", read(provider = oidc(true), canChange = false)) }
            manager.source.openHelp("scim_okta")
            assertNull("A manager has no SCIM help", manager.source.help)
        }

    @Test
    fun test_the_tokens_clip_holds_it_exactly_and_is_marked_sensitive() {
        mockkStatic(ClipData::class)
        mockkConstructor(PersistableBundle::class)
        try {
            val description = mockk<ClipDescription>(relaxed = true)
            val clip = mockk<ClipData>()
            every { clip.description } returns description
            val texts = mutableListOf<CharSequence>()
            every { ClipData.newPlainText(any(), capture(texts)) } returns clip
            every { anyConstructed<PersistableBundle>().putBoolean(any(), any()) } just Runs
            TeamClipboard.sensitive("Your SCIM token", made, sdk = 33)
            assertEquals("The clip holds the token exactly", listOf<CharSequence>(made), texts)
            verify { anyConstructed<PersistableBundle>().putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
            verify { description.extras = any() }
        } finally {
            unmockkConstructor(PersistableBundle::class)
            unmockkStatic(ClipData::class)
        }
    }
}

private typealias DaysChoiceRefused = TeamSecurityPolicy.DaysChoice.Refused

private fun say(refused: DaysChoiceRefused): String = TeamStringsXml.sentence(refused.sentence)
