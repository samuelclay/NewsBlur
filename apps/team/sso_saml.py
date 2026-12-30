"""SAML 2.0 against a team's own identity provider (apps/team/models.py TeamSSOConnection with protocol saml): the
provider's metadata as the owner gives it (pasted, uploaded, at an address, or its three details typed by hand),
NewsBlur's own side for each team (its entity ID and metadata, its assertion consumer service, its sign on address),
the AuthnRequest a sign in started at NewsBlur sends, and the checks of the response the provider posts back
(check_response), which answer the same person apps/team/sso_oidc.py check_id_token answers.

pysaml2 checks the signatures and opens encrypted assertions with the xmlsec1 program, given the provider as saved
here, in memory, so nothing it does reads the network. It is imported only where a response is checked (_saml2), and
its loggers, which write whole documents, are silenced first. Every document is parsed with defusedxml, which refuses
a DTD, an entity and an external reference, and is at most MAX_DOCUMENT bytes. Around pysaml2, this module holds a
response to its own rules: exactly one assertion, read only once its signature (its own, or the response's that holds
it) was checked against a certificate saved for this connection; signatures only where SAML puts them; no ID twice;
the provider's entity ID as the issuer; NewsBlur's entity ID as the audience and its ACS as the destination and the
recipient; every time with SKEW seconds of skew; InResponseTo on the response and on every bearer confirmation, each
naming the request kept for this sign in; and each assertion used once (the cache, until it ends). Every response
checked here answers a request NewsBlur sent: a post to the ACS that answers no sign in kept for it is never read, and
only starts one (apps/team/sso_signin.py saml_acs). What goes wrong comes back as a reason word: nothing here logs a
document, a NameID, an email or a key.

NewsBlur's key pairs for encrypted assertions are settings.TEAM_SSO_SAML_KEYS, read with a default as
apps/team/channel_secrets.py reads its keys: a list, newest first, of {"private_key": PEM, "certificate": PEM}. The
first certificate is published in every team's metadata, and any of the keys opens an assertion. Without the setting,
or with any pair in it unreadable, no certificate is published and an encrypted assertion is refused with
encrypted_assertion."""

import base64
import binascii
import datetime
import hashlib
import logging
import re
import secrets
import time
import zlib
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
from xml.etree.ElementTree import ParseError
from xml.sax.saxutils import escape, quoteattr

import requests
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.urls import reverse

from apps.team import sso_oidc
from utils.url_safety import public_session

PROTOCOL = "urn:oasis:names:tc:SAML:2.0:protocol"
METADATA = "urn:oasis:names:tc:SAML:2.0:metadata"
ASSERTION = "urn:oasis:names:tc:SAML:2.0:assertion"
SIGNATURE = "http://www.w3.org/2000/09/xmldsig#"
ENCRYPTION = "http://www.w3.org/2001/04/xmlenc#"
BINDING_REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
BINDING_POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
STATUS_SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
NAMEID_UNSPECIFIED = "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"

# sso_saml.py: the most a metadata document, an uploaded file, a pasted one or a posted response may hold, in bytes.
MAX_DOCUMENT = 1024 * 1024
# sso_saml.py: a provider rotating its key lists two or three signing certificates; more is refused.
MAX_CERTIFICATES = 10
MAX_ENTITY_ID_LENGTH = 512
MAX_ADDRESS_LENGTH = 2048
MAX_ATTRIBUTE_NAME_LENGTH = 200
MAX_SUBJECT_LENGTH = 255
MAX_EMAIL_LENGTH = 254
MAX_NAME_LENGTH = 200
SKEW = 120
# sso_saml.py: an assertion is read for at most this long after it was issued, whatever its own times say, so the
# record that it was used (_first_use) never has to outlive it by more.
LONGEST_LIFETIME = 24 * 60 * 60
EXPIRING_WITHIN = datetime.timedelta(days=30)
FETCH_TIMEOUT = sso_oidc.FETCH_TIMEOUT

