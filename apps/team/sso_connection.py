"""A Premium Team Enterprise team's connection to its identity provider (apps/team/models.py TeamSSOConnection) as its
Security tab chooses, saves, removes and reads it (apps/team/sso_views.py), the owner's test sign in recorded on it
(apps/team/sso_signin.py), and the daily check of the provider's settings (apps/team/tasks.py
RefreshTeamSSOMetadata). The provider is OpenID Connect's (save_oidc) or SAML's (save_saml, apps/team/sso_saml.py),
and saving one of them replaces the other. A protocol is chosen before a provider is saved: once one is, choosing the
other is refused with provider_saved, so a click never leaves the team without its way in.

Only the team's owner changes any of it, under the team row lock, after apps/team/sso_policy.py says the team may use
single sign-on. The client secret is sealed with TEAM_CHANNEL_KEYS (apps/team/channel_secrets.py): with no usable
key a secret is refused, never stored in the clear, and it is never answered, logged or put in Activity. Activity
names a provider by its protocol and its host alone (the OpenID Connect issuer's, the SAML sign in address's)."""

import datetime
import secrets

from django.contrib.sites.models import Site
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.translation import gettext, gettext_lazy, ngettext

from apps.notifications.checkups import DATE_FORMAT
from apps.team import channel_secrets, sso_oidc, sso_saml
from apps.team.models import Team, TeamActivity, TeamMember, TeamSSOConnection
from apps.team.notify_feedlist import person
from apps.team.rates import dollars
from apps.team.sso_policy import ENTERPRISE_ONLY, is_enterprise
from utils import log as logging

SSO_PROVIDER_SAVED = "sso_provider_saved"
SSO_PROVIDER_REMOVED = "sso_provider_removed"
SSO_CHECK_FAILING = "sso_check_failing"
SSO_CHECK_RECOVERED = "sso_check_recovered"
SSO_JOINING_CHANGED = "sso_joining_changed"

# sso_connection.py: choosing the other protocol while a provider is saved (choose_protocol). Saving the other
# protocol's provider replaces it instead.
PROVIDER_SAVED = "provider_saved"
# sso_connection.py: the provider can't be removed while the team requires single sign-on (apps/team/sso_require.py),
# since teammates would have no way in left.
REQUIRE_SSO_IS_ON = "require_sso_is_on"
# sso_connection.py: the warning a SAML provider's answer carries while its signing certificates end within 30 days.
CERTIFICATE_EXPIRING = "certificate_expiring"
CERTIFICATE_EXPIRING_MESSAGE = gettext_lazy(
    "That certificate expires on %(date)s. Ask your provider for the new one soon."
)

TEST_NOT_TRIED = "not_tried"
TEST_WORKED = "worked"
TEST_FAILED = "failed"

MAX_CLIENT_ID_LENGTH = 255
MAX_CLIENT_SECRET_LENGTH = 1024
# sso_connection.py: a secret shorter than this shows no last four characters, which would be too much of it.
HINT_FROM_LENGTH = 12
HINT_LENGTH = 4

# sso_connection.py: the columns that make up the provider a team saved, emptied when it is removed. The row and its
# public_id stay, so the addresses the owner gave a provider keep working for the next one.
PROVIDER_FIELDS = (
    "idp_entity_id",
    "idp_sso_url",
    "idp_certificates",
    "metadata_url",
    "metadata_xml",
    "metadata_refreshed_date",
    "subject_source",
    "oidc_issuer",
    "oidc_client_id",
    "oidc_client_secret",
    "oidc_client_secret_hint",
    "oidc_discovery",
    "oidc_discovery_refreshed_date",
    "checked_date",
    "failing_since",
    "check_error",
)
# sso_connection.py: SAML's columns, emptied when an OpenID Connect provider replaces it (save_oidc).
SAML_FIELDS = (
    "idp_entity_id",
    "idp_sso_url",
    "idp_certificates",
    "metadata_url",
    "metadata_xml",
    "metadata_refreshed_date",
    "subject_source",
)
# sso_connection.py: OpenID Connect's columns, emptied when a SAML provider replaces it (save_saml), the client secret
# with them.
OIDC_FIELDS = (
    "oidc_issuer",
    "oidc_client_id",
    "oidc_client_secret",
    "oidc_client_secret_hint",
    "oidc_discovery",
    "oidc_discovery_refreshed_date",
)
TEST_FIELDS = (
    "tested_date",
    "tested_by",
    "tested_email",
    "tested_email_note",
    "last_test_date",
    "last_test_error",
)
# sso_connection.py: the team's SCIM token as it is kept (apps/team/scim.py), emptied when the owner turns SCIM off and
# when the provider is removed, which turns it off too. The team's directory records stay.
SCIM_FIELDS = (
    "scim_token_hash",
    "scim_token_hint",
    "scim_token_date",
    "scim_token_by",
    "scim_last_request_date",
)
SCIM_TURNED_OFF = "scim_turned_off"

