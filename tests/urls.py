from django.contrib import admin
from django.urls import include, path

from cms.views.seo import RobotsView, SitemapView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("treenode/", include(("treenode.urls", "treenode"), namespace="treenode")),
    path("robots.txt", RobotsView.as_view(), name="robots_txt"),
    path("sitemap.xml", SitemapView.as_view(), name="sitemap"),
    path("", include("cms.urls")),
]
