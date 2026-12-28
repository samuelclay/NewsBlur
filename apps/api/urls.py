from django.urls import re_path

from apps.api import social_auth, views

urlpatterns = [
    re_path(
        r"^social/delete_password_account/?$",
        social_auth.delete_password_account,
        name="social-delete-password-account",
    ),
    re_path(r"^social/account/?$", social_auth.account, name="social-account"),
    re_path(r"^social/delete_account/?$", social_auth.delete_account, name="social-delete-account"),
    re_path(r"^social/start/?$", social_auth.start, name="social-start"),
    re_path(r"^social/apple/callback/?$", social_auth.apple_callback, name="social-apple-callback"),
    re_path(r"^social/apple/?$", social_auth.apple, name="social-apple"),
    re_path(r"^social/google/callback/?$", social_auth.google_callback, name="social-google-callback"),
    re_path(r"^social/complete/?$", social_auth.complete, name="social-complete"),
    re_path(r"^logout", views.logout, name="api-logout"),
    re_path(r"^login", views.login, name="api-login"),
    re_path(r"^signup", views.signup, name="api-signup"),
    re_path(r"^add_site_load_script/(?P<token>\w+)", views.add_site_load_script, name="api-add-site-load-script"),
    re_path(r"^add_site/(?P<token>\w+)", views.add_site, name="api-add-site"),
    re_path(r"^add_url/(?P<token>\w+)", views.add_site, name="api-add-site"),
    re_path(r"^add_site/?$", views.add_site_authed, name="api-add-site-authed"),
    re_path(r"^add_url/?$", views.add_site_authed, name="api-add-site-authed"),
    re_path(r"^check_share_on_site/(?P<token>\w+)", views.check_share_on_site, name="api-check-share-on-site"),
    re_path(r"^share_story/(?P<token>\w+)", views.share_story, name="api-share-story"),
    re_path(r"^save_story/(?P<token>\w+)", views.save_story, name="api-save-story"),
    re_path(r"^share_story/?$", views.share_story),
    re_path(r"^save_story/?$", views.save_story),
    re_path(r"^ip_addresses/?$", views.ip_addresses),
]
