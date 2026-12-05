from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("cms", "0004_unique_library_file")]
    operations = [
        migrations.AddField(model_name="pageblocki18n", name="source_fingerprint", field=models.CharField(blank=True, editable=False, max_length=64, null=True)),
        migrations.AddField(model_name="blockitemi18n", name="source_fingerprint", field=models.CharField(blank=True, editable=False, max_length=64, null=True)),
    ]
