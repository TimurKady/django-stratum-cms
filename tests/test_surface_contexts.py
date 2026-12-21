"""Permanent contracts of CMS 1.5.2 surface contexts (Hero, Hero - Compact, Banner).

The section carries `cms-surface`; the stylesheet re-scopes the Bootstrap tokens for the surface chosen in
Section style, so headings, subtitle, text, links, buttons and focus follow it without per-block fixes.
"""
import re
from pathlib import Path

import pytest

import cms

ROOT = Path(cms.__file__).resolve().parent
CSS = (ROOT / "static/website/css/theme.css").read_text(encoding="utf-8")
SURFACE_TEMPLATES = ["hero.html", "hero-small.html", "banner.html"]
SURFACES = ["primary", "secondary", "success", "info", "danger", "dark", "warning", "light"]


@pytest.mark.parametrize("name", SURFACE_TEMPLATES)
def test_section_carries_the_surface_marker_and_keeps_section_style(name):
    html = (ROOT / "templates/website/blocks" / name).read_text(encoding="utf-8")
    section = re.search(r"<section class=\"([^\"]*)\"", html).group(1)
    assert "cms-surface" in section and "block.data.section_style" in section


@pytest.mark.parametrize("surface", SURFACES)
def test_every_surface_family_sets_heading_text_link_and_focus_tokens(surface):
    block = re.search(r":where\(\.cms-surface\):where\(\.text-bg-%s,\.bg-%s\) \{(.*?)\n\}" % (surface, surface), CSS, re.S)
    assert block, surface
    for token in ("--cms-s-heading", "--cms-s-subtitle", "--cms-s-text", "--cms-s-link", "--cms-s-focus"):
        assert token + ":" in block.group(1)
    assert f"var(--cms-{surface}-heading" in block.group(1)  # themes may set the colour


def test_the_heading_token_follows_the_surface_instead_of_the_global_heading_colour():
    assert re.search(r"\.cms-banner-surface\) \{\s*--bs-heading-color: var\(--cms-s-heading\);", CSS)
    assert ".cms-surface :where(.hero-copy, .cms-banner-text)" in CSS


def test_surface_rules_are_independent_of_palette_site_and_block_ids():
    start = CSS.index("CMS 1.5.2 - surface contexts")
    end = CSS.index("CMS 1.4.3 (#12): saved section styles")
    section = CSS[start:end]
    assert not re.search(r"#pb-|pb-\d", section)
    # the only literals are the on-colour fallbacks of Bootstrap pairs; no theme palette values
    assert not re.search(r"#(?:006d70|062d35|e3f4f3|43d4c8)", section, re.I)


def test_individual_styling_stays_possible():
    # surface assignments are zero-specificity so a utility in Section style / Content style wins
    assert ":where(.cms-surface):where(.text-bg-primary,.bg-primary)" in CSS
    for template in SURFACE_TEMPLATES:
        html = (ROOT / "templates/website/blocks" / template).read_text(encoding="utf-8")
        assert "block.data.section_style" in html


def test_banner_content_style_is_a_surface_of_its_own_and_light_surfaces_reset_the_tokens():
    # CMS 1.5.3: Content style such as `bg-primary text-light` on the inner container (and a light one
    # inside a dark section) gets the same treatment as Section style.
    html = (ROOT / "templates/website/blocks/banner.html").read_text(encoding="utf-8")
    content = re.search(r"<div class=\"cms-banner-content([^\"]*)\"", html).group(1)
    assert "cms-surface" in content and "block.data.content_style" in content
    assert re.search(r":where\(\.bg-body, \.bg-body-secondary, \.bg-body-tertiary, \.bg-white\) \{[^}]*--cms-s-heading: var\(--cms-root-heading\)", CSS, re.S)
    # the default dark Banner surface reads its colours through the tokens, so a light Content style wins
    assert re.search(r"\.cms-banner-surface \.cms-banner-title \{\s*color: var\(--cms-s-heading", CSS)