SUBJECT_NAMEID = "nameid"
SUBJECT_ATTRIBUTE = "attribute:"
EMAIL_ATTRIBUTES = ("email", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress")
DISPLAY_NAME_ATTRIBUTES = ("displayName",)
FIRST_NAME_ATTRIBUTES = (
    "firstName",
    "givenname",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/givenname",
)
LAST_NAME_ATTRIBUTES = (
    "lastName",
    "surname",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/surname",
)

# sso_saml.py: pysaml2's own loggers and its schema checker's, which write whole documents and the NameID.
QUIET_LOGGERS = ("saml2", "xmlschema")

# sso_saml.py: why the provider the owner gave can't be saved. apps/team/sso_views.py words each one.
SAML_DETAILS_MISSING = "saml_details_missing"
METADATA_TOO_LARGE = "metadata_too_large"
METADATA_INVALID = "metadata_invalid"
NO_IDENTITY_PROVIDER = "no_identity_provider"
SEVERAL_IDENTITY_PROVIDERS = "several_identity_providers"
NO_SIGN_IN_ADDRESS = "no_sign_in_address"
SIGN_IN_NOT_HTTPS = "sign_in_not_https"
NO_SIGNING_CERTIFICATE = "no_signing_certificate"
CERTIFICATE_MISSING = "certificate_missing"
CERTIFICATE_INVALID = "certificate_invalid"
CERTIFICATE_EXPIRED = "certificate_expired"
TOO_MANY_CERTIFICATES = "too_many_certificates"
ENTITY_ID_MISSING = "entity_id_missing"
INVALID_ENTITY_ID = "invalid_entity_id"
SIGN_IN_URL_MISSING = "sign_in_url_missing"
INVALID_METADATA_URL = "invalid_metadata_url"
INVALID_SUBJECT_SOURCE = "invalid_subject_source"
# sso_saml.py: the daily check found metadata naming another provider than the one saved (apps/team/sso_connection.py).
ENTITY_ID_CHANGED = "entity_id_changed"

# sso_saml.py: why a posted response is not a signed in person. apps/team/sso_connection.py TEST_MESSAGES words each.
PROVIDER_REFUSED = "provider_refused"
BAD_SIGNATURE = "bad_signature"
WRONG_ISSUER = sso_oidc.WRONG_ISSUER
WRONG_AUDIENCE = sso_oidc.WRONG_AUDIENCE
EXPIRED = sso_oidc.EXPIRED
WRONG_REQUEST = "wrong_request"
REPLAYED = "replayed"
ENCRYPTED_ASSERTION = "encrypted_assertion"
NO_SUBJECT = sso_oidc.NO_SUBJECT
RESPONSE_UNREADABLE = "response_unreadable"

INSTANT = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})?$")
PEM_CERTIFICATE = re.compile(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", re.S)

_xmlsec_path = []


def sp_entity_id(public_id):
    """NewsBlur's entity ID for one team's connection, which is also the address of its metadata."""
    return _address(reverse("sso-saml-metadata", kwargs={"public_id": public_id}))


def acs_url(public_id):
    """Where the team's provider posts its response (HTTP-POST)."""
    return _address(reverse("sso-saml-acs", kwargs={"public_id": public_id}))


def sign_on_url(public_id):
    """The team's sign on address, which a provider's app launcher opens (apps/team/sso_signin.py start)."""
    return _address(reverse("sso-start", kwargs={"public_id": public_id}))


def acs_pattern(public_id):
    """The ACS address as the regular expression OneLogin's "ACS URL Validator" asks for, slashes escaped."""
    return "^%s$" % re.escape(acs_url(public_id)).replace("/", "\\/")


def newsblur_details(public_id):
    """What the owner copies into their provider, as the Security tab prints it (apps/team/sso_connection.py)."""
    return {
        "entity_id": sp_entity_id(public_id),
        "acs_url": acs_url(public_id),
        "sign_on_url": sign_on_url(public_id),
        "metadata_url": sp_entity_id(public_id),
        "acs_url_pattern": acs_pattern(public_id),
    }


def key_pairs():
    """NewsBlur's key pairs for encrypted assertions, newest first, as [(private key PEM, certificate PEM)], from
    settings.TEAM_SSO_SAML_KEYS. Empty when it is unset, or when any pair can't be read or its certificate isn't its
    key's, so encryption is never half set up."""
    pairs = getattr(settings, "TEAM_SSO_SAML_KEYS", None)
    if isinstance(pairs, dict):
        pairs = [pairs]
    if not isinstance(pairs, (list, tuple)):
        return []
    usable = []
    for pair in pairs:
        try:
            key_pem, certificate_pem = pair["private_key"], pair["certificate"]
            key = serialization.load_pem_private_key(key_pem.encode("ascii"), password=None)
            certificate = x509.load_pem_x509_certificate(certificate_pem.encode("ascii"))
            matches = _public_bytes(key.public_key()) == _public_bytes(certificate.public_key())
        except (TypeError, KeyError, ValueError, AttributeError, UnicodeError):
            return []
        if not matches:
            return []
        usable.append((key_pem, certificate_pem))
    return usable


def sp_metadata(public_id):
    """NewsBlur's metadata for one team's connection, as bytes: its entity ID, its ACS for HTTP-POST, and the first
    certificate of key_pairs for encryption when there is one."""
    pairs = key_pairs()
    encryption = ""
    if pairs:
        encryption = (
            '<md:KeyDescriptor use="encryption"><ds:KeyInfo><ds:X509Data><ds:X509Certificate>%s'
            "</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>" % _base64_body(pairs[0][1])
        )
    document = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<md:EntityDescriptor xmlns:md="%s" xmlns:ds="%s" entityID=%s>'
        '<md:SPSSODescriptor AuthnRequestsSigned="false" WantAssertionsSigned="true" protocolSupportEnumeration="%s">'
        "%s<md:NameIDFormat>%s</md:NameIDFormat>"
        '<md:AssertionConsumerService Binding="%s" Location=%s index="0" isDefault="true"/>'
        "</md:SPSSODescriptor></md:EntityDescriptor>"
    ) % (
        METADATA,
        SIGNATURE,
        quoteattr(sp_entity_id(public_id)),
        PROTOCOL,
        encryption,
        NAMEID_UNSPECIFIED,
        BINDING_POST,
        quoteattr(acs_url(public_id)),
    )
    return document.encode("utf-8")


