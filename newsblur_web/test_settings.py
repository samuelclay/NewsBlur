import os
import sys

DOCKERBUILD = os.getenv("DOCKERBUILD")
from newsblur_web.settings import *
from newsblur_web.test_databases import database_names
from utils.test_mongo import configure_test_mongo_connection

# Each worktree tests against its own pair of databases, and runs keep them; see newsblur_web/test_databases.py.
TEST_POSTGRES_DATABASE_NAME, TEST_MONGO_DATABASE_NAME = database_names()

# Use PostgreSQL for tests to avoid SQLite concurrency issues
DATABASES["default"] = {
    "NAME": "newsblur",
    "ENGINE": "django.db.backends.postgresql_psycopg2",
    "USER": "newsblur",
    "PASSWORD": "newsblur",
    "HOST": "newsblur_db_postgres" if DOCKERBUILD else "localhost",
    "PORT": "5432",
    "TEST": {
        "NAME": TEST_POSTGRES_DATABASE_NAME,
    },
}

LOGGING_CONFIG = None

# Monkey-patch TransactionTestCase to ensure Site exists before each test
from django.test import TransactionTestCase

_original_fixture_setup = TransactionTestCase._fixture_setup


def _fixture_setup_with_site(self):
    """Override fixture setup to ensure Site exists before each test."""
    result = _original_fixture_setup(self)

    # Ensure the test Site exists before running the test
    from django.conf import settings
    from django.contrib.sites.models import Site

    try:
        Site.objects.update_or_create(
            pk=settings.SITE_ID, defaults={"domain": "testserver", "name": "Test Server"}
        )
    except Exception:
        pass

    return result


TransactionTestCase._fixture_setup = _fixture_setup_with_site

# DATABASES = {
#     'default':{
#         'ENGINE': 'django.db.backends.sqlite3',
#         'NAME': ':memory:',
#         'TEST_NAME': ':memory:',
#     },
# }


if DOCKERBUILD:
    MONGO_PORT = 29019
    MONGO_DB = {
        "name": TEST_MONGO_DATABASE_NAME,
        "host": "newsblur_db_mongo:29019",
    }

else:
    MONGO_PORT = 27017
    MONGO_DB = {
        "name": TEST_MONGO_DATABASE_NAME,
        "host": "127.0.0.1:27017",
    }

configure_test_mongo_connection(sys.modules[__name__])
SOUTH_TESTS_MIGRATE = False
DAYS_OF_UNREAD = 9999
DAYS_OF_UNREAD_FREE = 9999
TEST_DEBUG = True
DEBUG = True
DEBUG_QUERIES = False
AI_CREDITS_USAGE_BILLING = False
STRIPE_PRICE_TEXT_CLASSIFICATION = ""
OPENROUTER_API_KEY = ""

# Fast password hashing in tests (PBKDF2 kept as fallback for pre-hashed fixture users).
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# Avoid 258-file Pipeline globbing and uncached template reparsing on every HTML response.
DEBUG_ASSETS = False
STORAGES = {
    **STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
PIPELINE = {
    **PIPELINE,
    "PIPELINE_ENABLED": True,
    "PIPELINE_COLLECTOR_ENABLED": False,
    "SHOW_ERRORS_INLINE": False,
}
TEMPLATES = [
    {
        **TEMPLATES[0],
        "OPTIONS": {
            **TEMPLATES[0]["OPTIONS"],
            "debug": False,
            "loaders": [
                (
                    "django.template.loaders.cached.Loader",
                    (
                        "django.template.loaders.filesystem.Loader",
                        "django.template.loaders.app_directories.Loader",
                    ),
                ),
            ],
        },
    }
]

# Skip production-only observability and cosmetic header middleware in tests.
_SKIP_TEST_MIDDLEWARE = {
    "apps.profile.middleware.ServerTimingMiddleware",
    "utils.prometheus_middleware.PrometheusBeforeMiddlewareWrapper",
    "utils.prometheus_middleware.PrometheusAfterMiddlewareWrapper",
    "django.middleware.gzip.GZipMiddleware",
    "apps.profile.middleware.SimpsonsMiddleware",
    "apps.profile.middleware.ServerHostnameMiddleware",
}
MIDDLEWARE = tuple(m for m in MIDDLEWARE if m not in _SKIP_TEST_MIDDLEWARE)

# Tests share Redis with the dev server, so keep the per-domain fetch budget from
# ever throttling test fetches. The limiter's own unit tests mock Redis and override
# this setting. See utils/domain_fetch_limiter.py.
DOMAIN_FETCHES_PER_MINUTE = 10000

# Fix subdomain middleware warning in tests
PARENT_HOST = "testserver"
SESSION_COOKIE_DOMAIN = "testserver"
SITE_ID = 2
SENTRY_DSN = None
HOMEPAGE_USERNAME = "conesus"
SERVER_NAME = "test_newsblur"

# Run Celery tasks synchronously during tests
CELERY_ALWAYS_EAGER = True
CELERY_EAGER_PROPAGATES_EXCEPTIONS = True
BROKER_BACKEND = "memory"
CELERY_RESULT_BACKEND = "cache"
CELERY_CACHE_BACKEND = "memory"
