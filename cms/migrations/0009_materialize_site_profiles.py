"""Materialize CMS 1.2.1 inherited site values into own SiteProfile values (#5).

* Every existing profile gets the concrete values 1.2.1 rendered for it
  (cms.services.legacy_site.materialize, frozen 1.2.1 semantics).
* A legacy installation without profiles gets one profile only when its public
  root is unambiguous: no profiles at all and exactly one root outside
  ``CMS_PRIVATE_ROOTS``. Otherwise roots keep the transitional fallback until an
  administrator creates their profiles in Sites.
* ``canonical_host`` is never set (no domain routing is activated) and
  availability is copied, never opened.
* Nothing is deleted: singleton fields/metadata and page SEO columns remain.
* A root's legacy ``meta_description`` becomes the site default description
  only if the site has none.

Reverse is a no-op: materialized values are valid 1.2.1 overrides.
"""
from django.conf import settings
from django.db import migrations


def _admin_theme_title(apps):
    def resolve():
        try:
            theme_model = apps.get_model("admin_interface", "Theme")
        except LookupError:
            return None
        try:
            theme = theme_model.objects.filter(active=True).first()
        except Exception:
            return None
        if not theme:
            return None
        return (theme.title or "").strip() or (theme.name or "").strip() or None
    return resolve


def materialize_profiles(apps, schema_editor):
    from cms.services import legacy_site
    from cms.themes import BootswatchThemeCatalog

    SiteConfiguration = apps.get_model("cms", "SiteConfiguration")
    SiteProfile = apps.get_model("cms", "SiteProfile")
    WebPage = apps.get_model("cms", "WebPage")
    config = SiteConfiguration.objects.filter(pk=1).first()
    options = {
        "allowed_themes": BootswatchThemeCatalog.get_theme_slugs(),
        "default_site_title": str(getattr(settings, "CMS_DEFAULT_SITE_TITLE", "Site")),
        "default_brand_name": str(getattr(settings, "CMS_DEFAULT_BRAND_NAME", "Site")),
        "admin_theme_title": _admin_theme_title(apps),
    }
    global_values = legacy_site.global_values(config)
    private = {str(slug).strip().lower() for slug in getattr(settings, "CMS_PRIVATE_ROOTS", ()) if str(slug).strip()}

    profiles = list(SiteProfile.objects.all())
    if not profiles and config is not None:
        roots = list(WebPage.objects.filter(parent__isnull=True).order_by("pk"))
        public = [root for root in roots if (root.slug or "").lower() not in private]
        if len(public) == 1:
            profiles = [SiteProfile(root=public[0], canonical_host=None)]
            adopted = True
        else:
            adopted = False
    else:
        adopted = False

    for profile in profiles:
        source = None if adopted else legacy_site.profile_values(profile)
        values = legacy_site.materialize(global_values, source, **options)
        for name, value in values.items():
            setattr(profile, name, value)
        if not profile.default_description:
            root = WebPage.objects.filter(pk=profile.root_id).only("meta_description").first()
            profile.default_description = ((root.meta_description if root else "") or "").strip()
        # Historical models bypass SiteProfile.save()/full_clean(): values are copied as rendered.
        profile.save()


class Migration(migrations.Migration):

    dependencies = [
        ("cms", "0008_siteprofile_own_values"),
    ]

    operations = [
        migrations.RunPython(materialize_profiles, migrations.RunPython.noop),
    ]