def clean_subject_source(value):
    """(subject_source, None) for how the owner says each person is named: "nameid" (also for nothing given), or
    "attribute:<name>" with a name; else (None, INVALID_SUBJECT_SOURCE)."""
    value = (value or "").strip()
    if not value or value == SUBJECT_NAMEID:
        return SUBJECT_NAMEID, None
    if value.startswith(SUBJECT_ATTRIBUTE):
        name = value[len(SUBJECT_ATTRIBUTE) :].strip()
        if name and len(name) <= MAX_ATTRIBUTE_NAME_LENGTH and name.isprintable():
            return SUBJECT_ATTRIBUTE + name, None
    return None, INVALID_SUBJECT_SOURCE


def clean_metadata_url(value):
    """(address, None) for a metadata address as the owner typed it: trimmed, https, with a host and no user; or
    (None, INVALID_METADATA_URL). Whether it is public is found when it is fetched (fetch_metadata)."""
    address = (value or "").strip()
    if not address or len(address) > MAX_ADDRESS_LENGTH or any(ch.isspace() for ch in address):
        return None, INVALID_METADATA_URL
    try:
        parts = urlsplit(address)
        hostname = parts.hostname
    except ValueError:
        return None, INVALID_METADATA_URL
    if parts.scheme != "https" or not hostname or parts.username or parts.password:
        return None, INVALID_METADATA_URL
    return address, None


def fetch_metadata(address):
    """(the document at address, None), or (None, reason): NOT_PUBLIC when the address it connects to isn't public,
    UNREACHABLE when it can't be fetched, answers other than 200 (a redirect is never followed) or takes longer than
    apps/team/sso_oidc.py FETCH_DEADLINE, METADATA_TOO_LARGE past MAX_DOCUMENT. One request through a
    utils/url_safety.py public_session, with FETCH_TIMEOUT, as apps/team/sso_oidc.py fetches a discovery document.
    """
    session = public_session(_adapter())
    try:
        try:
            response = session.get(address, timeout=FETCH_TIMEOUT, stream=True)
        except requests.RequestException as error:
            return None, sso_oidc.NOT_PUBLIC if sso_oidc._refused_as_private(error) else sso_oidc.UNREACHABLE
        except (OSError, ValueError):
            return None, sso_oidc.UNREACHABLE
        try:
            if response.status_code != 200:
                return None, sso_oidc.UNREACHABLE
            body, reason = sso_oidc._read_capped(response, MAX_DOCUMENT)
            if reason == sso_oidc.UNREADABLE:
                return None, METADATA_TOO_LARGE
            if reason:
                return None, reason
            return body, None
        except (requests.RequestException, OSError):
            return None, sso_oidc.UNREACHABLE
        finally:
            response.close()
    finally:
        session.close()


def parse_metadata(document):
    """(provider, None, None) for the provider's SAML metadata, or (None, reason, None), or (None, CERTIFICATE_EXPIRED,
    the day the last of its certificates ended). provider is {"entity_id", "sso_url", "binding", "certificates" (PEM,
    those not ended), "document" (the metadata as text)}. The metadata names one identity provider for SAML 2.0, with
    an https sign in address for HTTP-Redirect (preferred) or HTTP-POST and at most MAX_CERTIFICATES signing
    certificates, every one readable."""
    data, reason = _bounded(document, METADATA_TOO_LARGE)
    if reason:
        return None, reason, None
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        return None, METADATA_INVALID, None
    root, reason = _parsed(data, METADATA_INVALID)
    if reason:
        return None, reason, None
    entity_id, descriptor, reason = _identity_provider(root)
    if reason:
        return None, reason, None
    sso_url, binding, reason = _sign_in_service(descriptor)
    if reason:
        return None, reason, None
    texts = []
    for key_descriptor in descriptor.findall(_tag(METADATA, "KeyDescriptor")):
        if key_descriptor.get("use") not in (None, "signing"):
            continue
        texts.extend(_text(found) for found in key_descriptor.iter(_tag(SIGNATURE, "X509Certificate")))
    texts = [found for found in texts if found]
    if not texts:
        return None, NO_SIGNING_CERTIFICATE, None
    certificates, reason, ended = _certificates(texts)
    if reason:
        return None, reason, ended
    return (
        {
            "entity_id": entity_id,
            "sso_url": sso_url,
            "binding": binding,
            "certificates": certificates,
            "document": text,
        },
        None,
        None,
    )


def provider_typed(entity_id, sign_in_url, certificate):
    """(provider, None, None) for the provider's three details typed by hand, as parse_metadata answers it (its binding
    HTTP-Redirect, no document), or (None, reason, None), or (None, CERTIFICATE_EXPIRED, the day it ended). The
    certificate is PEM, one or more, or the base64 of one."""
    entity_id = (entity_id or "").strip()
    if not entity_id:
        return None, ENTITY_ID_MISSING, None
    if len(entity_id) > MAX_ENTITY_ID_LENGTH or any(ch.isspace() for ch in entity_id):
        return None, INVALID_ENTITY_ID, None
    sso_url = (sign_in_url or "").strip()
    if not sso_url:
        return None, SIGN_IN_URL_MISSING, None
    if not _is_https(sso_url):
        return None, SIGN_IN_NOT_HTTPS, None
    certificate = (certificate or "").strip()
    texts = PEM_CERTIFICATE.findall(certificate) if "-----BEGIN" in certificate else [certificate]
    texts = [text for text in texts if text.strip()]
    if not texts:
        return None, CERTIFICATE_MISSING, None
    certificates, reason, ended = _certificates(texts)
    if reason:
        return None, reason, ended
    return (
        {
            "entity_id": entity_id,
            "sso_url": sso_url,
            "binding": BINDING_REDIRECT,
            "certificates": certificates,
            "document": None,
        },
        None,
        None,
    )


