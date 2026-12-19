"""Signing in through a team's identity provider, included at ^sso/ in newsblur_web/urls.py (apps/team/sso_signin.py,
and apps/team/sso_find.py for finding a team by work email, whose page /sso is routed there too). The Security tab's
own endpoints are under /team/sso in apps/team/urls.py; the apps' are under /api/sso in apps/api/urls.py. The page of
sign in pages, for local development only, is under dev/pages (apps/team/sso_preview.py)."""

from django.conf.urls import url

from apps.team import sso_find, sso_preview, sso_signin

urlpatterns = [
    url(r"^find/?$", sso_find.find, name="sso-find"),
    url(r"^start/(?P<public_id>[a-z0-9]{16})/?$", sso_signin.start, name="sso-start"),
    url(r"^oidc/callback/?$", sso_signin.oidc_callback, name="sso-oidc-callback"),
    url(r"^saml/(?P<public_id>[a-z0-9]{16})/metadata/?$", sso_signin.saml_metadata, name="sso-saml-metadata"),
    url(r"^saml/(?P<public_id>[a-z0-9]{16})/acs/?$", sso_signin.saml_acs, name="sso-saml-acs"),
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
    url(r"^switch/?$", sso_signin.switch_account, name="sso-switch"),
    url(r"^return/?$", sso_signin.app_return, name="sso-app-return"),
    url(r"^dev/pages/?$", sso_preview.pages, name="sso-dev-pages"),
    url(r"^dev/pages/(?P<name>[a-z0-9-]{1,80})/?$", sso_preview.page, name="sso-dev-page"),
]
