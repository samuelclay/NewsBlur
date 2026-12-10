"""OpenID Connect against a team's own identity provider (apps/team/models.py TeamSSOConnection): the provider's
discovery document, the address a sign in starts at (the authorization code flow with PKCE, S256), the code's exchange
for tokens, and the checks of the id token, with the provider's signing keys kept for an hour.

Every address here was typed by a team's owner or read from their provider, so every fetch goes through a
utils/url_safety.py public_session, which checks the address each connection reaches is public before anything is sent
on it, follows no redirect and ignores the environment's proxies; each has FETCH_TIMEOUT and reads at most MAX_BODY
bytes. Every endpoint the discovery document names must be https and public when it is saved, too. Nothing here logs,
raises or answers the client secret, a code or a token: what can go wrong comes back as a reason word."""

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit, urlunsplit

import jwt
import requests
from django.core.cache import cache

from utils.url_safety import (
    BLOCKED_PRIVATE_URL_MESSAGE,
    UnsafeUrlError,
    public_session,
    validate_public_url,
)

FETCH_TIMEOUT = 10
# sso_oidc.py: the longest a fetch may take in all, however slowly its answer arrives.
FETCH_DEADLINE = 2 * FETCH_TIMEOUT
MAX_BODY = 256 * 1024
READ_CHUNK = 16 * 1024
WELL_KNOWN = "/.well-known/openid-configuration"
SCOPE = "openid email profile"
MAX_ISSUER_LENGTH = 512
MAX_ADDRESS_LENGTH = 2048
MAX_TOKEN_LENGTH = 64 * 1024
MAX_KEYS = 50

# sso_oidc.py: the id token algorithms NewsBlur accepts, of those the provider's discovery document lists. Never none,
# never an HMAC one, whose key would be the client secret.
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "ES256")
DEFAULT_ALGORITHMS = ("RS256",)
LEEWAY = 120

AUTH_BASIC = "client_secret_basic"
AUTH_POST = "client_secret_post"

KEYS_SECONDS = 3600
KEYS_REFETCH_SECONDS = 60

# sso_oidc.py: what goes wrong, as reason words. The views word each one (apps/team/sso_views.py for a save,
# apps/team/sso_connection.py TEST_MESSAGES for a test sign in).
INVALID_ISSUER = "invalid_issuer"
NOT_PUBLIC = "not_public"
UNREACHABLE = "unreachable"
DISCOVERY_INVALID = "discovery_invalid"
ISSUER_MISMATCH = "issuer_mismatch"
ENDPOINT_NOT_HTTPS = "endpoint_not_https"
ENDPOINT_NOT_PUBLIC = "endpoint_not_public"
ENDPOINT_UNREACHABLE = "endpoint_unreachable"
AUTH_METHOD_UNSUPPORTED = "auth_method_unsupported"
ALGORITHM_UNSUPPORTED = "algorithm_unsupported"
TOKEN_FAILED = "token_failed"
KEYS_UNAVAILABLE = "keys_unavailable"
BAD_TOKEN = "bad_token"
WRONG_ISSUER = "wrong_issuer"
WRONG_AUDIENCE = "wrong_audience"
EXPIRED = "expired"
NONCE_MISMATCH = "nonce_mismatch"
NO_SUBJECT = "no_subject"

# sso_oidc.py: a fetch that answered, but not with a JSON document NewsBlur can read: not 200, longer than MAX_BODY,
# or not JSON. Each caller says what that means for it.
UNREADABLE = "unreadable"

ENDPOINTS = ("authorization_endpoint", "token_endpoint", "jwks_uri")


def clean_issuer(value):
    """(issuer, None) for an issuer address as the owner typed it: trimmed, https, with a host and no query, fragment
    or user; or (None, INVALID_ISSUER)."""
    issuer = (value or "").strip()
    if not issuer or len(issuer) > MAX_ISSUER_LENGTH or any(ch.isspace() for ch in issuer):
        return None, INVALID_ISSUER
    try:
        parts = urlsplit(issuer)
        hostname = parts.hostname
    except ValueError:
        return None, INVALID_ISSUER
    if parts.scheme != "https" or not hostname or parts.query or parts.fragment or parts.username:
        return None, INVALID_ISSUER
    return issuer, None


def issuer_host(issuer):
    """The host of an issuer address, as Activity names a provider, or an empty string."""
    try:
        return urlsplit(issuer or "").hostname or ""
    except ValueError:
        return ""


