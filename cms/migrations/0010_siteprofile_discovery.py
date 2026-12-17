# Additive (CMS discovery, issue #8): empty values keep the current robots.txt and no llms.txt.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('cms', '0009_materialize_site_profiles'),
    ]

    operations = [
        migrations.AddField(
            model_name='siteprofile',
            name='robots_txt',
            field=models.TextField(blank=True, db_default='', default='', help_text='Rules for search engine crawlers on this site. Empty: the automatic robots.txt. Required CMS restrictions and the Sitemap line are always added.', verbose_name='robots.txt'),
        ),
        migrations.AddField(
            model_name='siteprofile',
            name='llms_txt',
            field=models.TextField(blank=True, db_default='', default='', help_text='Markdown or plain text for AI agents: what the site is, guidance and links. Empty: no llms.txt (404). Not a replacement for robots.txt or access control.', verbose_name='llms.txt'),
        ),
    ]
