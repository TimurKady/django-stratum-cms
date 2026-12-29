"""Contracts for the built-in Horizontal Card, without browser or database services."""
import os
import re
from types import SimpleNamespace

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from cms.models import PageBlock
from cms.services.block_templates import sample_values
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

    def test_title_in_header_and_icon_in_body(self):
        html = render(title="Title<br>two", text="**formatted**", icon="bi bi-phone")
        self.assertLess(html.index("card-header"), html.index("Title<br>two"))
        self.assertLess(html.index("Title<br>two"), html.index("card-body"))
        self.assertLess(html.index("card-body"), html.index("bi bi-phone"))
        self.assertLess(html.index("bi bi-phone"), html.index("formatted"))
        self.assertIn('class="card-body p-4 d-flex align-items-start gap-3"', html)
        self.assertIn("justify-content-center align-items-start flex-shrink-0", html)
        self.assertIn('class="flex-grow-1 text-start text-break"', html)
        self.assertIn("<strong>formatted</strong>", html)
        self.assertNotIn("card-footer", html)
        self.assertNotIn("card-header", render(text="Body only"))
        self.assertNotIn("<h2", render(text="Body only"))

    def test_svg_icon_is_inline_sized_and_cleaned(self):
        svg = ('<svg viewBox="0 0 16 16" width="400" onload="alert(1)"><style>body{display:none}</style>'
               '<script>alert(2)</script><path d="M0 0h16v16z" fill="currentColor"/></svg>')
        html = render(icon=svg, image=IMG)
        for expected in ('width="1em"', 'height="1em"', 'aria-hidden="true"', 'viewBox="0 0 16 16"', "<path",
                         "card-body", "col-md-4"):
            self.assertIn(expected, html)
        for unsafe in ("onload", "alert", "<script", "<style", "display:none", "<?xml", "<i "):
            self.assertNotIn(unsafe, html)
        self.assertNotIn("<svg", render(icon="<svg><path"))
        self.assertIn('class="&quot;&gt;x"', render(icon='">x'))

    def test_image_covers_its_column_and_takes_the_title_as_alt(self):
        html = render(title='A <span>"quoted"</span> title', text="Body", image=IMG)
        self.assertIn('src="/media/' + IMG + '"', html)
        self.assertIn('alt="A &quot;quoted&quot; title"', html)
        self.assertIn("object-fit-cover", html)
        self.assertIn("col-12 col-md-4 position-relative", html)
        self.assertLess(html.index("<img"), html.index("card-body"))
        self.assertIn('alt=""', render(text="Body", image=IMG))
        alone = render(title="Title", image=IMG)
        self.assertNotIn("col-md-4", alone)
        self.assertNotIn("card-body", alone)
        self.assertNotIn("<img", render(title="Title", text="Body"))

    def test_subtitle_and_two_links_form_the_footer(self):
        html = render(title="Title", subtitle="Note", text="Body",
                      button1_text="Docs", button1_link="guide/", button1_icon="bi bi-book",
                      button2_text="More", button2_link="https://example.org/")
        footer = html[html.index("card-footer"):]
        self.assertLess(html.index("card-body"), html.index("card-footer"))
        self.assertIn("Note", footer)
        self.assertIn("ms-auto", footer)
        self.assertIn('<a href="/en/guide/">', footer)
        self.assertIn('<a href="https://example.org/">', footer)
        self.assertIn("bi bi-book", footer)
        self.assertNotIn("btn", footer)
        styled = render(button1_text="Docs", button1_link="#a", button1_style="btn-primary")
        self.assertIn('class="btn btn-sm btn-primary"', styled)

    def test_incomplete_links_do_not_create_footer(self):
        self.assertNotIn("card-footer", render(button1_text="Missing URL", button2_link="/missing-label"))
        self.assertNotIn("<a ", render(subtitle="Note", button1_text="Missing URL"))
        self.assertIn("card-footer", render(button2_text="Second", button2_link="#second"))

    def test_styles_and_surface_marker(self):
        html = render(title="Title", section_style="bg-body-tertiary", content_style="text-bg-dark")
        self.assertIn('class="py-5 bg-body-tertiary"', html)
        self.assertIn('class="card cms-surface overflow-hidden rounded-1 text-bg-dark"', html)

    def test_no_template_specific_data_keys(self):
        for key in ("card_header_text", "card_footer_text", "image_alt_text", "image_position", "image_width"):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                PageBlock(template=KEY, data={key: "x"}).clean()
