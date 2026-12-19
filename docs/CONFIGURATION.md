# Configuration

## Required and optional

| Part | Required? | Without it |
|---|---|---|
| Apps, middleware, context processors, URLconf ([Installation](INSTALLATION.md)) | yes | the CMS does not work |
| A site profile with at least one language | yes, to serve a public site | no public pages |
| `WEBSITE_CANONICAL_HOST`, `WEBSITE_CRAWL_POLICY` | no; only read by the robots.txt/sitemap.xml/llms.txt routes | unset means prelaunch: robots.txt blocks all, sitemap.xml and llms.txt 404 |
| Shared `CACHES["default"]` | with more than one process | page-tree and HTML caches differ between processes |
| Celery broker and worker | production with translation or large sites | with `CELERY_TASK_ALWAYS_EAGER = True` (as in the demo) tasks run inside the request |
| OpenAI key (`translator` extra) | only for automatic translation | no external requests are made: `DEFAULT_TRANSLATION_ENGINE` defaults to `"mock"` (test mode), pages show the source text until a translation exists; translations can still be entered by hand |
| Redis | no; any shared Django cache works | — |
| Domains / `CMS_LEGACY_HOST` / `CMS_RESERVED_HOSTS` | only to bind a domain to a site | a site without a domain is served on any allowed host |

## Host-provided public themes

Host applications may register a stylesheet in Django staticfiles without adding a CMS model:

```python
CMS_PUBLIC_THEMES = {
    "example-light": {
        "label": "Example Light",
        "css": "website/themes/example-light/bootstrap.min.css",
    },
}
```

Identifiers are lowercase ASCII slugs of at most 30 characters. `b` and built-in Bootswatch names are reserved; invalid or conflicting definitions raise `ImproperlyConfigured`. A theme is a resource; light and dark are only the conditions under which a site uses it. Since 1.4.0 there is one catalogue: built-in and registered themes appear in both Site Profile → Appearance selectors, and any theme may be chosen for either mode, including the same theme for both. Registrations from earlier versions that still carry a `"mode"` key are accepted; the value is ignored. Only stylesheets found by Django staticfiles are offered. If a selected stylesheet is unavailable, rendering uses the CMS fallback for that slot (`b` for light, `darkly` for dark), then Bootstrap default. When both slots use the same stylesheet, the dark mode keeps the theme's own palette: the CMS sets `data-bs-theme="light"` (the visitor's choice stays in `data-public-theme`), so Bootstrap's built-in dark variables do not override the theme. Bootstrap default (`b`) in both slots keeps Bootstrap's own dark mode. Theme styles and fonts must be loaded by the theme stylesheet itself so switching themes removes them. Deploy the static assets along with the host application and run collectstatic as part of the normal delivery process.

The Site Profile Appearance section also sets the site's base font size in pixels (12–24, default 16). The value applies to the HTML root in both public and preview rendering and is independent of the selected light or dark theme. Existing profiles receive 16 when migration `0011` runs; host projects overriding `website/base.html` must render `site_config.base_font_size` as the root font size too. Updating a profile changes its cache revision.

Use [Fieldnotes](../demo/README.md) for a local first run and the root README for embedding the reusable Django app. Install the `editor` extra and configure `unfold.apps.BasicAppConfig`, `unfold.contrib.import_export` and `cms.editor.apps.CmsAdminConfig` before the CMS applications to use the editor. Do not activate django-admin-interface on the same admin site as Unfold.

Where things are configured (1.3.0):

| Scope | Where | What |
|---|---|---|
| A site | **Sites** (one `SiteProfile` per root page) | root page, site name, canonical host, languages and default language, public availability and maintenance message, site title, light/dark themes, logo, favicon, brand name, default description, robots.txt and llms.txt texts, Open Graph image |
| Page content | **Pages** | structure, title, slug, template, access, redirects and assets. Page SEO and Open Graph are generated automatically |
| The CMS | **Appearance** | the administration interface only: title, logo, favicon, palette |
| The CMS | **Settings** | system settings; **Translator** for the superuser |
| Host project | Django settings, proxy | CMS source language (`LANGUAGE_CODE`), DNS, TLS, aliases, `ALLOWED_HOSTS`, `CMS_*` host settings |