# sso_connection.py: why the email of the owner's test sign in that worked wouldn't count for a teammate (the reason
# words of apps/team/sso_people.py vouched_email), so the owner learns at the test, not from a coworker who can't get
# in, why people couldn't join with a sign in like it. Shown on the result page and in the Security tab's last result.
TEST_EMAIL_NOTES = {
    "email_not_verified": gettext_lazy(
        "Your provider didn't mark this email as verified, so people who sign in like this can't join your team."
    ),
    "no_organization": gettext_lazy(
        "This account belongs to no organization at your provider, so people who sign in like this can't join "
        "your team."
    ),
    "other_organization": gettext_lazy(
        "Your provider says this account belongs to an organization on another domain than its email, so people "
        "who sign in like this can't join your team."
    ),
}

# sso_connection.py: why a test sign in didn't work, one sentence for each reason word of apps/team/sso_oidc.py,
# apps/team/sso_saml.py and apps/team/sso_signin.py, on the result page and in the Security tab's last result
# (SAML_TEST_MESSAGES first for a SAML provider).
TEST_MESSAGES = {
    "provider_refused": gettext_lazy("Your provider said no."),
    sso_oidc.TOKEN_FAILED: gettext_lazy(
        "Your provider didn't give NewsBlur a token. Check the client ID and client secret."
    ),
    sso_oidc.UNREACHABLE: gettext_lazy("We couldn't reach your provider."),
    sso_oidc.NOT_PUBLIC: gettext_lazy("Your provider's address isn't public, so NewsBlur can't use it."),
    sso_oidc.KEYS_UNAVAILABLE: gettext_lazy("We couldn't read your provider's signing keys."),
    sso_oidc.BAD_TOKEN: gettext_lazy("The token was signed with a key we don't know."),
    sso_oidc.WRONG_ISSUER: gettext_lazy(
        "The response came from a different provider than the one saved here."
    ),
    sso_oidc.WRONG_AUDIENCE: gettext_lazy("The token was for a different client ID."),
    sso_oidc.EXPIRED: gettext_lazy(
        "The response was too old. Check the clock on your provider's server, or try again."
    ),
    sso_oidc.NONCE_MISMATCH: gettext_lazy("The response was for a different sign in. Try again."),
    sso_oidc.NO_SUBJECT: gettext_lazy("The response didn't say who you are."),
    "secrets_unavailable": gettext_lazy("Client secrets can't be used right now. Try again later."),
    sso_saml.BAD_SIGNATURE: gettext_lazy("The signature didn't match the certificate we have."),
    sso_saml.WRONG_REQUEST: gettext_lazy("The response was for a different sign in. Try again."),
    sso_saml.REPLAYED: gettext_lazy("It was already used once."),
    sso_saml.ENCRYPTED_ASSERTION: gettext_lazy(
        "Your provider encrypted the response in a way NewsBlur can't open. Give your provider the certificate in "
        "NewsBlur's metadata, or turn off assertion encryption for this app."
    ),
    sso_saml.RESPONSE_UNREADABLE: gettext_lazy("NewsBlur couldn't read your provider's response."),
}
# sso_connection.py: where a reason word a SAML provider shares with OpenID Connect reads differently.
SAML_TEST_MESSAGES = {
    sso_saml.WRONG_AUDIENCE: gettext_lazy(
        "The response was for a different app. Check the Entity ID and ACS URL at your provider."
    ),
}