def read_discovery(issuer):
    """The provider's discovery document from <issuer>/.well-known/openid-configuration, as (document, None, None), the
    document holding only what a sign in needs; or (None, reason, None), or (None, ISSUER_MISMATCH, the issuer the
    document names). The document must name the issuer typed (a trailing slash aside), three https endpoints that are
    public, a client secret way of authenticating, and an algorithm in ALGORITHMS."""
    data, reason = _fetch_json("GET", issuer.rstrip("/") + WELL_KNOWN)
    if reason == UNREADABLE:
        return None, DISCOVERY_INVALID, None
    if reason:
        return None, reason, None
    if not isinstance(data, dict):
        return None, DISCOVERY_INVALID, None
    named = data.get("issuer")
    if not isinstance(named, str) or not named or len(named) > MAX_ISSUER_LENGTH:
        return None, DISCOVERY_INVALID, None
    if named.rstrip("/") != issuer.rstrip("/"):
        return None, ISSUER_MISMATCH, named
    document = {"issuer": named}
    for name in ENDPOINTS:
        address = data.get(name)
        if not isinstance(address, str) or not address or len(address) > MAX_ADDRESS_LENGTH:
            return None, DISCOVERY_INVALID, None
        reason = _endpoint_refusal(address)
        if reason:
            return None, reason, None
        document[name] = address
    methods = _strings(data.get("token_endpoint_auth_methods_supported"), [AUTH_BASIC])
    if AUTH_BASIC not in methods and AUTH_POST not in methods:
        return None, AUTH_METHOD_UNSUPPORTED, None
    algorithms = _strings(data.get("id_token_signing_alg_values_supported"), list(DEFAULT_ALGORITHMS))
    if not any(algorithm in algorithms for algorithm in ALGORITHMS):
        return None, ALGORITHM_UNSUPPORTED, None
    document["token_endpoint_auth_methods_supported"] = methods
    document["id_token_signing_alg_values_supported"] = algorithms
    return document, None, None


