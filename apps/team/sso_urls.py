"""Signing in through a team's identity provider, included at ^sso/ in newsblur_web/urls.py (apps/team/sso_signin.py).
The Security tab's own endpoints are under /team/sso in apps/team/urls.py."""

from django.conf.urls import url

from apps.team import sso_signin

urlpatterns = [
    url(r"^start/(?P<public_id>[a-z0-9]{16})/?$", sso_signin.start, name="sso-start"),
    url(r"^oidc/callback/?$", sso_signin.oidc_callback, name="sso-oidc-callback"),
    url(r"^finish/?$", sso_signin.finish, name="sso-finish"),
    url(r"^link/?$", sso_signin.link_account, name="sso-link"),
    url(r"^link/mail/?$", sso_signin.mail_link, name="sso-link-mail"),
    url(
        r"^link/mail/(?P<token>[A-Za-z0-9_-]{1,128})/?$",
        sso_signin.open_mailed_link,
        name="sso-link-mail-open",
    ),
    url(r"^link/session/?$", sso_signin.link_session, name="sso-link-session"),
    url(r"^link/owner/?$", sso_signin.link_owner, name="sso-link-owner"),
    url(r"^join/?$", sso_signin.join_team, name="sso-join"),
]