# sso_connection.py: why the last check of the provider's settings failed, as the Security tab says it.
CHECK_UNREACHABLE_MESSAGE = gettext_lazy("We couldn't reach your provider's settings when we last checked.")
CHECK_NOT_PUBLIC_MESSAGE = gettext_lazy("Your provider's settings now use an address that isn't public.")
CHECK_CHANGED_MESSAGE = gettext_lazy("Your provider's settings changed in a way NewsBlur can't use.")


def callback_url():
    """The one address every team registers at its OpenID Connect provider: this site's own, over https, as
    apps/team/slack_edits.py builds Slack's."""
    return "https://%s%s" % (Site.objects.get_current().domain, reverse("sso-oidc-callback"))


def test_url(public_id):
    """Where the owner's "Try it" opens, in a new window."""
    start = reverse("sso-start", kwargs={"public_id": public_id})
    return "https://%s%s?purpose=test" % (Site.objects.get_current().domain, start)


def provider_listing(team, seat):
    """The provider and joining groups of the Security tab as the seat reads them (apps/team/sso_views.py
    _sso_response): provider is None until the owner chooses a protocol. One query for the connection, the team's rates
    for the owner's joining amounts, and nothing is written."""
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).select_related("tested_by").first()
    owner = seat.role == TeamMember.ROLE_OWNER
    return {
        "provider": _provider_answer(connection, owner) if connection else None,
        "client_secrets_available": channel_secrets.available(),
        "joining": _joining_answer(team, connection, owner),
    }


def set_joining(member, on):
    """Turn joining at first sign in on or off for the team (TeamSSOConnection.join_on_sign_in), written to Activity by
    who and which way when it changes. None, or a reason: no_connection before a protocol is chosen, or the owner
    refusals (_locked_owner)."""
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None:
            return "no_connection"
        if connection.join_on_sign_in != on:
            connection.join_on_sign_in = on
            connection.save(update_fields=["join_on_sign_in"])
            TeamActivity.log(team, seat.user, SSO_JOINING_CHANGED, join_on_sign_in=on)
    return None


def choose_protocol(member, protocol):
    """Make the team's connection with its public_id for protocol, so the tab can show NewsBlur's details for the
    provider before anything is saved. None, or a reason: invalid_protocol, the owner refusals (_locked_owner), or
    provider_saved for the other protocol while a provider is saved, which only saving the other protocol's provider
    (or removing it) replaces."""
    if protocol not in (TeamSSOConnection.PROTOCOL_OIDC, TeamSSOConnection.PROTOCOL_SAML):
        return "invalid_protocol"
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None:
            _new_connection(team, seat.user, protocol)
        elif connection.protocol != protocol:
            if _has_provider(connection):
                return PROVIDER_SAVED
            connection.protocol = protocol
            connection.save(update_fields=["protocol"])
    return None


def save_oidc(member, issuer, client_id, client_secret):
    """Save the team's OpenID Connect provider: the issuer (its discovery document read now through
    apps/team/sso_oidc.py read_discovery), the client id, and the client secret, sealed. A save without a secret keeps
    the one saved. A new issuer, client id or secret clears the last test sign in, which tested the old ones.

    Returns (None, None), or (reason, the issuer the document names for issuer_mismatch, else None)."""
    issuer, reason = sso_oidc.clean_issuer(issuer)
    if reason:
        return reason, None
    client_id = (client_id or "").strip()
    if not client_id:
        return "client_id_missing", None
    if len(client_id) > MAX_CLIENT_ID_LENGTH:
        return "invalid_client_id", None
    client_secret = (client_secret or "").strip()
    if len(client_secret) > MAX_CLIENT_SECRET_LENGTH:
        return "invalid_client_secret", None
    saved = TeamSSOConnection.objects.filter(team_id=member.team_id).values_list(
        "oidc_client_secret", flat=True
    )
    if not client_secret and not any(saved):
        return "client_secret_missing", None
    if client_secret and not channel_secrets.available():
        return "secrets_unavailable", None
    discovery, reason, named = sso_oidc.read_discovery(issuer)
    if reason:
        return reason, named
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return reason, None
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if client_secret:
            sealed = channel_secrets.seal(client_secret)
            if sealed is None:
                return "secrets_unavailable", None
        elif not (connection and connection.oidc_client_secret):
            return "client_secret_missing", None
        if connection is None:
            connection = _new_connection(team, seat.user, TeamSSOConnection.PROTOCOL_OIDC)
        provider_changed = (
            connection.protocol != TeamSSOConnection.PROTOCOL_OIDC
            or connection.oidc_issuer != discovery["issuer"]
            or connection.oidc_client_id != client_id
        )
        secret_changed = bool(client_secret) and not _same_secret(
            connection.oidc_client_secret, client_secret
        )
        keys_changed = (connection.oidc_discovery or {}).get("jwks_uri") != discovery["jwks_uri"]
        now = datetime.datetime.now()
        connection.protocol = TeamSSOConnection.PROTOCOL_OIDC
        for field in SAML_FIELDS:
            setattr(connection, field, None)
        connection.oidc_issuer = discovery["issuer"]
        connection.oidc_client_id = client_id
        if client_secret:
            connection.oidc_client_secret = sealed
            connection.oidc_client_secret_hint = (
                client_secret[-HINT_LENGTH:] if len(client_secret) >= HINT_FROM_LENGTH else None
            )
        connection.oidc_discovery = discovery
        connection.oidc_discovery_refreshed_date = now
        connection.checked_date = now
        connection.failing_since = None
        connection.check_error = None
        if provider_changed or secret_changed:
            _clear_test(connection)
        connection.save()
        if provider_changed or keys_changed:
            _forget_keys_on_commit(connection.pk)
        TeamActivity.log(team, seat.user, SSO_PROVIDER_SAVED, **_provider_details(connection))
    return None, None


