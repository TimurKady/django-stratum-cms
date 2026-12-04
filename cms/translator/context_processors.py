"""Context processors for the translator app."""

from django.conf import settings

from .services import translate


class TranslatorContextBuilder:
    """Build translator-related context for templates."""

    def __init__(self, request):
        """Store request instance for language resolution."""
        self.request = request

    def get_lang(self) -> str:
        """Return target language using request fields or Django settings."""
        lang = getattr(self.request, "lang", None) or getattr(self.request, "LANGUAGE_CODE", None)
        if lang:
            return lang[:2]
        return getattr(settings, "LANGUAGE_CODE", "en")[:2]

    def build(self) -> dict:
        """Return context with template translation helper."""
        request_translate = getattr(self.request, "translate", None)
        if request_translate:
            return {"translate": request_translate}

        lang = self.get_lang()

        def template_translate(text, override=None):
            return translate(text, (override or lang)[:2])

        return {"translate": template_translate}


def translator(request):
    """Expose translate helper in templates."""
    return TranslatorContextBuilder(request).build()


# The End
