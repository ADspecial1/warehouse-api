from django.contrib import admin
from django.urls import include, path

from config.views import health, root

urlpatterns = [
    path("", root),
    path("admin/", admin.site.urls),
    path("health/", health),
    path("api/auth/", include("accounts.urls")),
    path("api/users/", include("accounts.urls_users")),
    path("api/", include("warehouse.urls")),
]
