"""A team's single sign-on domains as its Security tab reads and changes them, /team/sso (apps/team/sso_views.py,
apps/team/sso_domains.py), and the daily check of their DNS records (apps/team/tasks.py RecheckTeamDomains), with every
DNS lookup answered by a stand in for the resolver, so no test reaches the network.

Ways this can fail, listed before the code (the single sign-on design's section 2 and its S1, and the brief):
- a Premium Team owner, or the owner of a team whose plan has ended, adds, verifies or removes a domain by calling the
  endpoint, or anything is stored or looked up for them;
- a manager or a member changes domains; a member reads them; someone on another team reads or changes this team's;
- a public mail domain, newsblur.com or a name below it, an IP address, a name without a dot, a name with a path or an
  at sign, or a 21st domain is accepted;
- ACME.com., " acme.com " and acme.com become three rows instead of one; a name with non ASCII letters is stored
  unencoded;
- a record at the apex instead of _newsblur., a value with another team's token, or a value that holds the right one
  inside a longer string verifies;
- a DNS timeout verifies, raises, or is given longer than the lifetime; a lookup is made twice within 10 seconds;
- two teams both end up verified on one domain, or the second sees an error instead of the sentence;
- the daily check emails every day instead of once, unverifies before 7 days or keeps the verification after, lets one
  domain's broken check stop the rest, looks up or emails about a Premium Team's or an ended team's domain, or leaves
  failing_since set once the record is back;
- removing a domain leaves it verified, so another team can't verify it."""

import datetime
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.core import mail
from django.db import connection
from django.test import TestCase
from dns.exception import Timeout
from dns.resolver import NXDOMAIN, NoAnswer

from apps.team import sso_domains
from apps.team.billing import start_comp_team
from apps.team.models import Team, TeamActivity, TeamDomain, TeamMember
from apps.team.tests import TeamClientMixin

# apps/team/test_team_sso_domains.py: the block of ids these tests give accounts and teams, which nobody else's tests
# use.
SSO_TEST_IDS = (
    ("auth_user", 966000),
    ("team_team", 966000),
    ("team_teamdomain", 966000),
)


