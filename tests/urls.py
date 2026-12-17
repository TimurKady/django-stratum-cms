from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from cms.views.seo import LlmsView, RobotsView, SitemapView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("treenode/", include(("treenode.urls", "treenode"), namespace="treenode")),
    path("robots.txt", RobotsView.as_view(), name="robots_txt"),
    path("sitemap.xml", SitemapView.as_view(), name="sitemap"),
    path("llms.txt", LlmsView.as_view(), name="llms_txt"),
    path("", include("cms.urls")),
]
if settings.DEBUG:
    urlpatterns = static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) + urlpatterns
