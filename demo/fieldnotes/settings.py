"""Local demonstration settings, not a production deployment configuration."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ["FIELDNOTES_SECRET_KEY"]
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
USE_TZ = True
LANGUAGE_CODE = "en"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CMS_EDITOR_ENABLED = True
INSTALLED_APPS = [
    "unfold.apps.BasicAppConfig", "unfold.contrib.import_export", "cms.editor.apps.CmsAdminConfig",
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.messages", "django.contrib.staticfiles", "treenode", "import_export",
    "cms", "cms.translator", "cms.widgets", "fieldnotes",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware", "cms.translator.middleware.TranslationInterceptor",
    "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware", "cms.middleware.SiteMaintenanceMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "fieldnotes.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages",
        "cms.context_processors.site_globals", "cms.context_processors.main_menu",
        "cms.translator.context_processors.translator"]}}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
UNFOLD = {"SITE_TITLE": "Fieldnotes CMS", "SITE_HEADER": "Fieldnotes CMS"}
DEFAULT_TRANSLATION_ENGINE = "mock"
TRANSLATOR_AUTOMATIC_ENABLED = False
CELERY_TASK_ALWAYS_EAGER = True
WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE = False
