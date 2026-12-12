"""A small DTL profile over Django's engine, fed only explicit JSON values.

User templates see JSON primitives only (never ORM objects, request, settings or host
context). The profile is a curated subset of Django template tags and filters that is
large enough to write the same responsive markup as the built-in block templates.
"""
import json
import re
from html.parser import HTMLParser
from functools import lru_cache

import nh3
import tinycss2
import cssselect2
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.template import Context, Engine, Library, TemplateSyntaxError
from django.template.base import TextNode, VariableNode
from django.template.defaulttags import CommentNode, ForNode, IfNode, WithNode, comment, do_for, do_if, do_with
from django.template import defaultfilters
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

from cms.models.blockitem import render_block_item_markdown

POLICY_VERSION = 2
# Documented data keys: editor widgets and the field schema use these. Any other
# primitive key of the block's data JSON is projected too (``data.<key>``).
DATA_KEYS = {"section_style", "badge_text", "icon", "image", "button1_text", "button1_link", "button1_style", "button1_icon", "button2_text", "button2_link", "button2_style", "button2_icon", "currency", "period", "plan_type"}
DATA_COMPUTED = {"media_url", "button1_href", "button2_href"}
BLOCK_FIELDS = {"title", "subtitle", "text"}
ITEM_FIELDS = {"title", "subtitle", "text", "icon", "image", "link", "link_text"}
ITEM_PATHS = ITEM_FIELDS | {"text_html", "href", "media_url"}
FORLOOP_PATHS = {"counter", "counter0", "revcounter", "revcounter0", "first", "last"}
STATIC_PATHS = {*(f"block.{field}" for field in BLOCK_FIELDS | {"pk", "id"}), "page.title", "page.url", "lang", "MEDIA_URL"}
SEQUENCES = {"items", "block.items"}
RESERVED_NAMES = {"block", "data", "items", "page", "lang", "forloop", "MEDIA_URL"}
# A data key that names a dict method would make Django call that method on lookup misses.
RESERVED_DATA_KEYS = {name for name in dir(dict) if not name.startswith("_")}
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,40}")
# Kept for callers that list the documented data paths (field reference).
PATHS = STATIC_PATHS | {f"data.{key}" for key in DATA_KEYS | DATA_COMPUTED} | {f"block.data.{key}" for key in DATA_KEYS | DATA_COMPUTED}

TAGS = {"section", "article", "div", "span", "p", "h1", "h2", "h3", "h4", "h5", "h6", "a", "img", "br", "hr", "ul", "ol", "li", "strong", "em", "b", "i", "small", "blockquote", "pre", "code", "table", "thead", "tbody", "tr", "td", "th", "figure", "figcaption", "header", "footer", "nav", "button", "video", "source"}
VOID_TAGS = {"img", "br", "hr", "source"}
ATTRIBUTES = {
    "*": {"class", "title", "role", "id", "style", "tabindex", "hidden", "lang", "dir"},
    "a": {"href"}, "img": {"src", "alt", "width", "height", "loading", "decoding", "fetchpriority"},
    "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan", "scope"}, "button": {"type"},
    "video": {"autoplay", "muted", "loop", "playsinline", "controls", "poster", "preload", "width", "height"},
    "source": {"src", "type"},
}
# ARIA and Bootstrap's declarative data-bs-* API; any other data-* stays out.
ATTRIBUTE_PREFIXES = ("aria-", "data-bs-")
BOOLEAN_ATTRIBUTES = {"hidden", "autoplay", "muted", "loop", "playsinline", "controls"}
ENUMERATED = {"loading": {"lazy", "eager"}, "decoding": {"async", "sync", "auto"}, "fetchpriority": {"high", "low", "auto"},
              "preload": {"none", "metadata", "auto"}, "scope": {"row", "col", "rowgroup", "colgroup"}, "dir": {"ltr", "rtl", "auto"},
              "tabindex": {"-1", "0"}}
