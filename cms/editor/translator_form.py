"""Administrative form for the existing OpenAI translator settings."""
from copy import deepcopy
from cryptography.fernet import InvalidToken

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.views.decorators.debug import sensitive_variables
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget, UnfoldAdminTextareaWidget, UnfoldAdminPasswordWidget, UnfoldAdminIntegerFieldWidget, UnfoldAdminDecimalFieldWidget

from cms.translator.config import DEFAULTS, api_key, cipher, encrypt_api_key, runtime_settings


class TranslatorForm(forms.Form):
    DEFAULT_TRANSLATION_ENGINE = forms.ChoiceField(label="Synchronous engine", choices=(("openai", "OpenAI"), ("mock", "Mock (existing test engine)")), widget=UnfoldAdminSelectWidget)
    WEBSITE_TRANSLATION_MODE = forms.ChoiceField(label="Mode", choices=(("sync", "Synchronous"), ("batch", "Batch")), widget=UnfoldAdminSelectWidget,
        help_text="Batch uses the existing OpenAI Batch API. Mode changes apply to new jobs; submitted batches continue to be polled.")
    TRANSLATOR_AUTOMATIC_ENABLED = forms.BooleanField(label="Automatic translation enabled", required=False,
        help_text="Disabling stops new automatic translation and materialization. Existing translations remain available; submitted batches can finish.")
    OPENAI_TRANSLATION_MODEL = forms.CharField(label="Model ID", required=False, widget=UnfoldAdminTextInputWidget)
    OPENAI_PROJECT = forms.CharField(label="OpenAI project", required=False, widget=UnfoldAdminTextInputWidget)
    TRANSLATOR_SYSTEM_INSTRUCTION = forms.CharField(label="System prompt", required=False, widget=UnfoldAdminTextareaWidget,
        help_text="Existing instruction format; {language} is substituted with the target language name.")
    OPENAI_TRANSLATION_REASONING_EFFORT = forms.CharField(label="Reasoning effort", required=False, widget=UnfoldAdminTextInputWidget,
        help_text="Use a value supported by the selected model. The existing Responses request format is preserved.")
    OPENAI_TRANSLATION_TIMEOUT = forms.FloatField(label="Timeout (seconds)", required=False, min_value=0, widget=UnfoldAdminDecimalFieldWidget,
        help_text="Blank preserves the SDK's None timeout (no timeout).")
    OPENAI_TRANSLATION_MAX_RETRIES = forms.IntegerField(label="Retries", min_value=0, widget=UnfoldAdminIntegerFieldWidget)
    OPENAI_TRANSLATION_BATCH_WINDOW = forms.ChoiceField(label="Batch completion window", choices=(("24h", "24h"),), widget=UnfoldAdminSelectWidget)
    api_key = forms.CharField(label="Replace API key", required=False, widget=UnfoldAdminPasswordWidget(attrs={"autocomplete": "new-password"}, render_value=False),
        help_text="Blank keeps the current key. The stored value is never displayed.")
    reset_api_key = forms.BooleanField(label="Return to the server API key", required=False)
    fieldsets = (
        ("Translator", {"classes": ("tab",), "fields": ("TRANSLATOR_AUTOMATIC_ENABLED", "DEFAULT_TRANSLATION_ENGINE", "WEBSITE_TRANSLATION_MODE", "OPENAI_TRANSLATION_MODEL", "OPENAI_PROJECT", "api_key", "reset_api_key")}),
        ("System prompt", {"classes": ("tab",), "fields": ("TRANSLATOR_SYSTEM_INSTRUCTION",)}),
        ("Request parameters", {"classes": ("tab",), "fields": ("OPENAI_TRANSLATION_REASONING_EFFORT", "OPENAI_TRANSLATION_TIMEOUT", "OPENAI_TRANSLATION_MAX_RETRIES", "OPENAI_TRANSLATION_BATCH_WINDOW")}),
    )

    def __init__(self, *args, instance, **kwargs):
        self.instance = instance
        super().__init__(*args, initial=runtime_settings(), **kwargs)

    @sensitive_variables()
    def clean(self):
        data = super().clean()
        if data.get("api_key") and data.get("reset_api_key"):
            raise ValidationError("Choose replacement or server key, not both.")
        try:
            cipher()
        except (ValueError, TypeError):
            raise ValidationError("Translator encryption configuration is invalid. Correct the server encryption key.") from None
        if (data.get("DEFAULT_TRANSLATION_ENGINE") == "openai" or data.get("WEBSITE_TRANSLATION_MODE") == "batch") and data.get("TRANSLATOR_AUTOMATIC_ENABLED"):
            for name in ("OPENAI_TRANSLATION_MODEL", "TRANSLATOR_SYSTEM_INSTRUCTION"):
                if not data.get(name):
                    self.add_error(name, "Required for automatic OpenAI translation.")
            try:
                key_available = data.get("api_key") or (getattr(settings, "OPENAI_API_KEY", "") if data.get("reset_api_key") else api_key())
            except InvalidToken:
                self.add_error("api_key", "Stored key cannot be decrypted. Replace it or restore the server encryption key.")
                key_available = False
            if not key_available:
                self.add_error("api_key", "Configure an API key before enabling automatic OpenAI translation.")
        if not isinstance(self.instance.metadata or {}, dict) or not isinstance((self.instance.metadata or {}).get("translator", {}), dict):
            raise ValidationError("Translator configuration must be a JSON object.")
        return data

    @sensitive_variables()
    def save(self):
        metadata = deepcopy(self.instance.metadata or {})
        metadata["translator"] = {name: self.cleaned_data[name] for name in DEFAULTS}
        self.instance.metadata = metadata
        if self.cleaned_data["reset_api_key"]:
            self.instance.translator_api_key_encrypted = ""
        elif self.cleaned_data["api_key"]:
            self.instance.translator_api_key_encrypted = encrypt_api_key(self.cleaned_data["api_key"])
        elif not self.instance.translator_api_key_encrypted and getattr(settings, "OPENAI_API_KEY", ""):
            self.instance.translator_api_key_encrypted = encrypt_api_key(settings.OPENAI_API_KEY)
        self.instance.save()
        return self.instance

    @sensitive_variables()
    def check_connection(self):
        if self.cleaned_data["DEFAULT_TRANSLATION_ENGINE"] != "openai" and self.cleaned_data["WEBSITE_TRANSLATION_MODE"] != "batch":
            raise ValidationError("Mock has no external provider to test. Select OpenAI for a real connection check.")
        try:
            from openai import OpenAI
        except ModuleNotFoundError:
            raise ValidationError("Install the CMS translator extra to use OpenAI.") from None
        try:
            key = self.cleaned_data["api_key"] or (getattr(settings, "OPENAI_API_KEY", "") if self.cleaned_data["reset_api_key"] else api_key())
        except InvalidToken:
            raise ValidationError("Stored key cannot be decrypted. Replace it or restore the server encryption key.") from None
        if not key or not self.cleaned_data["OPENAI_TRANSLATION_MODEL"]:
            raise ValidationError("Configure the API key and model before checking the provider.")
        try:
            with OpenAI(api_key=key, project=self.cleaned_data["OPENAI_PROJECT"] or None,
                        timeout=self.cleaned_data["OPENAI_TRANSLATION_TIMEOUT"], max_retries=0) as client:
                client.models.retrieve(self.cleaned_data["OPENAI_TRANSLATION_MODEL"])
        except Exception:
            # Provider error bodies may contain credentials. Never return/log them.
            raise ValidationError("Provider check failed. Verify the key, project, model access and network.") from None
