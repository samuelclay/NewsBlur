"""Signing in through a team's identity provider, included at ^sso/ in newsblur_web/urls.py (apps/team/sso_signin.py).
The Security tab's own endpoints are under /team/sso in apps/team/urls.py."""

from django.conf.urls import url

from apps.team import sso_signin

urlpatterns = [
    url(r"^start/(?P<public_id>[a-z0-9]{16})/?$", sso_signin.start, name="sso-start"),
    url(r"^oidc/callback/?$", sso_signin.oidc_callback, name="sso-oidc-callback"),
    url(r"^finish/?$", sso_signin.finish, name="sso-finish"),
    url(r"^link/?$", sso_signin.link_account, name="sso-link"),
    url(r"^join/?$", sso_signin.join_team, name="sso-join"),
]
