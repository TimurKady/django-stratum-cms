from django.db import migrations, models


class Migration(migrations.Migration):
    """Per-site contact form settings (1.5.0). Defaults keep every existing site unchanged: the form is off."""

    dependencies = [("cms", "0012_template_library")]

    operations = [
        migrations.AddField("siteprofile", "contact_form_enabled", models.BooleanField(
            default=False, db_default=False, verbose_name="Enable contact form",
            help_text="Shows the contact form (a modal window) on this site. Needs a canonical host, a recipient and CMS_CONTACT_DELIVERY in the host project.")),
        migrations.AddField("siteprofile", "contact_recipient", models.EmailField(
            max_length=254, blank=True, default="", db_default="", verbose_name="Recipient email",
            help_text="Where messages from this site's contact form are delivered. Never shown to visitors or sent to the browser.")),
        migrations.AddField("siteprofile", "contact_subject_prefix", models.CharField(
            max_length=60, blank=True, default="", db_default="", verbose_name="Email subject prefix",
            help_text="Starts the subject of every message from this site, for example [Operanda].")),
        migrations.AddField("siteprofile", "contact_privacy_url", models.CharField(
            max_length=255, blank=True, default="", db_default="", verbose_name="Privacy notice",
            help_text="Page or address of the privacy notice linked under the form: /{lang}/privacy/ or https://example.com/privacy/. "
                      "{lang} becomes the visitor's language. Empty: no link.")),
    ]