def save_saml(
    member,
    metadata_xml=None,
    metadata_url=None,
    entity_id=None,
    sign_in_url=None,
    certificate=None,
    subject_source=None,
):
    """Save the team's SAML provider from the first of what the owner gave: its metadata document (pasted or
    uploaded), its metadata address (fetched now, and again each day by refresh_connections), or its entity ID, sign in
    address and signing certificate typed by hand (apps/team/sso_saml.py). subject_source says which value names each
    person. Saving replaces an OpenID Connect provider, its client secret with it. A new entity ID, sign in address,
    certificate or subject_source clears the last test sign in, which tested the old ones.

    Returns (None, None), or (reason, extra): extra holds expired_date for certificate_expired, else it is None.
    """
    subject_source, reason = sso_saml.clean_subject_source(subject_source)
    if reason:
        return reason, None
    address = None
    if metadata_xml:
        provider, reason, ended = sso_saml.parse_metadata(metadata_xml)
    elif (metadata_url or "").strip():
        address, reason = sso_saml.clean_metadata_url(metadata_url)
        if reason:
            return reason, None
        document, reason = sso_saml.fetch_metadata(address)
        if reason:
            return reason, None
        provider, reason, ended = sso_saml.parse_metadata(document)
    elif any((value or "").strip() for value in (entity_id, sign_in_url, certificate)):
        provider, reason, ended = sso_saml.provider_typed(entity_id, sign_in_url, certificate)
    else:
        return sso_saml.SAML_DETAILS_MISSING, None
    if reason:
        return reason, {"expired_date": _day(ended)} if ended else None
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return reason, None
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None:
            connection = _new_connection(team, seat.user, TeamSSOConnection.PROTOCOL_SAML)
        provider_changed = (
            connection.protocol != TeamSSOConnection.PROTOCOL_SAML
            or connection.idp_entity_id != provider["entity_id"]
            or connection.idp_sso_url != provider["sso_url"]
            or connection.idp_certificates != provider["certificates"]
            or connection.subject_source != subject_source
        )
        replaced_oidc = bool(connection.oidc_issuer)
        now = datetime.datetime.now()
        connection.protocol = TeamSSOConnection.PROTOCOL_SAML
        connection.idp_entity_id = provider["entity_id"]
        connection.idp_sso_url = provider["sso_url"]
        connection.idp_certificates = provider["certificates"]
        connection.metadata_url = address
        connection.metadata_xml = provider["document"]
        connection.metadata_refreshed_date = now if address else None
        connection.subject_source = subject_source
        for field in OIDC_FIELDS:
            setattr(connection, field, None)
        connection.checked_date = now
        connection.failing_since = None
        connection.check_error = None
        if provider_changed:
            _clear_test(connection)
        connection.save()
        if replaced_oidc:
            _forget_keys_on_commit(connection.pk)
        TeamActivity.log(team, seat.user, SSO_PROVIDER_SAVED, **_provider_details(connection))
    return None, None


