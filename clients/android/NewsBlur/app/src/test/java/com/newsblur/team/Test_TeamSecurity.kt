package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.team.TeamSecurityRules.Copy
import com.newsblur.team.TeamSecurityRules.FileRead
import com.newsblur.team.TeamSecurityRules.Line
import com.newsblur.team.TeamSecurityRules.SamlForm
import com.newsblur.team.TeamSecurityRules.SamlSave
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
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
    ) = """{"code": 1, "team_id": 12, "plan": "$plan", "enterprise_refusal": ${refusal?.let {
        """{"reason": "enterprise_only", "message": "$it"}"""
    } ?: "null"}, "can_change": $canChange, "domains": [${domains.joinToString(",")}], "domains_limit": $limit,
        "client_secrets_available": true, "provider": $provider, "scim": $scim}"""

    private fun parsed(text: String) = requireNotNull(TeamSecurityRules.read(json(text)))

    // ===== The source, with a dialog that answers each request when the test says =====

    private class Field : TeamSecretText {
        override var text = ""
    }

    private inner class Harness(
        scope: TestScope,
    ) {
        val sent = mutableListOf<Pair<TeamRequests.Request, CompletableDeferred<TeamApi.Answer>>>()
        var clock = now
        val copied = mutableListOf<String>()
        val opened = mutableListOf<String>()
        val field = Field()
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

                override fun openBrowser(url: String): Boolean = opened.add(url)

                override fun pickFile() {}

                override fun openBilling() {}
            }
        // Test_TeamSecurity.kt: the source runs in the test's background scope, on its clock, so a request a test leaves
        // unanswered ends with the test.
        val source = TeamSecuritySource(scope.backgroundScope, host, TeamSecretInput().apply { field = this@Harness.field }, memory)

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
    fun test_only_the_owner_and_managers_get_the_tab_and_only_a_shown_tab_asks() =
        runTest {
            assertTrue(TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "owner")))
            assertTrue(TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "manager")))
            assertFalse("A member has no Security tab", TeamDialogRules.tabShown("SECURITY", TeamPayload(role = "member")))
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
    fun test_premium_team_shows_the_card_with_the_switch_for_the_owner_alone_and_nothing_works() =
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
            val manager = TeamSecurityRules.mode(parsed(text), "manager")
            assertTrue(manager.card)
            assertFalse("Only the owner gets the switch", manager.switchPlan)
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
}