URL_SCHEMES = {"http", "https", "mailto", "tel"}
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
    return value if value.startswith(("/", "http://", "https://")) else safe_url(default_storage.url(value))


def name_error(tag, name):
    if name not in ATTRIBUTES["*"] | ATTRIBUTES.get(tag, set()) and not (name.startswith(ATTRIBUTE_PREFIXES) and re.fullmatch(r"[a-z]+(-[a-z]+)+", name)):
        return f"Attribute {name} is not allowed on <{tag}>."
    return None


def attribute_error(tag, name, value):
    """Return why ``name=value`` is not allowed on ``tag``, or None when it is."""
    if name_error(tag, name):
        return name_error(tag, name)
    if name in BOOLEAN_ATTRIBUTES:
        return None if value in (None, "", name) else f"Attribute {name} takes no value."
    value = value or ""
    if name in {"width", "height", "colspan", "rowspan"}:
        if not value.isdecimal() or not 1 <= int(value) <= (100 if name in {"colspan", "rowspan"} else 4096):
            return f"HTML attribute {name} is outside supported limits."
    elif name in {"href", "src", "poster"}:
        try:
            safe_url(value)
        except ValidationError as exc:
            return exc.messages[0]
        if name != "href" and value.lower().startswith(("mailto:", "tel:")):
            return "Image and media sources must be HTTP(S) or relative URLs."
    elif name in ENUMERATED and value not in ENUMERATED[name]:
        return f"Attribute {name} must be one of: {', '.join(sorted(ENUMERATED[name]))}."
    elif name == "id" and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,80}", value):
        return "Attribute id must start with a letter and use letters, digits, - and _."
    elif name == "type" and value not in ({"button"} if tag == "button" else {"video/mp4", "video/webm", "video/ogg"}):
        return f"Attribute type has an unsupported value on <{tag}>."
    elif name == "lang" and not re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2})?", value):
        return "Attribute lang must be a language code."
    elif name == "data-bs-target" and value and not re.fullmatch(r"#[A-Za-z][A-Za-z0-9_-]{0,80}", value):
        return "data-bs-target must reference an element id (#id)."
    elif name == "style":
        try:
            inline_style(value)
        except ValidationError as exc:
            return f"Inline style: {exc.messages[0]}"
    return None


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
            if name in seen:
                raise ValidationError(f"Attribute {name} is repeated on <{tag}>.")
            seen.add(name)
            # A dynamic value is checked after rendering; its attribute name is checked now.
            error = name_error(tag, name) if self.template and value and "{{" in value else attribute_error(tag, name, value)
            if error:
                raise ValidationError(error)
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if not self.stack or self.stack.pop() != tag:
            raise ValidationError(f"Unbalanced HTML closing tag </{tag}>.")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def finish(self):
        self.close()
        if self.stack:
            raise ValidationError(f"Unclosed HTML tag <{self.stack[-1]}>.")


def check_html(source, template=False):
    parser = FragmentPolicy(template)
    parser.feed(source)
    parser.finish()


def clean_html(html):
    """Silently reduce HTML to the profile (content); templates are checked strictly instead."""
    return nh3.clean(html, tags=TAGS, attributes=ATTRIBUTES, generic_attribute_prefixes=set(ATTRIBUTE_PREFIXES), url_schemes=URL_SCHEMES,
                     link_rel=None, attribute_filter=lambda tag, name, value: None if attribute_error(tag, name, value) else value)


def sanitized(value):
    """The profile's ``safe``: render formatted HTML, but only after sanitizing it."""
    return mark_safe(clean_html(str(value)))


def markdown(value):
    html = render_block_item_markdown(value)
    check_html(html)
    return mark_safe(clean_html(html))


def resolve_link(value, lang=""):
    from cms.templatetags.website_extras import ResolveLinkFilter
    return ResolveLinkFilter.resolve_link(safe_url(str(value or "")), str(lang or ""))


class BlockEngine(Engine):
    default_builtins = []