def valid_until(certificates):
    """The latest day any of the saved certificates ends, or None."""
    ends = [_ends(_loaded(pem)) for pem in certificates or []]
    ends = [end for end in ends if end is not None]
    return max(ends) if ends else None


def ending_soon(certificates):
    """The day the saved certificates end, when the latest of them ends within EXPIRING_WITHIN, else None."""
    end = valid_until(certificates)
    if end is not None and end - datetime.datetime.now(datetime.timezone.utc) <= EXPIRING_WITHIN:
        return end
    return None


def new_request_id():
    """An AuthnRequest's ID: an XML name, so it starts with an underscore."""
    return "_" + secrets.token_hex(20)


def authn_request(connection, request_id):
    """The AuthnRequest a sign in started at NewsBlur sends the team's provider: unsigned, asking for the response at
    the team's ACS by HTTP-POST, NameID policy unspecified with AllowCreate."""
    return (
        '<samlp:AuthnRequest xmlns:samlp="%s" xmlns:saml="%s" ID=%s Version="2.0" IssueInstant="%s" '
        'Destination=%s AssertionConsumerServiceURL=%s ProtocolBinding="%s">'
        "<saml:Issuer>%s</saml:Issuer>"
        '<samlp:NameIDPolicy Format="%s" AllowCreate="true"/>'
        "</samlp:AuthnRequest>"
    ) % (
        PROTOCOL,
        ASSERTION,
        quoteattr(request_id),
        datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        quoteattr(connection.idp_sso_url),
        quoteattr(acs_url(connection.public_id)),
        BINDING_POST,
        escape(sp_entity_id(connection.public_id)),
        NAMEID_UNSPECIFIED,
    )


def redirect_address(connection, request_xml, relay_state):
    """The provider's sign in address with the request for HTTP-Redirect: deflated, base64, and the RelayState."""
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    deflated = compressor.compress(request_xml.encode("utf-8")) + compressor.flush()
    query = urlencode({"SAMLRequest": base64.b64encode(deflated).decode("ascii"), "RelayState": relay_state})
    separator = "&" if urlsplit(connection.idp_sso_url).query else "?"
    return connection.idp_sso_url + separator + query


def posted_request(request_xml):
    """The request as an HTTP-POST form sends it."""
    return base64.b64encode(request_xml.encode("utf-8")).decode("ascii")


def posts_sign_in(connection):
    """Whether the provider takes the request only by HTTP-POST: its saved metadata lists no HTTP-Redirect sign in
    address, so the one saved is for HTTP-POST. A provider typed by hand takes HTTP-Redirect."""
    if not connection.metadata_xml:
        return False
    root, reason = _parsed(connection.metadata_xml.encode("utf-8"), METADATA_INVALID)
    if reason:
        return False
    _, descriptor, reason = _identity_provider(root)
    if reason:
        return False
    sso_url, binding, reason = _sign_in_service(descriptor)
    return not reason and binding == BINDING_POST and sso_url == connection.idp_sso_url


def check_response(connection, encoded, request_id):
    """(the person, None) for the provider's response (SAMLResponse, base64) when it passes every check, the person
    being {"subject", "email", "name", "protocol": "saml"}; or (None, reason). request_id is the ID of the AuthnRequest
    kept for this sign in, which the response must answer. The order: the document (RESPONSE_UNREADABLE), its
    status (PROVIDER_REFUSED), its shape (BAD_SIGNATURE), the response's and then the assertion's issuer, audience,
    destination, recipient, times and request, pysaml2's check of the signatures and the opening of an encrypted
    assertion, the same rules again on the assertion it opened, the person (NO_SUBJECT), and last the record that the
    assertion was used (REPLAYED)."""
    document, reason = _decoded(encoded)
    if reason:
        return None, reason
    root, reason = _parsed(document, RESPONSE_UNREADABLE)
    if reason:
        return None, reason
    if root.tag != _tag(PROTOCOL, "Response"):
        return None, RESPONSE_UNREADABLE
    now = time.time()
    reason = (
        _status_refusal(root)
        or _shape_refusal(root, decrypted=False)
        or _response_refusal(root, connection, request_id, now)
    )
    if reason:
        return None, reason
    assertion = _only_assertion(root)
    encrypted = assertion.tag == _tag(ASSERTION, "EncryptedAssertion")
    keys = [key for key, _ in key_pairs()] if encrypted else []
    if encrypted and not keys:
        return None, ENCRYPTED_ASSERTION
    if not encrypted:
        reason, _ = _assertion_refusal(assertion, connection, request_id, now)
        if reason:
            return None, reason
    checked, reason = _verified(connection, document, keys, request_id)
    if reason:
        return None, reason
    if checked is None or checked.assertion is None or len(checked.assertions) != 1:
        # sso_saml.py: pysaml2 answers no assertion, raising nothing, for one no key opened; and any checked
        # response holding no assertion read is refused too, never taken as a person with no subject.
        return None, ENCRYPTED_ASSERTION if encrypted else BAD_SIGNATURE
    if encrypted:
        opened, reason = _parsed(_as_bytes(checked.xmlstr), BAD_SIGNATURE)
        if reason or _shape_refusal(opened, decrypted=True):
            return None, BAD_SIGNATURE
        assertion = _only_assertion(opened)
    reason, end = _assertion_refusal(assertion, connection, request_id, now)
    if reason:
        return None, reason
    if checked.assertion.id != assertion.get("ID") or _name_id(assertion) != _checked_name_id(checked):
        return None, BAD_SIGNATURE
    person, reason = _person(assertion, connection.subject_source)
    if reason:
        return None, reason
    if not _first_use(connection.public_id, assertion.get("ID"), end, now):
        return None, REPLAYED
    return person, None