Each property has exactly one owner: a site never inherits public values from the
CMS-wide configuration. Settings → Translator is restricted to a superuser and controls the existing engine and sync/batch mode, automatic translation, model, prompt and provider parameters. API keys are stored encrypted and are not displayed after entry. Server settings remain initial defaults until explicitly overridden. Saving changes takes effect for subsequent operations without restarting.

For asynchronous processing configure the existing Celery broker and workers. Batch mode additionally needs periodic `cms.tasks.poll_waiting_translation_batches`; dictionary cleanup can use `cms.translator.tasks.cleanup_expired_cache`. The demo's eager execution is a local convenience: the translation workspace deliberately requires a background worker to start a job. Workers render pages, so they need the same collected static files (`STATIC_ROOT` with its manifest) as the web processes. Render tasks retry only transient errors (database, network, Redis connection); a configuration error fails once with one traceback.

With more than one process (several Gunicorn workers, Celery), `CACHES["default"]` must be a cache shared by all of them (Redis, Memcached or database): django-fast-treenode ≥ 3.2.12 keeps the page tree cache of every process current through it (`TREENODE_SHARED_CACHE`, default `"default"`).

Permissions are ordinary Django Groups and Permissions. Grant content, media and template editing only as required. Translation corrections are restricted to a superuser because one dictionary entry can affect every page. Review actual uses before applying a correction.
## Template library defaults (1.4.0)

Templates lists the files below `website/blocks/` and `website/pages/` that the Django template
loaders find, in loader order: a host file with the same path as a CMS file is the same template
(source *Host project*, marked as overriding the CMS file), never a second entry. Display names,
descriptions and categories that editors set are stored in the database (`TemplateMeta`,
`TemplateCategory`) and survive package updates. Before that, the CMS supplies defaults for its own
files, and a host project can describe its files (or replace CMS defaults) declaratively:

```python
CMS_TEMPLATE_METADATA = {
    "block": {
        "pricing.html": {"name": "Pricing Table", "category": "data",
                         "description": "Plans side by side with prices and a button each."},
    },
    "layout": {
        "workspace.html": {"name": "Workspace", "description": "Signed-in application pages."},
        "kiosk.html": {"name": "Kiosk", "system": True},
    },
}
```

`category` is a category slug (`hero`, `content`, `layout`, `cards`, `data`, `process`, `cta`, `forms`,
`navigation`, `custom`, or one created in Templates → Categories). `system: True` keeps a layout or
block out of every choice for new assignments (the CMS marks `maintenance.html` this way). Keys
without metadata get a readable name from the file name. Invalid definitions raise
`ImproperlyConfigured`. Catalogue permissions are the ordinary model permissions of
`cms.TemplateMeta` (details, archive) and `cms.TemplateCategory`; they do not grant
`cms.*_blocktemplate` (HTML/CSS of Custom templates).

## Crawling & discovery

Each site serves three files at the root of its canonical domain, from the database,
per request (no physical files, no web server reload, no language prefix, UTF-8):

| File | Content | Closed site |
|---|---|---|
| `/robots.txt` | the profile text (Sites → SEO), or the automatic file when empty, plus the required restrictions and `Sitemap: https://<canonical host>/sitemap.xml` (once) | 200 `User-agent: *` / `Disallow: /` |
| `/llms.txt` | the profile text as written (Markdown or plain text; never generated or translated); empty = 404 | 404; 503 + Retry-After in maintenance |
| `/sitemap.xml` | generated: published, public pages of this site's tree (page and every ancestor), served by the CMS page view (not shadowed by a Django route), no redirects or private roots, not disallowed by the effective robots.txt; every site language, canonical HTTPS URLs, real `lastmod` | 404; 503 + Retry-After in maintenance |

A site is **open** only with `WEBSITE_CRAWL_POLICY=launch`, the site available and the
request on its canonical host. Priority of robots.txt rules, from highest:

1. the global gate above (prelaunch, maintenance, another host): block-all — a
   profile never opens crawling;
2. required restrictions (`CMS_ROBOTS_DISALLOW_PREFIXES`, and
   `/<lang>/<segment>/` for `CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS`): inserted at the start
   of every `User-agent` group (first-match crawlers) and a `User-agent: *` group is
   added when the text has none; an `Allow` that could reopen one of them (longest-match
   crawlers, where `Allow` wins a tie) is replaced by a `# Removed by the CMS` comment;
