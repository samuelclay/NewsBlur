import os
import sys

import yaml

# ===========================
# = Directory Declaractions =
# ===========================

SETTINGS_DIR = os.path.dirname(__file__)
NEWSBLUR_DIR = os.path.join(SETTINGS_DIR, "../")
MEDIA_ROOT = os.path.join(NEWSBLUR_DIR, "media")
STATIC_ROOT = os.path.join(NEWSBLUR_DIR, "static")
UTILS_ROOT = os.path.join(NEWSBLUR_DIR, "utils")
VENDOR_ROOT = os.path.join(NEWSBLUR_DIR, "vendor")
LOG_FILE = os.path.join(NEWSBLUR_DIR, "logs/newsblur.log")
IMAGE_MASK = os.path.join(NEWSBLUR_DIR, "media/img/mask.png")

# ==============
# = PYTHONPATH =
# ==============

if "/utils" not in " ".join(sys.path):
    sys.path.append(UTILS_ROOT)

if "/vendor" not in " ".join(sys.path):
    sys.path.append(VENDOR_ROOT)

import datetime
import logging
import re

import boto3
import django.http
import paypalrestsdk
import redis
import sentry_sdk
from django.core.exceptions import RequestDataTooBig
from django.http import UnreadablePostError
from mongoengine import connect
from pymongo import monitoring
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.logging import ignore_logger
from sentry_sdk.integrations.redis import RedisIntegration

from utils.mongo_command_monitor import MongoCommandLogger
from utils.sentry_filters import scrub_feed_credentials

# ===================
# = Server Settings =
# ===================

ADMINS = (("Samuel Clay", "samuel@newsblur.com"),)

SERVER_NAME = "newsblur"
SERVER_EMAIL = "server@newsblur.com"
HELLO_EMAIL = "hello@newsblur.com"
NEWSBLUR_URL = "https://www.newsblur.com"
IMAGES_URL = "https://imageproxy.newsblur.com"
PUSH_DOMAIN = "push.newsblur.com"
SECRET_KEY = "YOUR_SECRET_KEY"
# apps/api/social_auth.py uses a native Apple ID and a Google web OAuth client.
SOCIAL_APPLE_CLIENT_IDS = ["com.newsblur.NewsBlur", "com.newsblur.NB-Alpha"]
# apps/api/social_auth.py uses a Sign in with Apple key mounted outside the repository for token revocation.
SOCIAL_APPLE_TEAM_ID = os.environ.get("SOCIAL_APPLE_TEAM_ID", "")
SOCIAL_APPLE_KEY_ID = os.environ.get("SOCIAL_APPLE_KEY_ID", "")
SOCIAL_APPLE_PRIVATE_KEY_PATH = os.environ.get("SOCIAL_APPLE_PRIVATE_KEY_PATH", "")
# apps/api/social_auth.py keeps the Apple Services ID audience separate from native iOS audiences.
SOCIAL_APPLE_WEB_CLIENT_ID = os.environ.get("SOCIAL_APPLE_WEB_CLIENT_ID", "")
SOCIAL_APPLE_REDIRECT_URI = "https://www.newsblur.com/api/social/apple/callback"
SOCIAL_GOOGLE_CLIENT_ID = os.environ.get("SOCIAL_GOOGLE_CLIENT_ID", "")
SOCIAL_GOOGLE_CLIENT_SECRET = os.environ.get("SOCIAL_GOOGLE_CLIENT_SECRET", "")
SOCIAL_GOOGLE_REDIRECT_URI = "https://www.newsblur.com/api/social/google/callback"
# web_social_auth.py uses browser callbacks separate from the mobile app callbacks.
SOCIAL_WEB_ENABLED = True
SOCIAL_APPLE_WEB_REDIRECT_URI = os.environ.get(
    "SOCIAL_APPLE_WEB_REDIRECT_URI", "https://www.newsblur.com/account/social/apple/callback"
)
SOCIAL_GOOGLE_WEB_REDIRECT_URI = os.environ.get(
    "SOCIAL_GOOGLE_WEB_REDIRECT_URI", "https://www.newsblur.com/account/social/google/callback"
)
IMAGES_SECRET_KEY = "YOUR_SECRET_IMAGE_KEY"
DNSIMPLE_TOKEN = "YOUR_DNSIMPLE_TOKEN"
RECAPTCHA_SECRET_KEY = "YOUR_RECAPTCHA_KEY"
YOUTUBE_API_KEY = "YOUR_YOUTUBE_API_KEY"
IMAGES_SECRET_KEY = "YOUR_IMAGES_SECRET_KEY"
DOCKERBUILD = os.getenv("DOCKERBUILD")
REDIS_USER = None
REDIS_STORY_SECONDARY = None
FLASK_SENTRY_DSN = None

# APNS settings for token-based authentication
APNS_TEAM_ID = "YOUR_APNS_TEAM_ID"  # Apple Developer Team ID
APNS_KEY_ID = "YOUR_APNS_KEY_ID"  # APNS Key ID from developer account

# settings.py: Firebase Cloud Messaging service account key for Android push notifications, the key's
# JSON file as a dict. send_android in apps/notifications/models.py sends nothing while this is None.
FCM_SERVICE_ACCOUNT_INFO = None

# ===================
# = Global Settings =
# ===================

DEBUG = True
TEST_DEBUG = False
SEND_BROKEN_LINK_EMAILS = False
DEBUG_QUERIES = False
MANAGERS = ADMINS
PAYPAL_RECEIVER_EMAIL = "samuel@ofbrooklyn.com"
TIME_ZONE = "GMT"
LANGUAGE_CODE = "en-us"
# settings.py: new-signup language revenue starts at the requested October 16, 2026 cutoff (UTC).
LANGUAGE_ANALYTICS_COHORT_START = "2026-10-16T23:25:40"
SITE_ID = 1
USE_I18N = True
from utils.languages import LANGUAGES as UI_LANGUAGES

LANGUAGES = [(code.lower(), name) for code, name in UI_LANGUAGES.items()]
LOCALE_PATHS = (os.path.join(NEWSBLUR_DIR, "locale"),)
LOGIN_REDIRECT_URL = "/"
LOGIN_URL = "/account/login"
MEDIA_URL = "/media/"

# URL prefix for admin media -- CSS, JavaScript and images. Make sure to use a
# trailing slash.
# Examples: "http://foo.com/media/", "/media/".
CIPHER_USERNAMES = False
DEBUG_ASSETS = True
HOMEPAGE_USERNAME = "popular"
ALLOWED_HOSTS = ["*"]
AUTO_PREMIUM_NEW_USERS = True
AUTO_ENABLE_NEW_USERS = True
ENFORCE_SIGNUP_CAPTCHA = False
ENABLE_PUSH = True
PAYPAL_TEST = False
DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5 MB
PROMETHEUS_EXPORT_MIGRATIONS = False
MAX_SECONDS_COMPLETE_ARCHIVE_FETCH = 60 * 60 * 1  # 1 hour
MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED = 60 * 15  # 15 minutes
MAX_EMAILS_SENT_PER_DAY_PER_USER = 20  # Most are story notifications

# Uncomment below to force all feeds to store this many stories. Default is to cut
# off at 25 stories for single subscriber non-premium feeds and 500 for popular feeds.
# OVERRIDE_STORY_COUNT_MAX = 1000

# ===========================
# = Django-specific Modules =
# ===========================

SHELL_PLUS_IMPORTS = [
    "from apps.search.models import SearchFeed, SearchStory, DiscoverStory",
    "import redis",
    "import datetime",
    "from pprint import pprint",
    "import requests",
    "import feedparser",
]
# SHELL_PLUS_PRINT_SQL = True

