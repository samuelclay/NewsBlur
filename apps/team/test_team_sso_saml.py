"""A team's SAML 2.0 provider (apps/team/sso_saml.py): saved from its metadata (pasted, uploaded or at an address) or
from its details typed by hand (/team/sso/saml, apps/team/sso_views.py and sso_connection.py), NewsBlur's metadata for
it (/sso/saml/<public_id>/metadata), a sign in or the owner's test through it (/sso/start, the ACS at
/sso/saml/<public_id>/acs, /sso/finish in apps/team/sso_signin.py), the person a response names handed to the rules
every sign in meets (apps/team/sso_people.py), and the daily check of its metadata address (apps/team/tasks.py
RefreshTeamSSOMetadata). The provider is the test's own: key pairs and certificates made here at run time, responses
signed and encrypted by the image's xmlsec1 through pysaml2, and the metadata address answered by the transport
apps/team/test_team_sso_oidc.py stands in for, so no test reaches the network.

Ways this can fail, listed before the code (the brief's three lists, the worst first):
- a posted document becomes a signed in person when nothing in it was signed by a certificate saved for the team, when
  what is read isn't what was signed (an assertion moved beside, inside or out of a signed one, a signature moved, an
  ID twice, two assertions, a comment that shortens the NameID), or when it was signed for another audience,
  recipient, destination or issuer, outside its times, for another sign in, or already used once;
- an encrypted assertion nobody here can open, or a response pysaml2 checked that holds no assertion, is taken as
  someone; an encrypted assertion sits beside a plain one;
- the ACS signs someone in, sets a cookie, or its key finishes in another browser than the one that started; a
  RelayState works twice or for another connection; a response that answers no sign in kept for it (the provider's
  app launcher) is read, checked, kept, logged or finished anywhere instead of only starting a sign in of the browser
  that follows it; a launcher sign in changes the account a browser is signed in to without asking; a provider that
  never hands the RelayState back goes round more than LAUNCHER_STARTS times, or the guard against it refuses one of
  those laps (a tile pressed in two tabs, or again after giving up at the provider), a start by hand, a second
  browser or a launcher pressed again after its sign in finished;
- a person from SAML reaches an account, a seat or a team by a way OpenID Connect's doesn't: an email on a domain the
  team hasn't verified makes an account, a team that may not use single sign-on signs anyone in;
- the owner's metadata or address harms: a DTD or entity is expanded, a document past 1 MB is read, an address that
  isn't public is fetched or a redirect followed, an expired or unreadable certificate, an http sign in address or
  NewsBlur's own metadata is saved; anyone but an Enterprise team's owner saves;
- the provider's key rotation breaks sign in, or a failing daily check wipes the last good certificates or another
  provider's metadata replaces the saved one;
- a response, assertion, NameID, email or key is logged, a temporary file is left, or xmlsec1 keeps running; an
  account that doesn't use SAML imports pysaml2."""

import base64
import datetime
import gc
import hashlib
import itertools
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from apps.api import social_auth
from apps.profile.session_index import end_sessions, list_key, session_server
from apps.team import sso_oidc, sso_saml, sso_signin
from apps.team.models import TeamActivity, TeamIdentity, TeamMember, TeamSSOConnection
from apps.team.test_team_sso_oidc import FakeResponse, sso_settings
from apps.team.test_team_sso_people import SSOPeopleMixin

# apps/team/test_team_sso_saml.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
SSO_SAML_TEST_IDS = (
    ("auth_user", 970000),
    ("team_team", 970000),
    ("team_teamssoconnection", 970000),
    ("team_teamdomain", 970000),
    ("team_teamidentity", 970000),
)
FIRST_ID = 970000
LAST_ID = 970499

IDP_ENTITY_ID = "https://idp.harbor.example/saml/metadata"
IDP_SSO_URL = "https://idp.harbor.example/saml/sso"
METADATA_URL = "https://idp.harbor.example/saml/metadata"
EMAIL = "maya@harbor.example"
BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
ASSERTION_NODE = "urn:oasis:names:tc:SAML:2.0:assertion:Assertion"
RESPONSE_NODE = "urn:oasis:names:tc:SAML:2.0:protocol:Response"
AES256 = "http://www.w3.org/2001/04/xmlenc#aes256-cbc"

SIGNATURE = (
    '<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#"><ds:SignedInfo>'
    '<ds:CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>'
    '<ds:SignatureMethod Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"/>'
    '<ds:Reference URI="#{id}"><ds:Transforms>'
    '<ds:Transform Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature"/>'
    '<ds:Transform Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/></ds:Transforms>'
    '<ds:DigestMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/><ds:DigestValue/></ds:Reference>'
    "</ds:SignedInfo><ds:SignatureValue/><ds:KeyInfo><ds:X509Data><ds:X509Certificate>{certificate}"
    "</ds:X509Certificate></ds:X509Data></ds:KeyInfo></ds:Signature>"
)
ASSERTION = (
    '<saml:Assertion xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="{id}" Version="2.0" '
    'IssueInstant="{issued}"><saml:Issuer>{issuer}</saml:Issuer>{signature}<saml:Subject>{name_id}{confirmation}'
    "</saml:Subject>{conditions}{advice}{statement}{attributes}</saml:Assertion>"
)
STATEMENT = (
    '<saml:AuthnStatement AuthnInstant="{issued}" SessionIndex="{id}"><saml:AuthnContext>'
    "<saml:AuthnContextClassRef>urn:oasis:names:tc:SAML:2.0:ac:classes:PasswordProtectedTransport"
    "</saml:AuthnContextClassRef></saml:AuthnContext></saml:AuthnStatement>"
)
RESPONSE = (
    '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
    'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="{id}" Version="2.0" IssueInstant="{issued}"{said}>'
    "<saml:Issuer>{issuer}</saml:Issuer>{signature}{extensions}"
    '<samlp:Status><samlp:StatusCode Value="{status}"/></samlp:Status>{body}</samlp:Response>'
)


def stamp(seconds=0):
    """A SAML time seconds from now."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + seconds))


_SAML_RSA_KEYS = {}


def key_pair(folder, name, days=365, started_days_ago=1):
    """apps/team/test_team_sso_saml.py: an RSA key (cached per name across test classes) and a certificate for it,
    valid from started_days_ago days ago for days days, as PEM in memory and as files in folder for xmlsec1.
    """
    key = _SAML_RSA_KEYS.get(name)
    if key is None:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _SAML_RSA_KEYS[name] = key
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "%s.harbor.example" % name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=started_days_ago))
        .not_valid_after(now - datetime.timedelta(days=started_days_ago) + datetime.timedelta(days=days))
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("ascii")
    certificate_pem = certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")
    key_file = os.path.join(folder, "%s-key.pem" % name)
    certificate_file = os.path.join(folder, "%s-cert.pem" % name)
    with open(key_file, "w") as written:
        written.write(key_pem)
    with open(certificate_file, "w") as written:
        written.write(certificate_pem)
    return SimpleNamespace(
        key_pem=key_pem,
        certificate_pem=certificate_pem,
        body="".join(certificate_pem.strip().splitlines()[1:-1]),
        key_file=key_file,
        certificate_file=certificate_file,
        ends=certificate.not_valid_after_utc,
    )


def signed(xml, node, signer, node_id):
    """xml with its empty signature for node_id filled in by xmlsec1 with signer's key, as a provider signs."""
    from saml2.sigver import CryptoBackendXmlSec1, get_xmlsec_binary

    crypto = CryptoBackendXmlSec1(get_xmlsec_binary())
    return (
        crypto.sign_statement(xml, node, signer.key_file, node_id)
        .replace('<?xml version="1.0"?>', "")
        .strip()
    )


def encrypted(response_xml, certificate_file):
    """response_xml with the assertion inside its EncryptedAssertion encrypted for certificate_file's key, as a
    provider encrypts for NewsBlur."""
    from saml2.sigver import ASSERT_XPATH, CryptoBackendXmlSec1, get_xmlsec_binary, pre_encryption_part

    crypto = CryptoBackendXmlSec1(get_xmlsec_binary())
    template = str(pre_encryption_part(msg_enc=AES256))
    return crypto.encrypt_assertion(
        response_xml, certificate_file, template, key_type="aes-256", node_xpath=ASSERT_XPATH
    )


