"""Isolated integration host for package A; never a production configuration."""
from .settings import *  # noqa: F403
from pathlib import Path

CMS_EDITOR_ENABLED = True
INSTALLED_APPS = [
    "unfold.apps.BasicAppConfig", "unfold.contrib.import_export", "cms.editor.apps.CmsAdminConfig",
    *[app for app in INSTALLED_APPS if app != "django.contrib.admin"],
]
UNFOLD = {
    "SITE_TITLE": "CMS", "SITE_HEADER": "CMS", "SITE_SUBHEADER": "Package A · isolated stand",
    "SIDEBAR": {"show_search": False, "show_all_applications": False},
}

# Opt-in persistent local acceptance stand. Tests remain in-memory by default.
if os.environ.get("CMS_STAND_DIR"):
    stand_dir = Path(os.environ["CMS_STAND_DIR"]).resolve()
    SECRET_KEY = (stand_dir / "django-secret.txt").read_text(encoding="utf8").strip()
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(stand_dir / "db.sqlite3")}}
    ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
    DEBUG = True
    MEDIA_ROOT = str(stand_dir / "media")
    # Synthetic English-only fixture; no paid provider or outgoing broker calls.
    WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE = False