FILTERS = ("escape", "default", "default_if_none", "lower", "upper", "capfirst", "title", "linebreaksbr", "linebreaks", "length", "truncatechars",
           "truncatewords", "striptags", "slice", "first", "last", "divisibleby", "add", "yesno")
library = Library()
for tag_name, compile_function in (("if", do_if), ("for", do_for), ("with", do_with), ("comment", comment)):
    library.tag(tag_name, compile_function)
for filter_name in FILTERS:
    library.filter(filter_name, defaultfilters.register.filters[filter_name])
library.filter("safe", sanitized, is_safe=True)
library.filter("markdown", markdown, is_safe=True)
library.filter("resolve_link", resolve_link)
engine = BlockEngine(loaders=[], libraries={}, context_processors=[], autoescape=True)
engine.template_builtins = [library]
FILTER_NAMES = {function: name for name, function in library.filters.items()}


def data_key_allowed(key):
    return bool(IDENTIFIER.fullmatch(key)) and key not in RESERVED_DATA_KEYS


def path_allowed(path, scope):
    parts = path.split(".")
    kind = scope.get(parts[0])
    if kind == "item":
        return len(parts) == 2 and parts[1] in ITEM_PATHS
    if kind == "forloop":
        return len(parts) == 2 and parts[1] in FORLOOP_PATHS
    if kind == "value":
        return len(parts) == 1
    if kind:
        return False
    if path in STATIC_PATHS:
        return True
    if parts[0] == "data" and len(parts) == 2 or parts[:2] == ["block", "data"] and len(parts) == 3:
        return data_key_allowed(parts[-1])
    return False


def is_sequence(path, scope):
    return path in SEQUENCES or scope.get(path) == "sequence"


def check_expression(expression, scope, mode="output"):
    """``mode``: output, condition or sequence (the source of a loop or with)."""
    lookups = getattr(expression.var, "lookups", None)
    names = [FILTER_NAMES.get(function, "") for function, _ in expression.filters]
    if lookups is not None:
        path = ".".join(lookups)
        if is_sequence(path, scope):
            # Lists only feed loops (optionally sliced) or give their length / first / last.
            slices = [name == "slice" for name in names]
            if mode == "sequence" and all(slices) or mode == "item" and names and all(slices[:-1]) and names[-1] in {"first", "last"}:
                pass
            elif mode == "condition" and not names or mode in {"output", "condition"} and names and all(slices[:-1]) and names[-1] == "length":
                pass
            else:
                raise ValidationError(f"'{path}' is a list: loop over it, or use |slice, |first, |last or |length.")
        elif mode == "sequence":
            raise ValidationError("Loops run over items, block.items or a sliced copy of them.")
        elif not path_allowed(path, scope) and not (mode == "condition" and scope.get(path) == "item"):
            raise ValidationError(f"Variable '{path}' is unavailable. Use the variable reference.")
    for function, arguments in expression.filters:
        for lookup, argument in arguments:
            lookups = getattr(argument, "lookups", None) if lookup else None  # None: a literal argument
            if lookups is not None and not path_allowed(".".join(lookups), scope):
                raise ValidationError(f"Variable '{'.'.join(lookups)}' is unavailable. Use the variable reference.")


def check_condition(condition, scope):
    if condition is None:
        return
    if getattr(condition, "id", None) == "literal":
        check_expression(condition.value, scope, "condition")
    else:
        check_condition(getattr(condition, "first", None), scope)
        check_condition(getattr(condition, "second", None), scope)


