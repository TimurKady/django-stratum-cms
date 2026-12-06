# -*- coding: utf-8 -*-
"""
Translation service layer with backend abstraction.

Supports automatic retrieval, storage, and generation of translations using
pluggable engines.

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

import copy
import hashlib
import json
import logging
import re
from dataclasses import dataclass

from django.conf import settings
from django.views.decorators.debug import sensitive_variables
from .config import runtime_settings, client_options
from django.db import IntegrityError, connection, transaction

from . import state
from .models import TranslationEntry

logger = logging.getLogger(__name__)

PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{0,63})\}")


def get_system_instruction() -> str:
    """Return the system instruction of the OpenAI backend (``TRANSLATOR_SYSTEM_INSTRUCTION``).

    The text may use ``{language}`` (the target language name). Missing setting = the
    translation is unavailable: the interactive path returns the source text, a batch fails.
    """
    text = str(runtime_settings()["TRANSLATOR_SYSTEM_INSTRUCTION"] or "")
    if not text.strip():
        raise LookupError("TRANSLATOR_SYSTEM_INSTRUCTION is not configured")
    return text


def render_instruction(text: str, **values: object) -> str:
    """Substitute each ``{name}`` once; substituted values are never re-scanned."""
    return PLACEHOLDER.sub(lambda match: str(values[match.group(1)]) if match.group(1) in values else match.group(0),
                           text)


LANGUAGE_NAMES = {
    "en": "English",
    "ru": "Russian",
    "tr": "Turkish",
    "uz": "Uzbek",
    "kz": "Kazakh",
}


class TranslationDirectionResolver:
    """Resolve source and target language direction for translations."""

    def normalize_lang(self, lang: str | None) -> str:
        """Return normalized two-letter language code."""
        if not lang:
            return "en"
        return lang.lower().split("-")[0]

    def get_source_lang(self) -> str:
        """Return source site language from Django settings."""
        return self.normalize_lang(getattr(settings, "LANGUAGE_CODE", "en"))

    def get_target_lang(self, lang: str | None) -> str:
        """Return normalized target language from incoming request context."""
        return self.normalize_lang(lang)

    def should_translate(self, source_lang: str, target_lang: str) -> bool:
        """Return True only when language direction requires translation."""
        return source_lang != target_lang


# Strict Structured Output for the translator reply ``{"lang": ..., "translated": ...}``.
TRANSLATION_TEXT_FORMAT = {
    "format": {
        "type": "json_schema",
        "name": "cp_translation",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"lang": {"type": "string"}, "translated": {"type": "string"}},
            "required": ["lang", "translated"],
            "additionalProperties": False,
        },
    }
}


def build_translation_request_options() -> dict:
    """Return the model contract shared by the synchronous and the Batch Responses payloads."""
    config = runtime_settings()
    return {
        "model": config["OPENAI_TRANSLATION_MODEL"],
        "text": copy.deepcopy(TRANSLATION_TEXT_FORMAT),
    }


def parse_translated_payload(content) -> str | None:
    """Return ``translated`` only from a JSON object holding it as a nonempty string, else None."""
    if not isinstance(content, str) or not content.strip():
        return None
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    translated = data.get("translated")
    if not isinstance(translated, str) or not translated.strip():
        return None
    return translated


@dataclass(frozen=True)
class TranslationResult:
    """Backend outcome: ``ok`` is False when ``text`` is only the source-text UI fallback."""

    text: str
    ok: bool


class TranslationBackend:
    """Abstract base class for translation backends."""

    def translate(self, text: str, lang: str, context: dict | None = None) -> str:
        """Perform text translation via API."""
        raise NotImplementedError("Subclasses must implement translate()")

    def translate_result(self, text: str, lang: str, context: dict | None = None) -> TranslationResult:
        """Return the translation with its success signal; plain backends always succeed."""
        return TranslationResult(text=self.translate(text, lang, context=context), ok=True)


class OpenAIBackend(TranslationBackend):
    """Translation backend using OpenAI Responses API."""

    def translate(self, text: str, lang: str, context: dict | None = None) -> str:
        """Perform text translation via API, returning the source text on any failure."""
        return self.translate_result(text, lang, context=context).text

    @sensitive_variables()
    def translate_result(self, text: str, lang: str, context: dict | None = None) -> TranslationResult:
        """Translate via the Responses API; every failure is a non-cacheable source-text fallback."""
        fallback = TranslationResult(text=text, ok=False)
        try:
            from openai import APIConnectionError, OpenAI, OpenAIError
            try:
                from openai import APITimeoutError
            except ImportError:
                APITimeoutError = None
        except ModuleNotFoundError:
            self._record_failure_context(context=context, lang=lang, error_type="sdk_unavailable")
            logger.warning("OpenAI SDK is not installed. Returning source text.")
            return fallback

        timeout_error_types = tuple(error for error in (APITimeoutError,) if error is not None)

        lang_name = LANGUAGE_NAMES.get(lang, lang)
        try:
            system_msg = render_instruction(get_system_instruction(), language=lang_name)
        except Exception as e:  # Like every backend failure: never fail the caller.
            self._record_failure_context(context=context, lang=lang, error_type="instruction_unavailable")
            logger.warning("Translation instruction is unavailable for lang '%s'. Returning source text. Error: %s",
                           lang, e)
            return fallback

        try:
            client = OpenAI(**client_options())
            rsp = client.responses.create(
                **build_translation_request_options(),
                input=[
                    {
                        "role": "system",
                        "content": [{"type": "input_text", "text": system_msg}],
                    },
                    {
                        "role": "user",
                        "content": [{"type": "input_text", "text": text}],
                    },
                ],
            )

            status = getattr(rsp, "status", None)
            if status is not None and status != "completed":
                return self._invalid_response(context=context, lang=lang, fallback=fallback,
                                              reason=f"status={status}")
            translated = parse_translated_payload(self._extract_output_text(rsp))
            if translated is None:
                return self._invalid_response(context=context, lang=lang, fallback=fallback,
                                              reason="missing or malformed 'translated'")
            return TranslationResult(text=translated, ok=True)

        except timeout_error_types as e:
            self._record_failure_context(context=context, lang=lang, error_type="api_timeout")
            logger.warning(
                "OpenAI translation timeout for lang '%s'. Returning source text. Error: %s",
                lang,
                type(e).__name__,
            )
            return fallback
        except APIConnectionError as e:
            self._record_failure_context(context=context, lang=lang, error_type="api_connection")
            logger.warning(
                "OpenAI translation connection error for lang '%s'. Returning source text. Error: %s",
                lang,
                type(e).__name__,
            )
            return fallback
        except (OpenAIError, Exception) as e:
            self._record_failure_context(context=context, lang=lang, error_type="openai_error")
            logger.warning(
                "Translation failed for lang '%s'. Returning source text. Error: %s",
                lang,
                type(e).__name__,
            )
            return fallback

    def _invalid_response(self, *, context: dict | None, lang: str, fallback: TranslationResult,
                          reason: str) -> TranslationResult:
        """Record and log an unusable provider reply, then return the source-text fallback."""
        self._record_failure_context(context=context, lang=lang, error_type="invalid_response")
        logger.warning("Translation response is unusable for lang '%s' (%s). Returning source text.", lang, reason)
        return fallback

    def _record_failure_context(self, *, context: dict | None, lang: str, error_type: str) -> None:
        """Append translation failure metadata so calling layers can inspect fallback reasons."""
        if not isinstance(context, dict):
            return
        collector = context.get("translation_failures")
        if not isinstance(collector, list):
            return
        collector.append(
            {
                "entity": context.get("entity", ""),
                "lang": context.get("lang", lang),
                "path": context.get("path", ""),
                "source_hash": context.get("source_hash", ""),
                "error_type": error_type,
            }
        )

    @staticmethod
    def _extract_output_text(response) -> str:
        """Return aggregated text output from a Responses API payload ("" when there is none)."""
        if getattr(response, "output_text", None):
            return response.output_text

        segments = []
        output = getattr(response, "output", None) or []
        for block in output:
            contents = getattr(block, "content", None) or []
            for piece in contents:
                text = getattr(piece, "text", None)
                if text:
                    segments.append(text)
        return "".join(segments)


class MockBackend(TranslationBackend):
    """Fallback backend that simulates translation."""

    def translate(self, text: str, lang: str, context: dict | None = None) -> str:
        """Perform text translation via API."""
        return f"[translate:{lang}] {text}"


BACKEND_MAP = {
    "openai": OpenAIBackend(),
    "mock": MockBackend(),
}

_DIRECTION_RESOLVER = TranslationDirectionResolver()


def get_translation_hash(text: str) -> str:
    """Generate a consistent hash for translation input."""
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def lock_translation_keys(keys) -> None:
    """Take transaction-scoped locks on ``(text, lang)`` dictionary keys, in one global order (#49).

    Every writer that decides a key's authoritative value -- operator approval/refresh and the final
    write of synchronous or Batch materialization -- holds these locks first, then any i18n row
    locks, and re-reads the dictionary while holding them. A key without a ``TranslationEntry`` row
    has nothing to ``SELECT ... FOR UPDATE``, hence PostgreSQL advisory locks. Must run inside
    ``transaction.atomic``; a no-op on other database vendors.
    """
    if connection.vendor != "postgresql":
        return
    lock_ids = sorted({
        int(hashlib.md5(f"cp.translator:{get_translation_hash(text)}:{lang}".encode("utf-8")).hexdigest()[:15], 16)
        for text, lang in keys
    })
    with connection.cursor() as cursor:
        for lock_id in lock_ids:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_id])


def current_translation(text: str, lang: str) -> TranslationEntry | None:
    """Return the dictionary row for ``(text, lang)`` read fresh from the database (no access write)."""
    return TranslationEntry.objects.filter(hash=get_translation_hash(text), lang=lang).first()


def store_generated_translation(*, text: str, lang: str, translated: str, model: str) -> TranslationEntry:
    """Persist a successful provider translation unless any entry already owns ``(hash, lang)``.

    Shared by the synchronous and Batch paths: an existing row (approved or generated) is never
    overwritten by provider output, so the first stored value stays the single authority.
    """
    translation_hash = get_translation_hash(text)
    try:
        with transaction.atomic():
            lock_translation_keys([(text, lang)])  # Serialize with a concurrent approval of this key.
            return TranslationEntry.objects.create(
                hash=translation_hash, source_text=text, lang=lang, translated=translated, model=model,
            )
    except IntegrityError:
        entry = TranslationEntry.objects.filter(hash=translation_hash, lang=lang).first()
        if entry is None:
            raise
        return entry


def translate(text: str, lang: str, context: dict | None = None) -> str:
    """Retrieve or generate a translation for input text and target language."""
    source_lang = _DIRECTION_RESOLVER.get_source_lang()
    target_lang = _DIRECTION_RESOLVER.get_target_lang(lang)
    if not _DIRECTION_RESOLVER.should_translate(source_lang, target_lang):
        return text
    if not state.TRANSLATOR_READY:
        collector = context.get("translation_failures") if isinstance(context, dict) else None
        if isinstance(collector, list):
            collector.append({
                "entity": context.get("entity", ""),
                "lang": target_lang,
                "path": context.get("path", ""),
                "source_hash": context.get("source_hash", get_translation_hash(text)),
                "error_type": "translator_not_ready",
            })
        return text

    translation_hash = get_translation_hash(text)
    entity = TranslationEntry.get_translation(hash=translation_hash, lang=target_lang)
    if entity:
        return entity.translated

    config = runtime_settings()
    if not config["TRANSLATOR_AUTOMATIC_ENABLED"]:
        return text
    backend_name = config["DEFAULT_TRANSLATION_ENGINE"]
    backend = BACKEND_MAP[backend_name]
    result = backend.translate_result(text, target_lang, context=context)
    if not result.ok:
        # Source-text UI fallback only: never persisted, so the next request retries the provider.
        return result.text
    # Another worker (or an operator approval) may have stored this key meanwhile: that row wins.
    return store_generated_translation(text=text, lang=target_lang, translated=result.text,
                                       model=backend_name).translated


# The End
