from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("cms", "0001_initial")]
    operations = [migrations.AddField(
        model_name="siteconfiguration", name="translator_api_key_encrypted",
        field=models.TextField(blank=True, default="", editable=False, serialize=False),
    )]
