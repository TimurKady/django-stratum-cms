"""CMS 1.3.1 browser acceptance (real Chromium) on the vps-2 stand: two sites, five remarks.

Run inside mcr.microsoft.com/playwright/python with --network host; writes /out/results.json
and screenshots. Stand-only credentials.
"""
import json
import re
import struct
import sys
import zlib

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18131"
PORT = 18131
OUT = "/out"
results = []


def check(name, condition, detail=""):
    results.append({"check": name, "pass": bool(condition), "detail": str(detail)[:500]})
    print("PASS" if condition else "FAIL", name, str(detail)[:200], flush=True)


def png(width, height, rgb):
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def svg_logo(label, color):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 48" onload="alert(1)">'
            f'<script>alert("x")</script><rect width="160" height="48" rx="10" fill="{color}"/>'
            f'<text x="80" y="31" font-family="sans-serif" font-size="20" text-anchor="middle" fill="#fff" onclick="alert(2)">Site {label} logo</text></svg>').encode()


ICON = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="#e8590c"/></svg>'
HOSTILE = (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="96" height="64">'
           b'<script>fetch("https://evil.test")</script><foreignObject><iframe xmlns="http://www.w3.org/1999/xhtml" src="https://evil.test"/></foreignObject>'
           b'<a xlink:href="javascript:alert(1)"><rect width="96" height="64" fill="#2b8a3e"/></a>'
           b'<image href="https://evil.test/pixel.png" width="1" height="1"/></svg>')
CLEAN = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 80"><polygon points="60,5 115,75 5,75" fill="#5f3dc4"/></svg>'


def file(name, mime, data):
    return {"name": name, "mimeType": mime, "buffer": data}


