"""Match the PostgreSQL prefix-search index without backend-dependent state."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("cms", "0005_translation_freshness")]

    operations = [
        migrations.RemoveIndex(model_name="webpage", name="idx_webpage_path"),
        migrations.AddIndex(
            model_name="webpage",
            index=models.Index(fields=["_path"], name="idx_webpage_path_ops", opclasses=["text_pattern_ops"]),
        ),
    ]