class SSODomainsMixin(TeamClientMixin):
    """apps/team/test_team_sso_domains.py: Harbor Dispatch on Premium Team Enterprise with its owner, a manager and a
    member; Bayport Courier, another Enterprise team; and Tidewater, a team on Premium Team. DNS answers come from
    self.records, by name: a list of TXT strings, or an exception to raise."""

    def setUp(self):
        # apps/team/test_team_sso_domains.py: a sequence keeps its place through a test's rollback, so it goes back to
        # where it was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in SSO_TEST_IDS:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        super().setUp()
        self.records = {}
        self.first_answers = {}
        self.lookups = []
        self.patch(sso_domains, "Resolver", new=self.stand_in_resolver())
        from apps.team.tasks import EmailTeamDomainProblem

        self.patch(
            EmailTeamDomainProblem, "delay", side_effect=lambda **kwargs: EmailTeamDomainProblem(**kwargs)
        )
        self.owner = self.person("ssoowner")
        self.team = self.enterprise_team(self.owner, "Harbor Dispatch")
        self.manager = self.person("ssomanager")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.member = self.person("ssomember")
        self.add_member(self.team, self.member)
        self.other_owner = self.person("ssoother")
        self.other_team = self.enterprise_team(self.other_owner, "Bayport Courier")
        self.plain_owner = self.person("ssoplain")
        self.plain_team = self.create_team(self.plain_owner, "Tidewater")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def stand_in_resolver(self):
        """dns.resolver.Resolver as apps/team/sso_domains.py uses it, answering from self.records and noting each
        lookup's name, type and the lifetime it was given."""
        test = self

        class StandInResolver:
            def __init__(self, *args, **kwargs):
                self.lifetime = None
                self.timeout = None

            def resolve(self, qname, rdtype="A", lifetime=None, **kwargs):
                name = str(qname).rstrip(".")
                test.lookups.append((name, rdtype, lifetime if lifetime is not None else self.lifetime))
                # apps/team/test_team_sso_domains.py: self.records holds TXT records alone. An answer waiting in
                # self.first_answers for the name is given once, before self.records answers.
                waiting = test.first_answers.get(name)
                if rdtype != "TXT":
                    answer = NoAnswer()
                elif waiting:
                    answer = waiting.pop(0)
                else:
                    answer = test.records.get(name, NXDOMAIN())
                if isinstance(answer, BaseException):
                    raise answer
                return [SimpleNamespace(strings=(value.encode("ascii"),)) for value in answer]

        return StandInResolver

    def person(self, username):
        return User.objects.create_user(
            username=username, password="password", email="%s@example.com" % username
        )

    def enterprise_team(self, owner, name):
        team, reason = start_comp_team(owner, name, Team.PLAN_TEAM_ENTERPRISE)
        self.assertIsNone(reason)
        return team

    def add(self, user, domain, team=None):
        return self.post(user, "sso/domains/add", team_id=(team or self.team).pk, domain=domain)

    def verify(self, user, domain_id, team=None):
        return self.post(user, "sso/domains/verify", team_id=(team or self.team).pk, domain_id=domain_id)

    def remove(self, user, domain_id, team=None):
        return self.post(user, "sso/domains/remove", team_id=(team or self.team).pk, domain_id=domain_id)

    def read(self, user, team=None):
        return self.get(user, "sso", team_id=(team or self.team).pk)

    def added(self, domain, team=None, owner=None):
        """The row of a domain the team's owner added through the endpoint."""
        answer = self.add(owner or self.owner, domain, team=team)
        self.assertEqual(answer["code"], 1, answer)
        return TeamDomain.objects.get(pk=answer["domain_id"])

    def put_record(self, row, *values):
        self.records["_newsblur.%s" % row.domain] = list(values or [row.record_value])

    def look_again_later(self, row):
        """As if the last look at the domain was 11 seconds ago."""
        TeamDomain.objects.filter(pk=row.pk).update(
            last_checked_date=datetime.datetime.now() - datetime.timedelta(seconds=11)
        )

    def assert_refused(self, answer, reason):
        self.assertEqual(answer["code"], -1, answer)
        self.assertEqual(answer["reason"], reason, answer)
        self.assertTrue(answer["message"], answer)

    def actions(self, team=None):
        return list(
            TeamActivity.objects.filter(team=team or self.team, action__startswith="domain_")
            .order_by("pk")
            .values_list("action", flat=True)
        )


class Test_TeamSSOEnterpriseGate(SSODomainsMixin, TestCase):
    def test_a_premium_team_owner_adds_verifies_and_removes_nothing_by_calling_the_endpoints(self):
        row = TeamDomain.objects.create(team=self.plain_team, domain="tidewater.example", token="t" * 32)
        self.put_record(row)

        refused = self.add(self.plain_owner, "tidewater.org", team=self.plain_team)
        self.assert_refused(refused, "enterprise_only")
        self.assertEqual(refused["message"], "Single sign-on is part of Premium Team Enterprise.")
        self.assert_refused(self.verify(self.plain_owner, row.pk, team=self.plain_team), "enterprise_only")
        self.assert_refused(self.remove(self.plain_owner, row.pk, team=self.plain_team), "enterprise_only")

        self.assertEqual(
            list(TeamDomain.objects.filter(team=self.plain_team).values_list("domain", flat=True)),
            ["tidewater.example"],
        )
        self.assertIsNone(TeamDomain.objects.get(pk=row.pk).verified_date)
        self.assertEqual(self.lookups, [])
        self.assertEqual(self.actions(self.plain_team), [])
        # apps/team/test_team_sso_domains.py: the read still answers, with the refusal, so the tab can say why.
        listing = self.read(self.plain_owner, team=self.plain_team)
        self.assertEqual(listing["code"], 1)
        self.assertEqual(listing["enterprise_refusal"]["reason"], "enterprise_only")
        self.assertFalse(listing["can_change"])

    def test_a_team_whose_plan_ended_adds_verifies_and_removes_nothing(self):
        row = self.added("harbor.example")
        self.put_record(row)
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)

        self.assert_refused(self.add(self.owner, "dispatch.example"), "enterprise_only")
        self.assert_refused(self.verify(self.owner, row.pk), "enterprise_only")
        self.assert_refused(self.remove(self.owner, row.pk), "enterprise_only")

        self.assertEqual(
            list(TeamDomain.objects.filter(team=self.team).values_list("domain", flat=True)),
            ["harbor.example"],
        )
        self.assertIsNone(TeamDomain.objects.get(pk=row.pk).verified_date)
        self.assertEqual(self.lookups, [])
        self.assertEqual(self.actions(), ["domain_added"])


