"""Isolated Docker development only; not an override for the production stack."""
from .settings_dev import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "azam_i18n_local",
        "USER": "azam_i18n_local",
        "PASSWORD": "local-only-password",
        "HOST": "db",
        "PORT": "5432",
    }
}
TRANSLATION_DEMO_ALLOWED = True
