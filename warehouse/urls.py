from django.urls import path

from warehouse.views import (
    DashboardView,
    EventsView,
    LoadView,
    LocationListView,
    PalletListView,
    ShuttleView,
    UnloadView,
)

urlpatterns = [
    path("locations/", LocationListView.as_view(), name="locations"),
    path("pallets/", PalletListView.as_view(), name="pallets"),
    path("operations/load/", LoadView.as_view(), name="load"),
    path("operations/unload/", UnloadView.as_view(), name="unload"),
    path("shuttle/", ShuttleView.as_view(), name="shuttle"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("events/", EventsView.as_view(), name="events"),
]
