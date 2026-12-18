# CMS 1.4.0: template library catalogue (additive; no existing row or column changes).

import django.db.models.deletion
from django.db import migrations, models

# Frozen copy of the initial categories; editors may rename, reorder or delete them later.
INITIAL_CATEGORIES = (
    ("hero", "Hero"),
    ("content", "Content"),
    ("layout", "Layout"),
    ("cards", "Cards"),
    ("data", "Data"),
    ("process", "Process"),
    ("cta", "CTA"),
    ("forms", "Forms"),
    ("navigation", "Navigation"),
    ("custom", "Custom"),
)


def seed_categories(apps, schema_editor):
    category = apps.get_model("cms", "TemplateCategory")
    for position, (slug, name) in enumerate(INITIAL_CATEGORIES):
        if not category.objects.filter(models.Q(slug=slug) | models.Q(name=name)).exists():
            category.objects.create(slug=slug, name=name, position=position)


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0011_siteprofile_base_font_size'),
    ]

    operations = [
        migrations.CreateModel(
            name='TemplateCategory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(help_text='Stable identifier used by declarative defaults and JSON export.', max_length=60, unique=True)),
                ('name', models.CharField(max_length=80, unique=True)),
                ('position', models.PositiveIntegerField(default=0)),
            ],
            options={
                'verbose_name': 'template category',
                'verbose_name_plural': 'template categories',
                'ordering': ('position', 'name'),
            },
        ),
        migrations.CreateModel(
            name='TemplateMeta',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('block', 'Block template'), ('layout', 'Page layout')], max_length=16)),
                ('key', models.CharField(help_text='PageBlock.template or WebPage.template value; read-only.', max_length=255)),
                ('display_name', models.CharField(blank=True, help_text='Custom templates use BlockTemplate.name instead.', max_length=160)),
                ('description', models.TextField(blank=True)),
                ('archived', models.BooleanField(default=False)),
                ('thumbnail', models.CharField(blank=True, help_text='Image from the Media library shown on the catalogue card.', max_length=500)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('category', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='templates', to='cms.templatecategory')),
            ],
            options={
                'verbose_name': 'template catalogue entry',
                'verbose_name_plural': 'template catalogue entries',
                'ordering': ('kind', 'key'),
                'constraints': [models.UniqueConstraint(fields=('kind', 'key'), name='cms_template_meta_kind_key')],
            },
        ),
        migrations.RunPython(seed_categories, migrations.RunPython.noop),
    ]
