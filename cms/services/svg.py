"""SVG images: validation and cleaning before storage (CMS 1.3.1).

The stored file stays vector: the markup is parsed, filtered and serialized again,
never rasterized. Anything that can run code or load another resource is removed:
scripts and foreign content, event handler attributes, links outside the document
(``href``/``xlink:href``, ``url()`` in attributes and CSS, ``@import``) and
animations of links or handlers. A DOCTYPE or entity declaration rejects the file.
"""
import re
from xml.etree import ElementTree
from xml.parsers import expat
from xml.sax.saxutils import escape, quoteattr

import tinycss2
from django.core.exceptions import ValidationError

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
MAX_ELEMENTS = 20_000
MAX_DEPTH = 64
# Browsers give an SVG without its own size a 300 × 150 box.
DEFAULT_SIZE = (300, 150)

ELEMENTS = {
    "svg", "g", "defs", "symbol", "use", "title", "desc", "switch", "view", "a", "style",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath", "image", "marker", "pattern", "clipPath", "mask",
    "linearGradient", "radialGradient", "stop",
    "filter", "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite", "feConvolveMatrix",
    "feDiffuseLighting", "feDisplacementMap", "feDistantLight", "feDropShadow", "feFlood",
    "feFuncA", "feFuncB", "feFuncG", "feFuncR", "feGaussianBlur", "feImage", "feMerge",
    "feMergeNode", "feMorphology", "feOffset", "fePointLight", "feSpecularLighting", "feSpotLight",
    "feTile", "feTurbulence",
    "animate", "animateTransform", "animateMotion", "mpath",
}
ANIMATIONS = {"animate", "animateTransform", "animateMotion"}
# Embedded raster data is the only non-fragment reference kept, and only in <image>.
DATA_IMAGE = re.compile(r"data:image/(?:png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]*", re.IGNORECASE)
URL_FUNCTION = re.compile(r"url\s*\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
UNSAFE_VALUE = re.compile(r"(?:java|vb)script\s*:|expression\s*\(|-moz-binding|behavior\s*:", re.IGNORECASE)
LENGTH = re.compile(r"\s*([0-9]*\.?[0-9]+)\s*(px)?\s*$", re.IGNORECASE)


class Cleaner:
    def __init__(self):
        self.removed = 0
        self.count = 0

    # Markup -----------------------------------------------------------------

    def element(self, node, depth=0):
        self.count += 1
        if self.count > MAX_ELEMENTS or depth > MAX_DEPTH:
            raise ValidationError("The SVG is too complex.")
        for name in list(node.attrib):
            value = self.attribute(local(node.tag), name, node.attrib[name])
            if value is None:
                del node.attrib[name]
                self.removed += 1
            elif name == f"{{{XLINK_NS}}}href":
                del node.attrib[name]
                node.attrib.setdefault("href", value)
            else:
                node.attrib[name] = value
        if local(node.tag) == "style":
            node.text = self.stylesheet(node.text or "")
            for child in list(node):
                node.remove(child)
                self.removed += 1
        for child in list(node):
            if not isinstance(child.tag, str) or namespace(child.tag) != SVG_NS or local(child.tag) not in ELEMENTS:
                node.remove(child)
                self.removed += 1
            else:
                self.element(child, depth + 1)

    def attribute(self, tag, name, value):
        space, attr = namespace(name), local(name)
        if space == XML_NS:
            return value if attr in {"space", "lang"} else None
        if space == XLINK_NS:
            return self.reference(tag, value) if attr == "href" else None
        if space or attr.lower().startswith("on"):
            return None
        if attr == "href":
            return self.reference(tag, value)
        if tag in ANIMATIONS and attr == "attributeName" and (value.split(":")[-1].strip().lower() in {"href", "style"} or value.strip().lower().startswith("on")):
            return None
        if attr == "style":
            return self.declarations(value)
        if UNSAFE_VALUE.search(value) or not internal_urls(value):
            return None
        return value

    def reference(self, tag, value):
        value = value.strip()
        if value.startswith("#") or (tag == "image" and DATA_IMAGE.fullmatch(value)):
            return value
        return None

    # CSS --------------------------------------------------------------------

    def stylesheet(self, css):
        return self.rules(tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True))

    def rules(self, rules):
        output = []
        for rule in rules:
            if rule.type == "qualified-rule":
                output.append(f"{tinycss2.serialize(rule.prelude).strip()}{{{self.declarations(rule.content)}}}")
            elif rule.type == "at-rule" and rule.content is not None and rule.lower_at_keyword in {"media", "supports", "keyframes", "-webkit-keyframes"}:
                inner = tinycss2.parse_rule_list(rule.content, skip_comments=True, skip_whitespace=True)
                output.append(f"@{rule.at_keyword} {tinycss2.serialize(rule.prelude).strip()}{{{self.rules(inner)}}}")
            elif rule.type == "at-rule" and rule.content is not None and rule.lower_at_keyword == "font-face":
                output.append(f"@font-face{{{self.declarations(rule.content)}}}")
            else:
                # @import, @namespace and anything unknown or broken.
                self.removed += 1
        return "".join(output)

    def declarations(self, css):
        output = []
        for declaration in tinycss2.parse_declaration_list(css, skip_comments=True, skip_whitespace=True):
            if declaration.type != "declaration":
                self.removed += 1
                continue
            value = tinycss2.serialize(declaration.value)
            if UNSAFE_VALUE.search(value) or not safe_tokens(declaration.value) or not internal_urls(value):
                self.removed += 1
                continue
            output.append(f"{declaration.name}:{value.strip()}{' !important' if declaration.important else ''}")
        return ";".join(output)