def check_nodes(nodes, scope=None, depth=0):
    scope = scope or {}
    if depth > 12:
        raise ValidationError("Template nesting exceeds 12 levels.")
    for node in nodes:
        if isinstance(node, VariableNode):
            check_expression(node.filter_expression, scope)
        elif isinstance(node, IfNode):
            for condition, child in node.conditions_nodelists:
                check_condition(condition, scope)
                check_nodes(child, scope, depth + 1)
        elif isinstance(node, ForNode):
            name = node.loopvars[0] if len(node.loopvars) == 1 else ""
            if "forloop" in scope or not IDENTIFIER.fullmatch(name) or name in RESERVED_NAMES:
                raise ValidationError("Use one item variable in a single-level loop over items.")
            check_expression(node.sequence, scope, "sequence")
            check_nodes(node.nodelist_loop, {**scope, name: "item", "forloop": "forloop"}, depth + 1)
            check_nodes(node.nodelist_empty, scope, depth + 1)
        elif isinstance(node, WithNode):
            inner = dict(scope)
            for name, expression in node.extra_context.items():
                if not IDENTIFIER.fullmatch(name) or name in RESERVED_NAMES:
                    raise ValidationError(f"{{% with %}} name '{name}' is reserved or invalid.")
                lookups = getattr(expression.var, "lookups", None)
                last = FILTER_NAMES.get(expression.filters[-1][0], "") if expression.filters else ""
                if lookups is not None and is_sequence(".".join(lookups), scope) and last in {"first", "last"}:
                    check_expression(expression, scope, "item")
                    inner[name] = "item"
                elif lookups is not None and is_sequence(".".join(lookups), scope) and last != "length":
                    check_expression(expression, scope, "sequence")
                    inner[name] = "sequence"
                else:
                    check_expression(expression, scope)
                    inner[name] = "value"
            check_nodes(node.nodelist, inner, depth + 1)
        elif not isinstance(node, (TextNode, CommentNode)):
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
    check_html(re.sub(r"{%.*?%}", "", re.sub(r"{#.*?#}", "", source), flags=re.DOTALL), template=True)
    return template


CSS_PROPERTIES = set("""color background background-color display visibility width max-width min-width height max-height min-height
inline-size max-inline-size min-inline-size block-size max-block-size min-block-size aspect-ratio
padding padding-top padding-right padding-bottom padding-left padding-inline padding-block
margin margin-top margin-right margin-bottom margin-left margin-inline margin-block
gap row-gap column-gap border border-top border-right border-bottom border-left border-width border-color border-style border-radius
outline outline-offset box-shadow box-sizing overflow overflow-x overflow-y
font-size font-weight font-style font-family line-height letter-spacing text-align text-decoration text-transform text-overflow
white-space overflow-wrap word-break hyphens
flex flex-direction flex-wrap flex-flow flex-grow flex-shrink flex-basis order
align-items align-content align-self justify-content justify-items justify-self place-items place-content place-self
grid grid-template grid-template-columns grid-template-rows grid-template-areas grid-auto-rows grid-auto-columns grid-auto-flow
grid-column grid-row grid-column-start grid-column-end grid-row-start grid-row-end grid-area
position top right bottom left inset z-index
object-fit object-position opacity cursor transition list-style-type border-collapse border-spacing vertical-align""".split())
CSS_FUNCTIONS = {"rgb", "rgba", "hsl", "hsla", "calc", "min", "max", "clamp", "minmax", "repeat", "fit-content"}
CSS_UNITS = {"px": 4096, "ms": 10_000, **dict.fromkeys(("em", "rem", "ch", "ex", "vh", "vw", "vmin", "vmax", "dvh", "dvw", "svh", "svw", "lvh", "lvw", "fr", "s"), 100)}
# Positioning stays inside the block: the wrapper contains layout and paint, and fixed is refused.
CSS_POSITIONS = {"static", "relative", "absolute", "sticky"}
PSEUDO_CLASSES = {"hover", "focus", "focus-visible", "focus-within", "active", "first-child", "last-child", "only-child", "first-of-type",
                  "last-of-type", "only-of-type", "empty", "disabled", "checked"}
PSEUDO_FUNCTIONS = {"nth-child", "nth-last-child", "nth-of-type", "nth-last-of-type", "not"}
ATTRIBUTE_SELECTORS = re.compile(r"(aria-[a-z-]+|data-bs-[a-z-]+|role|type|hidden|disabled)")


