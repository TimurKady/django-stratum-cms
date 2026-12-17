"""Discovery (issue #8) browser check: Site Profile → SEO → Crawling & discovery on two sites.

Run in mcr.microsoft.com/playwright/python with --network host; writes /out/*.png and results.
"""
import json
import urllib.request
from urllib.error import HTTPError

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18132"
OUT = "/out"
results = []
SITES = {
    "Cortex Suite": ("cortexsuite.cms.test", "User-agent: *\nDisallow: /en/guide/\nAllow: /admin/help/\n\nUser-agent: GPTBot\nDisallow: /ru/\n",
                     "# Cortex Suite\n\n> AI workers for SMEs.\n\n## Key pages\n- [About](https://cortexsuite.cms.test/en/about/)\n"),
    "Operanda": ("operanda.cms.test", "User-agent: *\nCrawl-delay: 2\nDisallow: /tr/guide/\n",
                 "# Operanda\n\nAn integrated work management platform for SMEs.\n"),
}


def check(name, condition, detail=""):
    results.append({"check": name, "pass": bool(condition), "detail": str(detail)[:400]})
    print("PASS" if condition else "FAIL", name, str(detail)[:200], flush=True)


def http(path, host):
    request = urllib.request.Request(BASE + path, headers={"Host": host})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read().decode()
    except HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read().decode(errors="replace")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1100}).new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"{BASE}/admin/login/")
        page.fill("input[name=username]", "acceptance")
        page.fill("input[name=password]", "acceptance-stand-only")
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")
        page.goto(f"{BASE}/admin/cms/siteprofile/")
        urls = {name: BASE + page.get_by_role("link", name=name, exact=True).first.get_attribute("href") for name in SITES}
        for name, (host, robots, llms) in SITES.items():
            slug = name.lower().replace(" ", "-")
            page.goto(urls[name])
            page.click("a[x-on\\:click*=\"'seo'\"]")
            check(f"{name}: SEO tab shows Crawling & discovery", page.locator("label, .field-crawling_discovery, legend, h2, h3", has_text="Crawling & discovery").count() > 0
                  and page.locator("[data-discovery-status=open]").is_visible())
            check(f"{name}: empty robots shows the automatic file", "automatic robots.txt is used" in page.content())
            # A broken robots.txt is refused with the line.
            page.fill("textarea[name=robots_txt]", "Disallow: /x/")
            page.click("button[name=_continue]")
            page.wait_for_load_state("networkidle")
            check(f"{name}: invalid robots.txt refused", "must follow a User-agent line" in page.content())
            page.click("a[x-on\\:click*=\"'seo'\"]")
            page.fill("textarea[name=robots_txt]", robots)
            page.fill("textarea[name=llms_txt]", llms)
            page.click("button[name=_continue]")
            page.wait_for_load_state("networkidle")
            check(f"{name}: saved", "was changed successfully" in page.content(), page.url)
            page.goto(urls[name])  # reopen
            page.click("a[x-on\\:click*=\"'seo'\"]")
            check(f"{name}: robots.txt shown after reopen", page.input_value("textarea[name=robots_txt]") == robots,
                  page.input_value("textarea[name=robots_txt]"))
            check(f"{name}: llms.txt shown after reopen", page.input_value("textarea[name=llms_txt]") == llms)
            effective = page.inner_text("[data-robots-effective]")
            system = page.locator("[data-robots-effective] [data-origin=system]").count()
            removed = page.locator("[data-robots-effective] [data-origin=removed]").count()
            check(f"{name}: effective robots marks CMS lines", system >= 3 and f"Sitemap: https://{host}/sitemap.xml" in effective, effective)
            if "Allow: /admin/help/" in robots:
                check(f"{name}: reopening Allow is struck out", removed == 1, effective)
            count = int(page.inner_text("[data-sitemap-count]"))
            link = page.get_attribute("[data-sitemap-info] a", "href")
            check(f"{name}: sitemap link and count", link == f"https://{host}/sitemap.xml" and count > 0, f"{link} {count}")
            page.locator("[data-sitemap-info]").scroll_into_view_if_needed()
            page.screenshot(path=f"{OUT}/discovery-{slug}.png", full_page=True)

            # Real HTTP on the site's own domain (Host header; no DNS).
            status, kind, body = http("/robots.txt", host)
            check(f"{name}: /robots.txt 200 text/plain = preview", status == 200 and kind == "text/plain; charset=utf-8"
                  and body.strip() == effective.strip(), body)
            status, kind, body = http("/llms.txt", host)
            check(f"{name}: /llms.txt 200 own text", status == 200 and kind == "text/plain; charset=utf-8" and body == llms, body)
            disallowed, kept = ("/en/guide/", "/ru/guide/") if "cortexsuite" in host else ("/tr/guide/", "/en/guide/")
            status, kind, body = http("/sitemap.xml", host)
            locs = [line.strip()[5:-6] for line in body.splitlines() if line.strip().startswith("<loc>")]
            other = "operanda" if "cortexsuite" in host else "cortexsuite"
            check(f"{name}: /sitemap.xml lists {count} own canonical URLs", status == 200 and len(locs) == count
                  and all(loc.startswith(f"https://{host}/") for loc in locs) and not any(other in loc for loc in locs), locs)
            check(f"{name}: sitemap skips draft, members, moved and {disallowed}, keeps {kept}",
                  not any(tail in loc for loc in locs for tail in ("/draft/", "/members/", "/moved/"))
                  and not any(loc.endswith(disallowed) for loc in locs) and any(loc.endswith(kept) for loc in locs), locs)
        check("no page errors", not errors, errors)
        browser.close()
    with open(f"{OUT}/results.json", "w") as handle:
        json.dump(results, handle, indent=1)
    print("TOTAL", sum(r["pass"] for r in results), "/", len(results))


main()