class Test_TeamSSODomainRoles(SSODomainsMixin, TestCase):
    def test_only_the_owner_changes_domains_and_a_manager_reads_them_without_the_records_value(self):
        row = self.added("harbor.example")
        self.put_record(row)

        for user in (self.manager, self.member):
            self.assert_refused(self.add(user, "dispatch.example"), "not_allowed")
            self.assert_refused(self.verify(user, row.pk), "not_allowed")
            self.assert_refused(self.remove(user, row.pk), "not_allowed")
        self.assert_refused(self.read(self.member), "not_allowed")
        self.assertEqual(
            list(TeamDomain.objects.filter(team=self.team).values_list("domain", flat=True)),
            ["harbor.example"],
        )
        self.assertEqual(self.lookups, [])

        manager_view = self.read(self.manager)
        self.assertFalse(manager_view["can_change"])
        self.assertEqual(manager_view["domains"][0]["record_name"], "_newsblur.harbor.example")
        self.assertIsNone(manager_view["domains"][0]["record_value"])
        owner_view = self.read(self.owner)
        self.assertTrue(owner_view["can_change"])
        self.assertEqual(owner_view["domains"][0]["record_value"], row.record_value)

    def test_someone_on_another_team_neither_reads_nor_changes_this_teams_domains(self):
        row = self.added("harbor.example")
        self.put_record(row)

        self.assert_refused(self.read(self.other_owner), "not_found")
        self.assert_refused(self.add(self.other_owner, "dispatch.example"), "not_found")
        self.assert_refused(self.verify(self.other_owner, row.pk), "not_found")
        # apps/team/test_team_sso_domains.py: through their own team, this team's domain is one that isn't there.
        self.assert_refused(self.verify(self.other_owner, row.pk, team=self.other_team), "domain_not_found")
        self.assert_refused(self.remove(self.other_owner, row.pk, team=self.other_team), "domain_not_found")

        self.assertTrue(TeamDomain.objects.filter(pk=row.pk, verified_date__isnull=True).exists())
        self.assertFalse(TeamDomain.objects.filter(team=self.other_team).exists())
        self.assertEqual(self.lookups, [])