MIDDLEWARE = (
    "apps.profile.middleware.ServerTimingMiddleware",
    "utils.prometheus_middleware.PrometheusBeforeMiddlewareWrapper",
    "apps.profile.middleware.UserAgentBanMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "apps.profile.language.LanguageCatalogMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "subdomains.middleware.SubdomainMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.static.acquisition.AcquisitionMiddleware",
    "apps.profile.middleware.AttackBanMiddleware",
    "apps.profile.middleware.TimingMiddleware",
    "apps.profile.middleware.LastSeenMiddleware",
    "apps.profile.middleware.ScannerTrackingMiddleware",
    "apps.profile.middleware.IPRateTrackingMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.profile.middleware.SimpsonsMiddleware",
    "apps.profile.middleware.ServerHostnameMiddleware",
    "apps.oauth.validators.ProApplicationMiddleware",
    "apps.profile.language.NewsBlurLocaleMiddleware",
    # 'debug_toolbar.middleware.DebugToolbarMiddleware',
    "utils.request_introspection_middleware.DumpRequestMiddleware",
    "apps.profile.middleware.DBProfilerMiddleware",
    "apps.profile.middleware.SQLLogToConsoleMiddleware",
    "utils.redis_raw_log_middleware.RedisDumpMiddleware",
    "utils.prometheus_middleware.PrometheusAfterMiddlewareWrapper",
)

AUTHENTICATION_BACKENDS = (
    "oauth2_provider.backends.OAuth2Backend",
    "django.contrib.auth.backends.ModelBackend",
)

CORS_ORIGIN_ALLOW_ALL = True
# CORS_ORIGIN_REGEX_WHITELIST = ('^(https?://)?(\w+\.)?newsblur\.com$', )
CORS_ALLOW_CREDENTIALS = True

OAUTH2_PROVIDER = {
    "SCOPES": {
        "read": "View new unread stories, saved stories, and shared stories.",
        "write": "Create new saved stories, shared stories, and subscriptions.",
        "ifttt": "Pair your NewsBlur account with other services.",
        "email": "Access your email address for account identification.",
        "archive": "Archive your browsing history and query it with AI.",
        "mcp": "Connect AI agents to read and write your NewsBlur data",
    },
    "CLIENT_ID_GENERATOR_CLASS": "oauth2_provider.generators.ClientIdGenerator",
    "OAUTH2_VALIDATOR_CLASS": "apps.oauth.validators.ProApplicationValidator",
    "ACCESS_TOKEN_EXPIRE_SECONDS": 60 * 60 * 24 * 365 * 10,  # 10 years
    "AUTHORIZATION_CODE_EXPIRE_SECONDS": 60 * 60,  # 1 hour
    "PKCE_REQUIRED": False,  # Allow legacy OAuth clients that don't support PKCE (e.g., Unread, other third-party apps)
}

# MCP OAuth - secret for the MCP server's upstream OAuth application
MCP_OAUTH_CLIENT_SECRET = "newsblur-mcp-dev-secret"

# ===========
# = Logging =
# ===========

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[%(asctime)-12s] %(message)s",
            "datefmt": "%b %d %H:%M:%S",
        },
        "simple": {"format": "%(message)s"},
    },
    "handlers": {
        "null": {
            "level": "DEBUG",
            "class": "logging.NullHandler",
        },
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "vendor.apns": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "log_file": {
            "level": "DEBUG",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": LOG_FILE,
            "maxBytes": 16777216,  # 16megabytes
            "formatter": "verbose",
        },
        "mail_admins": {
            "level": "CRITICAL",
            "class": "django.utils.log.AdminEmailHandler",
            # 'filters': ['require_debug_false'],
            "include_html": True,
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console", "log_file", "mail_admins"],
            "level": "ERROR",
            "propagate": False,
        },
        "django.db.backends": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.security.DisallowedHost": {
            "handlers": ["null"],
            "propagate": False,
        },
        "elasticsearch": {
            "handlers": ["console", "log_file"],
            "level": "ERROR",
            # 'level': 'DEBUG',
            "propagate": False,
        },
        "elasticsearch.trace": {
            "handlers": ["console", "log_file"],
            "level": "ERROR",
            # 'level': 'DEBUG',
            "propagate": False,
        },
        "zebra": {
            "handlers": ["console", "log_file"],
            # 'level': 'ERROR',
            "level": "DEBUG",
            "propagate": False,
        },
        "newsblur": {
            "handlers": ["console", "log_file"],
            "level": "DEBUG",
            "propagate": False,
        },
        "readability": {
            "handlers": ["console", "log_file"],
            "level": "WARNING",
            "propagate": False,
        },
        "apps": {
            "handlers": ["log_file"],
            "level": "DEBUG",
            "propagate": True,
        },
        "subdomains.middleware": {
            "level": "ERROR",
            "propagate": False,
        },
    },
    "filters": {"require_debug_false": {"()": "django.utils.log.RequireDebugFalse"}},
}

logging.getLogger("requests").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

# ==========================
# = Miscellaneous Settings =
# ==========================

DAYS_OF_UNREAD = 30
DAYS_OF_UNREAD_FREE = 14
DAYS_OF_UNREAD_ARCHIVE = 9999
# DoSH can be more, since you can up this value by N, and after N days,
# you can then up the DAYS_OF_UNREAD value with no impact.
# The max is for archive subscribers.
DAYS_OF_STORY_HASHES = DAYS_OF_UNREAD
DAYS_OF_STORY_HASHES_ARCHIVE = DAYS_OF_UNREAD_ARCHIVE

# SUBSCRIBER_EXPIRE sets the number of days after which a user who hasn't logged in
# is no longer considered an active subscriber
SUBSCRIBER_EXPIRE = 7

# PRO_MINUTES_BETWEEN_FETCHES sets the number of minutes to fetch feeds for
# Premium Pro accounts. Defaults to every 5 minutes, but that's for NewsBlur
# servers. On your local, you should probably set this to 10-15 minutes
PRO_MINUTES_BETWEEN_FETCHES = 5

# DOMAIN_FETCHES_PER_MINUTE caps how many feeds on a single domain can be fetched
# per minute across ALL task servers combined; feeds over budget are silently
# deferred, not errored. See utils/domain_fetch_limiter.py. Production data
# (July 2026) shows 99.75% of hosts stay under 1 fetch/minute, so this only
# touches the handful of hottest domains. 30/minute is one fetch every 2
# seconds, gentle for any single site.
DOMAIN_FETCHES_PER_MINUTE = 30

# Hosts that can take more than the default get raised budgets: multi-tenant hosts
# whose volume is breadth, not hammering, plus large single sites with power users
# whose many feeds deserve better than the default. Values chosen from measured
# production rates (utils/domain_fetch_limiter.py has the methodology).
# SCRAPINGBEE_HOST_DAILY_CREDIT_CAP is the most ScrapingBee credits any single target
# host may spend per day across every proxy call site; past it the paid proxies are
# skipped and the skip shows up as status="capped" on the ScrapingBee Usage dashboard
# row. Only the hottest few hosts spend even half this normally, while one user's
# 1,700 AbeBooks search feeds hit ~43K/day. See apps/statistics/rscrapingbee.py.
SCRAPINGBEE_HOST_DAILY_CREDIT_CAP = 1000
# SCRAPINGBEE_DORMANT_SUBSCRIBER_DAYS: a forbidden feed whose only subscriber hasn't been
# seen in this many days isn't fetched through the paid proxy until they come back (the
# skip shows as status="dormant" on the dashboard). Half of the 237K single-subscriber
# forbidden feeds belong to accounts idle for over a year (September 2026 audit). See
# Feed.has_dormant_sole_subscriber in apps/rss_feeds/models.py.
SCRAPINGBEE_DORMANT_SUBSCRIBER_DAYS = 365
# Per-user share of the ScrapingBee plan. Every proxied feed fetch is charged to the feed's
# subscribers (up to 20 of them), and a feed is only proxied while at least one of its
# subscribers is under budget, so no reader can drain the pool for everyone else. Leave
# SCRAPINGBEE_USER_PERIOD_CREDIT_BUDGET at None to split the credits left in the billing
# period evenly across the users charged in the last week (never assuming fewer than
# SCRAPINGBEE_USER_BUDGET_MIN_USERS of them), or set a fixed number of credits per user
# per period. Only feeds with a single active reader are rationed this way; a feed shared
# by two or more active readers (Feed.has_multiple_active_subscribers) is always proxied,
# since one credit serves all of them. Skips show as status="user_budget" on the dashboard.
# See RScrapingBee.user_period_budget in apps/statistics/rscrapingbee.py.
SCRAPINGBEE_USER_PERIOD_CREDIT_BUDGET = None
SCRAPINGBEE_USER_BUDGET_MIN_USERS = 5000