3. the profile's own rules;
4. the automatic `Sitemap:` line.

The profile text is validated on save (known directives, rules after `User-agent`,
paths starting with `/` or `*`, absolute Sitemap URLs, 64 KB; llms.txt 100 KB).
robots.txt is advice to crawlers, not access control: private content stays protected
by page access. Host projects register the three routes before the CMS catch-all
(see the root README); a host that served its own `llms.txt` replaces that route by
`cms.views.seo.LlmsView` and copies the text into the site profile.

## SVG images (1.3.1)

Media, site logos/favicons and the administration logo/favicon accept SVG. The CMS
stores a cleaned copy (no scripts, event handlers, foreign content or references
outside the file) and keeps it vector. The CMS registers `image/svg+xml` for `.svg`
with Python's `mimetypes`, which Django's static/media serving and most storage
backends use. A reverse proxy or object store that serves media directly must send
`Content-Type: image/svg+xml` for `.svg` (nginx: `mime.types` has it by default).
As defence in depth, serving the media location with
`Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox`
and `X-Content-Type-Options: nosniff` keeps any file opened directly inert. SVG files
already in storage before 1.3.1 were never cleaned: "Add earlier CMS uploads" does not
adopt them; upload them again through Media.

## Contact form (1.5.0)

A site can offer visitors a contact form without publishing an email address. It is a Bootstrap modal
(`#talkToTeamModal`) rendered by `website/base.html`, so every layout that extends the base gets it.

**Site profile → Contact Form** (per site, off by default): *Enable contact form*, *Recipient email*,
*Email subject prefix*, *Privacy notice* (a site path such as `/{lang}/privacy/` or an `https://` address;
`{lang}` becomes the page language; empty hides the sentence). Enabling needs a canonical host (the site is
recognised by its host, never by a request parameter) and a recipient.

**Opening it.** Any element with the class `.js-talk-to-team-modal-trigger` (the class of the earlier Cortex
site), and any link to `#contact` (for example `https://example.com/en/#contact`; also on page load). Both call
one function. On a site without the form the class and the fragment do nothing special.

**Host project.** Add `CMS_CONTACT_DELIVERY = "myproject.mail.deliver_contact"`: a callable taking one
JSON-serialisable `dict`. Without it the form stays unavailable. The CMS has no mail settings and stores nothing.

```python
payload = {
    "site": {"id": 3, "root_id": 7, "name": "Operanda", "host": "operanda.example.com"},
    "recipient": "support@example.com",      # from the profile; never sent to the browser
    "subject_prefix": "[Operanda]", "lang": "en",
    "name": "...", "email": "...", "company": "", "role": "", "message": "...",   # single-line fields, message up to 5000 characters
    "page_url": "https://operanda.example.com/en/pricing/",   # "" unless it is a page of the same host
    "ip": "203.0.113.9", "ua": "...", "ts": "2026-12-19T10:00:00+00:00",
}
```

Minimal asynchronous delivery (Celery task retried on failure; configure `EMAIL_*` and `DEFAULT_FROM_EMAIL`):

```python
# myproject/mail.py
from celery import shared_task
from django.core.mail import EmailMultiAlternatives

def deliver_contact(payload):
    send_contact.delay(payload)

@shared_task(bind=True, autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def send_contact(self, payload):
    site = payload["site"]
    subject = f"{payload['subject_prefix']} {payload['company'] or payload['name']}".strip()
    body = f"Site: {site['name']} ({site['host']})\nFrom: {payload['name']} <{payload['email']}>\n\n{payload['message']}"
    EmailMultiAlternatives(subject, body, to=[payload["recipient"]], reply_to=[payload["email"]]).send()
```

The payload holds personal data and the recipient: do not log it. The public endpoint is
`/<lang>/_contact/` (`cms:contact`, part of `cms.urls`: `GET` the form, `POST` the message, JSON answers); proxies
must pass it to the application like any page. Visitor-facing texts are translated by `cms.translator` (English
without it). Behind a reverse proxy set `TRUSTED_PROXY_IPS` and install `cms.middleware.ProxyHeaderClientIpMiddleware`,
otherwise all visitors share the proxy's rate-limit bucket.

