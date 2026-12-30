from django.http import JsonResponse
from django.utils.cache import patch_vary_headers
from oauth2_provider.middleware import OAuth2TokenMiddleware
from oauth2_provider.models import get_access_token_model
from oauthlib.oauth2 import InvalidClientError

from apps.mcp.validators import RFC8252OAuth2Validator
from apps.oauth.access import application_is_active
from apps.oauth.applications import owner_subscription_error
from apps.profile.middleware import SCIM_PATH_PREFIX


class InactiveApplication(Exception):
    pass


class ProApplicationValidator(RFC8252OAuth2Validator):
    def validate_user(self, username, password, client, request, *args, **kwargs):
        """The password grant's check of a username and password. A teammate whose team requires single sign-on
        (apps/team/sso_policy.py) gets no new grant by password, answered as a wrong password is; grants made before
        keep working, and a new one needs a signed in session, which for them is a single sign-on one. Only the
        password grant asks this, so no other grant pays for it; it costs one indexed query for any account, since
        this request loads no profile to answer from."""
        if not super().validate_user(username, password, client, request, *args, **kwargs):
            return False
        # validators.py: apps/team/sso_policy.py imports apps.team.models, which this module must not load early.
        from apps.team import auth_security
        from apps.team.sso_policy import requiring_team

        if requiring_team(request.user, any_plan=True) is not None:
            request.user = None
            return False
        # validators.py: enforce team IP allowlist and TOTP 2FA on OAuth password grants too.
        http_req = getattr(request, "_request", None) or getattr(request, "django_request", None)
        body = getattr(request, "body", None) or {}
        if isinstance(body, list):
            body = dict(body)
        totp = (
            body.get("totp_code") or body.get("two_factor_code") or body.get("otp")
            if isinstance(body, dict)
            else None
        )
        sec_refusal = auth_security.check_sign_in_security(
            request.user,
            request=http_req,
            method="oauth_password",
            totp_code=totp,
            any_plan=True,
        )
        if sec_refusal is not None:
            request.user = None
            return False
        return True

    def validate_code(self, client_id, code, client, request, *args, **kwargs):
        """An authorization code becomes a token only for an account that isn't closed (_closed_account)."""
        if not super().validate_code(client_id, code, client, request, *args, **kwargs):
            return False
        return not _closed_account(request.user)

    def validate_refresh_token(self, refresh_token, client, request, *args, **kwargs):
        """A refresh token is refreshed only for an account that isn't closed (_closed_account)."""
        if not super().validate_refresh_token(refresh_token, client, request, *args, **kwargs):
            return False
        return not _closed_account(request.user)

    def _load_application(self, client_id, request):
        application = super()._load_application(client_id, request)
        if application and not application_is_active(application):
            raise InvalidClientError(description=owner_subscription_error())
        return application

    def _load_access_token(self, token):
        # Join the owner and any exemption in oauth2_provider's token lookup, including for legacy tokens.
        access_token = (
            get_access_token_model()
            .objects.select_related("application__user__profile", "application__applicationexemption", "user")
            .filter(token=token)
            .first()
        )
        if (
            access_token
            and not access_token.is_expired()
            and not application_is_active(access_token.application)
        ):
            raise InactiveApplication()
        # validators.py: a token of a closed account is no token at all, so it acts as nobody (_closed_account).
        if access_token and _closed_account(access_token.user):
            return None
        return access_token


def _closed_account(user):
    """Whether user's account is one a team's single sign-on closed (apps/team/sso_accounts.py): no connected app acts
    as it, whatever token it holds, until a seat on that team opens it. The token's account is already loaded, so an
    active one pays nothing; an inactive one costs one query."""
    # validators.py: apps/team/models.py is loaded late, as validate_user loads apps/team/sso_policy.py.
    from apps.team.models import TeamAccountLock

    return TeamAccountLock.closed_lock(user) is not None


class ProApplicationMiddleware(OAuth2TokenMiddleware):
    def __call__(self, request):
        # validators.py: a SCIM request's bearer is a team's SCIM token (apps/team/scim.py), never an OAuth one, so it
        # isn't looked up here.
        if request.path.startswith(SCIM_PATH_PREFIX):
            return self.get_response(request)
        try:
            if request.META.get("HTTP_AUTHORIZATION", "").startswith("Bearer"):
                if not hasattr(request, "user") or request.user.is_anonymous:
                    from django.contrib.auth import authenticate

                    user = authenticate(request=request)
                    if user:
                        from apps.team import auth_security

                        sec_refusal = auth_security.check_request_ip_allowlist(user, request)
                        if sec_refusal is not None:
                            response = JsonResponse(
                                {"error": "ip_not_allowed", "error_description": sec_refusal.message()},
                                status=403,
                            )
                            response["Cache-Control"] = "no-store"
                            patch_vary_headers(response, ("Authorization",))
                            return response
                        request.user = request._cached_user = user
            response = self.get_response(request)
            patch_vary_headers(response, ("Authorization",))
            return response
        except InactiveApplication:
            response = JsonResponse(
                {"error": "invalid_client", "error_description": owner_subscription_error()}, status=403
            )
            response["Cache-Control"] = "no-store"
            patch_vary_headers(response, ("Authorization",))
            return response
