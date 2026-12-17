"""Per-site robots.txt: validation, required restrictions and rule matching (CMS discovery).

A site profile may store its own robots.txt text. The served file is that text plus the
restrictions the host project requires (``CMS_ROBOTS_DISALLOW_PREFIXES`` and
``CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS``). Priority, from highest:

1. the global crawl policy, maintenance and the canonical host check (block-all; see
   ``cms.views.seo``) — a profile never opens crawling by itself;
2. required restrictions: inserted at the start of every ``User-agent`` group (so they
   win for first-match crawlers) and protected from any profile ``Allow`` that could
   reopen them (so they win for longest-match crawlers such as Google, where a longer
   or equally long ``Allow`` would otherwise prevail);
3. the profile's own rules;
4. the automatic ``Sitemap:`` line of the site, added once.

robots.txt is advice to well-behaved crawlers, not access control.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError

MAX_ROBOTS_SIZE = 64 * 1024
GROUP_FIELDS = {"user-agent"}
RULE_FIELDS = {"allow", "disallow"}
OTHER_FIELDS = {"sitemap", "crawl-delay", "clean-param", "host"}
LINE = re.compile(r"^\s*([A-Za-z-]+)\s*:\s*(.*?)\s*$")
SYSTEM_NOTE = "# Required by the CMS (cannot be overridden by this site):"


def normalize_text(value: str | None) -> str:
    """LF line ends, no trailing spaces; an empty text stays empty."""
    lines = [line.rstrip() for line in str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    text = "\n".join(lines).strip("\n")
    return f"{text}\n" if text else ""


def split_line(line: str):
    """``(field, value)`` of a robots line, ``None`` for blank lines and comments."""
    content = line.split("#", 1)[0].strip()
    if not content:
        return None
    match = LINE.match(content)
    if not match:
        return ("", content)
    return match.group(1).lower(), match.group(2)


def validate(text: str) -> str:
    """Return the normalized text or raise ``ValidationError`` listing the faulty lines."""
    text = normalize_text(text)
    if len(text.encode("utf-8")) > MAX_ROBOTS_SIZE:
        raise ValidationError("robots.txt must not exceed 64 KB.")
    errors, seen_agent = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if any(ord(char) < 32 and char != "\t" for char in line):
            errors.append(f"line {number}: control characters are not allowed")
            continue
        parts = split_line(line)
        if parts is None:
            continue
        name, value = parts
        if name in GROUP_FIELDS:
            seen_agent = seen_agent or bool(value)
            if not value:
                errors.append(f"line {number}: User-agent needs a value, for example *")
        elif name in RULE_FIELDS:
            if not seen_agent:
                errors.append(f"line {number}: {name.title()} must follow a User-agent line")
            elif value and not value.startswith(("/", "*")):
                errors.append(f"line {number}: the path must start with / or *")
        elif name == "sitemap":
            url = urlsplit(value)
            if url.scheme not in {"http", "https"} or not url.netloc:
                errors.append(f"line {number}: Sitemap needs an absolute http(s) URL")
        elif name not in OTHER_FIELDS:
            errors.append(f"line {number}: unknown directive “{line.strip()[:60]}”")
    if errors:
        raise ValidationError("Correct robots.txt: " + "; ".join(errors[:10]) + ("; …" if len(errors) > 10 else "") + ".")
    return text


def literal_prefix(pattern: str) -> str:
    return re.split(r"[*$]", pattern, maxsplit=1)[0]


def reopens(pattern: str, required: str) -> bool:
    """Could ``Allow: pattern`` win over ``Disallow: required`` for some URL under it?"""
    literal = literal_prefix(pattern)
    if literal.startswith(required):
        return True  # an Allow inside the required path
    # A shorter literal part with wildcards ("/adm*", "*admin/") still reaches URLs under the
    # required path; the longer pattern wins and Allow wins a tie.
    return required.startswith(literal) and len(pattern) >= len(required)


@dataclass
class Line:
    text: str
    origin: str  # "site", "system" or "removed"


@dataclass
class Effective:
    lines: list[Line] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines) + "\n"


def required_paths(languages) -> list[str]:
    from cms.views.seo import private_locale_segments, private_root_prefixes
    paths = list(private_root_prefixes())
    for lang in languages:
        paths += [f"/{lang}/{segment}/" for segment in private_locale_segments()]
    return list(dict.fromkeys(paths))


def default_robots(languages, sitemap_url: str) -> str:
    """The automatic robots.txt (unchanged since CMS 1.2): used when the profile has none."""
    lines = ["User-agent: *", *[f"Disallow: {path}" for path in required_paths(languages)], "Allow: /", "", f"Sitemap: {sitemap_url}"]
    return "\n".join(lines) + "\n"


def effective(site_text: str, *, languages, sitemap_url: str) -> Effective:
    """The robots.txt served at launch, with the origin of every line for the editor preview."""
    required = required_paths(languages)
    result = Effective()
    if not normalize_text(site_text):
        result.lines = [Line(text, "system") for text in default_robots(languages, sitemap_url).rstrip("\n").split("\n")]
        return result
    system_block = [Line(SYSTEM_NOTE, "system"), *[Line(f"Disallow: {path}", "system") for path in required]]
    pending_group = False  # User-agent lines seen, required block not yet inserted
    has_star = False
    sitemaps = set()
    for raw in normalize_text(site_text).rstrip("\n").split("\n"):
        parts = split_line(raw)
        name, value = parts if parts else ("", "")
        if name == "user-agent":
            pending_group = True
            has_star = has_star or value.strip() == "*"
            result.lines.append(Line(raw, "site"))
            continue
        if pending_group and name in RULE_FIELDS | {"crawl-delay"}:
            result.lines.extend(Line(line.text, line.origin) for line in system_block)
            pending_group = False
        if name == "allow" and value and any(reopens(value, path) for path in required):
            result.lines.append(Line(f"# Removed by the CMS (would reopen a required restriction): {raw.strip()}", "removed"))
            continue
        if name == "sitemap":
            sitemaps.add(value.strip())
        result.lines.append(Line(raw, "site"))
    if pending_group:
        result.lines.extend(Line(line.text, line.origin) for line in system_block)
    if not has_star and required:
        result.lines += [Line("", "system"), Line("User-agent: *", "system"), *[Line(line.text, line.origin) for line in system_block]]
    if sitemap_url not in sitemaps:
        result.lines += [Line("", "system"), Line(f"Sitemap: {sitemap_url}", "system")]
    return result


# Matching (RFC 9309: longest match wins, Allow wins a tie) -------------------------

def rules_for(text: str, agent: str = "*") -> list[tuple[bool, str]]:
    """Rules of the group that applies to ``agent`` (``*`` group as fallback)."""
    groups, agents, rules, in_rules = [], [], [], False
    for raw in text.splitlines():
        parts = split_line(raw)
        if parts is None:
            continue
        name, value = parts
        if name == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(value.strip().lower())
        elif name in RULE_FIELDS and agents:
            in_rules = True
            if value:
                rules.append((name == "allow", value))
    if agents:
        groups.append((agents, rules))
    agent = agent.lower()
    chosen = [rules for names, rules in groups if agent != "*" and agent in names] or [rules for names, rules in groups if "*" in names]
    return [rule for rules in chosen for rule in rules]


def pattern_regex(pattern: str):
    body = re.escape(pattern.rstrip("$")).replace(r"\*", ".*")
    return re.compile(body + ("$" if pattern.endswith("$") else ""))


def allowed(rules: list[tuple[bool, str]], path: str) -> bool:
    best = None
    for allow, pattern in rules:
        if pattern_regex(pattern).match(path):
            key = (len(pattern), allow)
            if best is None or key > best:
                best = key
    return best is None or best[1]