Limits: one message per site and visitor address per minute (`cache.add()`; use a shared cache such as Redis with several
workers); message up to 5000 characters (`CMS_CONTACT_MESSAGE_MAX_LENGTH`).

## Sites (1.3)

A `SiteProfile` holds the public configuration of one site. It belongs to one root
**PK**, never a slug, and may have no domain. Its values are the site's own: there is
no Override/Inherit and no fallback to `SiteConfiguration`. Initial values are only
offered when a profile is created. Effective precedence: the profile → trusted host
rendering overrides.

Three names, three uses:

* **Site name** (`site_name`, General): the official name: `og:site_name`, the
  maintenance page; the initial value of the title and brand name.
* **Site title** (`title`, Appearance): shown in the site header (and as logo text)
  and appended to page titles in the browser tab: `Page | Site title`.
* **Brand name** (`brand_name`, SEO): the organization or product name in structured
  data for search engines.

The CMS-wide language list (translation workspace, dictionary corrections, jobs
without a page) is the union of all sites' languages; there is no separate setting.

Page metadata is automatic (`cms.services.page_meta`): `<title>` is the site title
on the root page and `Page | Site title` below it; the description is the text of
the first active block (markup, scripts and inactive content removed, about 160
characters) or the site's default description; `canonical` and `og:url` are the
page's own public URL; `og:site_name`, `og:locale` and the profile's Open Graph image
are added. The values are computed while HTML is rendered and stored with it, so a
hot cache hit adds no query. Templates receive `page_meta`; for overridden host
templates `page.seo_title`, `page.meta_description`, `page.og_title` and
`page.og_description` carry the same generated values. The former per-page SEO/OG
columns stay in the database but are neither editable nor rendered;
`manage.py cms_site_profiles_report` lists them with the before/after difference.

### Transitional roots (upgrade from 1.2)

A root page without a profile still renders with the CMS 1.2 values of the
singleton, exactly as before. This exists only for upgraded installations. Sites and
Overview list such roots with a **Create profile** link, prefilled with the values
they currently use. Application roots (`CMS_PRIVATE_ROOTS`) can receive a profile
manually, never a domain. The legacy singleton fields and metadata keys
`branding.public_website`, `seo` and `maintenance_message` are read-only, including
in Advanced JSON.

## Multisite (1.2)

The effective context is
immutable, request-local and reconstructed from DB ancestry in background jobs.

`canonical_host` is optional, unique, lowercase/IDNA normalized and strips a final
dot. Schemes, ports, paths and wildcards are rejected. One profile has one canonical
host; use proxy redirects for aliases. Domain assignment in the admin requires a
superuser plus model permission. `CMS_RESERVED_HOSTS` must list admin/application
hosts. Private roots (`CMS_PRIVATE_ROOTS`) cannot bind public domains.