DOMAIN_FETCHES_PER_MINUTE_OVERRIDES = {
    # 10,600+ distinct channels/hour; actual traffic goes to the YouTube Data API
    # at googleapis.com (utils/youtube_fetcher.py), which has its own quota. All
    # youtube subdomains (gdata.youtube.com legacy addresses) collapse into this
    # budget in feed_host(); combined demand measured ~425/min in August 2026.
    "youtube.com": 600,
    # Google's feed CDN, 6,900+ distinct feeds/hour, built to be crawled.
    "feeds.feedburner.com": 200,
    "feeds2.feedburner.com": 60,
    # Mostly Pro users' 5-minute search feeds (measured ~250/min demand in August
    # 2026); 120/min cycles every search roughly every 15-20 minutes.
    "news.google.com": 120,
    # Amazon-owned book marketplace with a Pro bookseller watching 1,700 search
    # feeds. At 120/min AbeBooks started answering bot-challenge pages to some task
    # server IPs (September 2026), and every challenged fetch was proxied through
    # ScrapingBee at a credit apiece. 60/min still cycles their feeds every ~15
    # minutes (the limiter's deferral cap is an hour) while halving the hammering.
    "abebooks.com": 60,
}

# Reddit feeds come from RedListen (utils/redlisten.py), not reddit.com, so reddit hosts
# skip the per-domain budget above (utils/domain_fetch_limiter.py). These are the Pro
# plan's monthly quotas; RedListen's own x-quota-limit and x-items-limit headers take
# over once a response carries them. Automatic fetching (the hourly poller in
# utils/redlisten_poller.py and the comment-thread and search feeds) stops at
# REDLISTEN_BACKGROUND_SHARE of each quota, leaving the rest for fetches a reader asks
# for (insta-fetch, refresh, retry). Pro allows 120 requests a minute per key.
REDLISTEN_API_KEY = None
REDLISTEN_MONTHLY_REQUESTS = 50000
REDLISTEN_MONTHLY_RESULTS = 1000000
REDLISTEN_BACKGROUND_SHARE = 0.99
REDLISTEN_REQUESTS_PER_MINUTE = 100
# Every key on the account draws on the production quota, so development servers only
# make one-off fetches unless this is turned on.
REDLISTEN_BACKGROUND_IN_DEBUG = False

# Individual X user feeds run on the X API v2 pay-per-use credit model
# (utils/x_api.py, utils/twitter_fetcher.py) billed through usage credits (apps/analyzer/ai_credits.py).
# Leave X_API_BEARER_TOKEN unset until configured in secrets.
X_API_BEARER_TOKEN = None
X_API_MONTHLY_BUDGET_CENTS = 50000  # $500/month soft budget (emails admins at each $500 milestone)
X_API_HARD_BUDGET_CAP = False  # Soft cap by default because readers pay for X posts through usage billing
X_API_BACKGROUND_SHARE = 0.90  # Reserve 10% for reader-requested adds/refreshes when hard cap is on
X_API_REQUESTS_PER_MINUTE = 60
X_API_BACKGROUND_IN_DEBUG = False
# Keep dormant legacy twitter.com/x.com feeds paused in the background until a reader
# with usage billing adds or manually refreshes them, unless flipped on explicitly.
X_API_FETCH_LEGACY_FEEDS = False
X_API_EXCLUDE_REPLIES_RETWEETS = True

ROOT_URLCONF = "newsblur_web.urls"
INTERNAL_IPS = ("127.0.0.1",)
LOGGING_LOG_SQL = True
APPEND_SLASH = False
SESSION_ENGINE = "redis_sessions.session"
TEST_RUNNER = "utils.testrunner.TestRunner"
SESSION_COOKIE_NAME = "newsblur_sessionid"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 365 * 10  # 10 years
SESSION_COOKIE_DOMAIN = ".newsblur.com"
SESSION_COOKIE_HTTPONLY = False
SESSION_COOKIE_SECURE = True
SENTRY_DSN = "https://XXXNEWSBLURXXX@app.getsentry.com/99999999"
SESSION_SERIALIZER = "django.contrib.sessions.serializers.PickleSerializer"
DATA_UPLOAD_MAX_NUMBER_FIELDS = None  # Handle long /reader/complete_river calls
EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"

# ==============
# = Subdomains =
# ==============

SUBDOMAIN_URLCONFS = {
    None: "newsblur_web.urls",
    "www": "newsblur_web.urls",
    "nb": "newsblur_web.urls",
}
REMOVE_WWW_FROM_DOMAIN = True

# ===========
# = Logging =
# ===========

LOG_LEVEL = logging.DEBUG
LOG_TO_STREAM = False

# ===============
# = Django Apps =
# ===============

OAUTH2_PROVIDER_APPLICATION_MODEL = "oauth2_provider.Application"

INSTALLED_APPS = (
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.admin",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django_extensions",
    "django_prometheus",
    "paypal.standard.ipn",
    "apps.rss_feeds",
    "apps.reader",
    "apps.analyzer",
    "apps.feed_import",
    "apps.profile",
    "apps.recommendations",
    "apps.statistics",
    "apps.notifications",
    "apps.static",
    "apps.mobile",
    "apps.push",
    "apps.social",
    "apps.oauth",
    "apps.search",
    "apps.categories",
    "apps.discover",
    "apps.describe",
    "apps.timeless",
    "apps.ask_ai",
    "apps.listen",
    "apps.webfeed",
    "apps.reorganize",
    "apps.archive_extension",
    "apps.mcp",
    "apps.archive_assistant",
    "apps.team",
    "apps.relevance",
    "apps.monitor",
    "utils",  # missing models so no migrations
    "vendor",
    "typogrify",
    "vendor.zebra",
    "anymail",
    "oauth2_provider",
    "corsheaders",
    "pipeline",
)

# ===================
# = Stripe & Paypal =
# ===================

STRIPE_SECRET = "YOUR-SECRET-API-KEY"
STRIPE_PUBLISHABLE = "YOUR-PUBLISHABLE-API-KEY"
# The signing secret of the Stripe webhook endpoint, which vendor/zebra/views.py checks each event against. Outside
# development, each event that arrives while it is empty reports an error.
STRIPE_WEBHOOK_SECRET = ""
ZEBRA_ENABLE_APP = True

# Usage billing for AI credits past a plan's monthly ones, charged at 1 cent each to the card
# the reader saves on Stripe (apps/analyzer/ai_credits.py). Without it and without the two
# per-classification prices usage billing used before credits, AI credits aren't counted,
# as on a self-hosted server.
AI_CREDITS_USAGE_BILLING = False
STRIPE_PRICE_TEXT_CLASSIFICATION = ""
STRIPE_PRICE_IMAGE_CLASSIFICATION = ""

PAYPAL_API_CLIENTID = "YOUR-PAYPAL-API-CLIENTID"
PAYPAL_API_SECRET = "YOUR-PAYPAL-API-SECRET"
# The id of the PayPal webhook, which apps/profile/views.py paypal_webhooks asks PayPal to verify each notification
# against. Outside development, each notification that arrives while it is empty reports an error.
PAYPAL_WEBHOOK_ID = ""

GOOGLE_PLAY_PACKAGE_NAME = "com.newsblur"
GOOGLE_PLAY_SERVICE_ACCOUNT_INFO = None

# ==========
# = Celery =
# ==========

