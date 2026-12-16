"""Explicit, repeatable creation of neutral sample content in an empty project."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, SiteConfiguration, SiteProfile, WebPage, WebPagePlacement
from cms.models.blockitem import render_block_item_markdown


class Command(BaseCommand):
    help = "Create Fieldnotes sample pages once in an empty database."

    def handle(self, *args, **options):
        if WebPage.objects.exists():
            self.stdout.write("Pages already exist; sample content was not changed.")
            return
        with transaction.atomic():
            config = SiteConfiguration.get_solo()
            if config.site_name and config.site_name != "Fieldnotes":
                raise CommandError("Existing site configuration belongs to another site.")
            config.site_name, config.languages, config.site_up = "Fieldnotes", "en, ru, tr", True
            config.save()
            home = WebPage.objects.create(title="Fieldnotes", slug="", published=True)
            # CMS 1.3: the site's public values live in its own profile (no domain binding).
            SiteProfile.objects.create(root=home, site_name="Fieldnotes", title="Fieldnotes", brand_name="Fieldnotes",
                                       languages="en,ru,tr", x_default_language="en", site_up=True,
                                       default_description="A small demonstration of a website managed with CMS.")
            about = WebPage.objects.create(title="About", slug="about", parent=home, published=True)
            contact = WebPage.objects.create(title="Contact", slug="contact", parent=home, published=True)
            for index, page in enumerate((home, about, contact)):
                WebPagePlacement.objects.create(page=page, area="nav", order=index, label=page.title)
            hero = PageBlock.objects.create(page=home, template="hero.html", title="Ideas worth keeping", subtitle="A small place for notes and stories.", data={})
            cards = PageBlock.objects.create(page=home, template="cards.html", title="Explore", data={})
            item = BlockItem.objects.create(block=cards, title="A simple beginning", text="Create pages, arrange blocks, and share your work.")
            about_block = PageBlock.objects.create(page=about, template="hero-small.html", title="About Fieldnotes", text="A small demonstration of a website managed with CMS.", data={})
            contact_block = PageBlock.objects.create(page=contact, template="hero-small.html", title="Get in touch", text="Add your contact details here.", data={})
            for lang, title, subtitle, card, item_title, item_text in (
                ("ru", "Идеи, которые стоит сохранить", "Небольшое место для заметок и историй.", "Посмотреть", "Простое начало", "Создавайте страницы, расставляйте блоки и делитесь своей работой."),
                ("tr", "Saklamaya değer fikirler", "Notlar ve hikâyeler için küçük bir alan.", "Keşfet", "Basit bir başlangıç", "Sayfalar oluşturun, blokları düzenleyin ve çalışmalarınızı paylaşın."),
            ):
                PageBlockI18n.objects.create(block=hero, lang=lang, title=title, subtitle=subtitle, data_json={})
                PageBlockI18n.objects.create(block=cards, lang=lang, title=card, data_json={})
                BlockItemI18n.objects.create(item=item, lang=lang, title=item_title, text=item_text, text_html=render_block_item_markdown(item_text))
                translations = {
                    "ru": (("О Fieldnotes", "Небольшой пример сайта под управлением CMS."), ("Свяжитесь с нами", "Добавьте здесь свои контактные данные.")),
                    "tr": (("Fieldnotes hakkında", "CMS ile yönetilen küçük bir web sitesi örneği."), ("İletişime geçin", "İletişim bilgilerinizi buraya ekleyin.")),
                }[lang]
                for block, (translated_title, translated_text) in zip((about_block, contact_block), translations):
                    PageBlockI18n.objects.create(block=block, lang=lang, title=translated_title, text=translated_text, data_json={})
        self.stdout.write(self.style.SUCCESS("Fieldnotes sample created. Create an administrator with createsuperuser."))