def _address(path):
    return "https://%s%s" % (Site.objects.get_current().domain, path)


def _adapter():
    """The transport public_session mounts: None for its own PublicAddressAdapter. A test stands in for the provider
    here."""
    return None


def _public_bytes(public_key):
    return public_key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def _base64_body(pem):
    """A PEM certificate's base64, on one line, as an X509Certificate element holds it."""
    found = PEM_CERTIFICATE.search(pem)
    return "".join((found.group(1) if found else pem).split())


def _bounded(document, too_large):
    """(the document as bytes, None) when it holds at most MAX_DOCUMENT bytes, else (None, too_large)."""
    data = document.encode("utf-8") if isinstance(document, str) else bytes(document or b"")
    if len(data) > MAX_DOCUMENT:
        return None, too_large
    return data, None


def _parsed(data, unreadable):
    """(the document's root element, None), or (None, unreadable) for one that isn't XML or holds a DTD, an entity or
    an external reference (defusedxml)."""
    if not data:
        return None, unreadable
    try:
        return fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True), None
    except (ParseError, DefusedXmlException, ValueError, TypeError):
        return None, unreadable


def _identity_provider(root):
    """(entity ID, its IDPSSODescriptor for SAML 2.0, None), or (None, None, reason): the metadata names exactly one."""
    if root.tag == _tag(METADATA, "EntityDescriptor"):
        entities = [root]
    elif root.tag == _tag(METADATA, "EntitiesDescriptor"):
        entities = list(root.iter(_tag(METADATA, "EntityDescriptor")))
    else:
        return None, None, METADATA_INVALID
    found = []
    for entity in entities:
        for descriptor in entity.findall(_tag(METADATA, "IDPSSODescriptor")):
            if PROTOCOL in (descriptor.get("protocolSupportEnumeration") or "").split():
                found.append((entity, descriptor))
                break
    if not found:
        return None, None, NO_IDENTITY_PROVIDER
    if len(found) > 1:
        return None, None, SEVERAL_IDENTITY_PROVIDERS
    entity, descriptor = found[0]
    entity_id = (entity.get("entityID") or "").strip()
    if not entity_id or len(entity_id) > MAX_ENTITY_ID_LENGTH:
        return None, None, METADATA_INVALID
    return entity_id, descriptor, None


def _sign_in_service(descriptor):
    """(address, binding, None) of the provider's sign in for HTTP-Redirect, else for HTTP-POST, an https address of
    at most MAX_ADDRESS_LENGTH; or (None, None, NO_SIGN_IN_ADDRESS or SIGN_IN_NOT_HTTPS)."""
    services = descriptor.findall(_tag(METADATA, "SingleSignOnService"))
    listed = False
    for binding in (BINDING_REDIRECT, BINDING_POST):
        for service in services:
            if service.get("Binding") != binding:
                continue
            listed = True
            address = (service.get("Location") or "").strip()
            if _is_https(address):
                return address, binding, None
    return None, None, SIGN_IN_NOT_HTTPS if listed else NO_SIGN_IN_ADDRESS


def _is_https(address):
    if not address or len(address) > MAX_ADDRESS_LENGTH or any(ch.isspace() for ch in address):
        return False
    try:
        parts = urlsplit(address)
        return parts.scheme == "https" and bool(parts.hostname)
    except ValueError:
        return False


def _certificates(texts):
    """(the certificates as PEM, None, None) of those not ended, or (None, reason, None), or (None,
    CERTIFICATE_EXPIRED, the day the last ended). Every one must be readable, and there are at most MAX_CERTIFICATES.
    """
    bodies = []
    for text in texts:
        body = "".join(text.split())
        if body not in bodies:
            bodies.append(body)
    if len(bodies) > MAX_CERTIFICATES:
        return None, TOO_MANY_CERTIFICATES, None
    now = datetime.datetime.now(datetime.timezone.utc)
    kept, ends = [], []
    for body in bodies:
        try:
            certificate = x509.load_der_x509_certificate(base64.b64decode(body, validate=True))
        except (ValueError, TypeError, binascii.Error):
            return None, CERTIFICATE_INVALID, None
        end = _ends(certificate)
        if end is None:
            return None, CERTIFICATE_INVALID, None
        ends.append(end)
        if end > now:
            kept.append(certificate.public_bytes(serialization.Encoding.PEM).decode("ascii"))
    if not kept:
        return None, CERTIFICATE_EXPIRED, max(ends)
    return kept, None, None


