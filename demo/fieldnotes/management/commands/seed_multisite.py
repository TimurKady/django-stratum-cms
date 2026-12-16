"""Local dual-host example. Run seed_demo first for editor/template samples."""
from django.core.management.base import BaseCommand
from cms.models import SiteProfile, WebPage, PageBlock, WebPagePlacement, Area


class Command(BaseCommand):
    help = "Create two public sample trees bound to a.cms.test and b.cms.test (local use only)."

    def handle(self, *args, **options):
        for label, light, dark, languages in (("a", "flatly", "cyborg", "en,ru"), ("b", "minty", "slate", "en,tr")):
            root = WebPage.objects.filter(parent=None, slug=f"demo-{label}").first()
            if root is None:
                root = WebPage.objects.create(slug=f"demo-{label}", title=f"Site {label.upper()}")
            profile, _ = SiteProfile.objects.get_or_create(root=root)
            profile.canonical_host = f"{label}.cms.test"
            name = f"Fieldnotes {label.upper()}"
            profile.site_name, profile.title, profile.brand_name = name, name, name
            profile.light_theme, profile.dark_theme = light, dark
            profile.languages, profile.x_default_language, profile.site_up = languages, "en", True
            profile.default_description = f"Independent sample site {label.upper()}."
            profile.save()
            about = WebPage.objects.filter(parent=root, slug="about").first()
            if about is None:
                about = WebPage.objects.create(parent=root, slug="about", title=f"About {label.upper()}")
            PageBlock.objects.get_or_create(page=about, template="hero.html", defaults={"title": f"Independent site {label.upper()}",
                "text": "One CMS, independent public appearance and canonical domain.", "data": {"badge_text": f"SITE {label.upper()}"}})
            WebPagePlacement.objects.get_or_create(page=about, area=Area.NAV)
            self.stdout.write(f"{profile.canonical_host}: /en/about/")
