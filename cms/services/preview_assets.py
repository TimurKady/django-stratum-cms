"""Embed the packaged public icon font in opaque-origin sandbox previews."""
from base64 import b64encode
from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=1)
def preview_icon_font():
    path = files("cms").joinpath("static/website/vendors/bootstrap-icons/font/fonts/bootstrap-icons.woff2")
    return "data:font/woff2;base64," + b64encode(path.read_bytes()).decode("ascii")
