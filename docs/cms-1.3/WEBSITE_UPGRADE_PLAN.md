# Website upgrade to CMS 1.3.0

Status: plan only, 2026-12-17. The Website repository (`vps-1`), TR-1, DNS, proxy and
production data have not been changed. Every stage below needs its own OWNER GO.
Evidence: [QUALIFICATION.md](QUALIFICATION.md) (real Website data, TR-1 backup
`website-20261216T171020Z-06a2b533`).

## Starting point

* **Production (TR-1):** Website with CMS 1.1.5, database at `cms` 0006, `site_up` off.
* **Website `main`** (`vps-1` 4cc31ee): Website 1.0.1 with CMS 1.2.1 (`node.json`,
  `pyproject.toml` `cms==1.2.1`). It passed the isolated lifecycle qualification under
  vps-1 #76; it has not been deployed.
* **CMS 1.3.0:** private release `v1.3.0`. Verify the wheel against `SHA256SUMS` and
  `SOURCE.txt` of the release before recording it in `node.json`.

Two routes, an OWNER choice:

* **A (recommended): one window, 1.1.5 → 1.3.0.** The next Website release carries CMS
  1.3.0 directly. Qualified: 0006 → 0009 gives the same result as the step path, and
  1.1.5 renders byte-identical anonymous pages after the 1.3.0 migration, so the
  existing rollback to the 1.1.5 release stays valid.
* **B: Website 1.0.1 (CMS 1.2.1) first**, as already planned in
  `docs/website/WEBSITE_1_0_1_PRODUCTION_PLAN.md`, then 1.3.0 in a second window. Two
  windows, the same end state.

## Stage 1 — consumer change (Website task, separate GO)

In `vps-1`, on a branch, under its AGENTS rules:

* **W6** Pin `cms==1.3.0`: supplier wheel in `deployment/nodes/website/suppliers/`,
  `node.json` (version, filename, hash, size, source SHA, provenance), `pyproject.toml`
  and `requirements.lock` together.
* **W1** `source/website/website/cortex_site/templates/website/base.html`: emit `og:site_name`, `og:locale` and
  `og:image` from `page_meta`. Without it, the profile's Open Graph image and site name
  never reach Website pages.
* **W2** `base.html`: read `page_meta.title`, `.description`, `.og_title`,
  `.og_description` instead of `page.seo_title` and siblings. Optional; the
  compatibility path works and is covered by a CMS test.
* **W3** Documentation: `docs/DEPLOYMENT.md` ("`SiteConfiguration.site_up` is the
  maintenance flag") and `docs/WEBSITE.md` (launch). Availability, the
  maintenance message and the domain of a site with a profile are set in **Sites**; the
  global flag applies only to roots without a profile.
* **W4** `tools/website/import_cms_to_website.py`: its smoke toggles the global `site_up`
  and writes `branding.public_website.title` (read-only in 1.3.0). For sites with a
  profile it must use the profile.
* **W5** `tools/website/qualification_fixture.py`: passes unchanged on 1.3.0; extend it
  with a site profile and `page_meta` assertions (title, description, canonical, og).

No data change in this stage: no profiles, no domains, `site_up` unchanged.

## Stage 2 — isolated Website package qualification (separate GO)

Existing trusted builder and qualification guard; no paid GitHub Actions without its
own authorization. On a copy of the current production backup with the real
PostgreSQL/Redis/worker stack:

1. `migrate` 0006 → 0009 (route A) or 0007 → 0009 (route B); `migrate --check`,
   `makemigrations --check`. Run `cms_site_profiles_report` before and after; expect
   no profile (two public roots) and both roots transitional.
2. Compare page IDs, tree, blocks, translations, media, menus, ACL and `site_up` before
   and after (expected identical, as in the CMS qualification).
3. Smoke: all languages, menus, ACL, editor and preview, maintenance (503 on every
   public page while `site_up` is off), robots/sitemap/llms, wizard, CP fragments;
   Website fixture phases seed, smoke, menu; hot-cache SQL ≤ the 1.0.1 baseline (11).
4. Page metadata: the 8 pages with hand-written SEO get automatic titles; descriptions
   become the first visible text in each language (accepted by K1).
5. Rollback rehearsal to the previous Website release without reverse migration;
   verify the same pages and admin.

## Stage 3 — production window on TR-1 (separate GO)

As in the 1.0.1 production plan: protected database, configuration and media backups;
`node-release` stage and preflight; `activate website <release> --migrate`; replace web
and worker together; acceptance checks; rollback with `node-release rollback website`
(no reverse migration). Nothing in Sites is changed in this window.

## Stage 4 — site profiles before launch (editorial, separate GO)

Done in the CMS editor (Sites), not in code:

* **Cortex Suite** (#11): create the profile from the prefill (legacy values and the
  root's description); OWNER corrects the title `Cortex Suıte` (C2); set the Open Graph
  image (C4).
* **Operanda** (#48, C1): its own profile: name, title
  `Operanda — Work Management, BPM & Kanban for SMEs`, default description (its root has
  no blocks, so pages would otherwise get an empty description).
* Availability stays off until OWNER opens the site.

## Stage 5 — domain profiles (separate GO)

`canonical_host` per profile fixes the pre-existing canonical `http://localhost/…` on
cached pages (P1). Prerequisites: decide the Operanda alias
(`operanda.cortexsuite.app` currently redirects `/` only), `ALLOWED_HOSTS`,
`CMS_LEGACY_HOST`/reserved hosts, DNS/TLS and proxy. Validate both hosts, unknown hosts,
workers, SEO, preview and cache isolation. Before any rollback below 1.3.0 with bound
domains, remove the bindings first (old code cannot enforce site boundaries).

## Out of scope

JSON-LD (K7), Profpark, Control Plane.
