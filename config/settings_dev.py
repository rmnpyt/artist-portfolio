"""Isolated local development settings; never use in production."""
from .settings import *  # noqa: F403

SECRET_KEY = 'development-only-not-for-production'
DEBUG = True
SEO_SITE_ORIGIN = ""
SEO_INDEXABLE = False
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'testserver']
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'dev.sqlite3'}}
MAILCHIMP_API_KEY = ''
MAILCHIMP_SERVER_PREFIX = ''
MAILCHIMP_AUDIENCE_ID = ''
TURNSTILE_SITE_KEY = ''
TURNSTILE_SECRET_KEY = ''
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

MAILCHIMP_ENABLED = False