def pkce_pair():
    """(verifier, challenge) for PKCE with S256: the verifier is sent with the code, its challenge with the sign in."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_address(discovery, client_id, redirect_uri, state, nonce, code_challenge, login_hint=None):
    """The provider's authorization endpoint with a sign in's parameters added to any it already carries. login_hint,
    when given, is OpenID Connect's: the email the person typed, which the provider may fill in for them; who they are
    still comes only from the provider's checked answer (apps/team/sso_signin.py clean_hint bounds it)."""
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if login_hint:
        params["login_hint"] = login_hint
    parts = urlsplit(discovery["authorization_endpoint"])
    query = [
        (name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True) if name not in params
    ]
    query.extend(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def exchange_code(discovery, client_id, client_secret, code, redirect_uri, code_verifier):
    """(id token, None) for the code the provider sent back, from its token endpoint, or (None, reason). The client
    authenticates with HTTP Basic (client_secret_basic, its parts form encoded as RFC 6749 asks) unless the provider
    lists only client_secret_post."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    methods = discovery.get("token_endpoint_auth_methods_supported") or [AUTH_BASIC]
    auth = None
    if AUTH_BASIC not in methods and AUTH_POST in methods:
        data["client_id"] = client_id
        data["client_secret"] = client_secret
    else:
        auth = (quote_plus(client_id), quote_plus(client_secret))
    answer, reason = _fetch_json(
        "POST", discovery["token_endpoint"], data=data, auth=auth, headers={"Accept": "application/json"}
    )
    if reason in (NOT_PUBLIC, UNREACHABLE):
        return None, reason
    token = answer.get("id_token") if isinstance(answer, dict) else None
    if reason or not isinstance(token, str) or not token:
        return None, TOKEN_FAILED
    return token, None


def check_id_token(connection_id, discovery, client_id, token, nonce):
    """(the person, None) for an id token that passes every check, the person being {"subject", "email", "name", "hd"}
    and "email_verified" when the token has that claim; or (None, reason). email_verified is passed on as the provider
    gave it, and hd (the organization the provider says the account belongs to) when it is a string:
    apps/team/sso_people.py vouched_email decides what they mean for the email. The checks: an algorithm in ALGORITHMS
    that discovery lists; the key named by kid in the provider's keys (signing_key); iss equal to discovery's issuer;
    aud holding the client id, and azp equal to it when aud holds several or azp is there at all; exp and iat with
    LEEWAY seconds of leeway; nonce equal to the sign in's; and sub.
    """
    if not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH:
        return None, BAD_TOKEN
    try:
        header = jwt.get_unverified_header(token)
    except (jwt.PyJWTError, ValueError, TypeError):
        return None, BAD_TOKEN
    algorithm = header.get("alg")
    if algorithm not in allowed_algorithms(discovery):
        return None, BAD_TOKEN
    kid = header.get("kid")
    key, reason = signing_key(
        connection_id, discovery["jwks_uri"], kid if isinstance(kid, str) else None, algorithm
    )
    if reason:
        return None, reason
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=[algorithm],
            audience=client_id,
            issuer=discovery["issuer"],
            leeway=LEEWAY,
            options={"require": ["iss", "aud", "exp", "iat"]},
        )
    except jwt.MissingRequiredClaimError as error:
        return None, {"iss": WRONG_ISSUER, "aud": WRONG_AUDIENCE}.get(error.claim, BAD_TOKEN)
    except (jwt.ExpiredSignatureError, jwt.ImmatureSignatureError):
        return None, EXPIRED
    except jwt.InvalidIssuerError:
        return None, WRONG_ISSUER
    except jwt.InvalidAudienceError:
        return None, WRONG_AUDIENCE
    except (jwt.PyJWTError, ValueError, TypeError):
        return None, BAD_TOKEN
    audiences = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
    azp = claims.get("azp")
    if (len(audiences) > 1 or azp is not None) and azp != client_id:
        return None, WRONG_AUDIENCE
    issued = claims.get("iat")
    if isinstance(issued, bool) or not isinstance(issued, (int, float)):
        return None, BAD_TOKEN
    if issued > _now() + LEEWAY:
        return None, EXPIRED
    said = claims.get("nonce")
    if not isinstance(said, str) or not secrets.compare_digest(said.encode("utf-8"), nonce.encode("utf-8")):
        return None, NONCE_MISMATCH
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        return None, NO_SUBJECT
    person = {
        "subject": subject,
        "email": _text(claims.get("email")),
        "name": _name(claims),
        "hd": _text(claims.get("hd")),
    }
    if "email_verified" in claims:
        # sso_oidc.py: kept only when the provider sent it, since one that says nothing (Microsoft Entra ID) is read
        # differently from one that says false.
        person["email_verified"] = claims["email_verified"]
    return person, None


def allowed_algorithms(discovery):
    listed = discovery.get("id_token_signing_alg_values_supported") or DEFAULT_ALGORITHMS
    return [algorithm for algorithm in ALGORITHMS if algorithm in listed]


def signing_key(connection_id, jwks_uri, kid, algorithm):
    """(the key, None) that signs a token whose header names kid, from the provider's keys as kept for this
    connection, or (None, reason). The keys are kept KEYS_SECONDS; a kid not among them fetches them again, but at most
    once in KEYS_REFETCH_SECONDS for a connection, so made up kids never make NewsBlur fetch in a loop. A token without
    a kid uses the provider's one key, when it has only one."""
    name = _keys_name(connection_id)
    kept = cache.get(name)
    if isinstance(kept, dict) and kept.get("jwks_uri") == jwks_uri:
        key = _find_key(kept.get("keys"), kid, algorithm)
        if key is not None:
            return key, None
        if _now() - kept.get("fetched", 0) < KEYS_REFETCH_SECONDS:
            return None, BAD_TOKEN if kept.get("keys") is not None else KEYS_UNAVAILABLE
    keys, reason = _fetch_json("GET", jwks_uri)
    cache.set(name, {"jwks_uri": jwks_uri, "keys": None if reason else keys, "fetched": _now()}, KEYS_SECONDS)
    if reason == NOT_PUBLIC:
        return None, NOT_PUBLIC
    if reason:
        return None, KEYS_UNAVAILABLE
    key = _find_key(keys, kid, algorithm)
    return (key, None) if key is not None else (None, BAD_TOKEN)


def forget_keys(connection_id):
    """Drops the provider's keys kept for a connection whose provider changed or went."""
    cache.delete(_keys_name(connection_id))


def _keys_name(connection_id):
    return "sso:keys:%s" % connection_id


def _find_key(keys, kid, algorithm):
    """The public key for algorithm among a JWKS's signing keys, by kid, or the only one when kid is None."""
    if not isinstance(keys, dict) or not isinstance(keys.get("keys"), list):
        return None
    found = []
    for entry in keys["keys"][:MAX_KEYS]:
        if not isinstance(entry, dict) or entry.get("use") not in (None, "sig"):
            continue
        if entry.get("alg") not in (None, algorithm):
            continue
        if kid is not None and entry.get("kid") != kid:
            continue
        try:
            found.append(jwt.PyJWK(entry, algorithm=algorithm).key)
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
            continue
    if len(found) != 1:
        return None
    return found[0]


def _endpoint_refusal(address):
    """None for an endpoint NewsBlur may use: https, with a host, resolving to public addresses only."""
    try:
        parts = urlsplit(address)
        hostname = parts.hostname
    except ValueError:
        return DISCOVERY_INVALID
    if parts.scheme != "https" or not hostname:
        return ENDPOINT_NOT_HTTPS
    try:
        validate_public_url(address)
    except UnsafeUrlError as error:
        return ENDPOINT_NOT_PUBLIC if _is_private(error) else ENDPOINT_UNREACHABLE
    return None


def _fetch_json(method, url, **kwargs):
    """(the JSON document at url, None), or (None, NOT_PUBLIC, UNREACHABLE or UNREADABLE). One request through a
    utils/url_safety.py public_session, with FETCH_TIMEOUT and no redirect followed, refused as NOT_PUBLIC when the
    address it connects to isn't public, and at most MAX_BODY bytes read within FETCH_DEADLINE."""
    session = public_session(_adapter())
    try:
        try:
            response = session.request(method, url, timeout=FETCH_TIMEOUT, stream=True, **kwargs)
        except requests.RequestException as error:
            return None, NOT_PUBLIC if _refused_as_private(error) else UNREACHABLE
        except (OSError, ValueError):
            return None, UNREACHABLE
        try:
            if response.status_code != 200:
                return None, UNREADABLE
            body, reason = _read_capped(response)
            if reason:
                return None, reason
            return json.loads(body.decode("utf-8")), None
        except (requests.RequestException, OSError):
            return None, UNREACHABLE
        except (ValueError, UnicodeError):
            return None, UNREADABLE
        finally:
            response.close()
    finally:
        session.close()


def _refused_as_private(error):
    """Whether a request failed because utils/url_safety.py PublicAddressAdapter found the address it connected to
    private. The UnsafeUrlError it raises reaches here inside the errors urllib3 and requests wrap it in, so the
    error's arguments, cause and context are looked through for it."""
    pending = [error]
    looked = 0
    while pending and looked < 20:
        current = pending.pop()
        looked += 1
        if isinstance(current, UnsafeUrlError):
            return _is_private(current)
        linked = list(current.args) + [
            current.__cause__,
            current.__context__,
            getattr(current, "reason", None),
        ]
        pending.extend(item for item in linked if isinstance(item, BaseException))
    return False


def _adapter():
    """The transport public_session mounts: None for its own PublicAddressAdapter. A test stands in for the provider
    here."""
    return None


def _read_capped(response, limit=MAX_BODY):
    """(the answer's body, None), or (None, UNREADABLE) once it passes limit bytes (MAX_BODY, or what
    apps/team/sso_saml.py allows a SAML provider's metadata), or (None, UNREACHABLE) once reading it passes
    FETCH_DEADLINE. Reading stops there."""
    try:
        length = int(response.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        length = 0
    if length > limit:
        return None, UNREADABLE
    deadline = time.monotonic() + FETCH_DEADLINE
    body = bytearray()
    for chunk in response.iter_content(chunk_size=READ_CHUNK):
        body.extend(chunk)
        if len(body) > limit:
            return None, UNREADABLE
        if time.monotonic() > deadline:
            return None, UNREACHABLE
    return bytes(body), None


def _is_private(error):
    return str(error).startswith(BLOCKED_PRIVATE_URL_MESSAGE)


def _strings(value, default):
    """A discovery list of names, as at most 20 short strings, or default when the document leaves it out."""
    if value is None:
        return default
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and len(item) <= 64][:20]


def _text(value, limit=254):
    return value[:limit] if isinstance(value, str) and value else None


def _name(claims):
    name = _text(claims.get("name"), 200)
    if name:
        return name
    parts = [_text(claims.get(part), 100) for part in ("given_name", "family_name")]
    return " ".join(part for part in parts if part) or None


def _now():
    return time.time()