def safe_tokens(tokens):
    for token in tokens:
        if token.type == "url" and not token.value.strip().startswith("#"):
            return False
        if token.type == "function":
            if token.lower_name in {"url", "image", "image-set", "-webkit-image-set", "src"}:
                if token.lower_name != "url" or not tinycss2.serialize(token.arguments).strip(" '\"").startswith("#"):
                    return False
            if not safe_tokens(token.arguments):
                return False
        if getattr(token, "content", None) and token.type in {"[] block", "() block", "{} block"} and not safe_tokens(token.content):
            return False
    return True


def internal_urls(value):
    return all(match.group(2).strip().startswith("#") for match in URL_FUNCTION.finditer(value))


def namespace(name):
    return name[1:].split("}", 1)[0] if name.startswith("{") else ""


def local(name):
    return name.split("}", 1)[1] if name.startswith("{") else name


def reject_declarations(data):
    """Expat would expand internal entities; a DOCTYPE has no place in an image."""
    parser = expat.ParserCreate()

    def refuse(*args):
        raise ValidationError("SVG files with a DOCTYPE or entity declarations are not accepted.")

    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    try:
        parser.Parse(data, True)
    except expat.ExpatError as exc:
        raise ValidationError("Invalid SVG: the file is not well-formed XML.") from exc


def adopt_namespace(node):
    """``<svg>`` without xmlns: every unqualified element is taken as SVG."""
    for item in node.iter():
        if isinstance(item.tag, str) and not item.tag.startswith("{"):
            item.tag = f"{{{SVG_NS}}}{item.tag}"


def dimension(value):
    match = LENGTH.match(value or "")
    return float(match.group(1)) if match else None


def size(root):
    width, height = dimension(root.get("width")), dimension(root.get("height"))
    box = [part for part in re.split(r"[\s,]+", (root.get("viewBox") or "").strip()) if part]
    try:
        box = [float(part) for part in box] if len(box) == 4 else None
    except ValueError:
        box = None
    if box and box[2] > 0 and box[3] > 0:
        if width and not height:
            height = width * box[3] / box[2]
        elif height and not width:
            width = height * box[2] / box[3]
        elif not width and not height:
            width, height = box[2], box[3]
    if not width or not height:
        return DEFAULT_SIZE
    return max(1, round(width)), max(1, round(height))


def clean_svg(data):
    """Return ``(svg_bytes, width, height, removed)`` for safe vector content.

    Raises ``ValidationError`` for anything that is not a well-formed SVG document.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    reject_declarations(data)
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        raise ValidationError("Invalid SVG: the file is not well-formed XML.") from exc
    if root.tag == "svg":
        adopt_namespace(root)
    if root.tag != f"{{{SVG_NS}}}svg":
        raise ValidationError("Invalid SVG: the root element must be <svg>.")
    cleaner = Cleaner()
    cleaner.element(root)
    width, height = size(root)
    output = serialize(root, top=True)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + output).encode("utf-8"), width, height, cleaner.removed


def serialize(node, top=False):
    """SVG namespace as the default one; only xml:* attributes keep a prefix."""
    parts = [f"<{local(node.tag)}"]
    if top:
        parts.append(f' xmlns="{SVG_NS}"')
    for name, value in node.attrib.items():
        parts.append(f" {'xml:' if namespace(name) == XML_NS else ''}{local(name)}={quoteattr(value)}")
    inner = escape(node.text or "") + "".join(serialize(child) for child in node)
    parts.append(f">{inner}</{local(node.tag)}>" if inner else " />")
    return "".join(parts) + escape(node.tail or "")