Without bindings all existing routes and settings retain legacy behavior. Once any
binding exists, set `CMS_LEGACY_HOST` explicitly to the sole host allowed to serve
unbound roots. Omitting it closes public legacy routes. Bound roots never enter
legacy fallback. Unknown hosts return 404 (or Django's 400 for disallowed Host).

```python
ALLOWED_HOSTS = ["www.example.test", "other.example.test", "admin.example.test"]
CMS_LEGACY_HOST = "www.example.test"  # unbound trees only; cannot itself be bound
CMS_RESERVED_HOSTS = ["admin.example.test"]
# CSRF_TRUSTED_ORIGINS only when cross-origin administration is actually required.
```

Strict URLs are `/<lang>/` and `/<lang>/<child-path>/`; internal root slugs never
appear. `WebPage.get_by_url(..., root_id=...)` has no fallback.
`page.get_public_url(lang, absolute=True)` uses the profile HTTPS origin;
`get_absolute_url()` retains its legacy contract for host consumers. Explicit
external links and authored HTML are preserved. Unsupported profile languages
return 404 in strict mode. Root redirect selects an enabled language. Public menu,
SEO and preview use the same site context. Do not bulk-update profiles or reparent
profiled roots with QuerySet.update: model validation is part of the write contract.

Theme `b` selects Bootstrap default. Favicon modes are the built-in CMS icon, none or
an upload; logo and Open Graph image are none or an upload. Availability belongs to
each site; turning it on or off requires confirmation. Maintenance gates public CMS routes,
returns 503 + Retry-After, and bypasses cached 200. Admin/API/health/static/media and
dedicated host URLconfs keep their existing ownership/security. Install
`SiteMaintenanceMiddleware` as before. Always configure `ALLOWED_HOSTS` and trusted
proxy headers in the host; database bindings never change Django trust settings.

The global `WEBSITE_CRAWL_POLICY=prelaunch` remains a block-all robots gate.
Launch robots and sitemaps advertise only their own canonical HTTPS tree, allowed
languages and published/public/unshadowed routes. No production crawl gate changes
are made by creating profiles or by their robots.txt/llms.txt texts (see Crawling &
discovery).

HTML keys use public-v4 + root + effective configuration digest + menu generation + page revision.
Global fallback changes affect all dependent trees. Profile changes invalidate all
descendants by configuration identity; rollback does not publish cache state.
Keys are captured before render so stale concurrent results cannot enter a newer
configuration namespace. Expired keys age out by TTL; no cache.clear or key scan.
Menus retain root/language/access identity and add the configuration digest.
The existing CMS-wide menu generation also versions embedded menus in page HTML.
A page save/move/delete or access-group change publishes a new generation after
commit; this conservatively invalidates HTML in all CMS trees, including both
source and destination trees on moves. Host-owned cache entries are unaffected.
Generations are unique tokens so eviction cannot resurrect an old generation and
backends without atomic increment cannot lose an invalidation.

HTTP routing, global configuration and effective root context are resolved once
per request and reused by maintenance, PageView and cache policy. Root slug hints
come from the actual site context. Independent worker/preview operations still
read current DB configuration, and no context is shared as mutable process state.
`WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE` still defaults to False; when enabled,
bounded public HTML rewarm is queued through Celery without translation. Profile
changes are lazy (first request rebuilds); `cms.tasks.rewarm_public_page` can queue
explicit affected pages. Workers resolve current profile languages before work;
disabled languages and existing translations are preserved, not deleted. Use the
existing translation job UI to materialize newly enabled languages. The source
language, shared dictionary, provider and approved corrections stay host-wide.

User light/dark preference is intentionally shared by trees on one origin and
isolated across origins by localStorage. Arbitrary root CSS is deferred because
there is no separate safe local-asset contract. Media/admin/dictionary/workers are
shared; profiles are not a security tenancy boundary.

Example proxy configuration (adapt offline; provisioning remains host-owned):

```nginx
server {
    listen 443 ssl;
    server_name other.example.test;
    # ssl_certificate / ssl_certificate_key: provision for this canonical domain.
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_pass http://127.0.0.1:8000;
    }
}
# Aliases get their own TLS server and return 301 https://other.example.test$request_uri;
```

Point canonical DNS to the owned proxy, provision TLS, explicitly allow the host,
then validate Host forwarding and route ownership before binding it in CMS. No DNS,
certificate, live Nginx or production settings are changed by this package.

## Settings reference

All settings are optional unless marked required. `WEBSITE_*`, `CMS_*` and `TRANSLATOR_*` names are kept from the original application.

| Setting | Default | Meaning |
|---|---|---|
| `WEBSITE_CANONICAL_HOST` | none (empty) | fallback public host for robots.txt/sitemap.xml absolute URLs of trees without a site profile |
| `WEBSITE_CRAWL_POLICY` | `"prelaunch"` | `launch` opens robots.txt, sitemap.xml and llms.txt on each site's canonical host; anything else: robots.txt blocks all, sitemap.xml and llms.txt 404 |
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
| `CMS_CONTACT_DELIVERY` | none | dotted path of the host's delivery callable for the contact form; without it the form is unavailable (1.5.0) |
| `CMS_CONTACT_MESSAGE_MAX_LENGTH` | `5000` | longest accepted contact message |
| `TRUSTED_PROXY_IPS` | `[]` | proxies whose `X-Forwarded-For` is trusted by `ProxyHeaderClientIpMiddleware` |

Request hooks for host views (unchanged from the source): `request.website_context_overrides`,
`request.website_menu_providers`, `request.website_forced_menu_root_slug`,
`request.website_disable_language_switcher`, `request.website_runtime_renderer`.
