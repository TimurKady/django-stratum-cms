# Website 1.0.2 with CMS 1.3.0 — upgrade plan

Status (2026-12-17): **stages 0 and 1 done** (OWNER GO), LOCAL evidence in vps-1
`docs/website/CMS_1_3_0.md`; awaiting the build GO. Production state verified read-only on
TR-1 on 2026-12-16 22:46Z. Every further stage needs its own OWNER GO; build, GitHub Actions,
deployment, DNS/TLS and changes to the live profiles are STOP.

Target: **Website 1.0.2** (package `cortex-website` 1.0.2) with supplier **CMS 1.3.0**
([release v1.3.0](https://github.com/TimurKady/cms/releases/tag/v1.3.0), wheel SHA-256
`442fe0dbbfce5a7e558617e766437d00eecc99a60460a4cfd240a91468141c67`).

## Production state (TR-1, read-only, 2026-12-16 22:46Z)

| Item | Fact |
|---|---|
| Active release | `website-1.0.1-7c0369ac68bf`: Website 1.0.1, CMS 1.2.1, Django 5.2.9; activated 2026-12-16 ~17:20Z (vps-1 #76) |
| Previous release | `website-1.0.0-b499115c8c37` (CMS 1.1.5) |
| Runtime | `cortex-node-website-runtime:9ec9b9e5bbee205a`; web healthy, worker running |
| Migrations | `cms` 0001–0007, `translator` 0001 |
| Content | 22 pages, 129 blocks, 54 media rows; roots #11 `cortex-suite`, #48 `operanda` |
| Site profiles | **2, both with a domain**, created in the editor on 2026-12-16 17:34–17:47Z (after the activation) |
| Availability | global `site_up` off; profile #1 off; profile #2 inherits (off) |
| Hosts | `cortexsuite.app` → root #11, `operanda.cortexsuite.app` → root #48, both answer 503 (maintenance) with canonical `https://<host>/en/`; `localhost` public paths 404 (admin via tunnel); `www.cortexsuite.app` 400 (separate task) |
| Settings | `ALLOWED_HOSTS` localhost, 127.0.0.1, both domains, `website`; `CMS_LEGACY_HOST`, `CMS_RESERVED_HOSTS`, `CMS_PRIVATE_ROOTS` unset |
| Backups | newest Website generation `website-20261216T171020Z-06a2b533` (pre-upgrade, schema 0006, no profiles); newest media archive 2026-12-10. **No backup contains the profiles.** |

Profiles as stored (1.2.1 `None` = inherited):

| Field | #1 Cortex Suite | #2 Operanda |
|---|---|---|
| root / domain | #11 / `cortexsuite.app` | #48 / `operanda.cortexsuite.app` |
| site name / title | inherited / `Cortex Suite` | `Operanda` / `Operanda` |
| brand name | `Cortex Suıte` (dotless ı) | inherited |
| default description | `""` | inherited |
| languages / x-default | de, en, es, fr, ru, tr / en | inherited / inherited |
| themes | b / b | minty / darkly |
| logo / favicon | own / own | own / inherited (built-in Website icon is rendered) |
| availability | off | inherited |

## What this changes against the CMS qualification

The CMS qualification ([QUALIFICATION.md](QUALIFICATION.md)) used the backup taken
12 minutes before the 1.0.1 activation: schema 0006, no profiles. The production path is
different and is **not yet qualified on real data**:

* migration path **0007 → 0008 → 0009**, not 0006 → 0009;
* 0009 materializes the **two existing domain profiles** (the "exactly one public root"
  rule does not apply);
* rollback target is **Website 1.0.1 / CMS 1.2.1**, not 1.1.5.

Expected 0009 result, computed with the 1.3.0 `legacy_site.materialize` on the values
read from production (no `problems`; domains and availability untouched):

| Field | #1 Cortex Suite | #2 Operanda |
|---|---|---|
| site name | `Cortex Suite` (was inherited) | `Operanda` |
| title | `Cortex Suite` | `Operanda` |
| brand name | `Cortex Suıte` | `Cortex Suite` (was inherited) |
| default description | root #11 description (was `""`) | root #48 description (was inherited) |
| languages / x-default | de,en,es,fr,ru,tr / en | de,en,es,fr,ru,tr / en (were inherited) |
| availability | off | off (was inherited) |
| favicon | own | built-in (same as rendered today) |
| maintenance message | `""` | `""` |

Consequences for the earlier open items:

* **C1 Operanda:** resolved by data. The profile exists with its own name, title, logo,
  themes and domain; after 0009 its default description is the root #48 description.
* **C2:** the typo is now in the **brand name** of profile #1 (structured data), not in
  the title. OWNER corrects it in Sites.
* **P1:** already resolved in production by `canonical_host` on both profiles.
* **Stage "domain profiles" of the previous plan:** already done in production by OWNER.

Rollback after the upgrade: `node-release rollback website` returns to
`website-1.0.1-7c0369ac68bf` (CMS 1.2.1), which supports domain profiles; materialized
values are valid 1.2.1 overrides, no reverse migration. **Never roll back further to
`b499…` (CMS 1.1.5)** while domains are bound: 1.1.5 cannot enforce site boundaries.

## Stage 0 — fresh protected backup (TR-1 write) — DONE 2026-12-17

Generation `website-20261217T082907Z-f8a34386` (`--protect pre-cms-1.3-website-1.0.2`) and
media archive `website-media-20261217T082914Z.tar.age`; restored locally (both profiles present).


`node-release backup website --protect pre-cms-1.3` and a current media archive. Verify
checksums and decryptability off-host as for #76. This backup is the qualification input
and the restore point; it is the first one that contains the two profiles.

## Stage 1 — Website 1.0.2 consumer change (vps-1) — DONE 2026-12-17

Directly on `main` of `vps-1` (its AGENTS rule for Cortex 1.x: no branches). Real-data
0007 → 0009, rollback to 1.0.1, fixture lifecycle and CSRF on both domains PASS locally.

* **W6** Version `cortex-website` 1.0.2; pin `cms==1.3.0`: supplier wheel in
  `deployment/nodes/website/suppliers/`, `node.json` (version, filename, hash, size,
  source SHA `1747038d605dbf69e27fd32e36a6e3e1975cad28`, provenance), `pyproject.toml`
  and `requirements.lock` together. Verify the wheel against the release `SHA256SUMS`
  and `SOURCE.txt`.
* **W1** `source/website/website/cortex_site/templates/website/base.html`: emit
  `og:site_name`, `og:locale` and `og:image` from `page_meta`. Without it, the profile's
  Open Graph image and site name never reach Website pages.
* **W2** `base.html`: read `page_meta.title`, `.description`, `.og_title`,
  `.og_description` instead of `page.seo_title` and siblings. Optional; the
  compatibility path works and is covered by a CMS test.
* **W3** `docs/DEPLOYMENT.md` ("`SiteConfiguration.site_up` is the maintenance flag") and
  `docs/WEBSITE.md`: both roots have profiles, so availability, the maintenance message
  and the domain are per site in **Sites**; the global flag no longer opens either site.
* **W4** `tools/website/import_cms_to_website.py`: its smoke toggles the global `site_up`
  and writes `branding.public_website.title` (read-only in 1.3.0); it must use the
  profiles.
* **W5** `tools/website/qualification_fixture.py`: add two domain profiles and assert
  per-host `page_meta` (title, description, canonical, og) and per-site maintenance.

## Stage 2 — build (STOP now; separate GO)

Trusted builder (VPS-2), `trusted_build.sh --nodes website`, runtime input unchanged
unless the lock changes it. No GitHub Actions without their own authorization.

## Stage 3 — isolated qualification on the Stage 0 backup (separate GO)

Disposable stand with the real PostgreSQL/Redis/worker stack and the Website settings
(both domains in `ALLOWED_HOSTS`):

1. Baseline with 1.0.1: renders for both hosts (all pages × 6 languages, maintenance
   on and, on a copy, sites opened), admin; record the profile rows and the page SEO
   columns directly (`cms_site_profiles_report` does not exist in 1.2.1).
2. Install 1.0.2, `migrate` 0007 → 0009, `migrate --check`; run
   `cms_site_profiles_report` and compare the profiles with the expected table above.
3. Integrity: page IDs, tree, blocks, translations, media, menus, ACL, profiles'
   domains and availability unchanged except the materialized fields.
4. Per host: status codes and bodies identical to the baseline; metadata changes only
   as accepted by K1 (automatic titles, localized descriptions); canonical stays
   `https://<host>/…`; maintenance 503 on both hosts with no page metadata.
5. Website fixture (seed, smoke, menu), hot-cache SQL ≤ 1.0.1 (11), worker/beat task.
6. Rollback to 1.0.1 on the same database without reverse migration: same renders as
   the baseline, admin works, profiles keep working.

## Stage 4 — production window on TR-1 (separate GO)

Per the 1.0.1 production plan: re-verify the active pointer, Stage 0 backup and service
state; transfer and verify the archive; `stage`, `preflight` (expects 0008, 0009);
`activate website <1.0.2 release> --migrate`; replace web and worker together.
Acceptance: both hosts, maintenance, admin via tunnel (Sites, both profiles, page
editor), worker. Compare profile rows with the expected table. Rollback:
`node-release rollback website` to 1.0.1 only.

## Stage 5 — after the upgrade (editorial, OWNER)

In Sites: correct the brand name of profile #1 (C2), set the Open Graph images, review
the default descriptions; open each site by its own availability switch when OWNER
decides.

## Observations, outside this plan

* `www.cortexsuite.app` answers 400 (not in `ALLOWED_HOSTS`): separate task.
* `CSRF_TRUSTED_ORIGINS` without `https://cortexsuite.app`: checked, not needed. The only
  public POST (Wizard) is same-origin on both domains; the Operanda entry only permits
  Operanda → apex POSTs, which no page makes.
* `operanda.cortexsuite.app/` on the public ingress redirects to `/operanda` (404 since the
  domain profile): legacy alias rule in `deployment/cp-host/nginx.conf`; domain routing task.
* JSON-LD (K7), Profpark, Control Plane: out of scope.
