"""Live values on SiteConfiguration; host settings remain the initial defaults.

Read from the database at operation boundaries, including in Celery workers.
No process cache or mutation of django.conf.settings.
"""
import base64

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

DEFAULTS = {
    "DEFAULT_TRANSLATION_ENGINE": "mock", "WEBSITE_TRANSLATION_MODE": "sync",
    "TRANSLATOR_AUTOMATIC_ENABLED": True, "OPENAI_TRANSLATION_MODEL": "",
    "TRANSLATOR_SYSTEM_INSTRUCTION": "", "OPENAI_PROJECT": "",
    "OPENAI_TRANSLATION_REASONING_EFFORT": "minimal", "OPENAI_TRANSLATION_TIMEOUT": 30,
    "OPENAI_TRANSLATION_MAX_RETRIES": 2, "OPENAI_TRANSLATION_BATCH_WINDOW": "24h",
}


def runtime_settings():
    from cms.models import SiteConfiguration
    metadata = SiteConfiguration.objects.filter(pk=1).values_list("metadata", flat=True).first()
    overrides = metadata.get("translator", {}) if isinstance(metadata, dict) else {}
    return {name: overrides.get(name, getattr(settings, name, default)) for name, default in DEFAULTS.items()}


def cipher():
    # A dedicated Fernet key is optional; otherwise derive a domain-separated key
    # from the existing high-entropy server secret. Never store either in the DB.
    key = getattr(settings, "CMS_TRANSLATOR_ENCRYPTION_KEY", None)
    if not key:
        key = base64.urlsafe_b64encode(HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
            info=b"cms.translator.api-key.v1").derive(settings.SECRET_KEY.encode()))
    return Fernet(key)


@sensitive_variables()
def encrypt_api_key(value):
    return cipher().encrypt(value.encode()).decode()


@sensitive_variables()
def api_key():
    from cms.models import SiteConfiguration
    token = SiteConfiguration.objects.filter(pk=1).values_list("translator_api_key_encrypted", flat=True).first()
    if token:
        return cipher().decrypt(token.encode()).decode()
    return getattr(settings, "OPENAI_API_KEY", "")


@sensitive_variables()
def client_options():
    values = runtime_settings()
    return {"api_key": api_key(), "project": values["OPENAI_PROJECT"] or None,
            "timeout": values["OPENAI_TRANSLATION_TIMEOUT"], "max_retries": values["OPENAI_TRANSLATION_MAX_RETRIES"]}