class SSOSamlMixin(SSOPeopleMixin):
    """apps/team/test_team_sso_saml.py: apps/team/test_team_sso_people.py's teams (Harbor Dispatch with harbor.example
    verified, Bayport Courier, Tidewater on Premium Team), with Harbor's provider SAML, saved from its pasted metadata,
    and NewsBlur's own key pair for encrypted assertions set."""

    test_ids = SSO_SAML_TEST_IDS

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # apps/team/test_team_sso_saml.py: pysaml2 is imported for the provider's signing here, so what it logs while
        # it loads is the test's, before any test watches what the checks log.
        import saml2.sigver  # noqa: F401

        cls.folder = tempfile.mkdtemp(prefix="saml-test-")
        cls.idp = key_pair(cls.folder, "idp")
        cls.rotated = key_pair(cls.folder, "rotated")
        cls.stranger = key_pair(cls.folder, "stranger")
        cls.newsblur = key_pair(cls.folder, "newsblur")
        cls.older_newsblur = key_pair(cls.folder, "older-newsblur")
        cls.someone_else = key_pair(cls.folder, "someone-else")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        keys = override_settings(TEAM_SSO_SAML_KEYS=[self.pair(self.newsblur)])
        keys.enable()
        self.addCleanup(keys.disable)
        super().setUp()
        self.patch(sso_saml, "_adapter", side_effect=lambda: self.provider)
        # apps/team/test_team_sso_saml.py: these tests sign in more often than the rate limit lets one address do in a
        # minute; Test_TeamSSOSamlDoors turns it back on.
        self.rate_limited = self.patch(social_auth, "rate_limited", return_value=False)

    def pair(self, made):
        return {"private_key": made.key_pem, "certificate": made.certificate_pem}

    def end_block_sessions(self):
        """apps/team/test_team_sso_saml.py: every account in this module's block, the ones single sign-on made
        included, leaves no session or list behind."""
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    # The provider's side.

    def metadata(
        self, entity_id=IDP_ENTITY_ID, services=None, certificates=None, descriptor="IDPSSODescriptor"
    ):
        services = [(sso_saml.BINDING_REDIRECT, IDP_SSO_URL)] if services is None else services
        certificates = [self.idp.body] if certificates is None else certificates
        keys = "".join(
            '<md:KeyDescriptor use="signing"><ds:KeyInfo><ds:X509Data><ds:X509Certificate>%s'
            "</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>" % body
            for body in certificates
        )
        listed = "".join(
            '<md:SingleSignOnService Binding="%s" Location="%s"/>' % service for service in services
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?><md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata"'
            ' xmlns:ds="http://www.w3.org/2000/09/xmldsig#" entityID="%s"><md:%s '
            'protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">%s%s</md:%s></md:EntityDescriptor>'
        ) % (entity_id, descriptor, keys, listed, descriptor)

    def save_saml(self, user=None, team=None, **data):
        return self.post(user or self.owner, "sso/saml", team_id=(team or self.team).pk, **data)

    def saved(self, team=None):
        """The team's connection after its owner saved Harbor's SAML provider from its pasted metadata."""
        team = team or self.team
        answer = self.save_saml(team.owner, team, metadata_xml=self.metadata())
        self.assertEqual(answer["code"], 1, answer)
        return TeamSSOConnection.objects.get(team=team)

    def confirmation(self, request_id=None, recipient=None, ends=300, starts=None, method=BEARER):
        said = []
        if ends is not None:
            said.append('NotOnOrAfter="%s"' % stamp(ends))
        if starts is not None:
            said.append('NotBefore="%s"' % stamp(starts))
        said.append('Recipient="%s"' % (recipient or sso_saml.acs_url(self.connection.public_id)))
        if request_id:
            said.append('InResponseTo="%s"' % request_id)
        return (
            '<saml:SubjectConfirmation Method="%s"><saml:SubjectConfirmationData %s/></saml:SubjectConfirmation>'
            % (method, " ".join(said))
        )

    def conditions(self, audiences=None, starts=-60, ends=300):
        audiences = [[sso_saml.sp_entity_id(self.connection.public_id)]] if audiences is None else audiences
        restrictions = "".join(
            "<saml:AudienceRestriction>%s</saml:AudienceRestriction>"
            % "".join("<saml:Audience>%s</saml:Audience>" % audience for audience in restriction)
            for restriction in audiences
        )
        return '<saml:Conditions NotBefore="%s" NotOnOrAfter="%s">%s</saml:Conditions>' % (
            stamp(starts),
            stamp(ends),
            restrictions,
        )

    def name_id(self, value=EMAIL):
        return (
            '<saml:NameID Format="urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified">%s</saml:NameID>'
            % value
        )

    def attributes(self, *pairs, **values):
        """An AttributeStatement of each (name, value) in pairs, then each name=value."""
        return "<saml:AttributeStatement>%s</saml:AttributeStatement>" % "".join(
            '<saml:Attribute Name="%s"><saml:AttributeValue>%s</saml:AttributeValue></saml:Attribute>' % pair
            for pair in list(pairs) + list(values.items())
        )

    def assertion(self, request_id=None, signer=None, assertion_id=None, name_id=EMAIL, **parts):
        """An assertion naming name_id for Harbor's connection, answering request_id, signed by signer (the
        provider's key; False for none). parts replace any piece of it, as XML."""
        assertion_id = assertion_id or "_a" + secrets.token_hex(10)
        signer = self.idp if signer is None else signer
        values = {
            "id": assertion_id,
            "issued": stamp(0),
            "issuer": IDP_ENTITY_ID,
            "name_id": self.name_id(name_id) if name_id else "",
            "confirmation": self.confirmation(request_id),
            "conditions": self.conditions(),
            "advice": "",
            "attributes": self.attributes(email=EMAIL),
        }
        values.update(parts)
        values["statement"] = parts.get(
            "statement", STATEMENT.format(issued=values["issued"], id=assertion_id)
        )
        values["signature"] = SIGNATURE.format(id=assertion_id, certificate=signer.body) if signer else ""
        xml = ASSERTION.format(**values)
        return signed(xml, ASSERTION_NODE, signer, assertion_id) if signer else xml

    def response(self, body, request_id=None, signer=False, response_id=None, destination=None, **parts):
        """A response holding body (its assertions, as XML), answering request_id, signed by signer (none by
        default, the assertion being signed)."""
        response_id = response_id or "_r" + secrets.token_hex(10)
        said = ' Destination="%s"' % (destination or sso_saml.acs_url(self.connection.public_id))
        if request_id:
            said += ' InResponseTo="%s"' % request_id
        values = {
            "id": response_id,
            "issued": stamp(0),
            "said": said,
            "issuer": IDP_ENTITY_ID,
            "extensions": "",
            "status": SUCCESS,
            "body": body,
        }
        values.update(parts)
        values["signature"] = SIGNATURE.format(id=response_id, certificate=signer.body) if signer else ""
        xml = RESPONSE.format(**values)
        return signed(xml, RESPONSE_NODE, signer, response_id) if signer else xml

    def good(self, request_id, **parts):
        return self.response(self.assertion(request_id, **parts), request_id)

    # NewsBlur's side.

    def request_of(self, started):
        """(the AuthnRequest's ID, the RelayState) a start sent the provider by HTTP-Redirect."""
        self.assertEqual(started.status_code, 302, started.content[:400])
        location = urlsplit(started["Location"])
        self.assertEqual("https://%s%s" % (location.netloc, location.path), IDP_SSO_URL)
        query = parse_qs(location.query)
        request = zlib.decompress(base64.b64decode(query["SAMLRequest"][0]), -15).decode("utf-8")
        self.sent_request = request
        return re.search(r' ID="([^"]+)"', request).group(1), query["RelayState"][0]

    def post_acs(self, xml, relay_state=None, public_id=None):
        """The provider's post to the ACS, from the browser, which sends no cookie on a post from another site."""
        data = {"SAMLResponse": base64.b64encode(xml.encode("utf-8")).decode("ascii")}
        if relay_state is not None:
            data["RelayState"] = relay_state
        return Client(HTTP_USER_AGENT="Mozilla/5.0").post(
            "/sso/saml/%s/acs" % (public_id or self.connection.public_id), data
        )

    def finish_from(self, browser, posted):
        self.assertEqual(posted.status_code, 303, posted.content[:400])
        return self.committed(lambda: browser.get(posted["Location"]))

    def through(self, make=None, browser=None, purpose="test", next_path=None):
        """A sign in (purpose) from start to finish in browser, the owner's by default: the provider answers
        make(request_id), or a good response. Returns what finish answered."""
        browser = browser or self.owner_browser
        query = {"purpose": purpose}
        if next_path is not None:
            query["next"] = next_path
        request_id, relay_state = self.request_of(
            browser.get("/sso/start/%s" % self.connection.public_id, query)
        )
        return self.finish_from(browser, self.post_acs((make or self.good)(request_id), relay_state))

    def assert_starts_a_sign_in(self, posted):
        """posted, the ACS's answer, is the 303 to this connection's own start of a plain sign in, marked as the app
        launcher's, with no cookie."""
        self.assertEqual(posted.status_code, 303, posted.content[:400])
        location = urlsplit(posted["Location"])
        self.assertEqual(location.path, "/sso/start/%s" % self.connection.public_id)
        self.assertEqual(parse_qs(location.query), {"purpose": ["signin"], sso_signin.LAUNCHER_MARK: ["1"]})
        self.assertEqual(posted["Referrer-Policy"], "no-referrer")
        self.assertEqual(dict(posted.cookies), {})

    def through_launcher(self, make=None, browser=None):
        """A sign in the provider's app launcher begins in browser (a signed out one by default): its post of a
        response that answers no sign in, the start the ACS sends the browser to, and the provider's answer to the
        request that start sent, make(request_id) or a good response. Returns what finish answered."""
        browser = browser or self.client_for(None)
        posted = self.post_acs(self.response(self.assertion()))
        self.assert_starts_a_sign_in(posted)
        request_id, relay_state = self.request_of(browser.get(posted["Location"]))
        return self.finish_from(browser, self.post_acs((make or self.good)(request_id), relay_state))

    def reason_of(self, make):
        return self.page_reason(self.through(make))

    def every_log_record(self):
        """Every record made from here to the test's end that reaches the root logger or NewsBlur's and pysaml2's
        own loggers at their most talkative, but Django's debugging of template contexts."""
        records = []

        class Keep(logging.Handler):
            def emit(self, record):
                if not record.name.startswith("django.template"):
                    records.append(record)

        handler = Keep(level=logging.DEBUG)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        for logger in [logging.getLogger(name) for name in ("newsblur", "saml2", "xmlschema")]:
            self.addCleanup(logger.setLevel, logger.level)
            self.addCleanup(logger.removeHandler, handler)
            logger.addHandler(handler)
            logger.setLevel(logging.DEBUG)
        return records

    def row(self):
        return TeamSSOConnection.objects.get(pk=self.connection.pk)