class Test_TeamSSODomainNames(SSODomainsMixin, TestCase):
    def test_a_domain_no_team_may_own_is_refused_and_nothing_is_stored(self):
        refusals = {
            "gmail.com": "public_domain",
            "Hotmail.co.uk": "public_domain",
            "newsblur.com": "newsblur_domain",
            "newsletters.newsblur.com": "newsblur_domain",
            "93.184.216.34": "invalid_domain",
            "[2001:db8::1]": "invalid_domain",
            "intranet": "invalid_domain",
            "acme..com": "invalid_domain",
            "acme_corp.com": "invalid_domain",
            # apps/team/test_team_sso_domains.py: every label a valid length, 259 characters in all.
            "%s.com" % ".".join(["a" * 63] * 4): "invalid_domain",
            "https://acme.com/login": "domain_has_path",
            "acme.com/team": "domain_has_path",
            "maya@acme.com": "domain_has_at",
            "maya@gmail.com": "public_domain",
        }
        for domain, reason in refusals.items():
            self.assert_refused(self.add(self.owner, domain), reason)
        self.assertFalse(TeamDomain.objects.filter(team=self.team).exists())
        # apps/team/test_team_sso_domains.py: a pasted address is answered with the domain to type instead.
        self.assertIn("acme.com", self.add(self.owner, "https://acme.com/login")["message"])
        self.assertIn("acme.com", self.add(self.owner, "maya@acme.com")["message"])

    def test_one_domain_written_three_ways_is_one_row_and_a_non_ascii_name_is_stored_encoded(self):
        self.added("ACME.com.")
        self.assert_refused(self.add(self.owner, " acme.com "), "domain_listed")
        self.assert_refused(self.add(self.owner, "acme.com"), "domain_listed")
        self.assertEqual(
            list(TeamDomain.objects.filter(team=self.team).values_list("domain", flat=True)), ["acme.com"]
        )

        row = self.added("Bücher.de")
        self.assertEqual(row.domain, "xn--bcher-kva.de")
        self.assertEqual(row.record_name, "_newsblur.xn--bcher-kva.de")
        listed = [domain for domain in self.read(self.owner)["domains"] if domain["domain_id"] == row.pk][0]
        self.assertEqual(listed["name"], "bücher.de")

    def test_a_team_adds_twenty_domains_at_most(self):
        for number in range(TeamDomain.DOMAINS_PER_TEAM):
            self.added("site%s.example" % number)
        self.assert_refused(self.add(self.owner, "one-more.example"), "too_many_domains")
        self.assertEqual(TeamDomain.objects.filter(team=self.team).count(), TeamDomain.DOMAINS_PER_TEAM)


class Test_TeamSSODomainVerify(SSODomainsMixin, TestCase):
    def test_only_its_own_name_holding_exactly_its_value_verifies_a_domain(self):
        row = self.added("acme.com")
        others = self.added("acme.com", team=self.other_team, owner=self.other_owner)

        self.records["acme.com"] = [row.record_value]
        self.assert_refused(self.verify(self.owner, row.pk), "record_not_found")
        for value in (others.record_value, "x%sx" % row.record_value, "%s extra" % row.record_value):
            self.look_again_later(row)
            self.put_record(row, value)
            self.assert_refused(self.verify(self.owner, row.pk), "record_mismatch")
            self.assertIsNone(TeamDomain.objects.get(pk=row.pk).verified_date)

        self.look_again_later(row)
        self.put_record(row, "v=spf1 -all", row.record_value)
        answer = self.verify(self.owner, row.pk)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(answer["domains"][0]["state"], "verified")
        self.assertEqual(self.actions(), ["domain_added", "domain_verified"])

    def test_a_dns_timeout_or_no_answer_is_a_record_not_found_yet_within_the_lifetime(self):
        row = self.added("acme.com")
        for failure in (Timeout(), NoAnswer(), NXDOMAIN()):
            self.look_again_later(row)
            self.records[row.record_name] = failure
            refused = self.verify(self.owner, row.pk)
            self.assert_refused(refused, "record_not_found")
        self.assertIsNone(TeamDomain.objects.get(pk=row.pk).verified_date)
        self.assertEqual(len(self.lookups), 3)
        for _, _, lifetime in self.lookups:
            self.assertIsNotNone(lifetime)
            self.assertLessEqual(lifetime, 5)

    def test_a_domain_is_looked_up_once_in_ten_seconds(self):
        row = self.added("acme.com")
        self.assert_refused(self.verify(self.owner, row.pk), "record_not_found")
        refused = self.verify(self.owner, row.pk)
        self.assert_refused(refused, "verify_too_soon")
        self.assertTrue(refused["retry_date"])
        self.assertEqual(len(self.lookups), 1)

        self.look_again_later(row)
        self.put_record(row)
        self.assertEqual(self.verify(self.owner, row.pk)["code"], 1)
        self.assertEqual(len(self.lookups), 2)

    def test_the_first_team_to_verify_a_domain_holds_it_and_the_second_is_told(self):
        ours = self.added("acme.com")
        theirs = self.added("acme.com", team=self.other_team, owner=self.other_owner)
        self.put_record(ours, ours.record_value, theirs.record_value)
        self.assertEqual(self.verify(self.other_owner, theirs.pk, team=self.other_team)["code"], 1)

        # apps/team/test_team_sso_domains.py: our record matches, so only team_domain_one_verified stops the save.
        refused = self.verify(self.owner, ours.pk)
        self.assert_refused(refused, "domain_taken")
        self.assertEqual(refused["message"], "Another team has verified acme.com.")
        self.assertEqual(TeamDomain.objects.filter(domain="acme.com", verified_date__isnull=False).count(), 1)
        self.assertIsNone(TeamDomain.objects.get(pk=ours.pk).verified_date)
        self.assertEqual(self.actions(), ["domain_added"])

    def test_a_domain_its_team_removed_can_be_verified_by_another_team(self):
        ours = self.added("acme.com")
        theirs = self.added("acme.com", team=self.other_team, owner=self.other_owner)
        self.put_record(ours, ours.record_value, theirs.record_value)
        self.assertEqual(self.verify(self.other_owner, theirs.pk, team=self.other_team)["code"], 1)

        answer = self.remove(self.other_owner, theirs.pk, team=self.other_team)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(answer["domains"], [])
        removed = TeamActivity.objects.get(team=self.other_team, action="domain_removed")
        self.assertTrue(removed.details["was_verified"])

        self.assertEqual(self.verify(self.owner, ours.pk)["code"], 1)
        self.assertIsNotNone(TeamDomain.objects.get(pk=ours.pk).verified_date)