def _loaded(pem):
    try:
        return x509.load_pem_x509_certificate(pem.encode("ascii"))
    except (ValueError, TypeError, AttributeError, UnicodeError):
        return None


def _ends(certificate):
    if certificate is None:
        return None
    try:
        return certificate.not_valid_after_utc
    except (ValueError, AttributeError):
        return None


def _decoded(encoded):
    """(the posted response's XML, None), or (None, RESPONSE_UNREADABLE) when it isn't base64 or passes
    MAX_DOCUMENT."""
    if not isinstance(encoded, str) or not encoded or len(encoded) > MAX_DOCUMENT * 2:
        return None, RESPONSE_UNREADABLE
    try:
        document = base64.b64decode("".join(encoded.split()), validate=True)
    except (ValueError, binascii.Error):
        return None, RESPONSE_UNREADABLE
    if not document or len(document) > MAX_DOCUMENT:
        return None, RESPONSE_UNREADABLE
    return document, None


def _status_refusal(root):
    status = root.find(_tag(PROTOCOL, "Status"))
    code = status.find(_tag(PROTOCOL, "StatusCode")) if status is not None else None
    if code is None or code.get("Value") != STATUS_SUCCESS:
        return PROVIDER_REFUSED
    return None


def _shape_refusal(root, decrypted):
    """BAD_SIGNATURE for a response whose shape lets what is read differ from what was signed, else None: exactly one
    assertion in the whole document, a child of the response (or, once opened, of its one EncryptedAssertion), with
    nothing still encrypted; no ID twice; and a signature only as a child of the response or of that assertion.
    """
    plain = [found for found in root.iter(_tag(ASSERTION, "Assertion"))]
    wrapped = [found for found in root.iter(_tag(ASSERTION, "EncryptedAssertion"))]
    children = list(root)
    if decrypted:
        if (
            len(wrapped) != 1
            or wrapped[0] not in children
            or len(plain) != 1
            or plain[0] not in list(wrapped[0])
        ):
            return BAD_SIGNATURE
        if any(True for _ in root.iter(_tag(ENCRYPTION, "EncryptedData"))):
            return BAD_SIGNATURE
    elif len(plain) + len(wrapped) != 1 or (plain + wrapped)[0] not in children:
        return BAD_SIGNATURE
    ids = [element.get("ID") for element in root.iter() if element.get("ID") is not None]
    if len(ids) != len(set(ids)):
        return BAD_SIGNATURE
    holders = (root, plain[0]) if plain else (root,)
    for parent in root.iter():
        for child in parent:
            if child.tag == _tag(SIGNATURE, "Signature") and not any(parent is holder for holder in holders):
                return BAD_SIGNATURE
    return None


def _only_assertion(root):
    for child in root:
        if child.tag == _tag(ASSERTION, "Assertion"):
            return child
        if child.tag == _tag(ASSERTION, "EncryptedAssertion"):
            inner = child.find(_tag(ASSERTION, "Assertion"))
            return inner if inner is not None else child
    return None


def _response_refusal(root, connection, request_id, now):
    """The rules the response itself is held to, where it says anything: its issuer, its destination, the request it
    answers and when it was issued. These only refuse: what is let in is read from the assertion."""
    issuer = root.find(_tag(ASSERTION, "Issuer"))
    if issuer is not None and _text(issuer) != connection.idp_entity_id:
        return WRONG_ISSUER
    destination = root.get("Destination")
    if destination is not None and destination != acs_url(connection.public_id):
        return WRONG_AUDIENCE
    issued = _instant(root.get("IssueInstant"))
    if issued is None or issued > now + SKEW:
        return EXPIRED
    if not _answers(root.get("InResponseTo"), request_id):
        return WRONG_REQUEST
    return None