@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_TeamSSOSamlProvider(SSOSamlMixin, TestCase):
    def test_choosing_saml_shows_newsblurs_addresses_and_metadata_before_anything_is_saved(self):
        chosen = self.post(self.other_owner, "sso/provider", team_id=self.other_team.pk, protocol="saml")
        self.assertEqual(chosen["code"], 1, chosen)
        connection = TeamSSOConnection.objects.get(team=self.other_team)
        provider = chosen["provider"]
        self.assertEqual((provider["protocol"], provider["saved"]), ("saml", False))
        details = provider["newsblur_details"]
        base = r"^https://[^/]+/sso/"
        self.assertRegex(details["entity_id"], base + "saml/%s/metadata$" % connection.public_id)
        self.assertEqual(details["metadata_url"], details["entity_id"])
        self.assertRegex(details["acs_url"], base + "saml/%s/acs$" % connection.public_id)
        self.assertRegex(details["sign_on_url"], base + "start/%s$" % connection.public_id)
        self.assertTrue(re.match(details["acs_url_pattern"], details["acs_url"]))
        self.assertFalse(re.match(details["acs_url_pattern"], details["acs_url"] + "x"))

        served = self.client_for(None).get(urlsplit(details["metadata_url"]).path)
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served["Content-Type"], "application/samlmetadata+xml")
        document = served.content.decode("utf-8")
        self.assertIn('entityID="%s"' % details["entity_id"], document)
        self.assertIn('Location="%s"' % details["acs_url"], document)
        self.assertIn(self.newsblur.body, document)
        self.assertNotIn("PRIVATE", document)
        with self.settings(TEAM_SSO_SAML_KEYS=None):
            self.assertNotIn(
                "KeyDescriptor",
                self.client_for(None).get(urlsplit(details["metadata_url"]).path).content.decode("utf-8"),
            )
        # apps/team/test_team_sso_saml.py: only a SAML connection of a team that may use single sign-on has metadata.
        oidc = TeamSSOConnection.objects.create(
            team=self.plain_team, public_id="tidewater0000001", protocol="oidc"
        )
        for public_id in (oidc.public_id, "nosuchconnectn01"):
            self.assertEqual(self.client_for(None).get("/sso/saml/%s/metadata" % public_id).status_code, 404)

    def test_pasted_or_uploaded_metadata_saves_the_provider_with_every_signing_certificate(self):
        document = self.metadata(
            services=[
                (sso_saml.BINDING_POST, IDP_SSO_URL + "/post"),
                (sso_saml.BINDING_REDIRECT, IDP_SSO_URL),
            ],
            certificates=[self.idp.body, self.rotated.body],
        )
        answer = self.save_saml(self.other_owner, self.other_team, metadata_xml=document)
        self.assertEqual(answer["code"], 1, answer)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual(
            (row.protocol, row.idp_entity_id, row.idp_sso_url), ("saml", IDP_ENTITY_ID, IDP_SSO_URL)
        )
        self.assertEqual(len(row.idp_certificates), 2)
        self.assertEqual((row.metadata_url, row.subject_source, row.oidc_issuer), (None, "nameid", None))
        provider = answer["provider"]
        self.assertEqual(
            (provider["saved"], provider["issuer"], provider["sign_in_url"]),
            (True, IDP_ENTITY_ID, IDP_SSO_URL),
        )
        self.assertIsNone(provider["certificate_warning"])
        self.assertTrue(provider["certificate_valid_until"])
        self.assertTrue(provider["encryption_available"])
        self.assertEqual(
            self.sso_actions(self.other_team),
            [("sso_provider_saved", {"protocol": "saml", "issuer_host": "idp.harbor.example"})],
        )

        uploaded = self.save_saml(
            self.other_owner,
            self.other_team,
            metadata_file=SimpleUploadedFile("idp.xml", self.metadata().encode("utf-8")),
            subject_source="attribute:employeeNumber",
        )
        self.assertEqual(uploaded["code"], 1, uploaded)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual((len(row.idp_certificates), row.subject_source), (1, "attribute:employeeNumber"))

    def test_metadata_that_cant_be_used_is_refused_with_its_reason_and_saves_nothing(self):
        expired = key_pair(self.folder, "expired", days=30, started_days_ago=60)
        entities = (
            '<md:EntitiesDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata">%s%s</md:EntitiesDescriptor>'
            % (
                self.metadata().split("?>", 1)[1],
                self.metadata(entity_id="https://idp.bayport.example").split("?>", 1)[1],
            )
        )
        laughs = (
            '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
            '<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="&lol2;"/>'
        )
        external = (
            '<?xml version="1.0"?><!DOCTYPE md [<!ENTITY file SYSTEM "file:///etc/passwd">]>'
            '<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="&file;"/>'
        )
        encryption_only = self.metadata().replace('use="signing"', 'use="encryption"')
        refused = {}
        for document, reason in (
            (sso_saml.sp_metadata(self.connection.public_id).decode("utf-8"), "no_identity_provider"),
            (self.metadata(services=[]), "no_sign_in_address"),
            (
                self.metadata(services=[(sso_saml.BINDING_REDIRECT, "http://idp.harbor.example/sso")]),
                "sign_in_not_https",
            ),
            (self.metadata(certificates=[]), "no_signing_certificate"),
            (encryption_only, "no_signing_certificate"),
            (self.metadata(certificates=[expired.body]), "certificate_expired"),
            (self.metadata(certificates=["bm90IGEgY2VydGlmaWNhdGU="]), "certificate_invalid"),
            (self.metadata(certificates=[self.idp.body, "@@@"]), "certificate_invalid"),
            (
                self.metadata(certificates=[key_pair(self.folder, "many%s" % n).body for n in range(11)]),
                "too_many_certificates",
            ),
            (entities, "several_identity_providers"),
            (laughs, "metadata_invalid"),
            (external, "metadata_invalid"),
            ("this is not XML", "metadata_invalid"),
            ("<md:EntityDescriptor " + "x" * sso_saml.MAX_DOCUMENT, "metadata_too_large"),
        ):
            answer = self.save_saml(self.other_owner, self.other_team, metadata_xml=document)
            self.assert_refused(answer, reason)
            refused[reason] = answer["message"]
        self.assertIn(str(expired.ends.year), refused["certificate_expired"])
        self.assertIn("10", refused["too_many_certificates"])
        too_large = SimpleUploadedFile("idp.xml", b" " * (sso_saml.MAX_DOCUMENT + 1))
        self.assert_refused(
            self.save_saml(self.other_owner, self.other_team, metadata_file=too_large), "metadata_too_large"
        )
        self.assert_refused(self.save_saml(self.other_owner, self.other_team), "saml_details_missing")
        self.assertFalse(TeamSSOConnection.objects.filter(team=self.other_team).exists())
        self.assertEqual(self.sso_actions(self.other_team), [])
        self.assertEqual(len(set(refused.values())), len(refused))

    def test_details_typed_by_hand_save_the_provider_and_each_missing_one_is_named(self):
        typed = dict(
            entity_id=IDP_ENTITY_ID,
            sign_in_url=IDP_SSO_URL,
            certificate=self.idp.certificate_pem + self.rotated.certificate_pem,
        )
        for changes, reason in (
            ({"entity_id": " "}, "entity_id_missing"),
            ({"entity_id": "harbor idp"}, "invalid_entity_id"),
            ({"sign_in_url": ""}, "sign_in_url_missing"),
            ({"sign_in_url": "http://idp.harbor.example/sso"}, "sign_in_not_https"),
            ({"certificate": ""}, "certificate_missing"),
            (
                {"certificate": "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----"},
                "certificate_invalid",
            ),
            ({"subject_source": "attribute:"}, "invalid_subject_source"),
            ({"subject_source": "email"}, "invalid_subject_source"),
        ):
            self.assert_refused(
                self.save_saml(self.other_owner, self.other_team, **dict(typed, **changes)), reason
            )
        self.assertFalse(TeamSSOConnection.objects.filter(team=self.other_team).exists())

        answer = self.save_saml(self.other_owner, self.other_team, **typed)
        self.assertEqual(answer["code"], 1, answer)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual(
            (row.idp_entity_id, row.idp_sso_url, len(row.idp_certificates)), (IDP_ENTITY_ID, IDP_SSO_URL, 2)
        )
        self.assertIsNone(row.metadata_xml)
        bare = self.save_saml(self.other_owner, self.other_team, **dict(typed, certificate=self.idp.body))
        self.assertEqual(bare["code"], 1, bare)

    def test_a_certificate_ending_within_thirty_days_is_saved_with_a_warning(self):
        ending = key_pair(self.folder, "ending", days=11)
        answer = self.save_saml(
            self.other_owner, self.other_team, metadata_xml=self.metadata(certificates=[ending.body])
        )
        self.assertEqual(answer["code"], 1, answer)
        warning = answer["provider"]["certificate_warning"]
        self.assertEqual(warning["reason"], "certificate_expiring")
        self.assertIn(str(ending.ends.year), warning["message"])
        # apps/team/test_team_sso_saml.py: the provider's next certificate, listed beside it, ends the warning.
        both = self.save_saml(
            self.other_owner,
            self.other_team,
            metadata_xml=self.metadata(certificates=[ending.body, self.idp.body]),
        )
        self.assertIsNone(both["provider"]["certificate_warning"])

    def test_a_metadata_address_is_fetched_with_a_timeout_never_past_a_redirect_a_private_address_or_its_cap(
        self,
    ):
        self.provider.answers[METADATA_URL] = FakeResponse(
            status=302, headers={"Location": "https://10.0.0.5/md"}
        )
        self.assert_refused(
            self.save_saml(self.other_owner, self.other_team, metadata_url=METADATA_URL), "unreachable"
        )
        self.assertEqual(len(self.provider.attempts), 1)
        big = FakeResponse(body=b"<" + b"x" * (2 * sso_saml.MAX_DOCUMENT))
        self.provider.answers[METADATA_URL] = big
        self.assert_refused(
            self.save_saml(self.other_owner, self.other_team, metadata_url=METADATA_URL), "metadata_too_large"
        )
        self.assertLess(big.chunks_read, 2 * sso_saml.MAX_DOCUMENT // sso_oidc.READ_CHUNK)
        self.provider.private_when_connected.add("idp.harbor.example")
        self.assert_refused(
            self.save_saml(self.other_owner, self.other_team, metadata_url=METADATA_URL), "not_public"
        )
        self.provider.private_when_connected.clear()
        # apps/team/test_team_sso_saml.py: metadata sent slowly is given up on at apps/team/sso_oidc.py
        # FETCH_DEADLINE; here each chunk read takes that long.
        self.provider.answers[METADATA_URL] = FakeResponse(
            body=self.metadata().encode("utf-8") + b" " * (4 * sso_oidc.READ_CHUNK)
        )
        ticks = itertools.count(0, sso_oidc.FETCH_DEADLINE)
        with mock.patch.object(
            sso_oidc, "time", SimpleNamespace(monotonic=lambda: next(ticks), time=time.time)
        ):
            self.assert_refused(
                self.save_saml(self.other_owner, self.other_team, metadata_url=METADATA_URL), "unreachable"
            )
        for address in (
            "http://idp.harbor.example/md",
            "https://user@idp.harbor.example/md",
            "idp.harbor.example",
        ):
            self.assert_refused(
                self.save_saml(self.other_owner, self.other_team, metadata_url=address),
                "invalid_metadata_url",
            )
        self.assertFalse(TeamSSOConnection.objects.filter(team=self.other_team).exists())

        self.provider.answers[METADATA_URL] = FakeResponse(body=self.metadata().encode("utf-8"))
        answer = self.save_saml(self.other_owner, self.other_team, metadata_url=" %s " % METADATA_URL)
        self.assertEqual(answer["code"], 1, answer)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual((row.metadata_url, row.idp_entity_id), (METADATA_URL, IDP_ENTITY_ID))
        self.assertIsNotNone(row.metadata_refreshed_date)
        self.assertEqual(answer["provider"]["provider_metadata_url"], METADATA_URL)

    def test_any_active_teammate_of_an_enterprise_team_saves_a_saml_provider_and_outsiders_cannot(self):
        elsewhere = self.metadata(entity_id="https://idp.elsewhere.example")
        self.assert_refused(self.save_saml(self.other_owner, metadata_xml=elsewhere), "not_found")
        self.assert_refused(
            self.save_saml(self.plain_owner, self.plain_team, metadata_xml=self.metadata()), "enterprise_only"
        )
        self.assertEqual(self.row().idp_entity_id, IDP_ENTITY_ID)
        self.assertFalse(TeamSSOConnection.objects.filter(team=self.plain_team).exists())
        self.assertEqual(self.save_saml(self.member, metadata_xml=elsewhere)["code"], 1)
        self.assertEqual(self.row().idp_entity_id, "https://idp.elsewhere.example")

    def test_saving_one_protocol_replaces_the_other_and_choosing_the_other_waits_for_a_removal(self):
        oidc = self.save(user=self.other_owner, team=self.other_team)
        self.assertEqual(oidc["code"], 1, oidc)
        self.assert_refused(
            self.post(self.other_owner, "sso/provider", team_id=self.other_team.pk, protocol="saml"),
            "provider_saved",
        )
        replaced = self.save_saml(self.other_owner, self.other_team, metadata_xml=self.metadata())
        self.assertEqual(replaced["code"], 1, replaced)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual((row.protocol, row.idp_entity_id), ("saml", IDP_ENTITY_ID))
        self.assertEqual(
            (
                row.oidc_issuer,
                row.oidc_client_id,
                row.oidc_client_secret,
                row.oidc_client_secret_hint,
                row.oidc_discovery,
            ),
            (None, None, None, None, None),
        )
        self.assert_refused(
            self.post(self.other_owner, "sso/provider", team_id=self.other_team.pk, protocol="oidc"),
            "provider_saved",
        )
        back = self.save(user=self.other_owner, team=self.other_team)
        self.assertEqual(back["code"], 1, back)
        row = TeamSSOConnection.objects.get(team=self.other_team)
        self.assertEqual(
            (row.protocol, row.idp_entity_id, row.idp_certificates, row.metadata_xml),
            ("oidc", None, None, None),
        )
        self.assertEqual(self.remove(self.other_owner, self.other_team)["code"], 1)
        self.assertEqual(
            self.post(self.other_owner, "sso/provider", team_id=self.other_team.pk, protocol="saml")["code"],
            1,
        )

    def test_a_new_certificate_or_entity_id_clears_the_last_test_and_the_same_metadata_keeps_it(self):
        self.assertEqual(self.reason_of(self.good), "")
        tested = self.row().tested_date
        self.assertIsNotNone(tested)
        self.assertEqual(self.save_saml(metadata_xml=self.metadata())["code"], 1)
        self.assertEqual(self.row().tested_date, tested)
        self.assertEqual(
            self.save_saml(metadata_xml=self.metadata(certificates=[self.rotated.body]))["code"], 1
        )
        self.assertIsNone(self.row().tested_date)
        self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "not_tried")


