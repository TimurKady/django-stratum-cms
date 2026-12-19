# Installation

This guide adds the CMS to an existing Django project. To try it first, use the
[Fieldnotes demo](../demo/README.md): it is a complete, working example of everything below.

## 1. Requirements

* Python 3.12+, Django `>=5.2,<6`, a project that already runs `migrate` and `runserver`.
* SQLite or PostgreSQL.
* With several processes (Gunicorn workers, Celery), a shared default cache: Redis,
  Memcached or a database cache. The local-memory cache is only for development.
* Optional: a Celery broker and worker (background rebuilds, translation jobs) and an
  OpenAI API key (automatic translation). Neither is needed to build and serve a site.

## 2. Install the package

The distribution is named `django-stratum-cms`; you still `import cms` and add `cms` to
`INSTALLED_APPS`. It is on PyPI (`python -m pip install "django-stratum-cms[editor]"`) and also published as GitHub release assets. The
`cms` project on PyPI is unrelated software: never run `pip install cms`. If an earlier
`cms` 1.x wheel from this project is installed, `pip uninstall cms` first: both distributions
provide the same `cms` package and must not be installed together.

Or install the wheel of a release (replace the version):

```sh
python -m pip install "https://github.com/TimurKady/django-stratum-cms/releases/download/v1.5.0/django_stratum_cms-1.5.0-py3-none-any.whl"
```

or from the tagged source:

```sh
python -m pip install "git+https://github.com/TimurKady/django-stratum-cms.git@v1.5.0"
```

Each release also carries `SHA256SUMS`; download the wheel and check it with
`sha256sum -c SHA256SUMS` before installing from a file.

Extras (append in brackets, for example `cms[editor] @ https://…whl`):

| Extra | Adds | Needed for |
|---|---|---|
| `editor` | django-unfold | the editor workspace (recommended) |
| `translator` | openai | automatic translation |
| `admin-interface` | django-admin-interface | the classic admin theme, instead of the editor |

Dependencies are installed from PyPI: Django, django-fast-treenode, django-import-export,
Markdown, Celery, cryptography, Pillow, nh3, tinycss2, cssselect2. The demo ships
`demo/constraints.txt`, the exact versions it was checked with; use it with `-c` for a
reproducible demo, not as a lock file for your project.

## 3. Settings

```python
INSTALLED_APPS = [
    # With the editor extra, these three come before every other app:
    "unfold.apps.BasicAppConfig",
    "unfold.contrib.import_export",
    "cms.editor.apps.CmsAdminConfig",       # replaces django.contrib.admin
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.messages", "django.contrib.staticfiles",
    "treenode", "import_export",
    "cms", "cms.translator", "cms.widgets",
    # your apps
]
CMS_EDITOR_ENABLED = True                    # only with the editor; see the note below

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "cms.translator.middleware.TranslationInterceptor",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "cms.middleware.SiteMaintenanceMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

TEMPLATES[0]["OPTIONS"]["context_processors"] += [
    "cms.context_processors.site_globals",
    "cms.context_processors.main_menu",
    "cms.translator.context_processors.translator",
]

LANGUAGE_CODE = "en"        # the source language of your content
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"       # production: served by your web server
```

Notes:

* **Without the editor** (plain Django admin), leave out the three unfold/editor entries, keep
  `django.contrib.admin`, and do not set `CMS_EDITOR_ENABLED`. Pages, blocks and site profiles
  then use the standard Django admin forms; the editor's template library, media library
  and translation workspace need the editor.
* `CMS_EDITOR_ENABLED = True` without `cms.editor.apps.CmsAdminConfig` in place of
  `django.contrib.admin` raises `ImproperlyConfigured` at startup, by design.
* Behind a reverse proxy, add `"cms.middleware.ProxyHeaderClientIpMiddleware"` after
  `SecurityMiddleware` and set `TRUSTED_PROXY_IPS`.
* The translator API key, if you enter one, is stored encrypted with a key derived from
  `SECRET_KEY` (or from `CMS_TRANSLATOR_ENCRYPTION_KEY` when set). Keep that value stable
  across restarts, upgrades and database moves.
* All other settings are optional; see [Configuration](CONFIGURATION.md#settings-reference).

## 4. URLconf

The CMS catch-all must come **last**:

```python
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("treenode/", include(("treenode.urls", "treenode"), namespace="treenode")),
    path("", include("cms.urls")),           # namespace "cms"; keep last
]
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)  # development only
```

To serve `robots.txt`, `sitemap.xml` and `llms.txt` from the CMS, add them before the
catch-all and set the two settings they need:

```python
from cms.views.seo import LlmsView, RobotsView, SitemapView

urlpatterns += [
    path("robots.txt", RobotsView.as_view(), name="robots_txt"),
    path("sitemap.xml", SitemapView.as_view(), name="sitemap"),
    path("llms.txt", LlmsView.as_view(), name="llms_txt"),
]  # before path("", include("cms.urls"))
```

```python
WEBSITE_CANONICAL_HOST = "www.example.com"   # optional; fallback host for trees without a domain
WEBSITE_CRAWL_POLICY = "prelaunch"           # default "prelaunch"; "launch" opens crawling, anything else blocks all
```

Leave these routes out if your project serves its own `robots.txt`; the settings are then not read.

## 5. Database, static and media

```sh
python manage.py migrate
python manage.py collectstatic          # production; not needed with runserver in development
```

* The CMS tables are prefixed `cms_` and `translator_`. Migrations create no pages.
* **Static files** (`website/vendors/…`, `website/css/theme.css`, admin assets) come with the
  package; serve `STATIC_ROOT` from your web server and run `collectstatic` on every upgrade.
  Celery workers render pages, so they need the same collected files as the web processes.
* **Media** is stored through Django's `default_storage` under `MEDIA_ROOT`. Make it persistent
  and back it up with the database. Serve `.svg` as `image/svg+xml`
  (see [Configuration](CONFIGURATION.md#svg-images-131)).

## 6. First administrator, site and page

```sh
python manage.py createsuperuser
python manage.py runserver
```

1. Open `/admin/` and sign in.
2. **Sites → Add site profile.** Enter a title for a new root page (and a slug), the site name,
   the languages (for example `en`) and the default language, and tick *Public site
   available* (the form asks you to confirm). The root page and its profile are created together.
3. **Pages**: open the root page, choose **Add block**, pick a template (for example *Hero —
   Introduction*), fill in the fields and save.
4. Open `/<language>/<root slug>/` (for example `/en/home/`), or use **View on site**.

An empty root slug is served at `/<language>/`. A site without a domain is served on any host
your project allows; assign a canonical domain only when you are ready to
([Configuration → Sites](CONFIGURATION.md#sites-13)).

For sample content instead of an empty site, copy the `fieldnotes` app of the
[demo](../demo/README.md) and run its `seed_demo` command.

## 7. Check

```sh
python manage.py check
python manage.py makemigrations --check --dry-run     # must report no changes
```

Next: [Editor guide](EDITOR_GUIDE.md), [Configuration](CONFIGURATION.md) and, for production,
the Django [deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
(`DEBUG=False`, `ALLOWED_HOSTS`, HTTPS, persistent database and media, backups).
