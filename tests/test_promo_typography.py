from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "cms/templates/website/blocks/promo.html"


def test_promo_subtitle_uses_adaptive_bootstrap_scale():
    html = TEMPLATE.read_text(encoding="utf-8")
    line = next(l for l in html.splitlines() if "promo-subtitle" in l)
    assert "fs-2" in line and "lh-sm" in line
    assert "display-6" not in line