@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_TeamSSOSamlChecks(SSOSamlMixin, TestCase):
    """Each check of a posted response, through the owner's test sign in, whose result page names the reason."""

    def test_a_signed_assertion_or_a_signed_response_names_who_signed_in(self):
        finished = self.through()
        self.assertEqual((finished.status_code, self.page_reason(finished)), (200, ""))
        self.assertIn(EMAIL, finished.content.decode("utf-8"))
        row = self.row()
        self.assertEqual((row.tested_by, row.tested_email, row.last_test_error), (self.owner, EMAIL, None))
        self.assertEqual(self.read(self.owner)["provider"]["test"]["state"], "worked")
        self.assertIn('AllowCreate="true"', self.sent_request)
        self.assertIn("nameid-format:unspecified", self.sent_request)
        self.assertNotIn("Signature", self.sent_request)

        by_response = self.reason_of(
            lambda request_id: self.response(
                self.assertion(request_id, signer=False), request_id, signer=self.idp
            )
        )
        self.assertEqual(by_response, "")

    def test_nothing_unsigned_or_signed_by_another_key_passes(self):
        for make in (
            lambda request_id: self.response(self.assertion(request_id, signer=False), request_id),
            lambda request_id: self.response(self.assertion(request_id, signer=self.stranger), request_id),
            lambda request_id: self.response(
                self.assertion(request_id, signer=False), request_id, signer=self.stranger
            ),
        ):
            self.assertEqual(self.reason_of(make), "bad_signature")
        self.assertEqual(self.row().last_test_error, "bad_signature")

    def test_what_is_read_is_what_was_signed(self):
        def forged(request_id, assertion_id, signature=""):
            made = self.assertion(
                request_id, signer=False, assertion_id=assertion_id, name_id="mallory@harbor.example"
            )
            return made.replace("</saml:Issuer>", "</saml:Issuer>" + signature, 1)

        def moved(request_id):
            legit = self.assertion(request_id, assertion_id="_legit")
            signature = re.search(r"<ds:Signature.*</ds:Signature>", legit, flags=re.S).group(0)
            return legit, signature

        def in_extensions(request_id):
            legit, _ = moved(request_id)
            extensions = "<samlp:Extensions>%s</samlp:Extensions>" % legit
            return self.response(forged(request_id, "_legit"), request_id, extensions=extensions)

        def copied_signature(request_id):
            legit, signature = moved(request_id)
            extensions = "<samlp:Extensions>%s</samlp:Extensions>" % legit
            return self.response(forged(request_id, "_legit", signature), request_id, extensions=extensions)

        def beside(request_id):
            legit, _ = moved(request_id)
            return self.response(forged(request_id, "_forged") + legit, request_id)

        def after(request_id):
            legit, _ = moved(request_id)
            return self.response(legit + forged(request_id, "_forged"), request_id)

        def in_advice(request_id):
            legit, _ = moved(request_id)
            made = self.assertion(
                request_id,
                signer=False,
                assertion_id="_forged",
                name_id="mallory@harbor.example",
                advice="<saml:Advice>%s</saml:Advice>" % legit,
            )
            return self.response(made, request_id)

        def signature_elsewhere(request_id):
            legit, signature = moved(request_id)
            extensions = "<samlp:Extensions>%s</samlp:Extensions>" % signature
            return self.response(legit.replace(signature, ""), request_id, extensions=extensions)

        def two_signed(request_id):
            return self.response(self.assertion(request_id) + self.assertion(request_id), request_id)

        def same_id_twice(request_id):
            return self.response(
                self.assertion(request_id, assertion_id="_twice"), request_id, response_id="_twice"
            )

        made = (
            in_extensions,
            copied_signature,
            beside,
            after,
            in_advice,
            signature_elsewhere,
            two_signed,
            same_id_twice,
        )
        self.assertEqual(
            {make.__name__: self.reason_of(make) for make in made},
            {make.__name__: "bad_signature" for make in made},
        )
        self.assertIsNone(self.row().tested_email)

    def test_a_comment_inside_the_name_id_never_shortens_who_signed_in(self):
        def commented(request_id):
            made = self.assertion(
                request_id,
                name_id="victim@harbor.example.evil.example",
                attributes=self.attributes(role="staff"),
            )
            return self.response(
                made.replace("victim@harbor.example", "victim@harbor.example<!---->", 1), request_id
            )

        self.assertEqual(self.reason_of(commented), "")
        self.assertEqual(self.row().tested_email, "victim@harbor.example.evil.example")

    def test_another_audience_recipient_destination_or_issuer_is_refused(self):
        other = "https://newsblur.evil.example/sso/saml/metadata"
        for parts, reason in (
            ({"conditions": self.conditions(audiences=[[other]])}, "wrong_audience"),
            ({"conditions": self.conditions(audiences=[])}, "wrong_audience"),
            ({"conditions": ""}, "wrong_audience"),
            (
                {
                    "conditions": self.conditions(
                        audiences=[[other], [sso_saml.sp_entity_id(self.connection.public_id)]]
                    )
                },
                "wrong_audience",
            ),
            ({"issuer": "https://idp.evil.example"}, "wrong_issuer"),
        ):
            self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, **parts)), reason, parts)
        for confirmation in (
            lambda request_id: self.confirmation(request_id, recipient="https://newsblur.evil.example/acs"),
            lambda request_id: self.confirmation(
                request_id, method="urn:oasis:names:tc:SAML:2.0:cm:holder-of-key"
            ),
            lambda request_id: self.confirmation(request_id)
            + self.confirmation(request_id, recipient="https://x.example/acs"),
        ):
            reason = self.reason_of(
                lambda request_id: self.good(request_id, confirmation=confirmation(request_id))
            )
            self.assertEqual(reason, "wrong_audience")
        self.assertEqual(
            self.reason_of(
                lambda request_id: self.response(
                    self.assertion(request_id), request_id, destination="https://x.example/acs"
                )
            ),
            "wrong_audience",
        )
        self.assertEqual(
            self.reason_of(
                lambda request_id: self.response(
                    self.assertion(request_id), request_id, issuer="https://idp.evil.example"
                )
            ),
            "wrong_issuer",
        )

    def test_every_time_is_held_with_two_minutes_of_skew(self):
        def timed(issued=0, starts=-60, ends=300, confirmation_ends=300, statement=None):
            def make(request_id):
                parts = dict(
                    issued=stamp(issued),
                    conditions=self.conditions(starts=starts, ends=ends),
                    confirmation=self.confirmation(request_id, ends=confirmation_ends),
                )
                if statement is not None:
                    parts["statement"] = statement
                return self.good(request_id, **parts)

            return make

        self.assertEqual(self.reason_of(timed(ends=-60, confirmation_ends=-60)), "")
        for make in (
            timed(ends=-150),
            timed(confirmation_ends=-150),
            timed(confirmation_ends=None),
            timed(starts=180),
            timed(issued=180),
            timed(issued=-2 * 24 * 3600, starts=-2 * 24 * 3600, ends=3600, confirmation_ends=3600),
            timed(
                statement=STATEMENT.replace(
                    "SessionIndex", 'SessionNotOnOrAfter="%s" SessionIndex' % stamp(-150)
                ).format(issued=stamp(0), id="_s")
            ),
            lambda request_id: self.response(self.assertion(request_id), request_id, issued=stamp(180)),
        ):
            self.assertEqual(self.reason_of(make), "expired")

    def test_a_response_answers_only_the_request_this_sign_in_sent(self):
        # apps/team/test_team_sso_saml.py: InResponseTo must be on the response and on every bearer confirmation, and
        # name this sign in's request wherever it is.
        for make in (
            lambda request_id: self.good("_another_request"),
            lambda request_id: self.response(self.assertion("_another_request"), request_id),
            lambda request_id: self.response(self.assertion(None), request_id),
            lambda request_id: self.response(self.assertion(request_id), "_another_request"),
            lambda request_id: self.response(self.assertion(request_id)),
            lambda request_id: self.response(self.assertion(None)),
            lambda request_id: self.response(
                self.assertion(
                    request_id,
                    confirmation=self.confirmation(request_id) + self.confirmation(None),
                ),
                request_id,
            ),
        ):
            self.assertEqual(self.reason_of(make), "wrong_request")
        self.assertEqual(TeamIdentity.objects.count(), 0)

    def test_a_sign_in_started_with_one_provider_ends_if_the_owner_saves_another(self):
        request_id, relay_state = self.request_of(self.start())
        other = self.metadata(entity_id="https://idp.bayport.example/saml")
        self.assertEqual(self.save_saml(metadata_xml=other)["code"], 1)
        self.assertEqual(
            self.page_reason(self.post_acs(self.good(request_id), relay_state)), "provider_changed"
        )
        self.assertIsNone(self.row().tested_date)

    def test_an_assertion_is_used_once(self):
        assertion_id = "_a" + secrets.token_hex(10)

        def same_assertion(request_id):
            return self.good(request_id, assertion_id=assertion_id)

        self.assertEqual(self.reason_of(same_assertion), "")
        self.assertEqual(self.reason_of(same_assertion), "replayed")
        self.assertEqual(self.reason_of(self.good), "")

    def test_a_relay_state_works_once_for_its_own_connection_and_its_key_only_in_its_own_browser(self):
        self.saved(self.other_team)
        request_id, relay_state = self.request_of(self.start())
        other = TeamSSOConnection.objects.get(team=self.other_team)
        refused = self.post_acs(self.good(request_id), relay_state, public_id=other.public_id)
        self.assertEqual(self.page_reason(refused), "sign_in_expired")

        request_id, relay_state = self.request_of(self.start())
        posted = self.post_acs(self.good(request_id), relay_state)
        # apps/team/test_team_sso_saml.py: the owner's other browser started a test of its own, so it holds a verifier,
        # but not the one this sign in's key was made for.
        other_browser = self.client_for(self.owner)
        self.request_of(self.start(other_browser))
        for stranger in (other_browser, self.client_for(None), self.client_for(self.manager)):
            self.assertEqual(self.page_reason(stranger.get(posted["Location"])), "other_browser")
        self.assertIsNone(self.row().tested_date)
        # apps/team/test_team_sso_saml.py: a used RelayState names no sign in kept, so the post only starts one.
        again = self.post_acs(self.good(request_id), relay_state)
        self.assert_starts_a_sign_in(again)
        self.request_of(self.owner_browser.get(again["Location"]))
        self.assertIsNone(self.row().tested_date)

        oidc_state = social_auth.remember(
            sso_signin.STATE_KIND,
            {
                "protocol": "oidc",
                "purpose": "test",
                "connection_id": self.connection.pk,
                "issuer": IDP_ENTITY_ID,
            },
        )
        refused = self.post_acs(self.good(None), oidc_state)
        self.assertEqual(self.page_reason(refused), "sign_in_expired")
        # apps/team/test_team_sso_saml.py: and a SAML sign in's RelayState is no OpenID Connect state.
        request_id, relay_state = self.request_of(self.start())
        callback = self.owner_browser.get("/sso/oidc/callback", {"state": relay_state, "code": "a-code"})
        self.assertEqual(self.page_reason(callback), "sign_in_expired")

    def test_an_encrypted_assertion_opens_only_with_newsblurs_keys(self):
        def sealed(certificate_file, signer=None, plain=""):
            def make(request_id):
                inside = "<saml:EncryptedAssertion>%s</saml:EncryptedAssertion>%s" % (
                    self.assertion(request_id, signer=signer),
                    plain and self.assertion(request_id),
                )
                return encrypted(self.response(inside, request_id), certificate_file)

            return make

        self.assertEqual(self.reason_of(sealed(self.newsblur.certificate_file)), "")
        self.assertEqual(self.row().tested_email, EMAIL)
        self.assertEqual(self.reason_of(sealed(self.someone_else.certificate_file)), "encrypted_assertion")
        self.assertEqual(
            self.reason_of(sealed(self.newsblur.certificate_file, signer=False)), "bad_signature"
        )
        self.assertEqual(self.reason_of(sealed(self.newsblur.certificate_file, plain="yes")), "bad_signature")
        with self.settings(TEAM_SSO_SAML_KEYS=None):
            self.assertEqual(self.reason_of(sealed(self.newsblur.certificate_file)), "encrypted_assertion")
            self.assertFalse(self.read(self.owner)["provider"]["encryption_available"])
        # apps/team/test_team_sso_saml.py: after NewsBlur's own rotation, an assertion for its older key still opens.
        with self.settings(TEAM_SSO_SAML_KEYS=[self.pair(self.newsblur), self.pair(self.older_newsblur)]):
            self.assertEqual(self.reason_of(sealed(self.older_newsblur.certificate_file)), "")
        with self.settings(
            TEAM_SSO_SAML_KEYS=[
                {"private_key": self.newsblur.key_pem, "certificate": self.stranger.certificate_pem}
            ]
        ):
            self.assertEqual(self.reason_of(sealed(self.newsblur.certificate_file)), "encrypted_assertion")

    def test_a_document_that_isnt_safe_xml_or_is_too_large_is_refused_unread(self):
        laughs = (
            '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol">&b;</samlp:Response>'
        )
        for make in (
            lambda request_id: laughs,
            lambda request_id: "not xml at all",
            lambda request_id: self.assertion(request_id),
            # apps/team/test_team_sso_saml.py: a signed assertion pysaml2 won't read, with two AuthnStatements.
            lambda request_id: self.good(
                request_id,
                statement=STATEMENT.format(issued=stamp(0), id="_one")
                + STATEMENT.format(issued=stamp(0), id="_two"),
            ),
        ):
            self.assertEqual(self.reason_of(make), "response_unreadable")
        request_id, relay_state = self.request_of(self.start())
        not_base64 = Client().post(
            "/sso/saml/%s/acs" % self.connection.public_id, {"SAMLResponse": "%%%", "RelayState": relay_state}
        )
        self.assertEqual(
            self.page_reason(self.finish_from(self.owner_browser, not_base64)), "response_unreadable"
        )
        too_large = Client().post(
            "/sso/saml/%s/acs" % self.connection.public_id,
            {"SAMLResponse": "A" * (sso_saml.MAX_DOCUMENT + 1), "RelayState": relay_state},
        )
        self.assertEqual((too_large.status_code, self.page_reason(too_large)), (413, "response_too_large"))

    def test_the_providers_refusal_is_named(self):
        refused = self.reason_of(
            lambda request_id: self.response(
                "", request_id, status="urn:oasis:names:tc:SAML:2.0:status:Requester"
            )
        )
        self.assertEqual(refused, "provider_refused")

    def test_who_signed_in_is_the_name_id_or_the_attribute_the_owner_named(self):
        claim = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"
        for parts, email in (
            (
                {"name_id": "00u1harbor", "attributes": self.attributes(email="maya.ruiz@harbor.example")},
                "maya.ruiz@harbor.example",
            ),
            (
                {"name_id": "00u1harbor", "attributes": self.attributes((claim, "claim@harbor.example"))},
                "claim@harbor.example",
            ),
            ({"name_id": "nameid@harbor.example", "attributes": ""}, "nameid@harbor.example"),
            ({"name_id": "00u1harbor", "attributes": ""}, None),
        ):
            self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, **parts)), "", parts)
            self.assertEqual(self.row().tested_email, email, parts)
        self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, name_id=None)), "no_subject")

        self.assertEqual(
            self.save_saml(metadata_xml=self.metadata(), subject_source="attribute:employeeNumber")["code"], 1
        )
        missing = self.reason_of(self.good)
        self.assertEqual(missing, "no_subject")
        named = self.reason_of(
            lambda request_id: self.good(
                request_id, attributes=self.attributes(employeeNumber="E-1042", email=EMAIL)
            )
        )
        self.assertEqual(named, "")

    def test_a_providers_second_certificate_checks_its_rotated_key(self):
        self.assertEqual(
            self.save_saml(metadata_xml=self.metadata(certificates=[self.idp.body, self.rotated.body]))[
                "code"
            ],
            1,
        )
        self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, signer=self.rotated)), "")
        self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, signer=self.idp)), "")
        self.assertEqual(
            self.reason_of(lambda request_id: self.good(request_id, signer=self.stranger)), "bad_signature"
        )

    def test_nothing_of_a_response_is_logged_left_on_disk_or_left_running(self):
        # apps/team/test_team_sso_saml.py: one check first, so the test's own signing below, through pysaml2's
        # loggers too, is as quiet as the checks leave them.
        self.assertEqual(self.reason_of(self.good), "")
        records = []

        class Keep(logging.Handler):
            def emit(self, record):
                # apps/team/test_team_sso_saml.py: Django's own debugging of every page's template context, which
                # this test's settings print and newsblur_web/settings.py keeps below its "django" logger's ERROR.
                if not record.name.startswith("django.template"):
                    records.append(record)

        handler = Keep(level=logging.DEBUG)
        # apps/team/test_team_sso_saml.py: everything that reaches the root logger, and every record pysaml2's and
        # NewsBlur's own loggers would make at their most talkative.
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        for logger in [
            logging.getLogger(name) for name in ("newsblur", "saml2", "saml2.response", "xmlschema")
        ]:
            self.addCleanup(logger.setLevel, logger.level)
            self.addCleanup(logger.removeHandler, handler)
            logger.addHandler(handler)
            logger.setLevel(logging.DEBUG)
        folder = tempfile.gettempdir()
        # apps/team/test_team_sso_saml.py: with the garbage collector off, a temporary file is gone only when nothing
        # holds it any more, not whenever the collector happens to run.
        gc.disable()
        self.addCleanup(gc.enable)

        def sealed_for(certificate_file):
            def make(request_id):
                inside = "<saml:EncryptedAssertion>%s</saml:EncryptedAssertion>" % self.assertion(request_id)
                return encrypted(self.response(inside, request_id), certificate_file)

            return make

        for make, reason in (
            (self.good, ""),
            (lambda request_id: self.good(request_id, signer=self.stranger), "bad_signature"),
            (lambda request_id: self.good(request_id, issuer="https://idp.evil.example"), "wrong_issuer"),
            (sealed_for(self.newsblur.certificate_file), ""),
            (sealed_for(self.someone_else.certificate_file), "encrypted_assertion"),
        ):
            # apps/team/test_team_sso_saml.py: the response is made, signed and encrypted first, so the files left are
            # the check's alone.
            request_id, relay_state = self.request_of(self.start())
            xml = make(request_id)
            files = set(os.listdir(folder))
            finished = self.finish_from(self.owner_browser, self.post_acs(xml, relay_state))
            self.assertEqual(self.page_reason(finished), reason)
            self.assertEqual(set(os.listdir(folder)) - files, set(), reason)
        running = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as cmdline:
                    if b"xmlsec1" in cmdline.read():
                        running.append(pid)
            except OSError:
                continue
        self.assertEqual(running, [])
        self.assertTrue([record for record in records if "Single sign-on test" in str(record.msg)])
        said = "\n".join("%s %r %s" % (record.msg, record.args, record.exc_text or "") for record in records)
        for secret in (
            EMAIL,
            self.idp.body[:40],
            self.newsblur.key_pem.splitlines()[1],
            "SAMLResponse",
            "Assertion",
        ):
            self.assertNotIn(secret, said)