def tokens_safe(tokens, in_function=False):
    for token in tokens:
        if token.type in {"url", "error", "at-keyword", "[] block", "{} block"} or token.type == "() block" and not in_function:
            raise ValidationError("CSS URLs and executable constructs are not supported.")
        if token.type == "() block":
            tokens_safe(token.content, True)
        if token.type == "function":
            if token.lower_name not in CSS_FUNCTIONS:
                raise ValidationError(f"CSS function {token.name}() is not supported.")
            tokens_safe(token.arguments, True)
        if token.type == "dimension" and (token.lower_unit not in CSS_UNITS or abs(token.value) > CSS_UNITS[token.lower_unit]):
            raise ValidationError("CSS dimension exceeds supported limits.")
        if token.type == "percentage" and not 0 <= token.value <= 100:
            raise ValidationError("CSS percentage must be between 0 and 100.")
        if token.type == "number" and abs(token.value) > 4096:
            raise ValidationError("CSS number exceeds supported limits.")


def declarations(content):
    output = []
    for declaration in content:
        if declaration.type != "declaration" or declaration.lower_name not in CSS_PROPERTIES or declaration.important:
            raise ValidationError("Unsupported CSS property or !important.")
        tokens_safe(declaration.value)
        if declaration.lower_name == "position" and any(token.type == "ident" and token.lower_value not in CSS_POSITIONS for token in declaration.value):
            raise ValidationError("CSS position supports static, relative, absolute and sticky.")
        output.append(declaration.serialize())
    return output


def inline_style(source):
    if len(source) > 2_000 or "<" in source:
        raise ValidationError("Inline style is too long or contains markup.")
    return ";".join(declarations(tinycss2.parse_blocks_contents(source, skip_comments=True, skip_whitespace=True)))


def selector_tokens_safe(tokens):
    tokens = list(tokens)
    for index, token in enumerate(tokens):
        previous = tokens[index - 1] if index else None
        after_colon = previous is not None and previous.type == "literal" and previous.value == ":"
        if token.type == "ident":
            if not re.fullmatch(r"-?[a-zA-Z_][a-zA-Z0-9_-]*", token.value) or not after_colon and token.value.lower() in {"html", "body"}:
                raise ValidationError("Global or escaped CSS selectors are not supported.")
            if after_colon and token.lower_value not in PSEUDO_CLASSES:
                raise ValidationError(f"CSS pseudo-class :{token.value} is not supported.")
        elif token.type == "function":
            if not after_colon or token.lower_name not in PSEUDO_FUNCTIONS:
                raise ValidationError("CSS functions in selectors are limited to :nth-*() and :not().")
            selector_tokens_safe(token.arguments)
        elif token.type == "hash":
            if not token.is_identifier:
                raise ValidationError("Invalid CSS id selector.")
        elif token.type == "[] block":
            content = [part for part in token.content if part.type != "whitespace"]
            if not content or content[0].type != "ident" or not ATTRIBUTE_SELECTORS.fullmatch(content[0].lower_value) or len(content) not in (1, 3) \
                    or len(content) == 3 and (content[1].type != "literal" or content[1].value != "=" or content[2].type not in {"ident", "string"}):
                raise ValidationError("Attribute selectors support [aria-*], [data-bs-*], [role], [type], [hidden] and [disabled].")
        elif token.type == "literal" and token.value == ":":
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if following is None or following.type not in {"ident", "function"}:
                raise ValidationError("Pseudo-elements (::) are not supported.")
        elif token.type in {"number", "dimension"}:
            pass  # :nth-child(2n+1) arguments
        elif not (token.type == "whitespace" or token.type == "literal" and token.value in {".", ">", "+", "~", "*", "-", ","}):
            raise ValidationError("Use tag, class, id, attribute and supported pseudo-class selectors with combinators.")