def _assertion_refusal(assertion, connection, request_id, now):
    """(None, the moment it ends) for an assertion that holds to every rule, else (reason, None): its issuer is the
    provider's entity ID; every audience restriction (there must be one) names NewsBlur's entity ID; it has a bearer
    confirmation, and each one's recipient is the ACS; it was issued, starts and ends within SKEW of now, each bearer
    confirmation saying when it ends; and each bearer confirmation answers request_id.
    """
    if _text(assertion.find(_tag(ASSERTION, "Issuer"))) != connection.idp_entity_id:
        return WRONG_ISSUER, None
    conditions = assertion.find(_tag(ASSERTION, "Conditions"))
    restrictions = (
        conditions.findall(_tag(ASSERTION, "AudienceRestriction")) if conditions is not None else []
    )
    audience = sp_entity_id(connection.public_id)
    if not restrictions or any(
        audience not in [_text(found) for found in restriction.findall(_tag(ASSERTION, "Audience"))]
        for restriction in restrictions
    ):
        return WRONG_AUDIENCE, None
    subject = assertion.find(_tag(ASSERTION, "Subject"))
    confirmations = [
        found.find(_tag(ASSERTION, "SubjectConfirmationData"))
        for found in (subject.findall(_tag(ASSERTION, "SubjectConfirmation")) if subject is not None else [])
        if found.get("Method") == BEARER
    ]
    acs = acs_url(connection.public_id)
    if not confirmations or any(data is None or data.get("Recipient") != acs for data in confirmations):
        return WRONG_AUDIENCE, None
    issued = _instant(assertion.get("IssueInstant"))
    if issued is None or issued > now + SKEW:
        return EXPIRED, None
    starts, ends = [], [issued + LONGEST_LIFETIME]
    for data in confirmations:
        ends.append(_instant(data.get("NotOnOrAfter")))
        if data.get("NotBefore") is not None:
            starts.append(_instant(data.get("NotBefore")))
    if conditions.get("NotOnOrAfter") is not None:
        ends.append(_instant(conditions.get("NotOnOrAfter")))
    if conditions.get("NotBefore") is not None:
        starts.append(_instant(conditions.get("NotBefore")))
    for statement in assertion.findall(_tag(ASSERTION, "AuthnStatement")):
        if statement.get("SessionNotOnOrAfter") is not None:
            ends.append(_instant(statement.get("SessionNotOnOrAfter")))
    if any(moment is None for moment in starts + ends):
        return EXPIRED, None
    if any(start > now + SKEW for start in starts) or min(ends) <= now - SKEW:
        return EXPIRED, None
    if not all(_answers(data.get("InResponseTo"), request_id) for data in confirmations):
        return WRONG_REQUEST, None
    return None, min(ends)


def _answers(said, request_id):
    """Whether an InResponseTo is there and names the request kept for this sign in."""
    if not said or not request_id:
        return False
    return secrets.compare_digest(said.encode("utf-8"), request_id.encode("utf-8"))


