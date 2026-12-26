from django.contrib import admin
from django.urls import include, path

from matches.views import Login

urlpatterns = [
    path("admin/login/", Login.as_view()),
    path("admin/", admin.site.urls),
    path("", include("matches.urls")),
]
