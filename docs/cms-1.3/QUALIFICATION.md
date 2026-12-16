# CMS 1.3.0 — qualification on Website data (issue #5)

OWNER: GO FOR QUALIFICATION. Local only: no merge, GitHub Actions, release, Website
change or deployment.

**Result: PASS, accepted by OWNER on 2026-12-17 (GO FOR RELEASE).** OWNER decisions on
the open items are recorded [at the end](#owner-decisions-2026-12-17). Evidence: [qualification/](qualification/). Local acceptance of
gates 2–4: [ACCEPTANCE.md](ACCEPTANCE.md).

## Stand

* **Data:** the Website database from the TR-1 backup generation
  `website-20261216T171020Z-06a2b533` (2026-12-16 17:10Z), already restored locally;
  a copy of that cluster on loopback (PostgreSQL 17.4, trust). Schema `cms` 0006: the
  backup was taken before the Website 1.0.1 / CMS 1.2.1 activation on 2026-12-16 ~17:20Z.
  Production state after it (0007, two domain profiles) and the resulting plan:
  [WEBSITE_UPGRADE_PLAN.md](WEBSITE_UPGRADE_PLAN.md). 22 pages, 2 roots (`cortex-suite` #11,
  `operanda` #48), 129 blocks, 302 items, 725 + 1806 translations, 54 media, 9 menu
  placements, 3577 translator entries. Global `site_up` is **off** (prelaunch).
  Media files are not in the database backup.
* **Code:** Website `main` (`vps-1` 4cc31ee = Website 1.0.1, templates and settings
  unchanged) with CMS 1.1.5 and 1.2.1 (supplier wheels) and 1.3.0 (wheel of this
  branch). Its dependency pins come from `requirements.lock`. A settings overlay adds dummy secrets and local
  cache, and blocks outbound connections (CP fragments, OpenAI).
* **Chains** (every step on its own database copy):
  * `qc`: the real data;
  * `qo`: the same, but with the legacy `site_up` switched on in the copy, so that pages
    can be compared (the real site answers 503 everywhere).
* **Steps:**
  * A0: 1.1.5 on 0006, as production ran when the backup was taken;
  * A1: 1.2.1 on 0007, Website `main`;
  * migration 0006 → 0007 (1.2.1) → 0008 → 0009 (1.3.0);
  * B: 1.3.0 render;
  * R-121 and R-115: rollback renders on the same database.

  Each render covers 144 URLs: 22 pages × 6 languages, `/`, `robots.txt`, `sitemap.xml`,
  `llms.txt`, 404, the wizard API and 6 admin pages. Anonymous requests are rendered
  twice (cold, then hot); the superuser renders the admin pages.

## 1. Migration of real data

* **The `0009` result is K2 behaviour.** Both roots are public and no profile exists, so
  the root is ambiguous: no profile is created and both roots stay transitional. They
  keep the 1.2.1 values: name `Cortex Suite`, title `Cortex Suıte`,
  languages de, en, es, fr, ru, tr, x-default en, **availability off**.
* **The direct path 0006 → 0009** gives the same report as the step path.
* **`makemigrations --check`:** no changes.
* **Reports:**
  * [before](qualification/report-before-0008.txt) — schema 0008, data untouched; the
    report needs the 1.3.0 models;
  * [after](qualification/report-after-0009.txt) and its
    [JSON](qualification/report-after-0009.json). They are identical, because 0009
    changes no data here.

**Page metadata, open copy, A1 → B:**

* **Unchanged:** all 126 page responses keep status 200 and an identical `<body>`;
  canonical, og:url, hreflang and favicon are unchanged.
* **8 pages with hand-written legacy SEO** (#11–#17, #48 × 6 languages = 48 URLs) get
  the automatic title and og:title. Details: [metadata-diff](qualification/metadata-diff-open-copy.json).
* **Description and og:description, 120 URLs:**
  * pages that had a legacy description now get the first visible text of the page,
    in the page's language (1.2.1 showed the English legacy text on every language);
  * 13 pages that had **no** description now have one (Trust Center, legal pages);
  * the Operanda root has no blocks, so its description is empty.

| Conflict | Effect | Needed (OWNER) |
|---|---|---|
| C1 Operanda root without a profile | uses the global legacy values: title `Cortex Suıte` instead of `Operanda — Work Management, BPM & Kanban for SMEs`, empty description | before launch, create its profile in Sites (name, title, description, its own domain if planned) |
| C2 legacy title `Cortex Suıte` (Turkish dotless ı) | already the title and navbar text in production; now also the suffix of every page title | correct it in the Cortex Suite profile |
| C3 K1: 8 pages lose their hand-written SEO titles and descriptions | the values stay in the database and appear in the report | accepted by K1; the root's legacy description becomes the site default when the profile is created (migration or Sites prefill) |
| C4 legacy `og_image` of pages #11 and #48 | not rendered in 1.3.0; Website `base.html` never emitted og:image anyway | set the profile's Open Graph image and see W1 |
| C5 KVKK, DPA and similar pages | the automatic description is their table of contents (the first text) | none required; an editor can make the first text a summary |
| P1 (pre-existing in 1.1.5 and 1.2.1) | cached pages have canonical/og:url `http://localhost/…`: no `canonical_host`, no `CMS_LEGACY_HOST` | set `canonical_host` in the profile at launch (fixes it in 1.3.0) |

## 2. Website compatibility

**Consumer templates:**

* Only `cortex_site/templates/website/base.html` and `layout/standard.html` read CMS
  values. The blocks and includes do not.
* `base.html` reads `page.seo_title`, `page.meta_description`, `page.og_title` and
  `page.og_description`. The render-only page copy carries the generated values. B shows
  them on every page: title, description, og:title, og:description.
* `seo.canonical_url` and `seo.current_absolute_url` come from page_meta.
* `public_branding` and `site_title` come from the site.

**Website's own qualification fixture** (`tools/website/qualification_fixture.py`, phases
seed, smoke and menu): PASS on 1.2.1 and on 1.3.0. Hot hit 11 SQL on both;
cookie bypass 25 SQL on both.

**Changes needed in Website** (listed, not implemented):

* **W1** `base.html`: emit `og:site_name`, `og:locale` and `og:image` from `page_meta`.
  Without it, the profile's Open Graph image and site name do not reach Website pages.
* **W2** `base.html`: read `page_meta.*` directly instead of the compatibility attributes
  of `page`. Optional: the compatibility path works and is covered by a CMS test.
* **W3** Launch documentation (`docs/DEPLOYMENT.md`: "`SiteConfiguration.site_up` is
  the maintenance flag"; `docs/WEBSITE.md`):
  * availability, the maintenance message and the domain move to Sites;
  * create the two profiles (Cortex Suite prefilled from the legacy values, Operanda),
    fix C2, set `canonical_host` (P1).
* **W4** `tools/website/import_cms_to_website.py`: its smoke switches the global `site_up`
  and writes `branding.public_website.title`. For sites with a profile, it must use the
  profile instead.
* **W5** `qualification_fixture.py`: passes unchanged on a fresh database (no profile);
  extend it with a profile and page_meta assertions.
* **W6** Pin `cms==1.3.0` (supplier wheel, lock) after the release.

## 3. Data integrity

Table snapshots: row count and md5 of all rows in text form, per table and column set
([snapshots/](qualification/snapshots/)).

**Identical from 0006 to 0009:**

* `cms_webpage`: ids, `_path`, `_depth`, `parent`, `priority`, `slug`, `published`,
  `visibility`, legacy SEO;
* blocks, items and both i18n tables;
* `cms_mediafile`;
* menus (`cms_webpageplacement`);
* ACL (`cms_webpage_allowed_groups`, auth groups and users);
* translator tables;
* `cms_siteconfiguration`, including `site_up = false`;
* `django_admin_log`, sessions and the Website tables.

**Changed — expected only:**

* `cms_siteprofile` created (0 rows);
* 4 permissions and 1 content type for `siteprofile`;
* `django_migrations`.

After the renders, only `auth_user.last_login` and `django_session` change; they come
from the harness login.

## 4. Rollback without reverse migration (same database)

| Comparison | Anonymous (144 URLs) | Admin |
|---|---|---|
| R-121 vs A1, real and open copy | 144/144 byte-identical | 6/6 200; 4 identical after normalizing the per-process CSRF token and the hash-seeded order of Unfold CSS classes; 2 page editors differ only in time-stamped signed snapshot tokens |
| R-115 vs A0, real and open copy | 144/144 byte-identical | the same; 1.1.5 shows no SiteProfile admin, as before |
| B (1.3.0, real data, closed) vs A1 | statuses identical (137 × 503, robots/sitemap 503 as before); maintenance `<head>` and `<body>` identical | — |

**Rollback after editing in 1.3.0** (the UI stand database: a new site created and the
Cortex Suite profile created through Sites):

* 1.2.1 serves it with the same statuses (the site stays closed, 503);
* the admin answers 200;
* `manage.py check` passes; `migrate --check` does not ask for migrations (0008/0009 are
  unknown to 1.2.1 and ignored).

## 5. Visual acceptance (Website templates, real data, Chromium 1440×1000)

| Screenshot | Content |
|---|---|
| [01-overview](qualification/screenshots/01-overview.png) | navigation Overview, Sites, Pages …; sites to complete |
| [02-sites-transitional](qualification/screenshots/02-sites-transitional.png) | Sites: both real roots listed as transitional |
| [03-site-add](qualification/screenshots/03-site-add.png) | new site (new root + profile in one step); saved: title/brand filled from the site name |
| [04-site-transition-prefilled](qualification/screenshots/04-site-transition-prefilled.png) | Cortex Suite profile prefilled with the current values, availability off |
| [05](qualification/screenshots/05-profile-general.png) · [06](qualification/screenshots/06-profile-appearance.png) · [07](qualification/screenshots/07-profile-seo.png) · [08](qualification/screenshots/08-profile-open-graph.png) | the four tabs General / Appearance / SEO / Open Graph |
| [09-sites-after](qualification/screenshots/09-sites-after.png) | two profiles; Operanda still transitional |
| [10-settings](qualification/screenshots/10-settings.png) · [11-appearance](qualification/screenshots/11-appearance.png) | Settings = system only; Appearance = administration only |
| [12-root-editor](qualification/screenshots/12-root-editor.png) · [13-child-editor](qualification/screenshots/13-child-editor.png) | root: Content/Access/Site Profile/Advanced; child: Content/Access/Advanced; 0 SEO/OG fields |
| [14-public-closed](qualification/screenshots/14-public-closed.png) | visitor after the transition: still the maintenance page (503) |

Browser log ([browser-results.json](qualification/browser-results.json)): no page error.
The only console errors are 404s for the two admin-interface media files (logo, favicon),
which are not part of the database backup.

## 6. Regression tests

**No test was removed. The number grew: 149 → 161 test ids.**

| Run | v1.2.1 | 1.3.0 |
|---|---|---|
| SQLite, plain admin | 120 passed, 29 skipped | 129 passed, 32 skipped |
| SQLite, editor settings | 149 passed | 161 passed |
| PostgreSQL 17.4, both settings | — | same counts as SQLite |

The skipped tests are editor-only tests in the plain-admin run, which is how the suite
was designed. Three of the new tests need the editor; that is the whole growth of the
skip count. No assertion is ever lost to a skip.

**Test ids compared with v1.2.1:** 3 replaced, 15 added, 0 removed.

**Replaced** (they pinned behaviour that OWNER decisions K1–K6 remove):

* `test_appearance_does_not_overwrite_settings_or_metadata` →
  `test_appearance_edits_only_administration_and_keeps_metadata`.
  * Still covered: injected public fields are ignored; host metadata kept; SEO metadata
    kept; admin log entry written.
  * The log-entry assertion was lost with the old Settings test; it has been restored here.
* `test_settings_preserve_host_keys_and_require_availability_confirmation` →
  `test_settings_do_not_edit_public_site_properties` +
  `test_advanced_json_cannot_edit_legacy_public_values`.
  * Host keys preserved: covered.
  * Availability confirmation: moved to the profile form
    (`test_profile_form_requires_complete_values_and_confirmation`).
* `test_unbound_theme_and_global_rollback` →
  `test_unbound_profile_is_independent_of_global_singleton`.
  * Still covered: rolled-back global save keeps the revision; unbound profile renders;
    domain site unaffected. Plus the new independence from the global singleton.

**Unchanged names, adjusted bodies:**

* `test_multisite.py`: fixtures with complete profiles; the immutable-config assertion is
  on an existing key; the explicit empty logo/favicon is tested without the removed
  inherit mode; singleton queries go from 1 to 0 (stricter).
* `test_malformed_existing_metadata_is_not_silently_erased`: same invariant; Settings no
  longer has a form error to return.

## Defects found and fixed during qualification

1. **Maintenance page and page metadata.**
   * On a closed site, the 503 page for `/de/…` carried canonical and og:url `/en/…`:
     page metadata was built for the page under the request language, which is `en` on
     a maintenance response.
   * Fix: maintenance responses get no page metadata (as in 1.2.1).
   * Regression assertion in `test_two_sites_are_independent_and_pages_get_own_metadata`;
     it fails without the fix.
2. **Sites prefill and the root description.**
   * The Sites form for a transitional root did not prefill the root's legacy
     description, while migration 0009 does.
   * Fix: the prefill now matches 0009.
   * Assertion in `test_sites_navigation_order_and_transitional_roots_are_listed`; it
     fails without the fix.

Not a CMS defect: on Windows, `cms_site_profiles_report` redirected to a file needs
`PYTHONIOENCODING=utf-8` (cp1251 console and the dotless ı in the data); Linux production
uses UTF-8.

## Open (outside this task)

* Website changes W1–W6 and the OWNER data decisions C1–C3 and P1.
* JSON-LD (K7) is a separate task.
* The staging/production qualification of the Website upgrade path is part of the
  Website task.

## OWNER decisions (2026-12-17)

| Item | Decision |
|---|---|
| C1 Operanda | Not a CMS defect. Its own profile is created after the Website upgrade. |
| C2 `Cortex Suıte` | Ignored here; OWNER corrects the title. |
| P1 canonical | Fixed when the domain profiles are configured. Does not block the CMS release. |
| W1–W6 | A separate Website upgrade task: [WEBSITE_UPGRADE_PLAN.md](WEBSITE_UPGRADE_PLAN.md). |
| JSON-LD (K7) | A separate task, outside 1.3.0. |

Release of CMS 1.3.0 approved. STOP stays in force for paid GitHub Actions, Website
changes, deployment on TR-1, activation of domain profiles and the Profpark migration.