def _instant(value):
    """A SAML time (xs:dateTime, UTC when it names no zone) as seconds since the epoch, or None."""
    found = INSTANT.match((value or "").strip())
    if not found:
        return None
    try:
        moment = datetime.datetime(*[int(part) for part in found.groups()[:6]], tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    seconds = moment.timestamp()
    if found.group(7):
        seconds += float("0." + found.group(7))
    zone = found.group(8)
    if zone and zone != "Z":
        offset = int(zone[1:3]) * 3600 + int(zone[4:6]) * 60
        seconds -= offset if zone[0] == "+" else -offset
    return seconds


def _verified(connection, document, keys, request_id):
    """(pysaml2's checked response, None), or (None, reason): its signatures checked against the connection's saved
    certificates alone, one of the response or the assertion signed, an encrypted assertion opened with keys, and
    the response answering request_id, the one request pysaml2 is told is outstanding.
    """
    saml2 = _saml2()
    config = saml2.config.SPConfig()
    config.load(
        {
            "entityid": sp_entity_id(connection.public_id),
            "xmlsec_binary": _xmlsec_binary(saml2),
            "crypto_backend": "xmlsec1",
            "metadata": {"inline": [_provider_metadata(connection)]},
            "accepted_time_diff": SKEW,
            "only_use_keys_in_metadata": True,
            "allow_unknown_attributes": True,
            "delete_tmpfiles": True,
            "service": {
                "sp": {
                    "endpoints": {
                        "assertion_consumer_service": [(acs_url(connection.public_id), BINDING_POST)]
                    },
                    "want_response_signed": False,
                    "want_assertions_signed": False,
                    "want_assertions_or_response_signed": True,
                    # sso_saml.py: _response_refusal and _assertion_refusal hold InResponseTo to the request kept for
                    # this sign in first; pysaml2 holds the response to it again.
                    "allow_unsolicited": False,
                    "authn_requests_signed": False,
                }
            },
        }
    )
    client = saml2.client.Saml2Client(config=config)
    certificates = {request_id: [{"key": key} for key in keys]} if keys else None
    try:
        checked = client.parse_authn_request_response(
            base64.b64encode(document).decode("ascii"),
            BINDING_POST,
            outstanding={request_id: acs_url(connection.public_id)},
            outstanding_certs=certificates,
        )
    except Exception as error:
        # sso_saml.py: pysaml2 refuses with many classes, plain Exception among them; each becomes a reason word.
        return None, _reason_of(saml2, error)
    return checked, None


def _reason_of(saml2, error):
    if isinstance(error, saml2.sigver.MissingKey):
        return WRONG_ISSUER
    if isinstance(error, (saml2.sigver.SigverError, saml2.response.IncorrectlySigned)):
        return BAD_SIGNATURE
    if isinstance(error, saml2.response.StatusError):
        return PROVIDER_REFUSED
    if isinstance(error, saml2.response.UnsolicitedResponse):
        return WRONG_REQUEST
    if isinstance(error, (saml2.validate.ToEarly, saml2.validate.ResponseLifetimeExceed)):
        return EXPIRED
    # sso_saml.py: anything else pysaml2 refuses (an AuthnStatement missing, a schema it doesn't accept) is a response
    # NewsBlur couldn't read.
    return RESPONSE_UNREADABLE


def _saml2():
    """pysaml2's modules, imported here on first use and never at the load of a module every request loads, with its
    loggers silenced before anything of it runs, and again once its modules made theirs."""
    _silence()
    import saml2.client
    import saml2.config
    import saml2.response
    import saml2.sigver
    import saml2.validate

    _silence()
    return SimpleNamespace(
        client=saml2.client,
        config=saml2.config,
        response=saml2.response,
        sigver=saml2.sigver,
        validate=saml2.validate,
    )


def _silence():
    """Every logger of QUIET_LOGGERS and below them turned off. Disabled, a logger makes no record whatever level its
    library sets on it later (xmlschema sets its own while it builds a schema), and it hands none on."""
    names = [
        name
        for name in list(logging.Logger.manager.loggerDict)
        if any(name == quiet or name.startswith(quiet + ".") for quiet in QUIET_LOGGERS)
    ]
    for name in set(names) | set(QUIET_LOGGERS):
        quiet = logging.getLogger(name)
        quiet.disabled = True
        quiet.propagate = False
        quiet.setLevel(logging.CRITICAL + 1)


def _xmlsec_binary(saml2):
    if not _xmlsec_path:
        _xmlsec_path.append(saml2.sigver.get_xmlsec_binary())
    return _xmlsec_path[0]


def _provider_metadata(connection):
    """The provider as saved here (its entity ID, sign in address and signing certificates), as the metadata pysaml2
    reads in memory. The owner's own metadata document is never given to pysaml2."""
    keys = "".join(
        '<md:KeyDescriptor use="signing"><ds:KeyInfo><ds:X509Data><ds:X509Certificate>%s</ds:X509Certificate>'
        "</ds:X509Data></ds:KeyInfo></md:KeyDescriptor>" % _base64_body(pem)
        for pem in connection.idp_certificates or []
    )
    return (
        '<md:EntityDescriptor xmlns:md="%s" xmlns:ds="%s" entityID=%s>'
        '<md:IDPSSODescriptor protocolSupportEnumeration="%s">%s'
        '<md:SingleSignOnService Binding="%s" Location=%s/></md:IDPSSODescriptor></md:EntityDescriptor>'
    ) % (
        METADATA,
        SIGNATURE,
        quoteattr(connection.idp_entity_id),
        PROTOCOL,
        keys,
        BINDING_REDIRECT,
        quoteattr(connection.idp_sso_url),
    )


def _as_bytes(text):
    return text.encode("utf-8") if isinstance(text, str) else bytes(text or b"")


def _name_id(assertion):
    subject = assertion.find(_tag(ASSERTION, "Subject"))
    return _text(subject.find(_tag(ASSERTION, "NameID"))) if subject is not None else None


def _checked_name_id(checked):
    subject = checked.assertion.subject
    name_id = subject.name_id if subject is not None else None
    return (name_id.text or "").strip() or None if name_id is not None else None


def _person(assertion, subject_source):
    """(the person, None) the assertion names, or (None, NO_SUBJECT). The subject is the NameID, or the first value of
    the attribute subject_source names; the email is the email attribute, else the emailaddress claim, else a NameID
    that is an email address; the name, for the test's result only, from the name attributes."""
    name_id = _name_id(assertion)
    attributes = _attributes(assertion)
    if (subject_source or "").startswith(SUBJECT_ATTRIBUTE):
        subject = _first(attributes, (subject_source[len(SUBJECT_ATTRIBUTE) :],))
    else:
        subject = name_id
    if not subject or len(subject) > MAX_SUBJECT_LENGTH:
        return None, NO_SUBJECT
    email = _first(attributes, EMAIL_ATTRIBUTES) or (name_id if name_id and "@" in name_id else None)
    name = _first(attributes, DISPLAY_NAME_ATTRIBUTES) or " ".join(
        part
        for part in (_first(attributes, FIRST_NAME_ATTRIBUTES), _first(attributes, LAST_NAME_ATTRIBUTES))
        if part
    )
    return (
        {
            "subject": subject,
            "email": email[:MAX_EMAIL_LENGTH] if email else None,
            "name": name[:MAX_NAME_LENGTH] or None,
            "protocol": "saml",
        },
        None,
    )


def _attributes(assertion):
    """{name: [values]} of the assertion's attributes, each under its Name and its FriendlyName."""
    found = {}
    for statement in assertion.findall(_tag(ASSERTION, "AttributeStatement")):
        for attribute in statement.findall(_tag(ASSERTION, "Attribute")):
            values = [_text(value) for value in attribute.findall(_tag(ASSERTION, "AttributeValue"))]
            values = [value for value in values if value]
            for name in (attribute.get("Name"), attribute.get("FriendlyName")):
                if name:
                    found.setdefault(name, []).extend(values)
    return found


def _first(attributes, names):
    for name in names:
        values = attributes.get(name)
        if values:
            return values[0]
    return None


def _first_use(public_id, assertion_id, end, now):
    """Whether this is the first time the assertion is used: one cache write that only succeeds once, kept until the
    assertion ends plus SKEW."""
    digest = hashlib.sha256((assertion_id or "").encode("utf-8")).hexdigest()
    seconds = max(1, int(end - now + SKEW) + 1)
    return cache.add("sso:seen:%s:%s" % (public_id, digest), True, seconds)


def _tag(namespace, name):
    return "{%s}%s" % (namespace, name)


def _text(element):
    """An element's text trimmed, or None for none; an element holding other elements has no one text to read, so
    None too."""
    if element is None or element.text is None or len(element):
        return None
    return element.text.strip() or None
