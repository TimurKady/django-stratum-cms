"""Identical hot-HTML probe for an exported source tree or the working checkout."""
import argparse, json, os, statistics, sys, time
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser()
p.add_argument('source');p.add_argument('label');p.add_argument('--strict',action='store_true')
p.add_argument('--output-dir',type=Path,default=Path('.local'))
a=p.parse_args()
sys.path.insert(0,str(Path(a.source).resolve()))
os.environ['DJANGO_SETTINGS_MODULE']='tests.settings'
import django
django.setup()
from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from cms.models import SiteConfiguration, WebPage, WebPagePlacement, Area
settings.TRANSLATOR_AUTOMATIC_ENABLED=False
connection.settings_dict.setdefault('TEST',{}).update(MIGRATE=True,NAME='test_cms_perf_'+a.label.replace('-','_'))
db=connection.creation.create_test_db(verbosity=0,autoclobber=True,serialize=False)
try:
    config=SiteConfiguration.get_solo();config.site_up=True;config.languages='en';config.save()
    root=WebPage.objects.create(title='Home',slug=None)
    section=WebPage.objects.create(title='Section',slug='section',parent=root)
    page=WebPage.objects.create(title='About',slug='about',parent=section)
    WebPagePlacement.objects.create(page=page,area=Area.NAV)
    for i in range(10):
        sibling=WebPage.objects.create(title=f'Link {i}',slug=f'link-{i}',parent=root)
        WebPagePlacement.objects.create(page=sibling,area=Area.NAV)
    host='example.test'
    if a.strict:
        from cms.models import SiteProfile
        SiteProfile.objects.create(root=root,canonical_host='a.test',title='Brand A')
        host='a.test'
    client=Client()
    url='/en/section/about/'
    for _ in range(10):
        assert client.get(url,HTTP_HOST=host).status_code==200
    with CaptureQueriesContext(connection) as queries:
        response=client.get(url,HTTP_HOST=host)
    captured=list(queries.captured_queries)
    from cms.services.cache_builder import WebPageCacheBuilder
    with patch.object(WebPageCacheBuilder,'rebuild_cache',side_effect=AssertionError('must be a hot hit')):
        samples=[]
        for _ in range(150):
            started=time.perf_counter()
            assert client.get(url,HTTP_HOST=host).status_code==200
            samples.append((time.perf_counter()-started)*1000)
    result={'label':a.label,'database':connection.vendor,'mode':'strict' if a.strict else 'legacy','samples':len(samples),
        'sql_count':len(captured),'median_ms':round(statistics.median(samples),3),'p95_ms':round(sorted(samples)[142],3),
        'queries':[q['sql'] for q in captured]}
    a.output_dir.mkdir(parents=True,exist_ok=True)
    (a.output_dir / ('perf-'+a.label+'.json')).write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='queries'}))
finally:
    connection.creation.destroy_test_db(db,verbosity=0)