def remove_provider(member):
    """Remove the team's provider: every provider column and the last test sign in are emptied, the client secret with
    them. The row and its public_id stay. SCIM, which needs a saved provider, is turned off with it: its token is
    cleared (SCIM_FIELDS) and Activity says so, and the team's directory records stay. None, or a reason: no_provider,
    require_sso_is_on while the team requires single sign-on, or the owner refusals (_locked_owner).
    """
    with transaction.atomic():
        team, seat, reason = _locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None or not _has_provider(connection):
            return "no_provider"
        if connection.require_sso_date is not None:
            return REQUIRE_SSO_IS_ON
        details = _provider_details(connection)
        scim_was_on = bool(connection.scim_token_hash)
        for field in PROVIDER_FIELDS + SCIM_FIELDS:
            setattr(connection, field, None)
        _clear_test(connection)
        connection.save()
        _forget_keys_on_commit(connection.pk)
        TeamActivity.log(team, seat.user, SSO_PROVIDER_REMOVED, **details)
        if scim_was_on:
            TeamActivity.log(team, seat.user, SCIM_TURNED_OFF, provider_removed=True)
    return None


def record_test(
    connection_id,
    issuer,
    client_id,
    user,
    email,
    reason,
    email_note=None,
    protocol=TeamSSOConnection.PROTOCOL_OIDC,
):
    """Keep the outcome of the owner's test sign in on the connection, under the team row lock: when it worked, by
    whom, for which email, and why that email wouldn't count for a teammate (email_note, a key of TEST_EMAIL_NOTES, or
    None when it would); or when it didn't and why. Nothing is kept once the connection's provider is no longer the
    one the test used: for OpenID Connect the issuer and client id, for SAML the protocol and the entity ID (issuer).
    Returns whether it was kept."""
    connection = TeamSSOConnection.objects.filter(pk=connection_id).first()
    if connection is None:
        return False
    if protocol == TeamSSOConnection.PROTOCOL_SAML:
        same_provider = {"protocol": TeamSSOConnection.PROTOCOL_SAML, "idp_entity_id": issuer}
    else:
        same_provider = {"oidc_issuer": issuer, "oidc_client_id": client_id}
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=connection.team_id).first()
        connection = TeamSSOConnection.objects.filter(pk=connection_id, **same_provider).first()
        if connection is None:
            return False
        now = datetime.datetime.now()
        connection.last_test_date = now
        connection.last_test_error = reason
        if not reason:
            connection.tested_date = now
            connection.tested_by = user
            connection.tested_email = (email or "")[:254] or None
            connection.tested_email_note = email_note if email_note in TEST_EMAIL_NOTES else None
        connection.save(update_fields=list(TEST_FIELDS))
    return True


def test_message(reason, protocol=None):
    if protocol == TeamSSOConnection.PROTOCOL_SAML:
        message = SAML_TEST_MESSAGES.get(reason) or TEST_MESSAGES.get(
            reason, TEST_MESSAGES[sso_saml.BAD_SIGNATURE]
        )
        return str(message)
    return str(TEST_MESSAGES.get(reason, TEST_MESSAGES[sso_oidc.BAD_TOKEN]))


