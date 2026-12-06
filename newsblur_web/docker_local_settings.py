import logging
import os

# ===================
# = Server Settings =
# ===================

ADMINS = (("Samuel Clay", "samuel@newsblur.com"),)

SERVER_EMAIL = "server@newsblur.com"
HELLO_EMAIL = "hello@newsblur.com"
NEWSBLUR_URL = "https://localhost"
PUSH_DOMAIN = "localhost"
SESSION_COOKIE_DOMAIN = "localhost"

# ===================
# = Global Settings =
# ===================

DOCKERBUILD = True
DEBUG = False
DEBUG = True

# DEBUG_ASSETS controls JS/CSS asset packaging. Turning this off requires you to run
# `./manage.py collectstatic` first. Turn this on for development so you can see
# changes in your JS/CSS.
DEBUG_ASSETS = False  # Make sure to run `./manage.py collectstatic` first
DEBUG_ASSETS = True

# DEBUG_QUERIES controls the output of the database query logs. Can be rather verbose
# but is useful to catch slow running queries. A summary is also useful in cutting
# down verbosity.
DEBUG_QUERIES = DEBUG
DEBUG_QUERIES_SUMMARY_ONLY = True
DEBUG_QUERIES_SUMMARY_ONLY = False

MEDIA_URL = "/media/"
IMAGES_URL = "/imageproxy"
# Uncomment below to debug iOS/Android widget
# IMAGES_URL = 'https://haproxy/imageproxy'
SECRET_KEY = "YOUR SECRET KEY"
AUTO_PREMIUM_NEW_USERS = True
AUTO_PREMIUM_ARCHIVE_NEW_USERS = True
AUTO_PREMIUM_PRO_NEW_USERS = True
AUTO_PREMIUM = True
# AUTO_PREMIUM = False
if not AUTO_PREMIUM:
    AUTO_PREMIUM_NEW_USERS = False
    AUTO_PREMIUM_ARCHIVE_NEW_USERS = False
    AUTO_PREMIUM_PRO_NEW_USERS = False
AUTO_ENABLE_NEW_USERS = True
ENFORCE_SIGNUP_CAPTCHA = False
ENABLE_PUSH = False

PRO_MINUTES_BETWEEN_FETCHES = 15

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://newsblur_db_redis:6579/6",
    },
}

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Set this to the username that is shown on the homepage to unauthenticated users.
HOMEPAGE_USERNAME = "popular"

# Default username for dev autologin (only works when DEBUG=True)
DEV_AUTOLOGIN_USERNAME = "samuel"

# Google Reader OAuth API Keys
OAUTH_KEY = "www.example.com"
OAUTH_SECRET = "SECRET_KEY_FROM_GOOGLE"

S3_ACCESS_KEY = "XXX"
S3_SECRET = "SECRET"
S3_BACKUP_BUCKET = "newsblur-backups"
S3_PAGES_BUCKET_NAME = "pages-XXX.newsblur.com"
S3_ICONS_BUCKET_NAME = "icons-XXX.newsblur.com"
S3_AVATARS_BUCKET_NAME = "avatars-XXX.newsblur.com"

STRIPE_SECRET = "YOUR-SECRET-API-KEY"
STRIPE_PUBLISHABLE = "YOUR-PUBLISHABLE-API-KEY"

# ===============
# = Social APIs =
# ===============

FACEBOOK_APP_ID = "111111111111111"
FACEBOOK_SECRET = "99999999999999999999999999999999"
TWITTER_CONSUMER_KEY = "ooooooooooooooooooooo"
TWITTER_CONSUMER_SECRET = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
YOUTUBE_API_KEY = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"

# =============
# = Databases =
# =============

DATABASES = {
    "default": {
        "NAME": "newsblur",
        "ENGINE": "django_prometheus.db.backends.postgresql",
        #'ENGINE': 'django.db.backends.mysql',
        "USER": "newsblur",
        "PASSWORD": "newsblur",
        "HOST": "newsblur_db_postgres",
        "PORT": 5432,
    },
}

MONGO_DB = {"name": "newsblur", "host": "newsblur_db_mongo:29019"}
MONGO_ANALYTICS_DB = {
    "name": "nbanalytics",
    "host": "newsblur_db_mongo:29019",
}

MONGODB_SLAVE = {"host": "newsblur_db_mongo"}

# Celery RabbitMQ/Redis Broker
BROKER_URL = "redis://newsblur_db_redis:6579/0"
CELERY_RESULT_BACKEND = BROKER_URL
CELERY_WORKER_CONCURRENCY = 1

REDIS_USER = {"host": "newsblur_db_redis", "port": 6579}
REDIS_PUBSUB = {"host": "newsblur_db_redis", "port": 6579}
REDIS_STORY = {"host": "newsblur_db_redis", "port": 6579}
REDIS_SESSIONS = {"host": "newsblur_db_redis", "port": 6579}

