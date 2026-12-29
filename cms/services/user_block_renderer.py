"""A small DTL profile over Django's engine, fed only explicit JSON values."""
import json
import re
from html.parser import HTMLParser
from functools import lru_cache

import nh3
import tinycss2
import cssselect2
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.template import Context, Engine, Library, TemplateSyntaxError
from django.template.base import TextNode, VariableNode
from django.template.defaulttags import ForNode, IfNode, do_for, do_if
from django.template import defaultfilters
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

from cms.models.blockitem import render_block_item_markdown

POLICY_VERSION = 1
DATA_KEYS = {"section_style", "content_style", "badge_text", "icon", "image", "button1_text", "button1_link", "button1_style", "button1_icon", "button2_text", "button2_link", "button2_style", "button2_icon", "currency", "period", "plan_type", "card_header_text", "card_footer_text", "image_alt_text", "image_position", "image_width"}
BLOCK_FIELDS = {"title", "subtitle", "text"}
ITEM_FIELDS = {"title", "subtitle", "text", "icon", "image", "link", "link_text"}
PATHS = {*(f"block.{field}" for field in BLOCK_FIELDS), *(f"data.{key}" for key in DATA_KEYS | {"media_url", "button1_href", "button2_href"}), *(f"block.data.{key}" for key in DATA_KEYS | {"media_url", "button1_href", "button2_href"}), "page.title", "page.url", "lang"}
TAGS = {"section", "article", "div", "span", "p", "h1", "h2", "h3", "h4", "h5", "h6", "a", "img", "br", "hr", "ul", "ol", "li", "strong", "em", "b", "i", "small", "blockquote", "pre", "code", "table", "thead", "tbody", "tr", "td", "th", "figure", "figcaption", "header", "footer", "nav"}
ATTRIBUTES = {"*": {"class", "title", "aria-label", "role"}, "a": {"href"}, "img": {"src", "alt", "width", "height", "loading"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan", "scope"}}
MAX_SOURCE = 50_000
MAX_OUTPUT = 512_000


def safe_url(value):
    if not isinstance(value, str):
        raise ValidationError("URL must be a string.")
    if value and (any(ord(char) < 33 or ord(char) == 127 for char in value) or value.startswith(("//", "\\")) or "\\" in value):
        raise ValidationError("URL contains unsafe characters.")
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value) and not value.lower().startswith(("https://", "http://", "mailto:", "tel:")):
        raise ValidationError("Only HTTP(S), mailto, tel and relative links are supported.")
    return value


def media_url(value):
    if not value:
        return ""
    safe_url(value)
    if value.lower().startswith(("mailto:", "tel:")):
        raise ValidationError("Image references must be HTTP(S) URLs or storage paths.")
    from cms.services.media_refs import media_url as resolve
    return safe_url(resolve(value))


class FragmentPolicy(HTMLParser):
    def __init__(self, template=False):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.template = template

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            raise ValidationError(f"HTML tag <{tag}> is not allowed.")
        seen = set()
        for name, value in attrs:
            if name in seen or name not in ATTRIBUTES["*"] | ATTRIBUTES.get(tag, set()):
                raise ValidationError(f"Attribute {name} is not allowed on <{tag}>.")
            seen.add(name)
            if name in {"width", "height", "colspan", "rowspan"} and not (self.template and value and "{{" in value):
                if not value or not value.isdecimal() or not 1 <= int(value) <= (100 if name in {"colspan", "rowspan"} else 4096):
                    raise ValidationError(f"HTML attribute {name} is outside supported limits.")
            if name in {"href", "src"} and not (self.template and value and "{{" in value):
                safe_url(value or "")
                if name == "src" and value and value.lower().startswith(("mailto:", "tel:")):
                    raise ValidationError("Image source must be an HTTP(S) or relative URL.")
        if tag not in {"img", "br", "hr"}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValidationError(f"Unbalanced HTML closing tag </{tag}>.")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in {"img", "br", "hr"}:
            self.handle_endtag(tag)

    def finish(self):
        self.close()
        if self.stack:
            raise ValidationError(f"Unclosed HTML tag <{self.stack[-1]}>.")


def check_html(source, template=False):
    parser = FragmentPolicy(template)
    parser.feed(source)
    parser.finish()


def markdown(value):
    html = render_block_item_markdown(value)
    check_html(html)
    return mark_safe(nh3.clean(html, tags=TAGS, attributes=ATTRIBUTES, url_schemes={"http", "https", "mailto", "tel"}, link_rel=None))


class BlockEngine(Engine):
    default_builtins = []


library = Library()
library.tag("if", do_if)
library.tag("for", do_for)
for filter_name in ("escape", "default", "default_if_none", "lower", "upper", "capfirst", "linebreaksbr", "length", "truncatechars"):
    library.filter(filter_name, getattr(defaultfilters, filter_name))
library.filter("markdown", markdown)
engine = BlockEngine(loaders=[], libraries={}, context_processors=[], autoescape=True)
engine.template_builtins = [library]


def check_expression(expression, locals_, sequence=False):
    def variable(var):
        lookups = getattr(var, "lookups", None)
        if lookups is None:
            return
        path = ".".join(lookups)
        allowed = PATHS | {f"{local}.{field}" for local in locals_ for field in ITEM_FIELDS | {"href", "media_url"}}
        allowed |= {"forloop.counter", "forloop.counter0", "forloop.first", "forloop.last"} if locals_ else set()
        if sequence:
            allowed = {"items", "block.items"}
        if path not in allowed:
            raise ValidationError(f"Variable '{path}' is unavailable. Use the variable reference.")
    variable(expression.var)
    if sequence and expression.filters:
        raise ValidationError("Loop sequences cannot use filters.")
    for function, arguments in expression.filters:
        for lookup, argument in arguments:
            if lookup:
                variable(argument)


def check_condition(condition, locals_):
    if condition is None:
        return
    if hasattr(condition, "value"):
        check_expression(condition.value, locals_)
    else:
        check_condition(getattr(condition, "first", None), locals_)
        check_condition(getattr(condition, "second", None), locals_)


def check_nodes(nodes, locals_=(), depth=0):
    if depth > 12:
        raise ValidationError("Template nesting exceeds 12 levels.")
    for node in nodes:
        if isinstance(node, VariableNode):
            check_expression(node.filter_expression, locals_)
        elif isinstance(node, IfNode):
            for condition, child in node.conditions_nodelists:
                check_condition(condition, locals_)
                check_nodes(child, locals_, depth + 1)
        elif isinstance(node, ForNode):
            if locals_ or len(node.loopvars) != 1 or not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", node.loopvars[0]) or node.loopvars[0] in {"block", "data", "page", "items", "lang", "forloop"}:
                raise ValidationError("Use one item variable in a single-level loop over items.")
            check_expression(node.sequence, locals_, sequence=True)
            check_nodes(node.nodelist_loop, (node.loopvars[0],), depth + 1)
            check_nodes(node.nodelist_empty, locals_, depth + 1)
        elif not isinstance(node, TextNode):
            raise ValidationError("Unsupported Django template tag.")


@lru_cache(maxsize=64)
def compiled(source, template_id, revision, policy=POLICY_VERSION):
    if len(source.encode("utf8")) > MAX_SOURCE:
        raise ValidationError("HTML template exceeds 50 KB.")
    try:
        template = engine.from_string(source)
    except (TemplateSyntaxError, RecursionError) as exc:
        raise ValidationError(f"Django template error: {exc}") from exc
    check_nodes(template.nodelist)
    # Validate structure with DTL controls removed; actual HTML is checked after rendering.
    check_html(re.sub(r"{%.*?%}", "", source, flags=re.DOTALL), template=True)
    return template


CSS_PROPERTIES = set("color background-color display width max-width min-width height max-height min-height padding padding-top padding-right padding-bottom padding-left margin margin-top margin-right margin-bottom margin-left gap row-gap column-gap border border-width border-color border-style border-radius box-shadow font-size font-weight font-style font-family line-height letter-spacing text-align text-decoration text-transform white-space overflow-wrap word-break flex flex-direction flex-wrap flex-grow flex-shrink flex-basis align-items align-content justify-content grid-template-columns grid-template-rows grid-column grid-row object-fit opacity list-style-type border-collapse border-spacing vertical-align".split())


def scoped_css(source, scope):
    if len(source.encode("utf8")) > 20_000 or "<" in source:
        raise ValidationError("CSS exceeds 20 KB or contains HTML markup.")

    def tokens_safe(tokens):
        for token in tokens:
            if token.type in {"url", "error", "at-keyword", "[] block", "{} block", "() block"}:
                raise ValidationError("CSS URLs and executable constructs are not supported.")
            if token.type == "function":
                if token.lower_name not in {"rgb", "rgba", "hsl", "hsla"}:
                    raise ValidationError(f"CSS function {token.name}() is not supported.")
                tokens_safe(token.arguments)
            if token.type == "dimension" and (abs(token.value) > (4096 if token.lower_unit == "px" else 100) or token.lower_unit not in {"px", "em", "rem", "vh", "vw", "s", "ms"}):
                raise ValidationError("CSS dimension exceeds supported limits.")
            if token.type == "percentage" and not 0 <= token.value <= 100:
                raise ValidationError("CSS percentage must be between 0 and 100.")
            if token.type == "number" and abs(token.value) > 4096:
                raise ValidationError("CSS number exceeds supported limits.")

    def rules(input_, depth=0):
        if depth > 2:
            raise ValidationError("CSS media nesting exceeds two levels.")
        output = []
        for rule in tinycss2.parse_stylesheet(input_, skip_comments=True, skip_whitespace=True):
            if rule.type == "at-rule":
                if rule.lower_at_keyword != "media" or rule.content is None:
                    raise ValidationError("Only @media CSS rules are supported.")
                if any(token.type not in {"ident", "whitespace", "() block", "literal", "dimension", "number"} for token in rule.prelude):
                    raise ValidationError("Unsupported media query.")
                for token in rule.prelude:
                    tokens_safe(getattr(token, "content", [token]))
                output.append("@media " + tinycss2.serialize(rule.prelude) + "{" + rules(rule.content, depth + 1) + "}")
                continue
            if rule.type != "qualified-rule":
                raise ValidationError("Invalid CSS rule.")
            groups = [[]]
            for token in rule.prelude:
                if token.type == "literal" and token.value == ",":
                    groups.append([])
                    continue
                if token.type == "ident":
                    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", token.value) or token.value.lower() in {"html", "body"}:
                        raise ValidationError("Global or escaped CSS selectors are not supported.")
                elif token.type == "literal" and token.value in {".", ">", "+", "~", "*"}:
                    pass
                elif token.type != "whitespace":
                    raise ValidationError("Use tag/class selectors and descendant or child combinators.")
                groups[-1].append(token)
            selectors = [tinycss2.serialize(group).strip() for group in groups]
            if not all(selectors) or any(selector[-1] in ".>+~" or selector[0] in ">+~" for selector in selectors):
                raise ValidationError("Invalid CSS selector.")
            try:
                cssselect2.compile_selector_list(",".join(selectors))
            except cssselect2.SelectorError as exc:
                raise ValidationError("Invalid CSS selector.") from exc
            declarations = []
            for declaration in tinycss2.parse_blocks_contents(rule.content, skip_comments=True, skip_whitespace=True):
                if declaration.type != "declaration" or declaration.lower_name not in CSS_PROPERTIES or declaration.important:
                    raise ValidationError("Unsupported CSS property or !important.")
                tokens_safe(declaration.value)
                declarations.append(declaration.serialize())
            output.append(",".join(f"#{scope} {selector}" for selector in selectors) + "{" + ";".join(declarations) + "}")
        return "".join(output)
    return rules(source)


def checked_json(value):
    def walk(item, depth=0):
        if depth > 6:
            raise ValidationError("Data nesting exceeds six levels.")
        if type(item) is dict:
            if len(item) > 40 or any(type(key) is not str for key in item):
                raise ValidationError("Data object has too many or invalid keys.")
            return {key: walk(child, depth + 1) for key, child in item.items()}
        if type(item) is list:
            if len(item) > 100:
                raise ValidationError("A block may contain at most 100 items.")
            return [walk(child, depth + 1) for child in item]
        if type(item) not in {str, int, float, bool, type(None)}:
            raise ValidationError("Only JSON primitives are permitted.")
        if type(item) is str and len(item) > 8_000:
            raise ValidationError("A template value exceeds 8,000 characters.")
        return item
    result = walk(value)
    try:
        size = len(json.dumps(result, allow_nan=False).encode("utf8"))
    except ValueError as exc:
        raise ValidationError("JSON contains an invalid numeric value.") from exc
    if size > 128_000:
        raise ValidationError("Block data exceeds 128 KB.")
    return result


def project(block, page, lang):
    """Read exact fields only; never pass ORM/proxies or request into the user engine."""
    data = {key: block.data.get(key, "") for key in DATA_KEYS}
    from cms.templatetags.website_extras import ResolveLinkFilter
    data["media_url"] = media_url(data["image"])
    for button in ("button1", "button2"):
        data[button + "_href"] = ResolveLinkFilter.resolve_link(safe_url(data[button + "_link"] or ""), lang)
    items = []
    for item in block.items.all():
        values = {key: str(getattr(item, key) or "") for key in ITEM_FIELDS}
        values["href"] = ResolveLinkFilter.resolve_link(safe_url(values["link"]), lang)
        values["media_url"] = media_url(values["image"])
        items.append(values)
    return checked_json({"block": {**{key: str(getattr(block, key) or "") for key in BLOCK_FIELDS}, "data": data, "items": items}, "data": data, "items": items,
                         "page": {"title": str(page.title or ""), "url": page.get_public_url(lang) if hasattr(page, "get_public_url") else page.get_absolute_url()}, "lang": str(lang)})


def render_user(definition, values, scope):
    values = checked_json(values)
    template = compiled(definition.html_source, str(definition.pk), definition.revision, POLICY_VERSION)
    css = scoped_css(definition.css_source, scope)
    context = Context(values, autoescape=True, use_l10n=False, use_tz=False)
    budget = {"nodes": 0, "size": 0}

    def measure(nodes):
        for node in nodes:
            budget["nodes"] += 1
            if isinstance(node, TextNode):
                budget["size"] += len(node.s.encode("utf8"))
            elif isinstance(node, VariableNode):
                budget["size"] += len(str(conditional_escape(node.filter_expression.resolve(context))).encode("utf8"))
            elif isinstance(node, IfNode):
                for condition, child in node.conditions_nodelists:
                    measure(child)
            elif isinstance(node, ForNode):
                sequence = node.sequence.resolve(context)
                if type(sequence) is not list:
                    raise ValidationError("Loop source must be an items list.")
                for item in sequence:
                    with context.push(**{node.loopvars[0]: item, "forloop": {"counter": 1, "counter0": 0, "first": False, "last": False}}):
                        measure(node.nodelist_loop)
                measure(node.nodelist_empty)
            if budget["nodes"] > 20_000 or budget["size"] > MAX_OUTPUT:
                raise ValidationError("Template exceeds render budget (20,000 nodes / 512 KB).")
    measure(template.nodelist)
    html = template.render(context)
    if len(html.encode("utf8")) > MAX_OUTPUT:
        raise ValidationError("Rendered block exceeds 512 KB.")
    check_html(html)
    html = nh3.clean(html, tags=TAGS, attributes=ATTRIBUTES, url_schemes={"http", "https", "mailto", "tel"}, link_rel=None)
    return format_html('<style>{}</style><div id="{}" class="cms-user-block" style="contain:layout paint style;isolation:isolate;overflow:clip;max-inline-size:100%">{}</div>', mark_safe(css), scope, mark_safe(html))
