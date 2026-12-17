# cms

Reusable Django app: tree-structured multilingual CMS with pages, blocks, menus, a per-language
HTML cache and an OpenAI-backed translator. Extracted without new features from the Cortex
Control Plane `website` app (cortex#3181). Private package: delivered to the Cortex Website as a
wheel pinned by SHA-256; never published to PyPI. No dependency on Cortex or any host project
(`tests/test_independence.py`).

## Packages

| Package | App label | Content |
|---|---|---|
| `cms` | `cms` | `WebPage` (django-fast-treenode), `WebPagePlacement`, `PageBlock`, `BlockItem`, `PageBlockI18n`, `BlockItemI18n`, `MaterializationJob`, `SiteConfiguration`; rendering, HTML cache, menus, language switcher, i18n materialization, page ACL (#52), maintenance middleware, robots.txt/sitemap.xml/llms.txt, admin, Celery tasks |
| `cms.translator` | `translator` | `TranslationEntry`, `TranslationBatchItem`, `translate()` / `{% load translator_filters %}{{ s\|translate:lang }}`, OpenAI interactive and batch backends, approval command |
| `cms.widgets` | `cms_widgets` | `FlatJsonWidget` with its template and static files |

Templates keep the `website/` namespace (`website/base.html`, `website/layout/standard.html`,
`website/pages/{public,maintenance}.html`, `website/blocks/*.html`): stored
`PageBlock.template` values (`hero.html`, …) are resolved as `website/blocks/<template>`. A host
project overrides any of them by putting its own copy earlier in the template search path.
Static files: `website/vendors/{bootstrap,bootstrap-icons,bootswatch}` (minified builds only),
`website/css/theme.css`, `website/js/cortex_toast.js`, `admin/flatjson_block_related_modal.js`.

## Installation

For an isolated first run, see [the Fieldnotes demo](demo/README.md). The [editor guide](docs/EDITOR_GUIDE.md), [configuration](docs/CONFIGURATION.md) and [upgrade guide](docs/UPGRADE.md) describe the CMS 1.1 workspace, media, translations and host integration.

CMS 1.1 package A adds an **opt-in Unfold administrative workspace**. Activation,
isolated acceptance stand, permissions and screenshots: [package A](docs/CMS_1_1_PACKAGE_A.md).
The configuration below keeps the existing admin; enabling the editor is explicit.
Current package A revision: [graphite palette, native tabs, branding and live Translator settings](docs/CMS_1_1_PACKAGE_A_R2.md).

```python
INSTALLED_APPS += ["treenode", "import_export", "cms", "cms.translator", "cms.widgets"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "cms.middleware.ProxyHeaderClientIpMiddleware",       # request.client_ip (TRUSTED_PROXY_IPS)
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "cms.translator.middleware.TranslationInterceptor",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "cms.middleware.SiteMaintenanceMiddleware",           # site_up gate
    "django.contrib.messages.middleware.MessageMiddleware",
]
TEMPLATES[0]["OPTIONS"]["context_processors"] += [
    "cms.context_processors.site_globals",
    "cms.context_processors.main_menu",
    "cms.translator.context_processors.translator",
]
# urls.py — the catch-all goes last:
urlpatterns += [
    path("robots.txt", RobotsView.as_view(), name="robots_txt"),   # cms.views.seo
    path("sitemap.xml", SitemapView.as_view(), name="sitemap"),
    path("llms.txt", LlmsView.as_view(), name="llms_txt"),
    path("treenode/", include(("treenode.urls", "treenode"), namespace="treenode")),
    path("", include("cms.urls")),                                  # namespace "cms"
]
```

Celery: `cms.tasks.rebuild_page_i18n`, `cms.tasks.process_page_content_change`,
`cms.tasks.poll_waiting_translation_batches` (schedule it for `WEBSITE_TRANSLATION_MODE="batch"`),
`cms.translator.tasks.cleanup_expired_cache`.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `WEBSITE_CANONICAL_HOST` | required | public host for robots.txt/sitemap.xml absolute URLs of trees without a site profile |
| `WEBSITE_CRAWL_POLICY` | required | `launch` opens robots.txt, sitemap.xml and llms.txt on each site's canonical host; anything else: robots.txt blocks all, sitemap.xml and llms.txt 404 |
| `CMS_PRIVATE_ROOTS` | `()` | root slugs of application shells: no HTML cache, view-driven render, signed-in navbar, locked language switcher, excluded from the sitemap |
| `CMS_MEDIA_ADOPT_PREFIXES` | `("cms/content/", "cms/media/")` | public media folders whose images "Add earlier CMS uploads" registers in the Media Library in place (no copy, move or URL change); CMS-referenced images outside them are skipped |
| `WEBSITE_NON_CACHEABLE_ROOTS`, `WEBSITE_VIEW_DRIVEN_ROOTS` | `CMS_PRIVATE_ROOTS` | the two uses above, separately |
| `CMS_ROBOTS_DISALLOW_PREFIXES` | `("/admin/", "/i18n/", "/treenode/")` | root-level `Disallow` lines every launch robots.txt keeps (a site profile cannot reopen them) |
| `CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS` | `()` | `/<lang>/<segment>/` families that are not CMS content |
| `CMS_MAINTENANCE_VIEW_NAMES` | `("cms:root_redirect", "cms:page-view", "sitemap", "llms_txt")` | routes answered with the maintenance 503 while `site_up` is off; `RobotsView` is never gated (block-all 200) |
| `CMS_MAINTENANCE_NAMESPACES` | `()` | URL namespaces gated the same way |
| `CMS_DEFAULT_SITE_TITLE` / `CMS_DEFAULT_BRAND_NAME` | `"Site"` | fallbacks when no admin theme title / SEO brand name is set |
| `TRANSLATOR_SYSTEM_INSTRUCTION` | none | system text of the OpenAI translator; `{language}` is replaced by the target language name. Missing = no translation (interactive path returns the source text, a batch fails) |
| `DEFAULT_TRANSLATION_ENGINE` | `"mock"` | `openai` in production |
| `OPENAI_API_KEY`, `OPENAI_PROJECT`, `OPENAI_TRANSLATION_MODEL`, `OPENAI_TRANSLATION_REASONING_EFFORT`, `OPENAI_TRANSLATION_TIMEOUT`, `OPENAI_TRANSLATION_MAX_RETRIES`, `OPENAI_TRANSLATION_BATCH_WINDOW` | | OpenAI backend |
| `WEBSITE_TRANSLATION_MODE` | `"sync"` | `batch` uses the OpenAI Batch API through `MaterializationJob` |
| `WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE`, `WEBSITE_REWARM_PAGE_LIMIT` | | HTML cache rewarm after a configuration save |
| `TRUSTED_PROXY_IPS` | `[]` | proxies whose `X-Forwarded-For` is trusted by `ProxyHeaderClientIpMiddleware` |

Request hooks for host views (unchanged from the source): `request.website_context_overrides`,
`request.website_menu_providers`, `request.website_forced_menu_root_slug`,
`request.website_disable_language_switcher`, `request.website_runtime_renderer`.

## Tests

```
pip install -e .[translator] pytest
python runtests.py                       # SQLite
CMS_TEST_POSTGRES=1 POSTGRES_USER=… POSTGRES_PASSWORD=… python runtests.py
```

Permanent contracts only: page ACL and HTML-cache isolation (#52), maintenance scope,
robots.txt/sitemap.xml, independence from host-project imports.

## Moving an existing `website` CMS to `cms`

Tables are `cms_*` (the source used `website_*`). Data moves with Django serialization: dump
the source models, rewrite model labels `website.*` → `cms.*`, `loaddata` into a database
migrated with `cms.0001`, then `sqlsequencereset cms translator`. A project that keeps its
existing tables renames them `website_*` → `cms_*` and records `cms.0001` with
`migrate cms 0001 --fake`.
# Sites (1.3)

Each public site is a root page with its own `SiteProfile`: name, title, languages,
availability, maintenance message, light/dark themes, branding, default description,
Open Graph image and optionally one canonical domain. Profile values are the site's
own; there is no inheritance from the CMS-wide Settings, which keep only CMS-wide
configuration (Administration appearance, Translator). Page titles, descriptions,
canonical and Open Graph tags are generated automatically (`page_meta`).

See [configuration](docs/CONFIGURATION.md#sites-13),
[editor operations](docs/EDITOR_GUIDE.md#sites-13),
[upgrade/rollback](docs/UPGRADE.md#upgrading-to-130) and the
[local dual-host example](demo/README.md#dual-host-example).
This is a shared trusted-administrator CMS, not tenant isolation.