CELERY_TASK_ROUTES = {
    "work-queue": {"queue": "work_queue", "binding_key": "work_queue"},
    # Long merges run on the work servers, off the fetch queues (apps/rss_feeds/tasks.py MergeFeeds).
    "merge-feeds": {"queue": "work_queue", "binding_key": "work_queue"},
    "new-feeds": {"queue": "new_feeds", "binding_key": "new_feeds"},
    "push-feeds": {"queue": "push_feeds", "binding_key": "push_feeds"},
    "update-feeds": {"queue": "update_feeds", "binding_key": "update_feeds"},
    "beat-tasks": {"queue": "cron_queue", "binding_key": "cron_queue"},
    "search-indexer": {"queue": "search_indexer", "binding_key": "search_indexer"},
    "discover-indexer": {
        "queue": "discover_indexer",
        "binding_key": "discover_indexer",
    },
    "archive-categorize": {"queue": "push_feeds", "binding_key": "push_feeds"},
    "archive-index-elasticsearch": {"queue": "push_feeds", "binding_key": "push_feeds"},
    "archive-process-batch": {"queue": "push_feeds", "binding_key": "push_feeds"},
    "archive-cleanup-old": {"queue": "push_feeds", "binding_key": "push_feeds"},
    "generate-user-briefing": {"queue": "work_queue", "binding_key": "work_queue"},
    "describe-feeds-search": {"queue": "work_queue", "binding_key": "work_queue"},
    "compute-story-clusters": {"queue": "update_feeds", "binding_key": "update_feeds"},
}
CELERY_TASK_QUEUES = {
    "work_queue": {
        "exchange": "work_queue",
        "exchange_type": "direct",
        "binding_key": "work_queue",
    },
    "new_feeds": {
        "exchange": "new_feeds",
        "exchange_type": "direct",
        "binding_key": "new_feeds",
    },
    "push_feeds": {
        "exchange": "push_feeds",
        "exchange_type": "direct",
        "binding_key": "push_feeds",
    },
    "update_feeds": {
        "exchange": "update_feeds",
        "exchange_type": "direct",
        "binding_key": "update_feeds",
    },
    "cron_queue": {
        "exchange": "cron_queue",
        "exchange_type": "direct",
        "binding_key": "cron_queue",
    },
    "beat_feeds_task": {
        "exchange": "beat_feeds_task",
        "exchange_type": "direct",
        "binding_key": "beat_feeds_task",
    },
    "search_indexer": {
        "exchange": "search_indexer",
        "exchange_type": "direct",
        "binding_key": "search_indexer",
    },
    "discover_indexer": {
        "exchange": "discover_indexer",
        "exchange_type": "direct",
        "binding_key": "discover_indexer",
    },
    "ask_ai": {
        "exchange": "ask_ai",
        "exchange_type": "direct",
        "binding_key": "ask_ai",
    },
}
CELERY_TASK_DEFAULT_QUEUE = "work_queue"

# settings.py: the queue apps/reorganize/tasks.py sends reorganization runs to. Staging runs no Celery worker
# of its own and shares production's broker, so its deploy (ansible/roles/web/tasks/staging_services.yml) sets
# this to a queue only staging's task-staging worker reads; production workers don't have unmerged tasks.
REORGANIZE_QUEUE = "work_queue"

# settings.py: the queue apps/describe/views.py sends Describe searches to. Staging runs no Celery worker of
# its own and shares production's broker, so its deploy (ansible/roles/web/tasks/staging_services.yml) sets
# this to a queue only staging's task-staging worker reads; production workers don't have unmerged tasks.
DESCRIBE_SEARCH_QUEUE = "work_queue"

# Worktree queue isolation: prefix all queue names so worktree celery workers
# only process tasks from their own worktree, not from main or other worktrees.
NEWSBLUR_WORKTREE = os.environ.get("NEWSBLUR_WORKTREE", "")
if NEWSBLUR_WORKTREE:
    CELERY_TASK_QUEUES = {
        f"{NEWSBLUR_WORKTREE}_{name}": {
            "exchange": f"{NEWSBLUR_WORKTREE}_{name}",
            "exchange_type": config["exchange_type"],
            "binding_key": f"{NEWSBLUR_WORKTREE}_{name}",
        }
        for name, config in CELERY_TASK_QUEUES.items()
    }
    CELERY_TASK_DEFAULT_QUEUE = f"{NEWSBLUR_WORKTREE}_{CELERY_TASK_DEFAULT_QUEUE}"
    CELERY_TASK_ROUTES = {
        name: {
            "queue": f"{NEWSBLUR_WORKTREE}_{route['queue']}",
            "binding_key": f"{NEWSBLUR_WORKTREE}_{route['binding_key']}",
        }
        for name, route in CELERY_TASK_ROUTES.items()
    }
    # settings.py: apps/describe/views.py names this queue itself, so the routes above never apply to it.
    DESCRIBE_SEARCH_QUEUE = f"{NEWSBLUR_WORKTREE}_{DESCRIBE_SEARCH_QUEUE}"

CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_IMPORTS = (
    "apps.rss_feeds.tasks",
    "apps.social.tasks",
    "apps.reader.tasks",
    "apps.profile.tasks",
    "apps.feed_import.tasks",
    "apps.search.tasks",
    "apps.statistics.tasks",
    "apps.ask_ai.tasks",
    "apps.reorganize.tasks",
    "apps.describe.tasks",
    "apps.timeless.tasks",
    "apps.archive_extension.tasks",
    "apps.archive_assistant.tasks",
    "apps.briefing.tasks",
    "apps.clustering.tasks",
    "apps.team.tasks",
    "apps.relevance.tasks",
)
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True  # Retry if task fails
# newsblur_web/settings.py: Each pool process is replaced after this many tasks. At 10, a busy fetch
# server forked a new process every couple of seconds, and on the 4 CPU servers some of those new
# processes couldn't get the CPU to report in before CELERY_WORKER_PROC_ALIVE_TIMEOUT and were
# SIGKILLed (most of the worker SIGKILLs in Sentry). CELERY_WORKER_MAX_MEMORY_PER_CHILD still
# recycles any process that grows too large.
CELERY_WORKER_MAX_TASKS_PER_CHILD = 50
CELERY_WORKER_MAX_MEMORY_PER_CHILD = 750 * 1024
# newsblur_web/settings.py: How long a freshly forked pool process has to report it's ready before
# celery kills it. The 4 second default is too short on a CPU-saturated server.
CELERY_WORKER_PROC_ALIVE_TIMEOUT = 30
CELERY_TASK_TIME_LIMIT = 12 * 30
CELERY_WORKER_DISABLE_RATE_LIMITS = True
SECONDS_TO_DELAY_CELERY_EMAILS = 60

# Master switch for the grandfathered $12/$24 -> $36 premium pricing migration. The nightly beat
# tasks below are always registered (cron-driven); they only act while this is True. Set here in
# base settings so every server (including the task workers that run the campaign) loads it.
# Shell calls to Profile.run_premium_pricing_migration(...) bypass this flag for testing.
PREMIUM_PRICING_MIGRATION_ENABLED = True

# Safety gate for actually cancelling a non-approving PayPal subscriber's old subscription.
# When True, legacy PayPal subscriptions that cannot be revised to $36 are cancelled before
# renewal and the subscriber receives the PayPal pricing migration email.
PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED = True

PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS = 30