def refresh_connections():
    """RefreshTeamSSOMetadata (apps/team/tasks.py): read the discovery document of every OpenID Connect provider, and
    the metadata of every SAML provider saved from a metadata address, that an active Premium Team Enterprise team
    saved, again. A failure keeps the last good document, marks the connection as failing since its first failure and
    logs sso_check_failing once; the next success clears it with sso_check_recovered. A connection whose check breaks
    is left as it was and never stops the others. Returns how many were checked."""
    connection_ids = list(
        TeamSSOConnection.objects.filter(
            Q(protocol=TeamSSOConnection.PROTOCOL_OIDC, oidc_issuer__isnull=False)
            | Q(protocol=TeamSSOConnection.PROTOCOL_SAML, metadata_url__isnull=False),
            team__plan=Team.PLAN_TEAM_ENTERPRISE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    checked = 0
    for connection_id in connection_ids:
        try:
            checked += _refresh_connection(connection_id)
        except Exception as e:
            # sso_connection.py: whatever broke one connection's check, the others still run today.
            logging.info(
                " ---> ~FRCouldn't check team single sign-on connection %s: %s"
                % (connection_id, e.__class__.__name__)
            )
    return checked


def _refresh_connection(connection_id):
    """One connection's daily check (refresh_connections): its fetch with no lock held, then what it found written
    under the team row lock, as long as the team may still use single sign-on and its issuer is the one fetched.
    Returns 1 when it was checked, else 0."""
    row = TeamSSOConnection.objects.select_related("team").filter(pk=connection_id).first()
    if row is not None and row.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return _refresh_saml_connection(row)
    if row is None or not row.oidc_issuer or not is_enterprise(row.team):
        return 0
    discovery, reason, _ = sso_oidc.read_discovery(row.oidc_issuer)
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=row.team_id).first()
        connection = TeamSSOConnection.objects.filter(pk=connection_id).first()
        if team is None or connection is None or not is_enterprise(team):
            return 0
        if (
            connection.oidc_issuer != row.oidc_issuer
            or connection.protocol != TeamSSOConnection.PROTOCOL_OIDC
        ):
            return 0
        now = datetime.datetime.now()
        connection.checked_date = now
        if reason:
            connection.check_error = reason
            if connection.failing_since is None:
                connection.failing_since = now
                TeamActivity.log(team, None, SSO_CHECK_FAILING, **_provider_details(connection))
        else:
            if connection.failing_since is not None:
                TeamActivity.log(team, None, SSO_CHECK_RECOVERED, **_provider_details(connection))
            if (connection.oidc_discovery or {}).get("jwks_uri") != discovery["jwks_uri"]:
                _forget_keys_on_commit(connection.pk)
            connection.failing_since = None
            connection.check_error = None
            connection.oidc_discovery = discovery
            connection.oidc_discovery_refreshed_date = now
        connection.save(
            update_fields=[
                "checked_date",
                "check_error",
                "failing_since",
                "oidc_discovery",
                "oidc_discovery_refreshed_date",
            ]
        )
    return 1


def _refresh_saml_connection(row):
    """A SAML connection's daily check (_refresh_connection): its metadata address fetched again with no lock held,
    then under the team row lock, while the team may still use single sign-on and the connection still names that
    address and that provider, the sign in address and certificates it lists now (a provider's rotation) written, or
    the failure kept as OpenID Connect's is. Metadata naming another entity ID fails with entity_id_changed: replacing
    the provider is the owner's to do. A rotation leaves the last test sign in as it was. Returns 1 when it was
    checked, else 0."""
    if not row.metadata_url or not is_enterprise(row.team):
        return 0
    provider = None
    document, reason = sso_saml.fetch_metadata(row.metadata_url)
    if not reason:
        provider, reason, _ = sso_saml.parse_metadata(document)
    if not reason and provider["entity_id"] != row.idp_entity_id:
        reason = sso_saml.ENTITY_ID_CHANGED
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=row.team_id).first()
        connection = TeamSSOConnection.objects.filter(pk=row.pk).first()
        if team is None or connection is None or not is_enterprise(team):
            return 0
        if (
            connection.protocol != TeamSSOConnection.PROTOCOL_SAML
            or connection.metadata_url != row.metadata_url
            or connection.idp_entity_id != row.idp_entity_id
        ):
            return 0
        now = datetime.datetime.now()
        connection.checked_date = now
        if reason:
            connection.check_error = reason
            if connection.failing_since is None:
                connection.failing_since = now
                TeamActivity.log(team, None, SSO_CHECK_FAILING, **_provider_details(connection))
        else:
            if connection.failing_since is not None:
                TeamActivity.log(team, None, SSO_CHECK_RECOVERED, **_provider_details(connection))
            connection.failing_since = None
            connection.check_error = None
            connection.idp_sso_url = provider["sso_url"]
            connection.idp_certificates = provider["certificates"]
            connection.metadata_xml = provider["document"]
            connection.metadata_refreshed_date = now
        connection.save(
            update_fields=[
                "checked_date",
                "check_error",
                "failing_since",
                "idp_sso_url",
                "idp_certificates",
                "metadata_xml",
                "metadata_refreshed_date",
            ]
        )
    return 1


