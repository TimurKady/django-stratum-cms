"""Public CMS routes: language root redirect and the catch-all page view.

Include last in the host project's root URLconf, after every project route:
    path("", include("cms.urls")),
"""

from django.urls import include, path, re_path

from cms.views.page import page_view, root_redirect_view

app_name = "cms"

lang_urlpatterns = [
    re_path(r"^(?P<url>.*)$", page_view, name="page-view"),
]

urlpatterns = [
    path("", root_redirect_view, name="root_redirect"),
    re_path(r"^(?P<lang>[a-z]{2})/", include(lang_urlpatterns)),
]