class Test_TeamSSODomainDailyCheck(SSODomainsMixin, TestCase):
    def run_daily_check(self):
        """apps/team/test_team_sso_domains.py: RecheckTeamDomains in place, then what it queued for after its commits,
        as a worker's commits would run them."""
        from apps.team.tasks import RecheckTeamDomains

        queued = len(connection.run_on_commit)
        RecheckTeamDomains()
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()

    def verified(self, domain, team=None, failing_for=None, with_record=True):
        row = TeamDomain.objects.create(
            team=team or self.team,
            domain=domain,
            token="token-%s" % domain.replace(".", "-"),
            verified_date=datetime.datetime.now() - datetime.timedelta(days=30),
            failing_since=failing_for and datetime.datetime.now() - failing_for,
        )
        if with_record:
            self.put_record(row)
        return row

    def test_a_missing_record_emails_the_owner_once_and_unverifies_only_after_seven_days(self):
        row = self.verified("acme.com", with_record=False)

        self.run_daily_check()
        self.run_daily_check()
        row.refresh_from_db()
        self.assertIsNotNone(row.failing_since)
        self.assertIsNotNone(row.verified_date)
        self.assertEqual([message.to for message in mail.outbox], [["ssoowner <ssoowner@example.com>"]])
        self.assertEqual(mail.outbox[0].subject, "acme.com stopped verifying")
        self.assertEqual(self.actions(), ["domain_failing"])

        TeamDomain.objects.filter(pk=row.pk).update(
            failing_since=datetime.datetime.now() - TeamDomain.LOSE_AFTER + datetime.timedelta(hours=1)
        )
        self.run_daily_check()
        self.assertIsNotNone(TeamDomain.objects.get(pk=row.pk).verified_date)
        self.assertEqual(len(mail.outbox), 1)

        TeamDomain.objects.filter(pk=row.pk).update(
            failing_since=datetime.datetime.now() - TeamDomain.LOSE_AFTER - datetime.timedelta(hours=1)
        )
        self.run_daily_check()
        self.run_daily_check()
        row.refresh_from_db()
        self.assertIsNone(row.verified_date)
        self.assertEqual(self.read(self.owner)["domains"][0]["state"], "lost")
        self.assertEqual(
            [message.subject for message in mail.outbox],
            ["acme.com stopped verifying", "acme.com is no longer verified"],
        )
        self.assertEqual(self.actions(), ["domain_failing", "domain_unverified"])

    def test_a_record_found_again_clears_the_failing_domain(self):
        row = self.verified("acme.com", failing_for=datetime.timedelta(days=2))
        self.run_daily_check()
        row.refresh_from_db()
        self.assertIsNone(row.failing_since)
        self.assertIsNotNone(row.verified_date)
        self.assertEqual(self.actions(), ["domain_verified"])
        self.assertEqual(mail.outbox, [])

    def test_one_domain_whose_check_breaks_never_stops_the_others(self):
        broken = self.verified("broken.example", with_record=False)
        self.records[broken.record_name] = RuntimeError("resolver broke")
        timing_out = self.verified("slow.example", with_record=False)
        self.records[timing_out.record_name] = Timeout()
        coming_back = self.verified("back.example", failing_for=datetime.timedelta(days=1))

        self.run_daily_check()
        self.assertIsNone(TeamDomain.objects.get(pk=broken.pk).last_checked_date)
        self.assertIsNotNone(TeamDomain.objects.get(pk=timing_out.pk).failing_since)
        self.assertIsNone(TeamDomain.objects.get(pk=coming_back.pk).failing_since)
        # apps/team/test_team_sso_domains.py: the domain that times out is asked twice before it counts as a miss.
        self.assertEqual(len(self.lookups), 4)

    def test_a_lookup_that_times_out_once_is_asked_again_and_a_record_found_then_changes_nothing(self):
        row = self.verified("acme.com")
        self.first_answers[row.record_name] = [Timeout()]

        self.run_daily_check()
        row.refresh_from_db()
        self.assertIsNone(row.failing_since)
        self.assertIsNotNone(row.verified_date)
        self.assertEqual(self.actions(), [])
        self.assertEqual(mail.outbox, [])
        self.assertEqual(len(self.lookups), 2)

    def test_a_domain_whose_dns_never_answers_is_a_miss_after_two_lookups(self):
        row = self.verified("acme.com", with_record=False)
        self.records[row.record_name] = Timeout()

        self.run_daily_check()
        row.refresh_from_db()
        self.assertIsNotNone(row.failing_since)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.actions(), ["domain_failing"])
        self.assertEqual(len(self.lookups), 2)

    def test_dns_saying_there_is_no_such_name_or_no_txt_is_a_miss_after_one_lookup(self):
        gone = self.verified("acme.com", with_record=False)
        self.records[gone.record_name] = NXDOMAIN()
        empty = self.verified("harbor.example", with_record=False)
        self.records[empty.record_name] = NoAnswer()

        self.run_daily_check()
        for row in (gone, empty):
            row.refresh_from_db()
            self.assertIsNotNone(row.failing_since)
        self.assertEqual(len(self.lookups), 2)

    def test_only_domains_of_active_enterprise_teams_are_looked_up_or_emailed_about(self):
        plain = self.verified("tidewater.example", team=self.plain_team, with_record=False)
        ended = self.verified("bayport.example", team=self.other_team, with_record=False)
        Team.objects.filter(pk=self.other_team.pk).update(status=Team.STATUS_INACTIVE)
        ours = self.verified("harbor.example")

        self.run_daily_check()
        self.assertEqual([lookup[0] for lookup in self.lookups], ["_newsblur.harbor.example"])
        for row in (plain, ended):
            row.refresh_from_db()
            self.assertIsNone(row.failing_since)
            self.assertIsNone(row.last_checked_date)
        self.assertIsNotNone(TeamDomain.objects.get(pk=ours.pk).last_checked_date)
        self.assertEqual(mail.outbox, [])
