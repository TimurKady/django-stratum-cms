[![Docs](https://img.shields.io/badge/Documentation-GitHub-blue)](https://github.com/TimurKady/django-stratum-cms/tree/main/docs)
[![PyPI](https://img.shields.io/pypi/v/django-stratum-cms.svg)](https://pypi.org/project/django-stratum-cms/)
[![License](https://img.shields.io/github/license/TimurKady/django-stratum-cms)](https://github.com/TimurKady/django-stratum-cms/blob/main/LICENSE)
[![Published on Django Packages](https://img.shields.io/badge/Published%20on-Django%20Packages-0c3c26)](https://djangopackages.org/packages/p/django-stratum-cms/)
[![Sponsor](https://img.shields.io/github/sponsors/TimurKady)](https://github.com/sponsors/TimurKady)

# Stratum CMS

Stratum CMS is a reusable Django app: a tree-structured, multilingual content management system. Pages
are built from blocks and items rendered by templates; each public site has its own
profile (name, languages, themes, branding, optional domain); published pages are cached
per language. It ships an optional editor workspace (based on
[django-unfold](https://github.com/unfoldadmin/django-unfold)), a template library, a media
library and an optional OpenAI-backed translator.

![Page editor](docs/images/editor.png)

## Features

* **Pages and blocks.** A page tree ([django-fast-treenode](https://pypi.org/project/django-fast-treenode/)),
  blocks and items on each page, menus and a language switcher, per-page access rules.
* **Template library.** Built-in block templates and page layouts with names, categories and
  previews; host projects can add or override templates; trusted administrators can create
  custom templates in the Template Designer.
* **Sites.** One site profile per root page: languages, light/dark themes (Bootswatch or
  themes registered by the host), logo, favicon, Open Graph image, maintenance mode, and
  optionally one canonical domain, so one installation can serve several domains.
  This is a shared-administrator CMS, not tenant isolation.
* **Multilingual.** Content in several languages with a per-language HTML cache and a
  translation workspace. Automatic translation through OpenAI is optional.
* **Media library.** Upload, search and reuse images, including SVG (sanitized on upload).
* **Discovery.** Generated `sitemap.xml`, per-site `robots.txt` and `llms.txt`.

![Template library](docs/images/template-library.png)

## Requirements

* Python 3.12 or newer, Django 5.2 (`>=5.2,<6`).
* SQLite or PostgreSQL. With more than one process, `CACHES["default"]` must be shared
  (Redis, Memcached or database cache).
* Optional: Redis or another Celery broker with a worker for background rebuilds and
  translation jobs; an OpenAI API key for automatic translation. The CMS works without
  either (see [Configuration](docs/CONFIGURATION.md)).

The package has no dependency on any other project (`tests/test_independence.py`).

## Quick start

The Fieldnotes demo runs locally with SQLite and sample content. It is not a production
configuration.

```sh
git clone --branch v1.5.4 https://github.com/TimurKady/django-stratum-cms.git
cd django-stratum-cms
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -c demo/constraints.txt '.[editor]'

export FIELDNOTES_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
# PowerShell: $env:FIELDNOTES_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
python demo/manage.py migrate
python demo/manage.py seed_demo
python demo/manage.py createsuperuser
python demo/manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/en/> for the public page and <http://127.0.0.1:8000/admin/> for
the editor. Keep the same `FIELDNOTES_SECRET_KEY` when you restart the demo.

![Public page](docs/images/public-page.png)

To add the CMS to your own project, see [INSTALLATION.md](docs/INSTALLATION.md).

## Documentation

| Document | Content |
|---|---|
| [Installation](docs/INSTALLATION.md) | Install the package, settings, URLconf, migrations, static/media, first page |
| [Configuration](docs/CONFIGURATION.md) | Settings reference, sites and domains, themes, languages, discovery, Celery and translator |
| [Editor guide](docs/EDITOR_GUIDE.md) | Pages, blocks, templates, media, translations, publishing |
| [Upgrade](docs/UPGRADE.md) | Upgrading, backups, migrations, compatibility, rollback |
| [Changelog](CHANGELOG.md) | Released versions |
| [Demo](demo/README.md) | The Fieldnotes demo and the dual-host example |
| [Third-party notices](THIRD_PARTY_NOTICES.md), [dependency inventory](docs/OSS_INVENTORY.md) | Bundled assets and dependency licenses |

## Tests

```sh
pip install -e '.[translator]' pytest
python runtests.py                       # SQLite
CMS_TEST_POSTGRES=1 POSTGRES_USER=… POSTGRES_PASSWORD=… python runtests.py
```

## Distribution

Releases are published as GitHub release assets (wheel, source archive, `SHA256SUMS`).
The distribution is named `django-stratum-cms` and is on PyPI
(`pip install "django-stratum-cms[editor]"`); the Python package and Django app stay `cms`.
The `cms` project on PyPI is unrelated software, so `pip install cms` installs something else.

## License

Stratum CMS is released under the [MIT License](LICENSE). Bundled third-party assets keep
their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
