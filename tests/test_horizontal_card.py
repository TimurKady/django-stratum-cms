"""Contracts for the built-in Horizontal Card, without browser or database services."""
import os
import re
from types import SimpleNamespace

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from cms.models import PageBlock
from cms.services.block_templates import sample_values, variable_reference
from cms.services.i18n_materializer import I18nMaterializer
from cms.services.template_library import BLOCK, BUILTIN_SAMPLE, DEFAULTS
from cms.templates import list_templates_in

KEY = "horizontal_card.html"
PATH = "website/blocks/" + KEY
IMG = "cms/media/abc/pic.png"


def render(title="", subtitle="", text="", **data):
    block = SimpleNamespace(pk=1, title=title, subtitle=subtitle, text=text, data=data)
    return re.sub(r"\s+", " ", render_to_string(PATH, {"block": block, "lang": "en"}))


class HorizontalCardTests(SimpleTestCase):
    def test_library_and_sample(self):
        self.assertIn(PATH, list_templates_in("website/blocks"))
        self.assertEqual(DEFAULTS[BLOCK][KEY]["name"], "Horizontal Card")
        self.assertEqual(DEFAULTS[BLOCK][KEY]["category"], "cards")
        values = sample_values(BUILTIN_SAMPLE)
        html = render(
            title=values["block"]["title"], subtitle=values["block"]["subtitle"],
            text=values["block"]["text"], **values["data"])
        self.assertIn("bi bi-stars", html)
        self.assertIn("Get started", html)

    def test_no_image_or_icon(self):
        html = render(title="Title", text="**formatted**")
        self.assertIn("card w-100", html)
        self.assertIn("<strong>formatted</strong>", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<i ", html)
        self.assertNotIn("col-md-", html)
        self.assertNotIn("card-header", html)
        self.assertNotIn("card-footer", html)

    def test_icon_and_image_independent_and_together(self):
        image = render(title="Title", image=IMG, image_alt_text="An illustration")
        self.assertIn('src="/media/' + IMG + '"', image)
        self.assertIn('alt="An illustration"', image)
        self.assertNotIn("<i ", image)
        icon = render(title="Title", icon="bi bi-phone")
        self.assertIn("bi bi-phone", icon)
        self.assertNotIn("<img", icon)
        both = render(title="Title", image=IMG, icon="bi bi-phone")
        self.assertLess(both.index("<img"), both.index("bi bi-phone"))
        self.assertLess(both.index("bi bi-phone"), both.index("Title"))
        self.assertIn('aria-hidden="true"', both)

    def test_image_width_and_position(self):
        for width, column in (("25", "3"), ("33", "4"), ("50", "6"), ("", "4"), ("invalid", "4")):
            with self.subTest(width=width):
                html = render(image=IMG, image_width=width, image_position="right")
                self.assertIn(f"col-12 col-md-{column} order-md-last", html)
                self.assertLess(html.index("<img"), html.index("card-body"))
        self.assertNotIn("order-md-last", render(image=IMG, image_position="left"))

    def test_header_footer_and_two_actions(self):
        html = render(title="Title", card_header_text="Header", card_footer_text="Footer",
                      button1_text="Docs", button1_link="guide/", button1_icon="bi bi-book",
                      button2_text="More", button2_link="https://example.org/", button2_style="btn-primary")
        self.assertLess(html.index("card-header"), html.index("card-body"))
        self.assertLess(html.index("card-body"), html.index("card-footer"))
        self.assertIn("Footer", html)
        self.assertIn('href="/en/guide/"', html)
        self.assertIn('href="https://example.org/"', html)
        self.assertIn("btn btn-link", html)
        self.assertIn("btn btn-primary", html)
        self.assertIn("bi bi-book", html)

    def test_incomplete_actions_do_not_create_footer(self):
        self.assertNotIn("card-footer", render(button1_text="Missing URL", button2_link="/missing-label"))
        self.assertNotIn("<a ", render(card_footer_text="Footer", button1_text="Missing URL"))
        self.assertIn("card-footer", render(button2_text="Second", button2_link="#second"))
        self.assertNotIn("<h2", render(text="Body only"))

    def test_data_contract_and_translation(self):
        data = {
            "card_header_text": "Header", "card_footer_text": "Footer", "image_alt_text": "Picture",
            "image_position": "right", "image_width": "25",
        }
        PageBlock(template=KEY, data=data).clean()
        sample = sample_values({"data": data})
        self.assertEqual({key: sample["data"][key] for key in data}, data)
        materializer = I18nMaterializer()
        references = {entry["path"]: entry["translated"] for entry in variable_reference()}
        for key in data:
            expected = key.endswith("_text")
            self.assertEqual(materializer._is_translatable_data_key(key), expected)
            self.assertEqual(references["data." + key], expected)

    def test_plain_labels_are_escaped_and_styles_preserved(self):
        html = render(title="<b>Text</b>", card_header_text="<b>Header</b>",
                      card_footer_text="<b>Footer</b>", section_style="py-2", content_style="bg-light")
        self.assertIn("&lt;b&gt;Text&lt;/b&gt;", html)
        self.assertIn("&lt;b&gt;Header&lt;/b&gt;", html)
        self.assertIn("&lt;b&gt;Footer&lt;/b&gt;", html)
        self.assertIn("py-4 py-2", html)
        self.assertIn("align-self-center bg-light", html)