def natural_width(page, selector):
    return page.eval_on_selector(selector, "img => img.complete ? img.naturalWidth : -1")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(args=[f"--host-resolver-rules=MAP a.cms.test 127.0.0.1, MAP b.cms.test 127.0.0.1"])
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"{BASE}/admin/login/")
        page.fill("input[name=username]", "acceptance")
        page.fill("input[name=password]", "acceptance-stand-only")
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")

        # 1. Site Profile images, on both sites ------------------------------------------
        page.goto(f"{BASE}/admin/cms/siteprofile/")
        profiles = {}
        for label in ("A", "B"):
            href = page.get_by_role("link", name=f"Fieldnotes {label}", exact=True).first.get_attribute("href")
            profiles[label] = BASE + href
        for label, color, favicon in (("A", "#1f6feb", file("favicon-a.svg", "image/svg+xml", ICON)),
                                      ("B", "#c2255c", file("favicon-b.png", "image/png", png(32, 32, (194, 37, 92))))):
            url = profiles[label]
            page.goto(url)
            page.set_input_files("input[name=logo_upload]", file(f"logo-{label.lower()}.svg", "image/svg+xml", svg_logo(label, color)))
            page.set_input_files("input[name=favicon_upload]", favicon)
            page.set_input_files("input[name=og_image_upload]", file(f"share-{label.lower()}.png", "image/png", png(1200, 630, (30, 60, 90))))
            page.click("button[name=_continue]")
            page.wait_for_load_state("networkidle")
            check(f"profile {label}: saved with three new images", "was changed successfully" in page.content(), page.url)
            sources = {}
            for field, name in (("logo", f"logo-{label.lower()}.svg"), ("favicon", favicon["name"]), ("og_image", f"share-{label.lower()}.png")):
                figure = f"figure[data-current-image={field}]"
                shown = page.locator(f"{figure} [data-current-image-name]").inner_text() if page.locator(figure).count() else ""
                sources[field] = page.get_attribute(f"{figure} img", "src") if shown else None
                width = natural_width(page, f"{figure} img") if shown else -1
                check(f"profile {label}: {field} shows thumbnail and file name after reopen", shown == name and width > 0, f"{shown} width={width}")
                opened = page.locator(f"{figure} a", has_text="Open image")
                response = page.request.get(BASE + opened.get_attribute("href")) if opened.count() else None
                kind = response.headers.get("content-type", "") if response else ""
                body = response.body() if response else b""
                expected = "image/svg+xml" if name.endswith(".svg") else "image/png"
                check(f"profile {label}: {field} opens with {expected}", response and response.status == 200 and kind.startswith(expected)
                      and b"<script" not in body and b"onload" not in body, kind)
            page.click("a[x-on\\:click*=\"'appearance'\"]")
            page.locator("figure[data-current-image=logo]").scroll_into_view_if_needed()
            page.screenshot(path=f"{OUT}/profile-{label.lower()}-appearance.png", full_page=True)
            page.click("a[x-on\\:click*=\"'open-graph'\"]")
            page.screenshot(path=f"{OUT}/profile-{label.lower()}-open-graph.png", full_page=True)
            # Save again without new files: nothing changes.
            page.click("button[name=_continue]")
            page.wait_for_load_state("networkidle")
            again = {field: page.get_attribute(f"figure[data-current-image={field}] img", "src") for field in sources}
            check(f"profile {label}: save without new files keeps all images", again == sources, again)
            # Open Graph stays raster.
            page.set_input_files("input[name=og_image_upload]", file("share.svg", "image/svg+xml", ICON))
            page.click("button[name=_continue]")
            page.wait_for_load_state("networkidle")
            check(f"profile {label}: SVG refused for Open Graph", "SVG is not supported here" in page.content())
            page.goto(url)
            # Public site uses the vector logo and favicon.
            public = page.context.new_page()
            public.goto(f"http://{label.lower()}.cms.test:{PORT}/en/about/")
            icon = public.locator("link[rel=icon]").first
            logo_ok = public.eval_on_selector("nav img", "img => img.complete && img.naturalWidth > 0 && img.src") if public.locator("nav img").count() else False
            check(f"public {label}: logo image rendered", bool(logo_ok) and logo_ok.endswith(f"logo-{label.lower()}.svg"), logo_ok)
            check(f"public {label}: favicon link", icon.get_attribute("href", timeout=2000) == sources["favicon"] and
                  (icon.get_attribute("type") == "image/svg+xml") == (label == "A"), f"{icon.get_attribute('href')} {icon.get_attribute('type')}")
            public.screenshot(path=f"{OUT}/public-{label.lower()}.png")
            public.close()

        # 2./3. Blocks: filters and live search -------------------------------------------
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "/admin/cms/pageblock/?" in request.url else None)
        page.goto(f"{BASE}/admin/cms/pageblock/?site=&page=&q=")
        page.evaluate("window.__cmsMarker = 'same-document'")
        headers = page.locator("#result_list thead").inner_text()
        check("blocks: column header Block title", "Block title" in headers and "Page title" not in headers, headers.replace("\n", " | "))
        site_options = page.locator("select[data-cms-block-filter=site] option").all_inner_texts()
        check("blocks: Site filter lists the sites", {"Fieldnotes A", "Fieldnotes B"} <= set(site_options), site_options)
        roots = {"A": None, "B": None}
        for option in page.locator("select[data-cms-block-filter=site] option").all():
            text = option.inner_text().strip()
            if text in ("Fieldnotes A", "Fieldnotes B"):
                roots[text[-1]] = option.get_attribute("value")

        def rows():
            return [(row.locator("th, td.field-block_title").first.inner_text().strip(), row.locator("td.field-page").inner_text().strip())
                    for row in page.locator("#result_list tbody tr").all()]

        def choose(name, value):
            page.select_option(f"select[data-cms-block-filter={name}]", value)
            page.wait_for_function(f"new URLSearchParams(location.search).get('{name}') === '{value}' && !document.querySelector('#changelist-form[aria-busy]')")
            page.wait_for_load_state("networkidle")

        choose("site", roots["A"])
        page_options = page.locator("select[data-cms-block-filter=page] option").all_inner_texts()
        check("blocks: Page list limited to site A tree with its root", page_options[:1] == ["All pages"] and "Site A" in page_options
              and not any("B" == option.strip()[-1:] for option in page_options[1:]), page_options)
        listed = rows()
        a_pages = {option.replace("—", "").strip() for option in page_options[1:]}
        check("blocks: site A filter (server side, same document)", listed and all(page_name in a_pages for _, page_name in listed)
              and page.evaluate("window.__cmsMarker") == "same-document", listed)
        page.screenshot(path=f"{OUT}/blocks-site-a.png", full_page=True)
        root_value = page.locator("select[data-cms-block-filter=page] option", has_text=re.compile(r"^Site A$")).get_attribute("value")
        choose("page", root_value)
        check("blocks: root page selectable, only its blocks", {title for title, _ in rows()} == {"AI Worker Platform", "Why now"}, rows())
        choose("site", roots["B"])
        listed = rows()
        check("blocks: site B filter resets page and paginates", page.locator("select[data-cms-block-filter=page]").input_value() == ""
              and len(listed) == 100 and all(page_name in {"Site B", "About B", "Pricing"} for _, page_name in listed), len(listed))
        pagination = page.locator("#cms-block-pagination").inner_text()
        check("blocks: result count reflects the filter", "133" in pagination, pagination.replace("\n", " "))
        page.screenshot(path=f"{OUT}/blocks-site-b.png", full_page=True)
        # Sorting by Block title, then page 2: the filter stays.
        page.locator("#result_list thead a", has_text="Block title").first.click()
        page.wait_for_load_state("networkidle")
        check("blocks: sorting keeps the site filter", f"site={roots['B']}" in page.url and "o=" in page.url, page.url)
        second = page.locator("#cms-block-pagination a", has_text=re.compile(r"^\s*2\s*$")).first
        second.click()
        page.wait_for_load_state("networkidle")
        check("blocks: pagination keeps site and sorting", f"site={roots['B']}" in page.url and "p=" in page.url and "o=" in page.url and len(rows()) == 33, page.url)
        # Live search: no Enter, no reload, 300 ms after typing, scoped to the selected site.
        page.evaluate("window.__cmsMarker = 'same-document'")
        requests.clear()
        page.locator("#searchbar").fill("")
        page.locator("#searchbar").press_sequentially("row 12", delay=60)
        page.wait_for_function("new URLSearchParams(location.search).get('q') === 'row 12' && !document.querySelector('#changelist-form[aria-busy]')")
        page.wait_for_load_state("networkidle")
        titles = sorted(title for title, _ in rows())
        check("blocks: live search updates the list in place", page.evaluate("window.__cmsMarker") == "same-document"
              # Django search: every word must match ("row" and "12").
              and titles == ["Price row 012", "Price row 112", *[f"Price row {n}" for n in range(120, 130)]], titles)
        check("blocks: search waits for the pause (debounced requests)", 1 <= len(requests) <= 2, requests)
        check("blocks: live search drops the page number and keeps site", "p=" not in page.url and f"site={roots['B']}" in page.url, page.url)
        header = page.locator("#header-inner h1").inner_text()
        check("blocks: header counter follows the live search", "12 results" in header, header)
        page.screenshot(path=f"{OUT}/blocks-live-search.png", full_page=True)
        choose("site", roots["A"])
        check("blocks: search kept when the site changes", page.locator("#searchbar").input_value() == "row 12" and rows() == [], rows())
        for term, expected in (("cards", {"Capabilities", "Details grid"}), ("Agents at work", {"AI Worker Platform"}), ("needle", {"Capabilities"})):
            page.locator("#searchbar").fill(term)
            page.wait_for_function(f"new URLSearchParams(location.search).get('q') === {json.dumps(term)} && !document.querySelector('#changelist-form[aria-busy]')")
            page.wait_for_load_state("networkidle")
            check(f"blocks: search '{term}' in site A (title/subtitle/text/template)", {title for title, _ in rows()} == expected, rows())
        # Return from the block editor keeps the filters.
        page.locator("#searchbar").fill("cards")
        page.wait_for_function("new URLSearchParams(location.search).get('q') === 'cards' && !document.querySelector('#changelist-form[aria-busy]')")
        page.wait_for_load_state("networkidle")
        page.locator("#result_list tbody a", has_text="Capabilities").first.click()
        page.wait_for_load_state("networkidle")
        page.click("button[name=_save]")
        page.wait_for_load_state("networkidle")
        check("blocks: Save in the block editor returns to the filtered list", "/admin/cms/pageblock/" in page.url and f"site={roots['A']}" in page.url
              and page.locator("#searchbar").input_value() == "cards" and page.locator("select[data-cms-block-filter=site]").input_value() == roots["A"], page.url)
        page.goto(f"{BASE}/admin/")
        page.locator("a", has_text="Blocks").first.click()
        page.wait_for_load_state("networkidle")
        check("blocks: Blocks in the navigation restores the last filters", f"site={roots['A']}" in page.url and "q=cards" in page.url, page.url)
        page.locator("#header-inner h1 a", has_text="total").click()
        page.wait_for_load_state("networkidle")
        check("blocks: 'total' link shows every block", page.locator("select[data-cms-block-filter=site]").input_value() == ""
              and page.locator("#searchbar").input_value() == "" and "142" in page.locator("#cms-block-pagination").inner_text(), page.url)

        # 4. Media: SVG upload, thumbnails, MIME, picker ----------------------------------
        page.goto(f"{BASE}/admin/media/")
        page.set_input_files("#cms-file-upload", [file("hostile-mark.svg", "image/svg+xml", HOSTILE), file("triangle.svg", "image/svg+xml", CLEAN)])
        page.locator("#cms-upload-form button", has_text="Upload files").click()
        page.wait_for_load_state("networkidle")
        content = page.content()
        check("media: two SVG files uploaded at once", "Uploaded triangle.svg." in content and "Uploaded hostile-mark.svg. Removed" in content)
        for name in ("hostile-mark.svg", "triangle.svg"):
            card = page.locator("article.cms-media-card", has=page.locator("h2", has_text=name)).first
            width = card.locator("img").evaluate("img => img.complete ? img.naturalWidth : -1")
            href = card.locator("a", has_text="View file").get_attribute("href")
            response = page.request.get(BASE + href)
            body = response.body()
            check(f"media: {name} thumbnail shown, vector kept", width > 0 and "SVG, vector" in card.inner_text(), f"width={width}")
            check(f"media: {name} served as image/svg+xml without active content", response.headers.get("content-type", "").startswith("image/svg+xml")
                  and body.lstrip().startswith(b"<?xml") and b"<svg" in body and b"<script" not in body and b"evil.test" not in body
                  and b"javascript" not in body and b"foreignObject" not in body, response.headers.get("content-type"))
        page.screenshot(path=f"{OUT}/media-svg.png", full_page=True)
        page.goto(f"{BASE}/admin/cms/pageblock/?site={roots['A']}&page=&q=Why")
        page.locator("#result_list tbody a", has_text="Why now").first.click()
        page.wait_for_load_state("networkidle")
        page.locator("a", has_text="Select / upload image").first.click()
        page.wait_for_load_state("networkidle")
        page.locator("article.cms-media-card", has=page.locator("h2", has_text="triangle.svg")).locator("[data-select-image]").first.click()
        page.wait_for_load_state("networkidle")
        check("media: SVG chosen for a block in the editor", "Image assigned." in page.content(), page.url)
        public = page.context.new_page()
        public.goto(f"http://a.cms.test:{PORT}/en/")
        image = public.locator("img[src$='triangle.svg']")
        image.scroll_into_view_if_needed()  # the block template loads images lazily
        loaded = image.count() == 1 and public.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=image.element_handle(), timeout=10000)
        check("public A: block renders the SVG image", bool(loaded), image.get_attribute("src"))
        public.screenshot(path=f"{OUT}/public-a-block-svg.png", full_page=True)
        public.close()
        check("no page errors", not errors, errors)
        browser.close()
    with open(f"{OUT}/results.json", "w") as handle:
        json.dump(results, handle, indent=1)
    failed = [item for item in results if not item["pass"]]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