def scoped_css(source, scope):
    if len(source.encode("utf8")) > 20_000 or "<" in source:
        raise ValidationError("CSS exceeds 20 KB or contains HTML markup.")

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
            selector_tokens_safe(rule.prelude)
            groups = [[]]
            for token in rule.prelude:
                if token.type == "literal" and token.value == ",":
                    groups.append([])
                else:
                    groups[-1].append(token)
            selectors = [tinycss2.serialize(group).strip() for group in groups]
            if not all(selectors) or any(selector[-1] in ".>+~:" or selector[0] in ">+~" for selector in selectors):
                raise ValidationError("Invalid CSS selector.")
            try:
                cssselect2.compile_selector_list(",".join(selectors))
            except cssselect2.SelectorError as exc:
                raise ValidationError("Invalid CSS selector.") from exc
            content = declarations(tinycss2.parse_blocks_contents(rule.content, skip_comments=True, skip_whitespace=True))
            output.append(",".join(f"#{scope} {selector}" for selector in selectors) + "{" + ";".join(content) + "}")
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


def assemble(pk, block, data, items, page, lang):
    """The one data contract of user templates, for test data and real content alike.

    ``block``/``page`` hold strings, ``data`` the block's data JSON (primitive values of
    identifier keys are kept), ``items`` dicts of item fields plus optional ``text_html``.
    """
    lang = str(lang)
    values = {key: data[key] for key in data if type(key) is str and data_key_allowed(key) and type(data[key]) in {str, int, float, bool}}
    values.update({key: values.get(key, "") for key in DATA_KEYS})
    values["media_url"] = media_url(str(values["image"] or ""))
    for button in ("button1", "button2"):
        values[button + "_href"] = str.__str__(resolve_link(values[button + "_link"], lang))
    projected = []
    for item in items:
        row = {key: str(item.get(key) or "") for key in ITEM_FIELDS}
        # Plain str: projected values never carry Django's "safe" mark into the user engine.
        row["text_html"] = str.__str__(str(item.get("text_html") or "") or render_block_item_markdown(row["text"]))
        row["href"] = str.__str__(resolve_link(row["link"], lang))
        row["media_url"] = media_url(row["image"])
        projected.append(row)
    return checked_json({
        "block": {**{key: str(block.get(key) or "") for key in BLOCK_FIELDS}, "pk": pk, "id": pk, "data": values, "items": projected},
        "data": values, "items": projected, "page": {"title": str(page.get("title") or ""), "url": safe_url(str(page.get("url") or ""))},
        "lang": lang, "MEDIA_URL": str(settings.MEDIA_URL or ""),
    })


def project(block, page, lang):
    """Read exact fields only; never pass ORM/proxies or request into the user engine."""
    items = [{**{key: getattr(item, key) for key in ITEM_FIELDS}, "text_html": getattr(item, "text_html", "")} for item in block.items.all()]
    return assemble(block.pk, {key: getattr(block, key) for key in BLOCK_FIELDS}, block.data if isinstance(block.data, dict) else {}, items,
                    {"title": page.title, "url": page.get_absolute_url()}, lang)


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
                    with context.push(**{node.loopvars[0]: item, "forloop": dict.fromkeys(FORLOOP_PATHS, 1)}):
                        measure(node.nodelist_loop)
                measure(node.nodelist_empty)
            elif isinstance(node, WithNode):
                with context.push(**{name: value.resolve(context) for name, value in node.extra_context.items()}):
                    measure(node.nodelist)
            if budget["nodes"] > 20_000 or budget["size"] > MAX_OUTPUT:
                raise ValidationError("Template exceeds render budget (20,000 nodes / 512 KB).")
    with context.bind_template(template):  # missing data keys resolve to "" as when rendering
        measure(template.nodelist)
    html = template.render(context)
    if len(html.encode("utf8")) > MAX_OUTPUT:
        raise ValidationError("Rendered block exceeds 512 KB.")
    check_html(html)
    html = clean_html(html)
    return format_html('<style>{}</style><div id="{}" class="cms-user-block" style="contain:layout paint style;isolation:isolate;overflow:clip;max-inline-size:100%">{}</div>', mark_safe(css), scope, mark_safe(html))
