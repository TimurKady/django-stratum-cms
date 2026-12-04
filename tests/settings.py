import os

SECRET_KEY = "cms-tests"
USE_TZ = True
DEBUG = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
ALLOWED_HOSTS = ["*"]
LANGUAGE_CODE = "en"
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "treenode",
    "import_export",
    "cms",
    "cms.translator",
    "cms.widgets",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "cms.middleware.ProxyHeaderClientIpMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "cms.translator.middleware.TranslationInterceptor",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "cms.middleware.SiteMaintenanceMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "tests.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "cms.context_processors.site_globals",
        "cms.context_processors.main_menu",
        "cms.translator.context_processors.translator",
    ]},
}]
if os.environ.get("CMS_TEST_POSTGRES"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "cms_tests",
                             "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
                             "PORT": os.environ.get("POSTGRES_PORT", "5432"),
                             "USER": os.environ["POSTGRES_USER"], "PASSWORD": os.environ["POSTGRES_PASSWORD"]}}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
CELERY_TASK_ALWAYS_EAGER = True
WEBSITE_CANONICAL_HOST = "example.test"
WEBSITE_CRAWL_POLICY = "prelaunch"
DEFAULT_TRANSLATION_ENGINE = "mock"
# Host-project hooks exercised by the contract tests.
CMS_PRIVATE_ROOTS = ("console",)
CMS_ROBOTS_DISALLOW_PREFIXES = ("/admin/", "/i18n/")
CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS = ("console", "invite")
