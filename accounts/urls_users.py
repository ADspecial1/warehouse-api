from django.urls import path

from accounts.admin_views import (
    UserDetailView,
    UserListCreateView,
    UserSetPasswordView,
)

urlpatterns = [
    path("", UserListCreateView.as_view(), name="users"),
    path("<int:pk>/", UserDetailView.as_view(), name="user-detail"),
    path("<int:pk>/set-password/", UserSetPasswordView.as_view(), name="user-set-password"),
]
