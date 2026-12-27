from django.conf import settings
from django.conf.urls import include, url
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.contrib.sitemaps.views import sitemap
from django.views.generic import RedirectView

from apps.mcp import views as mcp_views
from apps.notifications import views as notification_views
from apps.profile import views as profile_views
from apps.profile import web_social_auth
from apps.profile.language import (
    FLIPPED_STYLESHEET_PATTERN,
    JAVASCRIPT_CATALOG_PATTERN,
    flipped_stylesheet,
    javascript_catalog,
)
from apps.reader import views as reader_views
from apps.social import views as social_views
from apps.static import views as static_views
from apps.static.sitemaps import StaticSitemap
from apps.team import sso_find

admin.autodiscover()

urlpatterns = [
    url(JAVASCRIPT_CATALOG_PATTERN, javascript_catalog, name="javascript-catalog"),
    url(FLIPPED_STYLESHEET_PATTERN, flipped_stylesheet, name="flipped-stylesheet"),
    url(r"^account/social/start/?$", web_social_auth.start, name="web-social-start"),
    url(
        r"^account/social/(?P<provider>apple|google)/callback/?$",
        web_social_auth.callback,
        name="web-social-callback",
    ),
    url(r"^account/social/finish/?$", web_social_auth.finish, name="web-social-finish"),
    url(r"^account/social/continue/?$", web_social_auth.continue_signin, name="web-social-continue"),
    url(r"^account/social/disconnect/?$", web_social_auth.disconnect, name="web-social-disconnect"),
    url(r"^$", reader_views.index, name="index"),
    url(r"^reader/", include("apps.reader.urls")),
    url(r"^ask-ai/", include("apps.ask_ai.urls")),
    url(r"^listen/", include("apps.listen.urls")),
    url(r"^webfeed/", include("apps.webfeed.urls")),
    url(r"^reorganize/", include("apps.reorganize.urls")),
    url(r"^welcome/?$", reader_views.welcome_req, name="welcome-page"),
    url(r"^add(?:/.*)?$", reader_views.index),
    url(r"^try/?", reader_views.index),
    url(r"^site/(?P<feed_id>\d+)?", reader_views.index),
    url(r"^folder/(?P<folder_name>\d+)?", reader_views.index, name="folder"),
    url(r"^saved/(?P<tag_name>\d+)?", reader_views.index, name="saved-stories-tag"),
    url(r"^saved/?", reader_views.index),
    url(r"^read/?", reader_views.index),
    url(r"^trending/?", reader_views.index),
    url(r"^archive/?$", reader_views.index),
    url(r"^briefing/?$", reader_views.index),
    url(r"^briefing/(?!stories|preferences|status|generate)", reader_views.index),
    url(r"^social/\d+/.*?", reader_views.index),
    url(r"^user/.*?", reader_views.index),
    url(r"^null/.*?", reader_views.index),
    url(r"^story/.*?", reader_views.index),
    url(r"^feed/?", social_views.shared_stories_rss_feed_noid),
    url(r"^rss_feeds/", include("apps.rss_feeds.urls")),
    url(r"^discover/", include("apps.discover.urls")),
    url(r"^analyzer/", include("apps.analyzer.urls")),
    url(r"^classifier/", include("apps.analyzer.urls")),
    url(r"^folder_rss/", include("apps.profile.urls")),
    url(r"^profile/", include("apps.profile.urls")),
    url(r"^import/", include("apps.feed_import.urls")),
    url(r"^api/", include("apps.api.urls")),
    url(r"^api/archive/", include("apps.archive_extension.urls")),
    url(r"^archive-assistant/", include("apps.archive_assistant.urls")),
    url(r"^recommendations/", include("apps.recommendations.urls")),
    url(r"^notifications/?", include("apps.notifications.urls")),
    url(r"^media_player/", include("apps.media_player.urls")),
    url(r"^statistics/", include("apps.statistics.urls")),
    url(r"^social/", include("apps.social.urls")),
    url(r"^search/", include("apps.search.urls")),
    url(r"^oauth/", include("apps.oauth.urls")),
    url(r"^mobile/", include("apps.mobile.urls")),
    url(r"^m/", include("apps.mobile.urls")),
    # urls.py: the Web Push service worker, served from the site's root so it can be registered for its own scope.
    url(r"^push_worker\.js$", notification_views.push_worker, name="push-worker"),
    url(r"^push/", include("apps.push.urls")),
    url(r"^newsletters/", include("apps.newsletters.urls")),
    url(r"^categories/", include("apps.categories.urls")),
    url(r"^briefing/", include("apps.briefing.urls")),
    url(r"^team/", include("apps.team.urls")),
    # urls.py: the page that asks for a work email to sign in with a team's single sign-on (apps/team/sso_find.py).
    url(r"^sso/?$", sso_find.find_page, name="sso"),
    url(r"^sso/", include("apps.team.sso_urls")),
    # urls.py: SCIM 2.0, where a Premium Team Enterprise team's identity provider keeps its directory (apps/team/scim.py).
    url(r"^scim/v2/", include("apps.team.scim_urls")),
    url(r"^relevance/", include("apps.relevance.urls")),
    url(r"^_haproxychk", static_views.haproxy_check),
    url(r"^admin/", admin.site.urls),
    url(r"^pricing/?$", static_views.pricing, name="pricing"),
    url(r"^pricing/premium/?$", static_views.pricing_premium, name="pricing-premium"),
    url(r"^pricing/archive/?$", static_views.pricing_archive, name="pricing-archive"),
    url(r"^pricing/pro/?$", static_views.pricing_pro, name="pricing-pro"),
    url(r"^features/?$", static_views.features, name="features"),
    url(
        r"^features/intelligence-training/?$",
        static_views.feature_intelligence_training,
        name="feature-intelligence-training",
    ),
    url(r"^features/ask-ai/?$", static_views.feature_ask_ai, name="feature-ask-ai"),
    url(r"^features/listen/?$", static_views.feature_listen, name="feature-listen"),
    url(r"^features/web-feeds/?$", static_views.feature_web_feeds, name="feature-web-feeds"),
    url(r"^features/newsletters/?$", static_views.feature_newsletters, name="feature-newsletters"),
    url(r"^features/search/?$", static_views.feature_search, name="feature-search"),
    url(r"^features/archive/?$", static_views.feature_archive, name="feature-archive"),
    url(r"^features/saved-stories/?$", static_views.feature_saved_stories, name="feature-saved-stories"),
    url(r"^features/native-apps/?$", static_views.feature_native_apps, name="feature-native-apps"),
    url(r"^features/mcp/?$", static_views.feature_mcp, name="feature-mcp"),
    url(r"^features/cli/?$", static_views.feature_cli, name="feature-cli"),
    url(r"^features/mcp-cli/?$", static_views.feature_mcp_cli_redirect, name="feature-mcp-cli"),
    url(
        r"^features/story-clustering/?$",
        static_views.feature_story_clustering,
        name="feature-story-clustering",
    ),
    url(
        r"^features/daily-briefing/?$",
        static_views.feature_daily_briefing,
        name="feature-daily-briefing",
    ),
    url(r"^features/discover/?$", static_views.feature_discover, name="feature-discover"),
    url(r"^features/reorganize/?$", static_views.feature_reorganize, name="feature-reorganize"),
    url(r"^features/reddit-and-x/?$", static_views.feature_reddit_and_x, name="feature-reddit-and-x"),
    url(r"^features/team/?$", static_views.feature_team, name="feature-team"),
    url(r"^features/youtube/?$", static_views.feature_youtube, name="feature-youtube"),
    url(r"^features/import/?$", static_views.feature_import, name="feature-import"),
    url(r"^compare/feedly/?", static_views.compare_feedly, name="compare-feedly"),
    url(r"^compare/inoreader/?", static_views.compare_inoreader, name="compare-inoreader"),
    url(r"^compare/readwise-reader/?", static_views.compare_readwise, name="compare-readwise"),
    url(r"^compare/the-old-reader/?", static_views.compare_the_old_reader, name="compare-the-old-reader"),
    url(r"^alternative/open-source-rss-reader/?", static_views.alt_open_source, name="alt-open-source"),
    url(r"^alternative/self-hosted-rss-reader/?", static_views.alt_self_hosted, name="alt-self-hosted"),
    url(r"^alternative/google-reader/?", static_views.alt_google_reader, name="alt-google-reader"),
    url(r"^alternative/feedly/?", static_views.alt_feedly, name="alt-feedly"),
    url(r"^alternative/inoreader/?", static_views.alt_inoreader, name="alt-inoreader"),
    url(
        r"^alternative/flipboard-and-google-news/?$",
        static_views.alt_flipboard_google_news,
        name="alt-flipboard-google-news",
    ),
    url(r"^compare/feedbin/?", static_views.compare_feedbin, name="compare-feedbin"),
    url(r"^compare/rss-readers/?$", static_views.compare_rss_readers, name="compare-rss-readers"),
    url(r"^best-rss-reader/?$", static_views.best_rss_reader, name="best-rss-reader"),
    url(r"^web-windows-linux/?$", static_views.web_windows_linux, name="web-windows-linux"),
    url(r"^llms\.txt$", static_views.llms_txt, name="llms-txt"),
    url(r"^llms-full\.txt$", static_views.llms_full_txt, name="llms-full-txt"),
    url(
        r"^sitemap\.xml$",
        sitemap,
        {"sitemaps": {"static": StaticSitemap}},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    url(r"^about/?", static_views.about, name="about"),
    url(r"^contact/?$", static_views.contact, name="contact"),
    url(r"^faq/?", static_views.faq, name="faq"),
    url(r"^what-is-rss/?$", static_views.what_is_rss, name="what-is-rss"),
    url(r"^integrations/?$", static_views.integrations, name="integrations"),
    url(r"^api/faq/?$", static_views.faq_data, name="faq-data"),
    url(r"^api/?$", static_views.api, name="api"),
    url(r"^press/?", static_views.press, name="press"),
    url(r"^feedback/?", static_views.feedback, name="feedback"),
    url(r"^privacy/?", static_views.privacy, name="privacy"),
    url(r"^tos/?", static_views.tos, name="tos"),
    url(r"^manifest.webmanifest", static_views.webmanifest, name="webmanifest"),
    # MCP OAuth discovery (RFC 8414 / RFC 9728). The /mcp-less root forms are
    # for clients on the 2025-03-26 MCP auth spec, which strip the server path
    # and only look at the origin root (forum #13806, apps/mcp/views.py).
    url(
        r"^\.well-known/oauth-authorization-server(?:/mcp)?/?$",
        mcp_views.oauth_authorization_server_metadata,
        name="mcp-oauth-metadata",
    ),
    url(
        r"^\.well-known/oauth-protected-resource(?:/mcp)?/?$",
        mcp_views.oauth_protected_resource_metadata,
        name="mcp-oauth-protected-resource",
    ),
    url(
        r"^.well-known/apple-app-site-association",
        static_views.apple_app_site_assoc,
        name="apple-app-site-assoc",
    ),
    url(
        r"^.well-known/apple-developer-merchantid-domain-association",
        static_views.apple_developer_merchantid,
        name="apple-developer-merchantid",
    ),
    url(
        r"^\.well-known/assetlinks\.json$",
        static_views.assetlinks,
        name="assetlinks",
    ),
    url(r"^ios/download/?", static_views.ios_download, name="ios-download"),
    url(r"^ios/NewsBlur.plist", static_views.ios_plist, name="ios-download-plist"),
    url(r"^ios/NewsBlur.ipa", static_views.ios_ipa, name="ios-download-ipa"),
    url(r"^ios/?", static_views.ios, name="ios-static"),
    url(r"^iphone/?", static_views.ios),
    url(r"^ipad/?", static_views.ios),
    url(r"^mac/?$", static_views.mac, name="mac-static"),
    url(r"^macos/?$", static_views.mac),
    url(r"^android/?", static_views.android, name="android-static"),
    url(r"^firefox/?", static_views.firefox, name="firefox"),
    url(r"zebra/", include("zebra.urls", namespace="zebra")),
    url(r"^login/?$", RedirectView.as_view(pattern_name="login", permanent=True)),
    url(r"^signup/?$", RedirectView.as_view(pattern_name="signup", permanent=True)),
    url(r"^forgot-password/?$", RedirectView.as_view(pattern_name="profile-forgot-password", permanent=True)),
    url(r"^refer/(?P<username>[\w.]+)/?$", profile_views.referral_landing, name="referral-landing"),
    url(
        r"^gift/(?P<gift_tier>premium|archive|pro)/(?P<username>[\w.]+)/(?P<gift_code>[a-zA-Z0-9]+)/?$",
        profile_views.gift_redeem,
        name="gift-redeem",
    ),
    url(r"^account/redeem_code/?$", profile_views.redeem_code, name="redeem-code"),
    url(r"^account/login/?$", profile_views.login, name="login"),
    url(r"^account/signup/?$", profile_views.signup, name="signup"),
    url(r"^account/logout/?$", LogoutView.as_view(next_page="/"), name="logout"),
    url(r"^account/ifttt/v1/", include("apps.oauth.urls")),
    url(r"^account/", include("apps.oauth.account_urls", namespace="oauth2_provider")),
    url(r"^monitor/", include("apps.monitor.urls"), name="monitor"),
    url(r"^health-check/?", static_views.health_check, name="health-check"),
    url("", include("django_prometheus.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