CELERY_BEAT_SCHEDULE = {
    "task-feeds": {
        "task": "task-feeds",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "beat_feeds_task"},
    },
    "task-broken-feeds": {
        "task": "task-broken-feeds",
        "schedule": datetime.timedelta(hours=6),
        "options": {"queue": "beat_feeds_task"},
    },
    # Fetches every subreddit and Reddit user that active feeds read, in batches,
    # on the RedListen budget (utils/redlisten_poller.py).
    "poll-redlisten": {
        "task": "poll-redlisten",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    "freshen-homepage": {
        "task": "freshen-homepage",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    "collect-stats": {
        "task": "collect-stats",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    "collect-feedback": {
        "task": "collect-feedback",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    # Pulls a read-only 28-day Google Search Console snapshot for /monitor/seo-funnel
    # and the SEO & Conversion Funnel Grafana dashboard (apps/statistics/tasks.py).
    "collect-gsc-metrics": {
        "task": "collect-gsc-metrics",
        "schedule": datetime.timedelta(hours=12),
        "options": {"queue": "cron_queue"},
    },
    "share-popular-stories": {
        "task": "share-popular-stories",
        "schedule": datetime.timedelta(minutes=10),
        "options": {"queue": "cron_queue"},
    },
    "refresh-trending-stories": {
        "task": "refresh-trending-stories",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    "curate-global-shared-stories": {
        "task": "curate-global-shared-stories",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    "clean-analytics": {
        "task": "clean-analytics",
        "schedule": datetime.timedelta(hours=12),
        "options": {"queue": "cron_queue", "timeout": 720 * 10},
    },
    "reimport-stripe-history": {
        "task": "reimport-stripe-history",
        "schedule": datetime.timedelta(hours=6),
        "options": {"queue": "cron_queue"},
    },
    # 'clean-spam': {
    #     'task': 'clean-spam',
    #     'schedule': datetime.timedelta(hours=1),
    #     'options': {'queue': 'cron_queue'},
    # },
    "clean-social-spam": {
        "task": "clean-social-spam",
        "schedule": datetime.timedelta(hours=6),
        "options": {"queue": "cron_queue"},
    },
    "premium-expire": {
        "task": "premium-expire",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Lapses teams past their paid period, puts back teammates' overwritten Pro flags and deletes the undo records of
    # bulk reads of team sites older than 7 days (apps/team/tasks.py).
    "team-pro-grants": {
        "task": "team-pro-grants",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Finishes a Move to team whose read state and training a crash left unmoved (apps/team/move_to_team.py).
    "team-finish-moves": {
        "task": "team-finish-moves",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Applies a team folder rename's or move's path moves whose task a crash lost (apps/team/folders.py).
    "team-finish-path-moves": {
        "task": "team-finish-path-moves",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Puts right the marker rows of teams' notification rules that a lost sync left (apps/team/notify_rules.py).
    "team-resync-notification-markers": {
        "task": "team-resync-notification-markers",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Queues the count of how long each team folder's stories waited for a first read, for each team whose owner's
    # clock has passed 3 AM two days after its last counted day (apps/team/folder_days.py).
    "team-folder-days": {
        "task": "team-folder-days",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Starts and ends Time off in each person's timezone and announces regular rotation turns (apps/team/time_off.py).
    "team-schedules": {
        "task": "team-schedules",
        "schedule": datetime.timedelta(minutes=5),
        "options": {"queue": "cron_queue"},
    },
    # Checks due unread-story escalations for team notification rules (apps/team/escalation.py).
    "team-escalations": {
        "task": "team-escalations",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    # Alerts once per unread episode when a team folder goes unread for coverage_stale_days (apps/team/unread_alerts.py).
    "team-unread-alerts": {
        "task": "team-unread-alerts",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Sends the weekly coverage report email on Friday afternoon in each recipient's timezone (apps/team/coverage_report.py).
    "team-coverage-reports": {
        "task": "team-coverage-reports",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Checks active teams' feeds for >=24h fetch/page exceptions or unusual silence (apps/team/broken_feeds.py).
    "team-broken-feeds": {
        "task": "team-broken-feeds",
        "schedule": datetime.timedelta(hours=6),
        "options": {"queue": "cron_queue"},
    },
    # Prunes channel delivery log entries older than 14 days (apps/team/channel_providers.py).
    "team-prune-channel-deliveries": {
        "task": "team-prune-channel-deliveries",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Sends scheduled external/internal team email digests when due in their timezone (apps/team/digests.py).
    "team-send-digests": {
        "task": "team-send-digests",
        "schedule": datetime.timedelta(minutes=15),
        "options": {"queue": "cron_queue"},
    },
    # Generates shared daily AI team briefings at each team's configured hour (apps/team/team_briefing.py).
    "team-daily-briefings": {
        "task": "team-daily-briefings",
        "schedule": datetime.timedelta(minutes=30),
        "options": {"queue": "cron_queue"},
    },
    # Checks due page change watchers on active teams and publishes visible-text diffs (apps/team/page_watchers.py).
    "team-page-watchers": {
        "task": "team-page-watchers",
        "schedule": datetime.timedelta(minutes=30),
        "options": {"queue": "cron_queue"},
    },
    # Enforces Enterprise team data retention policies daily (apps/team/compliance.py).
    "team-enforce-retention": {
        "task": "team-enforce-retention",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Looks again for the DNS record of every verified single sign-on domain of a Premium Team Enterprise team, emails
    # the owner when one goes missing and unverifies a domain missing it for 7 days (apps/team/sso_domains.py).
    "team-recheck-domains": {
        "task": "team-recheck-domains",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Ends the sessions older than the session length limit a Premium Team Enterprise team set, for each of its
    # teammates, the owner included (apps/team/sso_sessions.py end_long_sessions).
    "team-end-long-sessions": {
        "task": "team-end-long-sessions",
        "schedule": datetime.timedelta(minutes=10),
        "options": {"queue": "cron_queue"},
    },
    # Ends each seat a deactivation in a Premium Team Enterprise team's SCIM directory still owes, one whose removal
    # couldn't happen when the directory turned the person off (apps/team/scim.py end_owed_seats).
    "team-end-owed-directory-seats": {
        "task": "team-end-owed-directory-seats",
        "schedule": datetime.timedelta(minutes=10),
        "options": {"queue": "cron_queue"},
    },
    # Reads again the settings of every single sign-on provider a Premium Team Enterprise team saved, keeping the last
    # good ones when they can't be read (apps/team/sso_connection.py).
    "team-refresh-sso-metadata": {
        "task": "team-refresh-sso-metadata",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Sends the summary of each notification window that ended (apps/notifications/frequency.py).
    "notifications-flush-held": {
        "task": "notifications-flush-held",
        "schedule": datetime.timedelta(minutes=5),
        "options": {"queue": "cron_queue"},
    },
    # Turns the reads waiting for each relevance profile into signals and mirrors its saves and shares
    # (apps/relevance/tasks.py).
    "relevance-collect-signals": {
        "task": "relevance-collect-signals",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    # Queues the relevance profile rebuilds that presses and collections asked for, once they are due
    # (apps/relevance/tasks.py).
    "relevance-refresh-requested": {
        "task": "relevance-refresh-requested",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    # Queues the rescorings of relevance scores that changes to training asked for, once they are due
    # (apps/relevance/tasks.py).
    "relevance-rescore-requested": {
        "task": "relevance-rescore-requested",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    # Rebuilds every relevance profile used in the last 30 days (apps/relevance/tasks.py).
    "relevance-refresh-used": {
        "task": "relevance-refresh-used",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    # Feeds nobody fetches are never trimmed by a fetch (apps/rss_feeds/tasks.py TrimAbandonedFeeds).
    "trim-abandoned-feeds": {
        "task": "trim-abandoned-feeds",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "activate-next-new-user": {
        "task": "activate-next-new-user",
        "schedule": datetime.timedelta(minutes=5),
        "options": {"queue": "cron_queue"},
    },
    "email-feed-limit-notifications": {
        "task": "email-feed-limit-notifications",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "charge-monthly-ai-credit-overage": {
        "task": "charge-monthly-ai-credit-overage",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "email-premium-renewal-notice": {
        "task": "email-premium-renewal-notice",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "generate-briefings": {
        "task": "generate-briefings",
        "schedule": datetime.timedelta(minutes=1),
        "options": {"queue": "cron_queue"},
    },
    "sync-timeless-corpus": {
        "task": "sync-timeless-corpus",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "poll-timeless-batches": {
        "task": "poll-timeless-batches",
        "schedule": datetime.timedelta(hours=2),
        "options": {"queue": "cron_queue"},
    },
    "fit-timeless-value-model": {
        "task": "fit-timeless-value-model",
        "schedule": datetime.timedelta(hours=6),
        "options": {"queue": "cron_queue"},
    },
    "refund-unredeemed-gifts": {
        "task": "refund-unredeemed-gifts",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "recheck-store-receipts": {
        "task": "recheck-store-receipts",
        "schedule": datetime.timedelta(hours=1),
        "options": {"queue": "cron_queue"},
    },
    "premium-pricing-migration": {
        "task": "premium-pricing-migration",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
    "reconcile-premium-pricing-migration": {
        "task": "reconcile-premium-pricing-migration",
        "schedule": datetime.timedelta(hours=24),
        "options": {"queue": "cron_queue"},
    },
}

# Beat tasks that should also run in worktrees during development.
# Tasks here ALSO exist in CELERY_BEAT_SCHEDULE above — this set just controls
# which ones survive the worktree filter. In production (no NEWSBLUR_WORKTREE env),
# this set is ignored and the full CELERY_BEAT_SCHEDULE runs as-is.
# Entries can be removed once a feature is stable and no longer needs worktree testing.
CELERY_WORKTREE_BEAT_TASKS = {
    "generate-briefings",
}

if NEWSBLUR_WORKTREE:
    CELERY_BEAT_SCHEDULE = {
        name: entry for name, entry in CELERY_BEAT_SCHEDULE.items() if name in CELERY_WORKTREE_BEAT_TASKS
    }

# =========
# = Mongo =
# =========

if DOCKERBUILD:
    MONGO_PORT = 29019
else:
    MONGO_PORT = 27017
MONGO_DB = {
    "host": f"newsblur_db_mongo:{MONGO_PORT}",
    "name": "newsblur",
}
MONGO_ANALYTICS_DB = {
    "host": f"newsblur_db_mongo_analytics:{MONGO_PORT}",
    "name": "nbanalytics",
}

# =================
# = Elasticsearch =
# =================

ELASTICSEARCH_FEED_HOST = "http://db-elasticsearch.service.nyc1.consul:9200"
ELASTICSEARCH_STORY_HOST = "http://db-elasticsearch.service.nyc1.consul:9200"
ELASTICSEARCH_DISCOVER_HOST = "http://db-elasticsearch-v8.service.nyc1.consul:9208"

# ====================
# = Database Routers =
# ====================


class MasterSlaveRouter(object):
    """A router that sets up a simple master/slave configuration"""

    def db_for_read(self, model, **hints):
        "Point all read operations to a random slave"
        return "slave"

    def db_for_write(self, model, **hints):
        "Point all write operations to the master"
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        "Allow any relation between two objects in the db pool"
        db_list = ("slave", "default")
        if obj1._state.db in db_list and obj2._state.db in db_list:
            return True
        return None

    def allow_migrate(self, db, model):
        "Explicitly put all models on all databases."
        return True


# ===============
# = Social APIs =
# ===============

FACEBOOK_APP_ID = "111111111111111"
FACEBOOK_SECRET = "99999999999999999999999999999999"
FACEBOOK_NAMESPACE = "newsblur"
TWITTER_CONSUMER_KEY = "ooooooooooooooooooooo"
TWITTER_CONSUMER_SECRET = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
YOUTUBE_API_KEY = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
KASARO_API_KEY = None
SCRAPINGBEE_API_KEY = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"

# Listen (apps/listen) reads stories aloud with ElevenLabs. Without a real key the feature reports itself
# unavailable. The node stream server (node/listen.coffee) reads the same key from node/.env.
ELEVENLABS_API_KEY = "sk_XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
LISTEN_MODEL = "eleven_v4_turbo"

# ===============
# = AWS Backing =
# ===============


BACKED_BY_AWS = {
    "pages_on_s3": False,
    "icons_on_s3": False,
}

PROXY_S3_PAGES = True
S3_BACKUP_BUCKET = "newsblur-backups"
S3_PAGES_BUCKET_NAME = "pages.newsblur.com"
S3_ICONS_BUCKET_NAME = "icons.newsblur.com"
S3_AVATARS_BUCKET_NAME = "avatars.newsblur.com"
S3_LISTEN_BUCKET_NAME = "listen.newsblur.com"

# ==================
# = Configurations =
# ==================

if DOCKERBUILD:
    from newsblur_web.docker_local_settings import *

try:
    from newsblur_web.local_settings import *
except ModuleNotFoundError:
    pass

if os.environ.get("MERCURY_PARSER_API_KEY"):
    MERCURY_PARSER_API_KEY = os.environ["MERCURY_PARSER_API_KEY"]

started_task_or_app = False
try:
    from newsblur_web.task_env import *

    print(" ---> Starting NewsBlur task server...")
    started_task_or_app = True
except ModuleNotFoundError:
    pass
try:
    from newsblur_web.app_env import *

    print(" ---> Starting NewsBlur app server...")
    started_task_or_app = True
except ModuleNotFoundError:
    pass
if not started_task_or_app:
    print(" ---> Starting NewsBlur development server...")

if DOCKERBUILD:
    CELERY_WORKER_CONCURRENCY = 2
elif "task-work" in SERVER_NAME or SERVER_NAME.startswith("task-"):
    CELERY_WORKER_CONCURRENCY = 4
elif (os.cpu_count() or 0) <= 4:
    # newsblur_web/settings.py: The 4 CPU, 7 GB fetch servers (htask-celery-01 through 10) ran CPU
    # saturated at 24 processes and are the only ones the kernel OOM killer and the slow-start
    # SIGKILLs hit. The memory cap is measured on RSS, which counts the ~190 MB a pool process
    # shares with its parent: processes measured ~355 MB RSS, ~160 MB of it their own. 16 at the
    # usual size use ~3 GB; 16 all at the 600 MB cap would use ~7 GB of the 7.7 GB, which is why
    # the cap is lower here than on the 15 GB servers. Chosen by the CPU count the worker sees, so
    # a server that's resized picks up the right setting.
    CELERY_WORKER_CONCURRENCY = 16
    CELERY_WORKER_MAX_MEMORY_PER_CHILD = 600 * 1024
else:
    CELERY_WORKER_CONCURRENCY = 24

if not DEBUG:
    INSTALLED_APPS += ("django_ses",)

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration(), RedisIntegration(), CeleryIntegration()],
        server_name=SERVER_NAME,
        # Set traces_sample_rate to 1.0 to capture 100%
        # of transactions for performance monitoring.
        # We recommend adjusting this value in production,
        traces_sample_rate=0.01,
        # If you wish to associate users to errors (assuming you are using
        # django.contrib.auth) you may enable sending PII data.
        send_default_pii=True,
        before_send=scrub_feed_credentials,
        before_send_transaction=scrub_feed_credentials,
        # UnreadablePostError is a client hanging up in the middle of a POST and
        # RequestDataTooBig is a bot posting an oversized body, mostly at the /push/
        # callbacks. Both come from the outside world, so there is nothing to fix.
        ignore_errors=[SystemExit, UnreadablePostError, RequestDataTooBig],
    )
    # Bots probing the servers by IP address send a bad Host header, which Django
    # reports as an error through this logger. It is noise, not a broken request.
    ignore_logger("django.security.DisallowedHost")
    sentry_sdk.utils.MAX_STRING_LENGTH = 8192

COMPRESS = not DEBUG
ACCOUNT_ACTIVATION_DAYS = 30
AWS_ACCESS_KEY_ID = S3_ACCESS_KEY
AWS_SECRET_ACCESS_KEY = S3_SECRET

os.environ["AWS_ACCESS_KEY_ID"] = AWS_ACCESS_KEY_ID
os.environ["AWS_SECRET_ACCESS_KEY"] = AWS_SECRET_ACCESS_KEY

os.environ["HF_HOME"] = "/srv/newsblur/docker/volumes/discover"


# Prometheus multiprocess mode is enabled only under Gunicorn, which sets
# PROMETHEUS_MULTIPROC_DIR in config/gunicorn_conf.py before Django loads.
# Setting it here would enable it for every Django process: Celery children
# (recycled by CELERY_WORKER_MAX_MEMORY_PER_CHILD) each wrote a counter and
# histogram file into .prom_cache that nothing ever scraped or deleted, which
# grew to 162,000 files on a task server. Without the env var,
# prometheus_client keeps metrics in memory and writes no files.

if DEBUG:
    template_loaders = [
        "django.template.loaders.filesystem.Loader",
        "django.template.loaders.app_directories.Loader",
    ]
else:
    template_loaders = [
        (
            "django.template.loaders.cached.Loader",
            (
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ),
        ),
    ]


BASE_DIR = os.path.dirname(os.path.dirname(__file__))

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            os.path.join(NEWSBLUR_DIR, "templates"),
            os.path.join(NEWSBLUR_DIR, "vendor/zebra/templates"),
        ],
        # 'APP_DIRS': True,
        "OPTIONS": {
            "context_processors": [
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.debug",
                "django.template.context_processors.media",
                "django.template.context_processors.request",
                "apps.profile.language.language_context",
                "django.contrib.messages.context_processors.messages",
            ],
            "loaders": template_loaders,
        },
    }
]

# =========
# = Email =
# =========

ANYMAIL = {
    "MAILGUN_API_KEY": MAILGUN_ACCESS_KEY,
    "MAILGUN_SENDER_DOMAIN": MAILGUN_SERVER_NAME,
}

# =========
# = Mongo =
# =========

MONGO_COMMAND_LOGGER = MongoCommandLogger()
monitoring.register(MONGO_COMMAND_LOGGER)

MONGO_DB_DEFAULTS = {
    "name": "newsblur",
    "host": f"newsblur_db_mongo:{MONGO_PORT}",
    "alias": "default",
    "unicode_decode_error_handler": "ignore",
    "connect": False,
}
MONGO_DB = dict(MONGO_DB_DEFAULTS, **MONGO_DB)
MONGO_DB_NAME = MONGO_DB.pop("name")
# MONGO_URI = 'mongodb://%s' % (MONGO_DB.pop('host'),)

# if MONGO_DB.get('read_preference', pymongo.ReadPreference.PRIMARY) != pymongo.ReadPreference.PRIMARY:
#     MONGO_PRIMARY_DB = MONGO_DB.copy()
#     MONGO_PRIMARY_DB.update(read_preference=pymongo.ReadPreference.PRIMARY)
#     MONGOPRIMARYDB = connect(MONGO_PRIMARY_DB.pop('name'), **MONGO_PRIMARY_DB)
# else:
#     MONGOPRIMARYDB = MONGODB
# MONGODB = connect(MONGO_DB.pop('name'), host=MONGO_URI, **MONGO_DB)
MONGODB = connect(MONGO_DB_NAME, **MONGO_DB)
# MONGODB = connect(host="mongodb://localhost:27017/newsblur", connect=False)

MONGO_ANALYTICS_DB_DEFAULTS = {
    "name": "nbanalytics",
    "host": f"newsblur_db_mongo_analytics:{MONGO_PORT}",
    "alias": "nbanalytics",
}
MONGO_ANALYTICS_DB = dict(MONGO_ANALYTICS_DB_DEFAULTS, **MONGO_ANALYTICS_DB)
# MONGO_ANALYTICS_DB_NAME = MONGO_ANALYTICS_DB.pop('name')
# MONGOANALYTICSDB = connect(MONGO_ANALYTICS_DB_NAME, **MONGO_ANALYTICS_DB)

# Analytics is optional data, so it fails fast rather than holding a request
# open for pymongo's 30 second default while the server is unreachable. Callers
# guard these operations with utils/analytics_degradation.py, which trips a
# circuit breaker after the first timeout.
MONGO_ANALYTICS_TIMEOUTS = {
    "serverSelectionTimeoutMS": 2000,
    "connectTimeoutMS": 2000,
    "socketTimeoutMS": 5000,
}

if "username" in MONGO_ANALYTICS_DB:
    MONGOANALYTICSDB = connect(
        db=MONGO_ANALYTICS_DB["name"],
        host=f"mongodb://{MONGO_ANALYTICS_DB['username']}:{MONGO_ANALYTICS_DB['password']}@{MONGO_ANALYTICS_DB['host']}/?authSource=admin",
        alias="nbanalytics",
        **MONGO_ANALYTICS_TIMEOUTS,
    )
else:
    MONGOANALYTICSDB = connect(
        db=MONGO_ANALYTICS_DB["name"],
        host=f"mongodb://{MONGO_ANALYTICS_DB['host']}/",
        alias="nbanalytics",
        **MONGO_ANALYTICS_TIMEOUTS,
    )


# =========
# = Redis =
# =========
if DOCKERBUILD:
    # REDIS_PORT = 6579
    REDIS_STORY_PORT = 6579
    REDIS_USER_PORT = 6579
    REDIS_SESSION_PORT = 6579
    REDIS_PUBSUB_PORT = 6579
else:
    REDIS_STORY_PORT = 6380
    REDIS_USER_PORT = 6381
    REDIS_SESSION_PORT = 6382
    REDIS_PUBSUB_PORT = 6383

if REDIS_USER is None:
    # REDIS has been renamed to REDIS_USER.
    REDIS_USER = REDIS

CELERY_REDIS_DB_NUM = 4
SESSION_REDIS_DB = 5
CELERY_BROKER_URL = "redis://%s:%s/%s" % (
    REDIS_USER["host"],
    REDIS_USER_PORT,
    CELERY_REDIS_DB_NUM,
)
CELERY_RESULT_BACKEND = CELERY_BROKER_URL
# newsblur_web/settings.py: Each htask-work server runs its own celery beat for redundancy.
# This scheduler takes a redis lock per task interval so a scheduled task only runs once,
# instead of once per beat process. See newsblur_web/celery_beat.py.
CELERY_BEAT_SCHEDULER = "newsblur_web.celery_beat:DedupPersistentScheduler"
CELERY_WORKER_LOG_FORMAT = "%(message)s"
CELERY_WORKER_TASK_LOG_FORMAT = "%(message)s"
# newsblur_web/settings.py: The celery app reads settings with the CELERY_ prefix
# (newsblur_web/celeryapp.py), so these were ignored while they were named BROKER_TRANSPORT_OPTIONS.
# max_retries and interval_* apply for the first time, on purpose: publishing a task gives up after
# about a second of broker connection errors instead of retrying forever, so a request fails rather
# than hangs (payment providers retry a webhook that fails).
# visibility_timeout stays at kombu's 1 hour default. A task waits unacknowledged in a worker until
# it finishes, countdown tasks included, and the broker hands it to another worker once that passes.
# A worker that is killed instead of restarted (a forced container stop, autoheal, an OOM kill)
# hands nothing back, so its tasks come back only after the timeout; raising it would hold every
# queue's tasks that long. Keep countdowns well under an hour instead: the archive backfill queues
# one batch of walks at a time for that reason (apps/reader/models.py dispatch_archive_backfill).
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "max_retries": 3,
    "interval_start": 0,
    "interval_step": 0.2,
    "interval_max": 0.5,
}

SESSION_REDIS = {
    "host": REDIS_SESSIONS["host"],
    "port": REDIS_SESSION_PORT,
    "db": SESSION_REDIS_DB,
    # 'password': 'password',
    "prefix": "",
    "socket_timeout": 10,
    "retry_on_timeout": True,
}

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://%s:%s/6" % (REDIS_USER["host"], REDIS_USER_PORT),
    },
}

REDIS_POOL = redis.ConnectionPool(host=REDIS_USER["host"], port=REDIS_USER_PORT, db=0, decode_responses=True)
REDIS_ANALYTICS_POOL = redis.ConnectionPool(
    host=REDIS_USER["host"], port=REDIS_USER_PORT, db=2, decode_responses=True
)
REDIS_STATISTICS_POOL = redis.ConnectionPool(
    host=REDIS_USER["host"], port=REDIS_USER_PORT, db=3, decode_responses=True
)
REDIS_FEED_UPDATE_POOL = redis.ConnectionPool(
    host=REDIS_USER["host"], port=REDIS_USER_PORT, db=4, decode_responses=True
)
REDIS_STORY_HASH_TEMP_POOL = redis.ConnectionPool(
    host=REDIS_USER["host"], port=REDIS_USER_PORT, db=10, decode_responses=True
)
# REDIS_CACHE_POOL         = redis.ConnectionPool(host=REDIS_USER['host'], port=REDIS_USER_PORT, db=6) # Duped in CACHES
REDIS_STORY_HASH_POOL = redis.ConnectionPool(
    host=REDIS_STORY["host"], port=REDIS_STORY_PORT, db=1, decode_responses=True
)
# Replica pool for read-heavy background tasks (clustering). Falls back to primary if no secondary configured.
if REDIS_STORY_SECONDARY:
    REDIS_STORY_HASH_REPLICA_POOL = redis.ConnectionPool(
        host=REDIS_STORY_SECONDARY["host"],
        port=REDIS_STORY_SECONDARY.get("port", REDIS_STORY_PORT),
        db=1,
        decode_responses=True,
    )
else:
    REDIS_STORY_HASH_REPLICA_POOL = REDIS_STORY_HASH_POOL
REDIS_FEED_READ_POOL = redis.ConnectionPool(
    host=REDIS_SESSIONS["host"], port=REDIS_SESSION_PORT, db=1, decode_responses=True
)
REDIS_FEED_SUB_POOL = redis.ConnectionPool(
    host=REDIS_SESSIONS["host"], port=REDIS_SESSION_PORT, db=2, decode_responses=True
)
REDIS_SESSION_POOL = redis.ConnectionPool(
    host=REDIS_SESSIONS["host"], port=REDIS_SESSION_PORT, db=5, decode_responses=True
)
REDIS_PUBSUB_POOL = redis.ConnectionPool(
    host=REDIS_PUBSUB["host"], port=REDIS_PUBSUB_PORT, db=0, decode_responses=True
)

# ==================
# = IP Rate Limits =
# ==================

# IP rate tracking configuration (see utils/ip_rate_tracker.py)
# When enabled, requests exceeding the threshold will be blocked with 429
IP_RATE_LIMITING_ENABLED = True
IP_RATE_LIMIT_THRESHOLD = 500  # Max requests per 5-min window before blocking with 429
IP_RATE_WINDOW_MINUTES = 5  # Time window for counting requests
IP_RATE_TTL_SECONDS = 3600  # How long to keep rate data (1 hour)
# Signed-out requests per address per minute; blurblog and shared-story page loads past it get a 429
IP_RATE_LIMIT_ANONYMOUS_PER_MINUTE = 120
# Also refuse other signed-out requests past that limit; while off they are only logged as WOULD BLOCK
IP_RATE_LIMITING_ANONYMOUS_ENABLED = False

# ==========
# = Celery =
# ==========

# celeryapp.autodiscover_tasks(INSTALLED_APPS)
accept_content = ["pickle", "json", "msgpack", "yaml"]

# ==========
# = Assets =
# ==========

STATIC_URL = "/static/"

# STATICFILES_STORAGE = 'pipeline.storage.PipelineManifestStorage'
STATICFILES_STORAGE = "utils.pipeline_utils.PipelineStorage"
# STATICFILES_STORAGE = 'utils.pipeline_utils.GzipPipelineStorage'
STATICFILES_FINDERS = (
    # 'pipeline.finders.FileSystemFinder',
    # 'django.contrib.staticfiles.finders.FileSystemFinder',
    # 'django.contrib.staticfiles.finders.AppDirectoriesFinder',
    # 'pipeline.finders.AppDirectoriesFinder',
    "utils.pipeline_utils.AppDirectoriesFinder",
    "utils.pipeline_utils.FileSystemFinder",
    # 'pipeline.finders.PipelineFinder',
)
STATICFILES_DIRS = [
    # '/usr/local/lib/python3.9/site-packages/django/contrib/admin/static/',
    MEDIA_ROOT,
]
with open(os.path.join(SETTINGS_DIR, "assets.yml")) as stream:
    assets = yaml.safe_load(stream)

PIPELINE = {
    "PIPELINE_ENABLED": not DEBUG_ASSETS,
    "PIPELINE_COLLECTOR_ENABLED": not DEBUG_ASSETS,
    "SHOW_ERRORS_INLINE": DEBUG_ASSETS,
    "CSS_COMPRESSOR": "utils.pipeline_utils.LightningCSSCompressor",
    "JS_COMPRESSOR": "pipeline.compressors.terser.TerserCompressor",
    # 'CSS_COMPRESSOR': 'pipeline.compressors.NoopCompressor',
    # 'JS_COMPRESSOR': 'pipeline.compressors.NoopCompressor',
    "TERSER_ARGUMENTS": "--compress --mangle",
    "JAVASCRIPT": {
        "common": {
            "source_filenames": assets["javascripts"]["common"],
            "output_filename": "js/common.js",
        },
        "statistics": {
            "source_filenames": assets["javascripts"]["statistics"],
            "output_filename": "js/statistics.js",
        },
        "payments": {
            "source_filenames": assets["javascripts"]["payments"],
            "output_filename": "js/payments.js",
        },
        "bookmarklet": {
            "source_filenames": assets["javascripts"]["bookmarklet"],
            "output_filename": "js/bookmarklet.js",
        },
        "blurblog": {
            "source_filenames": assets["javascripts"]["blurblog"],
            "output_filename": "js/blurblog.js",
        },
    },
    "STYLESHEETS": {
        "common": {
            "source_filenames": assets["stylesheets"]["common"],
            "output_filename": "css/common.css",
        },
        "rtl": {
            "source_filenames": assets["stylesheets"]["rtl"],
            "output_filename": "css/rtl.css",
        },
        "bookmarklet": {
            "source_filenames": assets["stylesheets"]["bookmarklet"],
            "output_filename": "css/bookmarklet.css",
        },
        "blurblog": {
            "source_filenames": assets["stylesheets"]["blurblog"],
            "output_filename": "css/blurblog.css",
        },
    },
}

paypalrestsdk.configure(
    {
        "mode": "sandbox" if DEBUG else "live",
        "client_id": PAYPAL_API_CLIENTID,
        "client_secret": PAYPAL_API_SECRET,
    }
)

# =======
# = AWS =
# =======

S3_CONN = None
if BACKED_BY_AWS.get("pages_on_s3") or BACKED_BY_AWS.get("icons_on_s3"):
    boto_session = boto3.Session(
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET,
    )
    S3_CONN = boto_session.resource("s3")

django.http.request.host_validation_re = re.compile(r"^([a-z0-9.-_\-]+|\[[a-f0-9]*:[a-f0-9:]+\])(:\d+)?$")


from django.contrib import auth


def monkey_patched_get_user(request):
    """
    Return the user model instance associated with the given request session.
    If no user is retrieved, return an instance of `AnonymousUser`.

    Monkey patched for the django 2.0 upgrade because session authentication,
    added in 1.7 and required in 1.10, invalidates all existing 1.5 session auth
    tokens. These tokens need to be refreshed as users login over the year, so
    until then, leave this moneky patch running until we're ready to invalidate
    any user who hasn't logged in during the window between the django 2.0 launch
    and when this monkey patch is removed.
    """
    from django.contrib.auth.models import AnonymousUser

    user = None
    try:
        user_id = auth._get_user_session_key(request)
        backend_path = request.session[auth.BACKEND_SESSION_KEY]
    except KeyError:
        pass
    else:
        if backend_path in AUTHENTICATION_BACKENDS:
            backend = auth.load_backend(backend_path)
            user = backend.get_user(user_id)
            session_hash = request.session.get(auth.HASH_SESSION_KEY)
            logging.debug(
                request,
                " ---> Ignoring session hash: %s vs %s"
                % (user.get_session_auth_hash() if user else "[no user]", session_hash),
            )
            # # Verify the session
            # if hasattr(user, 'get_session_auth_hash'):
            #     session_hash = request.session.get(HASH_SESSION_KEY)
            #     session_hash_verified = session_hash and constant_time_compare(
            #         session_hash,
            #         user.get_session_auth_hash()
            #     )
            #     if not session_hash_verified:
            #         request.session.flush()
            #         user = None

    return user or AnonymousUser()


auth.get_user = monkey_patched_get_user

# Patch Django's HttpResponseRedirect to allow chrome-extension:// URLs
# This is needed for browser extension OAuth flows
from django.http import HttpResponseRedirect

if "chrome-extension" not in HttpResponseRedirect.allowed_schemes:
    HttpResponseRedirect.allowed_schemes = list(HttpResponseRedirect.allowed_schemes) + [
        "chrome-extension",
        "moz-extension",
    ]
