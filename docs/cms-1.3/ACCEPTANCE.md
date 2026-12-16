# CMS 1.3.0 — local acceptance (issue #5, gates 2–4)

Branch `issue-5-site-profile`, baseline tag `v1.2.1` (988fdfe). Local checks only:
no GitHub Actions, release, Website integration, TR-1 or Profpark. Architecture and
OWNER decisions: [AUDIT.md](AUDIT.md) §9. Qualification on Website data: [QUALIFICATION.md](QUALIFICATION.md).

## Implemented

| Requirement | Where |
|---|---|
| SiteProfile = own values, no Override/Inherit, no singleton fallback | `cms/models/siteprofile.py`, `cms/services/site_context.py` (`profile_config`) |
| Tabs General / Appearance / SEO / Open Graph, availability confirmation, K4 names prefilled from site name, K5 strict form | `cms/siteprofile_form.py`, `cms/admin/siteprofile.py` |
| Sites creates root + profile atomically (K6); lists roots without profile | `cms/siteprofile_form.py` (`save_profile`), `cms/admin/siteprofile.py` |
| Navigation Overview, Sites, Pages, … Appearance, Settings; Overview lists transitional roots | `cms/editor/site.py`, `overview.html` |
| Settings: system only; Appearance: administration only | `cms/editor/forms.py`, `configuration.html` |
| Advanced JSON cannot change legacy public keys/columns | `cms/admin/config.py` |
| Page editor: root Content/Access/Site Profile/Advanced, child Content/Access/Advanced; no SEO/OG; no page image in Media picker | `cms/admin/webpage.py`, `cms/forms.py`, `cms/editor/media.py` |
| Automatic page metadata; host template contract (`page.seo_title` …) carries generated values | `cms/services/page_meta.py`, `cache_builder.py`, `site_globals.py`, `website/base.html` |
| CMS-wide languages = union of profiles (+ transitional roots) | `cms/services/langs.py` |
| Migration 0008/0009, frozen 1.2.1 semantics | `cms/migrations/`, `cms/services/legacy_site.py` |
| Upgrade/difference report | `manage.py cms_site_profiles_report [--json]` |

## Results

| Check | Result |
|---|---|
| `runtests.py`, SQLite, legacy admin | PASS: 129 passed, 32 skipped (editor-only) |
| `runtests.py`, SQLite, `tests.editor_settings` | PASS: 161 passed |
| Same two runs on a disposable PostgreSQL 17.4 cluster (loopback, trust, scratch dir) | PASS: 129 + 32 skipped; 161 passed |
| `django check` (both settings), `makemigrations --check`, `git diff --check` | PASS |
| New permanent contracts `tests/test_site_profiles.py` | migration adoption/materialization/never open/never route/application roots; two independent sites; per-page title/description/canonical/og; HTML and drafts excluded from description; host template contract; no content/singleton SQL on a hot hit; language union; strict form + confirmation; atomic Sites creation; editor tabs and permissions; navigation and transitional roots |
| Replaced obsolete 1.2 contracts | `test_editor_security.py` (Settings/Appearance no longer edit public values; JSON back door closed), `test_multisite.py` (fixtures with complete own values; global singleton no longer reaches a profiled site; 0 singleton queries) |

### Upgrade, code-only rollback, restore

Harness: the same database rendered by v1.2.1 code (worktree of the tag) and by
1.3.0 code; 7 public URLs, cold and hot, two scenarios: (1) one legacy root
(adopted by 0009), (2) a legacy root plus a domain profile with partial overrides
(not adopted: ambiguous).

| Step | SQLite | PostgreSQL |
|---|---|---|
| 1.2.1 seed → 1.3.0 `migrate` | PASS | PASS |
| 1.3.0 migrated DB rendered by 1.2.1 (code-only rollback) | byte-identical HTML on all pages, both scenarios | byte-identical |
| `pg_dump` before upgrade → `pg_restore` into new DB → 1.2.1 | — | byte-identical |
| Profile edited in 1.3.0, then 1.2.1 | title/branding edits visible (shared columns); Open Graph image and edited maintenance message not used by 1.2.1 | — |
| `migrate cms 0007` then 1.2.1 | works; drops only `og_image`, `maintenance_message` | — |
| Hot-hit SQL per request, 1.2.1 → 1.3.0 | legacy host 7/11 → 7/11; domain site 5/8 → 4/7 | same |
| Cold render SQL | equal, or lower on the domain site (26→23, 31→28, 59→44 on PostgreSQL) | — |

Metadata differences (expected, K1) are listed per page by the report: e.g.
`About SEO` → `About | Legacy Title`, description from the page's first text block.
A root page title becomes the site title (`Home | Legacy Title` → `Legacy Title`).

### Browser (real Chromium, local stand)

[`browser-results.json`](browser-results.json): two hosts × light/dark with the actual
toggle; title `About X | Fieldnotes X`, independent Bootswatch CSS, canonical and
og:url `https://x.cms.test/en/about/`, og:site_name; root pages; navigation order;
Sites, Add site, Settings, Appearance; profile tabs; availability change blocked
without confirmation; theme save immediately visible on its site only; root editor
tabs Content/Access/Site Profile/Advanced and child Content/Access/Advanced, no SEO
fields. No page errors or failed requests. Two browser console warnings caused by the
plain-HTTP stand (COOP on an untrustworthy origin; `unload` permissions policy in the
admin) were filtered.

Screenshots: [A light](a-light.png), [A dark](a-dark.png), [B light](b-light.png),
[B dark](b-dark.png), [Overview](overview.png), [Sites](sites.png),
[Add site](site-add.png), [General](profile-general.png),
[Appearance](profile-appearance.png), [SEO](profile-seo.png),
[Open Graph](profile-open-graph.png), [root page](root-editor.png),
[child page](child-editor.png), [Settings](settings.png), [Appearance (admin)](appearance.png).

## Open points for qualification

* Website Cortex Suite: run `cms_site_profiles_report` on a copy of its database
  (expected: one root adopted, see AUDIT K2) and review its overridden `base.html`;
  it receives generated values through `page.seo_title` and similar. Separate GO.
* Host views rendered by their own templates (view-driven pages) should use
  `page_meta`; stored legacy columns are still readable there by host code.
* JSON-LD type (K7) remains `SoftwareApplication`; separate task.
* One existing `CheckConstraint.check` deprecation warning is unchanged.
