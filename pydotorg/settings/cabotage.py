"""Django settings for the cabotage production deployment."""

import sentry_sdk
from decouple import Csv
from sentry_sdk.integrations.django import DjangoIntegration

from pydotorg.sentry import before_send_transaction, traces_sampler
from pydotorg.settings.base import *

DEBUG = TEMPLATE_DEBUG = False

LOGGING["handlers"]["console"]["formatter"] = "json"

DATABASE_CONN_MAX_AGE = 600
DATABASES["default"]["CONN_MAX_AGE"] = DATABASE_CONN_MAX_AGE

## Django Caching

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache_table",
    }
}

HAYSTACK_SEARCHBOX_SSL_URL = config("SEARCHBOX_SSL_URL")

HAYSTACK_CONNECTIONS = {
    "default": {
        "ENGINE": "haystack.backends.elasticsearch7_backend.Elasticsearch7SearchEngine",
        "URL": HAYSTACK_SEARCHBOX_SSL_URL,
        "INDEX_NAME": config("HAYSTACK_INDEX", default="haystack-prod"),
        "KWARGS": {
            "ca_certs": "/var/run/secrets/cabotage.io/ca.crt",
        },
    },
}

SECRET_KEY = config("SECRET_KEY")

ALLOWED_HOSTS = config("ALLOWED_HOSTS", cast=Csv())

MIDDLEWARE = ["whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE]

MEDIAFILES_LOCATION = "media"
STORAGES = {
    "default": {
        "BACKEND": "custom_storages.storages.MediaStorage",
    },
    "staticfiles": {
        "BACKEND": "custom_storages.storages.PipelineManifestStorage",
    },
}

SPONSORS_CONTRACT_STORAGE_BACKEND = "custom_storages.storages.S3ContractStorage"
SPONSORS_CONTRACT_STORAGE_LOCATION = "contracts-private"
SPONSORS_ASSET_STORAGE_BACKEND = "custom_storages.storages.S3SponsorAssetStorage"
SPONSORS_ASSET_STORAGE_LOCATION = "sponsor-assets-private"
AGREEMENTS_STORAGE_BACKEND = "custom_storages.storages.S3AgreementStorage"
AGREEMENTS_STORAGE_LOCATION = "agreements-private"

EMAIL_HOST = config("EMAIL_HOST")
EMAIL_HOST_USER = config("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD")
EMAIL_PORT = int(config("EMAIL_PORT"))
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL")

# Fastly API Key
FASTLY_API_KEY = config("FASTLY_API_KEY")

SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_FASTLY_SSL", "1")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "Fastly-Client-IP"

sentry_sdk.init(
    dsn=config("SENTRY_DSN"),
    integrations=[DjangoIntegration()],
    release=config("SOURCE_COMMIT"),
    send_default_pii=True,
    traces_sampler=traces_sampler,
    traces_sample_rate=0.1,
    before_send_transaction=before_send_transaction,
    profiles_sample_rate=0.1,
)

AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY")
AWS_STORAGE_BUCKET_NAME = config("AWS_STORAGE_BUCKET_NAME")
AWS_DEFAULT_ACL = config("AWS_DEFAULT_ACL", default="public-read")
AWS_AUTO_CREATE_BUCKET = False
AWS_S3_OBJECT_PARAMETERS = {
    "CacheControl": "max-age=86400",
}
AWS_QUERYSTRING_AUTH = False
AWS_S3_FILE_OVERWRITE = False
AWS_S3_REGION_NAME = config("AWS_S3_REGION_NAME", default="us-east-1")
AWS_S3_USE_SSL = True
AWS_S3_ENDPOINT_URL = config("AWS_S3_ENDPOINT_URL", default="https://s3.amazonaws.com")
