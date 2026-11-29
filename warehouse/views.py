from django.db.models import Prefetch
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin, IsTechnicianOrAdmin
from warehouse.dashboard import build_dashboard
from warehouse.models import Location, Pallet, Shuttle, StockEvent
from warehouse.serializers import (
    LoadSerializer,
    LocationSerializer,
    PalletSerializer,
    ShuttleSerializer,
    StockEventSerializer,
    UnloadSerializer,
)
from warehouse.services import load_pallet, unload_pallet


class LocationListView(ListAPIView):
    """All 25 locations, each with is_occupied and its nested in-stock pallet."""

    serializer_class = LocationSerializer

    def get_queryset(self):
        instock = Pallet.objects.filter(
            status=Pallet.Status.IN_STOCK
        ).select_related("loaded_by")
        return Location.objects.prefetch_related(
            Prefetch("pallets", queryset=instock, to_attr="instock_pallets")
        ).order_by("row", "column")


class PalletListView(ListAPIView):
    """Pallets, filterable by ?status= and ?search= (pallet_number/barcode/item_name)."""

    serializer_class = PalletSerializer

    def get_queryset(self):
        qs = Pallet.objects.select_related("location", "loaded_by", "unloaded_by")
        status_param = self.request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param.upper())
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            from django.db.models import Q

            qs = qs.filter(
                Q(pallet_number__icontains=search)
                | Q(barcode__icontains=search)
                | Q(item_name__icontains=search)
            )
        return qs


class ShuttleView(APIView):
    """The single shuttle object."""

    def get(self, request):
        shuttle = Shuttle.objects.order_by("identifier").first()
        if shuttle is None:
            return Response(
                {"detail": "No shuttle configured.", "code": "no_shuttle"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(ShuttleSerializer(shuttle).data)


class LoadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = LoadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet = load_pallet(serializer.validated_data, request.user)
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class UnloadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = UnloadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet = unload_pallet(serializer.validated_data, request.user)
        return Response(PalletSerializer(pallet).data, status=status.HTTP_200_OK)


class DashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        return Response(build_dashboard())


class EventsView(APIView):
    """Recent stock events, newest first. ?limit= default 20, max 100."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        try:
            limit = int(request.query_params.get("limit", 20))
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 100))
        events = (
            StockEvent.objects.select_related("pallet", "location", "user")
            .order_by("-created_at")[:limit]
        )
        return Response(StockEventSerializer(events, many=True).data)