@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_TeamSSOSamlSignIn(SSOSamlMixin, TestCase):
    """A SAML person meets the rules every sign in meets (apps/team/sso_people.py)."""

    def test_a_coworker_gets_an_account_a_seat_and_an_identity_keyed_by_the_providers_entity_id(self):
        browser = self.client_for(None)

        def make(request_id):
            return self.good(
                request_id, name_id="00u1maya", attributes=self.attributes(email="Maya.Ruiz@harbor.example")
            )

        done = self.through(make, browser=browser, purpose="signin", next_path="/?next=team")
        self.assertEqual((done.status_code, done["Location"]), (302, "/?next=team"))
        user = User.objects.get(pk=self.signed_in_as(browser))
        self.assertEqual((user.username, user.email), ("mayaruiz", "Maya.Ruiz@harbor.example"))
        self.assertEqual(
            list(TeamIdentity.objects.values_list("team_id", "issuer", "subject", "user_id")),
            [(self.team.pk, IDP_ENTITY_ID, "00u1maya", user.pk)],
        )
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
        again = self.client_for(None)
        self.assertEqual(self.through(make, browser=again, purpose="signin").status_code, 302)
        self.assertEqual(self.signed_in_as(again), user.pk)
        self.assertEqual(User.objects.filter(email="Maya.Ruiz@harbor.example").count(), 1)

    def test_an_email_on_a_domain_the_team_hasnt_verified_makes_nothing(self):
        users = User.objects.count()
        browser = self.client_for(None)
        page = self.through(
            lambda request_id: self.good(
                request_id, name_id="00u1kim", attributes=self.attributes(email="kim@bayport.example")
            ),
            browser=browser,
            purpose="signin",
        )
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual((User.objects.count(), self.identities()), (users, []))
        self.assertEqual(self.page_reason(page), "ask_for_invite")

    def test_a_response_that_answers_no_kept_sign_in_is_never_read_and_only_starts_one(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        browser = self.client_for(None)
        request_id, relay_state = self.request_of(self.start(browser, purpose="signin"))
        # apps/team/test_team_sso_saml.py: signed, fresh and naming a teammate and a request NewsBlur sent, and still
        # posted with no RelayState of a kept sign in.
        xml = self.good(request_id)
        checked = self.patch(sso_saml, "check_response", wraps=sso_saml.check_response)
        kept = self.patch(social_auth, "remember", wraps=social_auth.remember)
        records = self.every_log_record()
        providers_own = "https://idp.harbor.example/app/newsblur/launch"
        poster = Client(HTTP_USER_AGENT="Mozilla/5.0")
        acs = "/sso/saml/%s/acs" % self.connection.public_id
        for posted in (
            self.post_acs(xml),
            self.post_acs(xml, ""),
            self.post_acs(xml, providers_own),
            self.post_acs(xml, "x" * 200),
            self.post_acs("<not a SAML response"),
            poster.post(acs, {"SAMLResponse": "%%% not base64 %%%", "RelayState": providers_own}),
            poster.post(acs, {}),
        ):
            self.assert_starts_a_sign_in(posted)
        self.assertIsNone(self.signed_in_as(poster))
        self.assertEqual(checked.call_count, 0)
        self.assertEqual(kept.call_count, 0)
        self.assertIsNone(cache.get("social:%s:%s:used" % (sso_signin.STATE_KIND, providers_own)))
        said = "\n".join("%s %r" % (record.msg, record.args) for record in records)
        for secret in (EMAIL, providers_own, "SAMLResponse", request_id):
            self.assertNotIn(secret, said)
        self.assertEqual(TeamIdentity.objects.filter(user=holder).count(), 1)
        # apps/team/test_team_sso_saml.py: the same response, posted with the RelayState of the sign in it answers,
        # finishes that sign in: nothing of the posts above was kept, its assertion included.
        done = self.finish_from(browser, self.post_acs(xml, relay_state))
        self.assertEqual((done.status_code, done["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)

    def test_a_browser_following_someone_elses_launcher_post_only_begins_its_own_sign_in(self):
        posted = self.post_acs(
            self.response(
                self.assertion(
                    name_id="00u1poster", attributes=self.attributes(email="poster@harbor.example")
                )
            )
        )
        self.assert_starts_a_sign_in(posted)
        member_browser = self.client_for(self.member)
        signed_out = self.client_for(None)
        started = {}
        for browser in (member_browser, signed_out):
            # apps/team/test_team_sso_saml.py: the provider, never a page about the poster's identity.
            started[browser] = self.request_of(browser.get(posted["Location"]))
        self.assertEqual(self.signed_in_as(member_browser), self.member.pk)
        self.assertIsNone(self.signed_in_as(signed_out))
        self.assertEqual(TeamIdentity.objects.count(), 0)
        self.assertFalse(User.objects.filter(email="poster@harbor.example").exists())
        # apps/team/test_team_sso_saml.py: each browser's own sign in, answered by its own provider, ends as that
        # answer says: the member's own identity keeps the member signed in, and the signed out browser's names
        # someone the team has no seat or account for.
        TeamIdentity.objects.create(
            team=self.team, issuer=IDP_ENTITY_ID, subject="00u1member", user=self.member
        )
        request_id, relay_state = started[member_browser]
        done = self.finish_from(
            member_browser, self.post_acs(self.good(request_id, name_id="00u1member"), relay_state)
        )
        self.assertEqual((done.status_code, done["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(member_browser), self.member.pk)
        request_id, relay_state = started[signed_out]
        page = self.finish_from(
            signed_out,
            self.post_acs(
                self.good(
                    request_id, name_id="00u1kim", attributes=self.attributes(email="kim@bayport.example")
                ),
                relay_state,
            ),
        )
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertIsNone(self.signed_in_as(signed_out))
        self.assertEqual(
            list(TeamIdentity.objects.values_list("subject", "user_id")), [("00u1member", self.member.pk)]
        )

    def test_a_launcher_sign_in_finishes_in_its_own_browser_and_asks_before_changing_the_account_there(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        browser = self.client_for(None)
        landed = self.through_launcher(browser=browser)
        self.assertEqual((landed.status_code, landed["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        # apps/team/test_team_sso_saml.py: the launcher pressed again once that sign in finished starts afresh.
        self.assertEqual(self.through_launcher(browser=browser).status_code, 302)

        member_browser = self.client_for(self.member)
        asked = self.through_launcher(browser=member_browser)
        self.assert_template(asked, "team/sso_switch.html")
        self.assertEqual(self.signed_in_as(member_browser), self.member.pk)

        # apps/team/test_team_sso_saml.py: a finish key works only with this browser's verifier, whatever its
        # sign in holds: none here, in a browser with no sign in under way or with one of its own.
        under_way = self.client_for(None)
        self.request_of(self.start(under_way, purpose="signin"))
        for stranger in (self.client_for(None), under_way):
            key = social_auth.remember(
                sso_signin.RETURN_KIND,
                {
                    "protocol": TeamSSOConnection.PROTOCOL_SAML,
                    "purpose": "signin",
                    "connection_id": self.connection.pk,
                    "public_id": self.connection.public_id,
                    "team_id": self.team.pk,
                    "issuer": IDP_ENTITY_ID,
                    "client_id": None,
                    "next": "/",
                    "request_id": None,
                    "challenge": None,
                    "app": None,
                    "unsolicited": True,
                    "person": {"subject": EMAIL, "email": EMAIL, "name": "", "protocol": "saml"},
                    "reason": None,
                },
            )
            finished = self.committed(lambda: stranger.get("/sso/finish", {"result": key}))
            self.assertEqual(self.page_reason(finished), "other_browser")
            self.assertIsNone(self.signed_in_as(stranger))

    def test_a_provider_that_never_hands_the_relay_state_back_stops_after_launcher_starts_laps(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        browser = self.client_for(None)
        posted = self.post_acs(self.response(self.assertion()))
        # apps/team/test_team_sso_saml.py: each lap, the provider answers the marked start's request, but without the
        # RelayState; every one of LAUNCHER_STARTS laps goes on, the next is refused.
        for _ in range(sso_signin.LAUNCHER_STARTS):
            request_id, _ = self.request_of(browser.get(posted["Location"]))
            posted = self.post_acs(self.good(request_id))
            self.assert_starts_a_sign_in(posted)
        refused = browser.get(posted["Location"])
        self.assertEqual(self.page_reason(refused), sso_signin.START_FROM_NEWSBLUR)
        self.assertIsNone(self.signed_in_as(browser))
        # apps/team/test_team_sso_saml.py: another browser's launcher goes on, and so does a start by hand in the same
        # browser, which stays refused for the launcher until a sign in there finishes.
        self.request_of(self.client_for(None).get(posted["Location"]))
        request_id, relay_state = self.request_of(self.start(browser, purpose="signin"))
        self.assertEqual(self.page_reason(browser.get(posted["Location"])), sso_signin.START_FROM_NEWSBLUR)
        done = self.finish_from(browser, self.post_acs(self.good(request_id), relay_state))
        self.assertEqual((done.status_code, self.signed_in_as(browser)), (302, holder.pk))
        for _ in range(sso_signin.LAUNCHER_STARTS):
            self.request_of(browser.get(posted["Location"]))
        self.assertEqual(self.page_reason(browser.get(posted["Location"])), sso_signin.START_FROM_NEWSBLUR)
        # apps/team/test_team_sso_saml.py: once LAUNCHER_WINDOW has passed since the first, the launcher goes on.
        later = time.time() + sso_signin.LAUNCHER_WINDOW + 1
        with mock.patch.object(sso_signin, "time", SimpleNamespace(time=lambda: later)):
            self.request_of(browser.get(posted["Location"]))

    def test_a_marked_start_is_only_ever_a_plain_sign_in(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        browser = self.client_for(None)
        # apps/team/test_team_sso_saml.py: a test would be refused to a signed out browser, and next would be followed.
        started = browser.get(
            "/sso/start/%s" % self.connection.public_id,
            {"purpose": "test", sso_signin.LAUNCHER_MARK: "1", "next": "/?next=team"},
        )
        request_id, relay_state = self.request_of(started)
        done = self.finish_from(browser, self.post_acs(self.good(request_id), relay_state))
        self.assertEqual((done.status_code, done["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        self.assertIsNone(self.row().tested_date)

    def test_the_acs_signs_nobody_in_and_sets_no_cookie(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        request_id, relay_state = self.request_of(self.start(self.client_for(None), purpose="signin"))
        poster = Client(HTTP_USER_AGENT="Mozilla/5.0")
        posted = poster.post(
            "/sso/saml/%s/acs" % self.connection.public_id,
            {
                "SAMLResponse": base64.b64encode(self.good(request_id).encode("utf-8")).decode("ascii"),
                "RelayState": relay_state,
            },
        )
        self.assertEqual(posted.status_code, 303)
        self.assertTrue(posted["Location"].startswith("/sso/finish?"), posted["Location"])
        self.assertEqual(posted["Referrer-Policy"], "no-referrer")
        self.assertEqual(dict(posted.cookies), {})
        self.assertIsNone(self.signed_in_as(poster))
        # A GET, which a provider never sends, is refused.
        self.assertEqual(Client().get("/sso/saml/%s/acs" % self.connection.public_id).status_code, 405)

    def test_a_connection_that_isnt_live_signs_nobody_in(self):
        xml = self.response(self.assertion())
        self.assertEqual(
            self.page_reason(self.post_acs(xml, public_id="nosuchconnectn01")), "connection_not_found"
        )
        oidc = TeamSSOConnection.objects.create(
            team=self.plain_team, public_id="tidewater0000001", protocol="oidc"
        )
        self.assertEqual(
            self.page_reason(self.post_acs(xml, public_id=oidc.public_id)), "connection_not_found"
        )
        # A team on Premium Team, which may not use single sign-on, with a SAML provider saved before: the post only
        # starts a sign in, which start refuses.
        TeamSSOConnection.objects.filter(pk=oidc.pk).update(
            protocol="saml",
            idp_entity_id=IDP_ENTITY_ID,
            idp_sso_url=IDP_SSO_URL,
            idp_certificates=self.row().idp_certificates,
        )
        posted = self.post_acs(xml, public_id=oidc.public_id)
        self.assertEqual(posted.status_code, 303)
        self.assertEqual(self.page_reason(self.client_for(None).get(posted["Location"])), "not_available")
        # A sign in started while the provider was live, answered once the owner removed it.
        browser = self.client_for(None)
        request_id, relay_state = self.request_of(self.start(browser, purpose="signin"))
        self.assertEqual(self.remove()["code"], 1)
        self.assertEqual(self.page_reason(self.post_acs(self.good(request_id), relay_state)), "not_available")
        self.assertEqual(self.page_reason(browser.get(self.post_acs(xml)["Location"])), "not_available")
        self.assertEqual(TeamIdentity.objects.count(), 0)

    def test_the_owner_links_their_own_sign_in_from_a_test_that_worked(self):
        result = self.through(lambda request_id: self.good(request_id, name_id="00u1owner"))
        linked = self.committed(
            lambda: self.owner_browser.post("/sso/link/owner", {"link": self.form_value(result, "link")})
        )
        self.assertEqual((linked.status_code, self.page_reason(linked)), (200, ""))
        self.assertEqual(
            list(TeamIdentity.objects.values_list("issuer", "subject", "user_id")),
            [(IDP_ENTITY_ID, "00u1owner", self.owner.pk)],
        )

    def test_require_single_sign_on_turns_on_once_a_saml_test_worked_and_keeps_the_provider(self):
        self.assertEqual(
            [found["reason"] for found in self.read(self.owner)["require_sso"]["reasons"]], ["not_tested"]
        )
        self.assertEqual(self.reason_of(self.good), "")
        self.assertTrue(self.read(self.owner)["require_sso"]["can_turn_on"])
        self.assertEqual(self.post(self.owner, "sso/require", team_id=self.team.pk, on="true")["code"], 1)
        self.assert_refused(self.remove(), "require_sso_is_on")

    def test_an_app_sign_in_through_saml_lands_on_the_app_with_a_handoff(self):
        holder = self.holder()
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=IDP_ENTITY_ID, subject=EMAIL, user=holder)
        verifier = secrets.token_urlsafe(32)
        challenge = hashlib.sha256(verifier.encode("utf-8")).hexdigest()
        app = Client(HTTP_USER_AGENT="NewsBlur iOS App")
        started = app.post(
            "/api/sso/start", {"email": EMAIL, "platform": "ios", "challenge": challenge}
        ).json()
        self.assertEqual(started["code"], 1, started)
        address = urlsplit(started["url"])
        browser = self.client_for(None)
        request_id, relay_state = self.request_of(browser.get(address.path + "?" + address.query))
        landed = self.finish_from(browser, self.post_acs(self.good(request_id), relay_state))
        location = urlsplit(landed["Location"])
        self.assertEqual((location.scheme, location.netloc), ("newsblur-auth", "sso"))
        handoff = parse_qs(location.query)["handoff"][0]
        completed = self.committed(
            lambda: app.post("/api/sso/complete", {"handoff": handoff, "verifier": verifier})
        )
        self.assertEqual(completed.json()["code"], 1, completed.content)
        self.assertIsNone(self.signed_in_as(browser))

    def test_a_provider_that_takes_only_a_post_gets_the_request_from_a_form_page(self):
        self.assertEqual(
            self.save_saml(metadata_xml=self.metadata(services=[(sso_saml.BINDING_POST, IDP_SSO_URL)]))[
                "code"
            ],
            1,
        )
        page = self.start()
        self.assertEqual((page.status_code, page["Referrer-Policy"]), (200, "no-referrer"))
        content = page.content.decode("utf-8")
        self.assertIn('action="%s"' % IDP_SSO_URL, content)
        request = base64.b64decode(self.form_value(page, "SAMLRequest")).decode("utf-8")
        request_id = re.search(r' ID="([^"]+)"', request).group(1)
        posted = self.post_acs(self.good(request_id), self.form_value(page, "RelayState"))
        self.assertEqual(self.page_reason(self.finish_from(self.owner_browser, posted)), "")


@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_TeamSSOSamlDoors(SSOSamlMixin, TestCase):
    def test_the_acs_and_the_metadata_are_rate_limited(self):
        self.rate_limited.return_value = True
        self.assertEqual(self.post_acs(self.response(self.assertion())).status_code, 429)
        self.assertEqual(
            self.client_for(None).get("/sso/saml/%s/metadata" % self.connection.public_id).status_code, 429
        )

    def test_an_account_that_doesnt_use_saml_never_imports_pysaml2(self):
        code = (
            "import sys, django; django.setup(); from django.urls import resolve; "
            "[resolve(path) for path in ('/', '/team/sso', '/sso/start/abcdefghijklmnop', "
            "'/sso/saml/abcdefghijklmnop/acs', '/api/sso/start')]; "
            "import apps.team.tasks, apps.team.sso_saml, apps.api.sso; "
            "print(sorted(name for name in sys.modules if name.split('.')[0] in ('saml2', 'xmlschema')))"
        )
        ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
        self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])
        self.assertEqual(ran.stdout.strip().splitlines()[-1], "[]")


@sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)
class Test_TeamSSOSamlDailyRefresh(SSOSamlMixin, TestCase):
    def refresh(self):
        from apps.team.tasks import RefreshTeamSSOMetadata

        RefreshTeamSSOMetadata()

    def test_a_metadata_address_takes_the_providers_rotation_and_a_failure_keeps_the_last_good_metadata(self):
        self.provider.answers[METADATA_URL] = FakeResponse(body=self.metadata().encode("utf-8"))
        self.assertEqual(self.save_saml(metadata_url=METADATA_URL)["code"], 1)
        self.assertEqual(self.reason_of(self.good), "")
        tested = self.row().tested_date
        rotated = self.metadata(certificates=[self.idp.body, self.rotated.body])
        self.provider.answers[METADATA_URL] = FakeResponse(body=rotated.encode("utf-8"))
        self.refresh()
        row = self.row()
        self.assertEqual((len(row.idp_certificates), row.tested_date, row.failing_since), (2, tested, None))
        self.assertEqual(self.reason_of(lambda request_id: self.good(request_id, signer=self.rotated)), "")

        for failure, reason in (
            (requests.ConnectionError("no answer"), "unreachable"),
            (
                FakeResponse(body=self.metadata(entity_id="https://idp.evil.example").encode("utf-8")),
                "entity_id_changed",
            ),
            (FakeResponse(body=b"<not metadata"), "metadata_invalid"),
        ):
            self.provider.answers[METADATA_URL] = failure
            self.refresh()
            row = self.row()
            self.assertEqual(
                (row.check_error, row.idp_entity_id, len(row.idp_certificates)), (reason, IDP_ENTITY_ID, 2)
            )
            self.assertIsNotNone(row.failing_since)
        self.assertEqual([action for action, _ in self.sso_actions()].count("sso_check_failing"), 1)
        self.provider.answers[METADATA_URL] = FakeResponse(body=self.metadata().encode("utf-8"))
        self.refresh()
        row = self.row()
        self.assertEqual((row.check_error, row.failing_since, len(row.idp_certificates)), (None, None, 1))
        self.assertEqual([action for action, _ in self.sso_actions()].count("sso_check_recovered"), 1)

    def test_a_provider_saved_without_an_address_is_never_fetched(self):
        self.refresh()
        self.assertEqual(self.provider.attempts, [])
        self.assertIsNone(self.row().check_error)
