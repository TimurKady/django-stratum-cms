"""Permanent contracts of the CMS 1.5.1 Text Cards template and the page_text filter.

Block title/subtitle are centred above the composition (no empty wrapper without them); Page text is
rendered through the CMS Markdown renderer with media images resolved; the item graphic is the icon,
else the image, else no container; the Block Data image is the cover background of the left card only.
"""
import os
import re
from types import SimpleNamespace

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from cms.templatetags.website_extras import page_text

IMG = "cms/media/abc/pic.png"


def render(title="", subtitle="", text="", data=None, items=()):
    its = [SimpleNamespace(**{"title": "", "subtitle": "", "text_html": "", "icon": "", "image": "", **i}) for i in items]
    block = SimpleNamespace(pk=1, title=title, subtitle=subtitle, text=text, data=data or {},
                            items=SimpleNamespace(all=lambda: its))
    return re.sub(r"\s+", " ", render_to_string("website/blocks/text_cards.html", {"block": block}))


class PageTextTests(SimpleTestCase):
    def test_markdown_and_html(self):
        out = page_text("## T\n\n**b**\n\n- a\n\n<p class='x'>h</p>")
        for part in ("<h2>T</h2>", "<strong>b</strong>", "<li>a</li>", "<p class='x'>h</p>"):
            self.assertIn(part, out)

    def test_images_resolved_in_markdown_and_html(self):
        out = page_text(f'![a]({IMG})\n\n<img src="{IMG}" alt="b"> ![e](https://e.org/x.png)')
        self.assertEqual(out.count("/media/" + IMG), 2)
        self.assertIn("https://e.org/x.png", out)

    def test_explicit_br_not_doubled(self):
        self.assertEqual(page_text("a \r\n<br>\r\n<br>\r\nb").count("<br"), 2)


class TextCardsTemplateTests(SimpleTestCase):
    def test_no_heading_wrappers_without_values(self):
        html = render(text="x")
        self.assertNotIn("<h2", html)
        self.assertNotIn("lead", html)

    def test_heading_centred_above_composition(self):
        html = render(title="T", subtitle="S", text="x")
        self.assertLess(html.index("text-center"), html.index("row g-4"))
        self.assertEqual(html.count("text-center"), 2)

    def test_item_graphics(self):
        base = {"title": "t"}
        self.assertIn('<i class="bi bi-a">', render(text="x", items=[{**base, "icon": "bi bi-a"}]))
        self.assertIn("card-media-image", render(text="x", items=[{**base, "image": IMG}]))
        both = render(text="x", items=[{**base, "icon": "bi bi-a", "image": IMG}])
        self.assertIn("bi bi-a", both)
        self.assertNotIn("card-media-image", both)
        self.assertNotIn("card-media ", render(text="x", items=[base]))
        self.assertNotIn("card-media ", render(text="x", items=[{}]))

    def test_background_only_on_left_card(self):
        html = render(text="x", data={"image": IMG}, items=[{"title": "t"}])
        self.assertEqual(html.count("background-image"), 1)
        for part in ("background-size:cover", "background-position:center", "background-repeat:no-repeat"):
            self.assertIn(part, html)
        self.assertLess(html.index("background-image"), html.index("pb-text-cards-grid gap"))
        self.assertNotIn("background-image", render(text="x"))