CELERY_REDIS_DB_NUM = 4
SESSION_REDIS_DB = 5

ELASTICSEARCH_FEED_HOSTS = ["newsblur_db_elasticsearch:9200"]
ELASTICSEARCH_STORY_HOSTS = ["newsblur_db_elasticsearch:9200"]
ELASTICSEARCH_DISCOVER_HOSTS = ["newsblur_db_elasticsearch:9200"]

ELASTICSEARCH_FEED_HOST = "http://newsblur_db_elasticsearch:9200"
ELASTICSEARCH_STORY_HOST = "http://newsblur_db_elasticsearch:9200"
ELASTICSEARCH_DISCOVER_HOST = "http://newsblur_db_elasticsearch:9200"
BACKED_BY_AWS = {
    "pages_on_node": False,
    "pages_on_s3": False,
    "icons_on_s3": False,
}

# AI Provider API Keys
# Replace placeholders with real keys to enable AI features.
# AI classifiers (content + image filters) work automatically when
# a real Anthropic key is configured -- no billing setup needed.
OPENAI_API_KEY = "sk-svcacct-XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
ANTHROPIC_API_KEY = "sk-ant-XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
GOOGLE_GEMINI_API_KEY = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
XAI_GROK_API_KEY = "xai-XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
ELEVENLABS_API_KEY = "sk_XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"  # Listen: stories read aloud
ASK_AI_MODEL = "anthropic"  # Options: anthropic, openai, google, xai
BRIEFING_MODEL = "openai"  # Options: anthropic, openai, google, xai
WEBFEED_MODEL = "openai"  # Options: anthropic, openai, google, xai

# Ask AI, Daily Briefing and Web Feed can also run on your own model, served by anything
# that speaks the OpenAI Chat Completions API (Ollama, vLLM, llama.cpp, LM Studio,
# OpenRouter). AI filters, the Archive Assistant, voice questions and search embeddings
# still use the keys above.
# LOCAL_MODEL = {
#     "provider": "openai_compatible",
#     "model_id": "qwen2.5:7b",
#     "display_name": "Qwen 2.5 7B",
#     "vendor_display": "Ollama",
#     "base_url": "http://ollama:11434/v1",
#     "api_key": "",  # only if the server checks one
#     "extra_body": {"top_k": 40},  # optional request fields
#     "max_tokens_parameter": "max_tokens",  # optional non-streaming token limit field
#     "max_tokens_multiplier": 1,  # optional, work around thinking tokens included in max_tokens
# }
# ASK_AI_MODELS = {"local": LOCAL_MODEL}
# BRIEFING_MODELS = {"local": LOCAL_MODEL}
# ASK_AI_MODEL = BRIEFING_MODEL = WEBFEED_MODEL = "local"

# Text view can render articles whose text is built in JavaScript (the plain fetch finds an empty
# page). Install webrouter (Python 3.11+) and the obscura binary, then turn it on. A hosted backend
# that renders pages works too: name it and pass its key, e.g. {"firecrawl": {"api_key": "..."}}.
# ORIGINAL_TEXT_RENDERED_FETCH = True
# ORIGINAL_TEXT_RENDERED_FETCH_PROVIDER = "obscura"
# ORIGINAL_TEXT_RENDERED_FETCH_PROVIDER_CONFIG = None

# ===========
# = Logging =
# ===========

# Logging (setup for development)
LOG_TO_STREAM = True

if len(logging._handlerList) < 1:
    LOG_FILE = "~/newsblur/logs/development.log"
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)-12s: %(message)s",
        datefmt="%b %d %H:%M:%S",
        handler=logging.StreamHandler,
    )

MAILGUN_ACCESS_KEY = "key-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
MAILGUN_SERVER_NAME = "newsblur.com"

DO_TOKEN_LOG = "0000000000000000000000000000000000000000000000000000000000000000"
DO_TOKEN_FABRIC = "0000000000000000000000000000000000000000000000000000000000000000"

SERVER_NAME = "nblocalhost"
NEWSBLUR_URL = os.getenv("NEWSBLUR_URL", "https://localhost")

if NEWSBLUR_URL == "https://localhost":
    SESSION_COOKIE_DOMAIN = "localhost"

SESSION_ENGINE = "redis_sessions.session"

# CORS_ORIGIN_REGEX_WHITELIST = ('^(https?://)?(\w+\.)?nb.local\.com$', )

RECAPTCHA_SECRET_KEY = "0000000000000000000000000000000000000000"
IMAGES_SECRET_KEY = "0000000000000000000000000000000"

# APNS settings for token-based authentication
APNS_TEAM_ID = "XXXXXXXXXX"  # Apple Developer Team ID (10 characters)
APNS_KEY_ID = "XXXXXXXXXX"  # APNS Key ID (10 characters)