def provider_issuer(connection):
    """The issuer of the provider the connection has saved, as identities are keyed by it (apps/team/sso_people.py
    issuer_of): the SAML entity ID or the OpenID Connect issuer; None when no provider is saved."""
    if connection is None or not _has_provider(connection):
        return None
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return connection.idp_entity_id
    return connection.oidc_issuer


def _locked_owner(member):
    """(team, seat, None) with the team row locked and the seat read again under the lock, or (None, None, reason):
    not_found once the seat ended, enterprise_only for a team that may not use single sign-on (apps/team/sso_policy.py),
    not_allowed for anyone but the owner."""
    team = Team.objects.select_for_update().filter(pk=member.team_id).first()
    seat = (
        TeamMember.objects.select_related("user")
        .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not team or not seat:
        return None, None, "not_found"
    if not is_enterprise(team):
        return None, None, ENTERPRISE_ONLY
    if seat.role != TeamMember.ROLE_OWNER:
        return None, None, "not_allowed"
    return team, seat, None


def _new_connection(team, user, protocol):
    return TeamSSOConnection.objects.create(
        team=team, public_id=TeamSSOConnection.new_public_id(), protocol=protocol, created_by=user
    )


def _has_provider(connection):
    """Whether the connection has a provider saved for its protocol."""
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return bool(connection.idp_entity_id)
    return bool(connection.oidc_issuer)


def _same_secret(sealed, secret):
    """Whether the secret typed is the one already saved, when the saved one can be opened."""
    saved = channel_secrets.open_sealed(sealed)
    return saved is not None and secrets.compare_digest(saved.encode("utf-8"), secret.encode("utf-8"))


def _clear_test(connection):
    for field in TEST_FIELDS:
        setattr(connection, field, None)


def _forget_keys_on_commit(connection_id):
    transaction.on_commit(lambda: sso_oidc.forget_keys(connection_id))


def _provider_details(connection):
    """How an Activity entry names a provider: its protocol and its host (the OpenID Connect issuer's, or the SAML
    sign in address's, which names the provider better than an entity ID does), never the client id or anything of
    the secret."""
    return {"protocol": connection.protocol, "issuer_host": _provider_host(connection)}


def _provider_host(connection):
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return sso_oidc.issuer_host(connection.idp_sso_url)
    return sso_oidc.issuer_host(connection.oidc_issuer)


def _provider_answer(connection, owner):
    oidc = connection.protocol == TeamSSOConnection.PROTOCOL_OIDC
    saml = connection.protocol == TeamSSOConnection.PROTOCOL_SAML
    ending = sso_saml.ending_soon(connection.idp_certificates) if saml else None
    until = sso_saml.valid_until(connection.idp_certificates) if saml else None
    return {
        "protocol": connection.protocol,
        "newsblur_details": (
            {"redirect_uri": callback_url()} if oidc else sso_saml.newsblur_details(connection.public_id)
        ),
        "saved": _has_provider(connection),
        "issuer": connection.idp_entity_id if saml else connection.oidc_issuer,
        "issuer_host": _provider_host(connection) or None,
        "sign_in_url": connection.idp_sso_url if saml else None,
        "provider_metadata_url": connection.metadata_url if saml else None,
        "metadata_refreshed_date": _date(connection.metadata_refreshed_date) if saml else None,
        "subject_source": connection.subject_source if saml else None,
        "certificate_valid_until": _date(until.replace(tzinfo=None)) if until else None,
        "certificate_warning": (
            {
                "reason": CERTIFICATE_EXPIRING,
                "message": str(CERTIFICATE_EXPIRING_MESSAGE) % {"date": _day(ending)},
            }
            if ending
            else None
        ),
        "encryption_available": bool(sso_saml.key_pairs()) if saml else None,
        "client_id": connection.oidc_client_id,
        "client_secret_saved": bool(connection.oidc_client_secret),
        "client_secret_hint": connection.oidc_client_secret_hint if owner else None,
        "checked_date": _date(connection.checked_date),
        "discovery_refreshed_date": _date(connection.oidc_discovery_refreshed_date),
        "failing": connection.failing_since is not None,
        "failing_since": _date(connection.failing_since),
        "check_error": connection.check_error if connection.failing_since else None,
        "check_message": _check_message(connection) if connection.failing_since else None,
        "test": _test_answer(connection),
        "test_url": test_url(connection.public_id) if owner and _has_provider(connection) else None,
    }


def _joining_answer(team, connection, owner):
    """Joining at first sign in as the Security tab shows it: whether it is on (on by default, before there is a
    connection too), the team's maximum size, and for the owner alone, who pays, what each teammate who reads adds this
    month and the most a month can cost, read from the team's rates as the Billing tab reads them
    (Team.rates_this_month, Team.most_a_month_cents), with the sentences that say so. A comp costs nothing."""
    # sso_connection.py: apps/team/client_billing.py imports apps/team/tasks.py's chain, which imports this module.
    from apps.team.client_billing import CURRENCY

    answer = {
        "join_on_sign_in": connection.join_on_sign_in if connection else True,
        "seat_limit": team.seat_limit,
        "comped": team.is_comped,
        "currency": CURRENCY,
        "teammate_cents": None,
        "most_a_month_cents": None,
        "message": None,
        "confirm_message": None,
    }
    if not owner:
        return answer
    if team.is_comped:
        answer.update(
            teammate_cents=0,
            most_a_month_cents=0,
            message=gettext("The team's plan is free, so people who join when they sign in cost nothing."),
            confirm_message=gettext("Let people join at first sign in?"),
        )
        return answer
    teammate_cents = team.rates_this_month().teammate_cents
    most_cents = team.most_a_month_cents()
    values = {"teammate": dollars(teammate_cents), "most": dollars(most_cents), "count": team.seat_limit}
    answer.update(
        teammate_cents=teammate_cents,
        most_a_month_cents=most_cents,
        message=ngettext(
            "Each one who reads a story in a month adds $%(teammate)s to that month, for the part of the month they "
            "were on the team. Your team's maximum size is %(count)s, so a month costs at most $%(most)s.",
            "Each one who reads a story in a month adds $%(teammate)s to that month, for the part of the month they "
            "were on the team. Your team's maximum size is %(count)s, so a month costs at most $%(most)s.",
            team.seat_limit,
        )
        % values,
        confirm_message=ngettext(
            "Let people join at first sign in? Each new teammate who reads adds $%(teammate)s a month. A month costs "
            "at most $%(most)s at your maximum size of %(count)s.",
            "Let people join at first sign in? Each new teammate who reads adds $%(teammate)s a month. A month costs "
            "at most $%(most)s at your maximum size of %(count)s.",
            team.seat_limit,
        )
        % values,
    )
    return answer


def _test_answer(connection):
    if connection.last_test_error:
        state = TEST_FAILED
    elif connection.tested_date:
        state = TEST_WORKED
    else:
        state = TEST_NOT_TRIED
    worked = state == TEST_WORKED
    return {
        "state": state,
        "date": _date(connection.last_test_date),
        "email": connection.tested_email if worked else None,
        "by": person(connection.tested_by_id, connection.tested_by and connection.tested_by.username)
        if worked
        else None,
        "worked_date": _date(connection.tested_date),
        "reason": connection.last_test_error,
        "message": test_message(connection.last_test_error, connection.protocol)
        if state == TEST_FAILED
        else None,
        "email_note": _email_note_answer(connection.tested_email_note) if worked else None,
    }


def _email_note_answer(note):
    """Why the last test that worked had an email that wouldn't count for a teammate, as {"reason", "message"}, or
    None when it would."""
    if note not in TEST_EMAIL_NOTES:
        return None
    return {"reason": note, "message": str(TEST_EMAIL_NOTES[note])}


def _check_message(connection):
    if connection.check_error in (sso_oidc.UNREACHABLE, sso_oidc.ENDPOINT_UNREACHABLE):
        return str(CHECK_UNREACHABLE_MESSAGE)
    if connection.check_error in (sso_oidc.NOT_PUBLIC, sso_oidc.ENDPOINT_NOT_PUBLIC):
        return str(CHECK_NOT_PUBLIC_MESSAGE)
    return str(CHECK_CHANGED_MESSAGE)


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None


def _day(value):
    """A certificate's end as a sentence names it, like Jan 2, 2027."""
    return date_format(value, "M j, Y") if value else ""
