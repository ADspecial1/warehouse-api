"""Dashboard aggregation.

History is DERIVED from Pallet records, never stored, so it can never drift from
the live map. For each of the last 6 calendar days (Asia/Kolkata) we count pallets
in stock at 23:59:59; for today we count at `now`, so today's value always equals
the current occupancy.
"""

from datetime import datetime, time, timedelta

from django.db.models import Q, Sum
from django.utils import timezone

from warehouse.models import Location, Pallet, StockEvent
from warehouse.serializers import PalletSerializer, StockEventSerializer


def _occupied_at(t):
    """Pallets in stock at instant t: loaded_at <= t AND (unloaded_at IS NULL OR unloaded_at > t)."""
    return (
        Pallet.objects.filter(loaded_at__lte=t)
        .filter(Q(unloaded_at__isnull=True) | Q(unloaded_at__gt=t))
        .count()
    )


def _history(capacity):
    now = timezone.now()
    local_now = timezone.localtime(now)
    tz = local_now.tzinfo
    today = local_now.date()

    entries = []
    for days_ago in range(6, 0, -1):  # 6 past calendar days, oldest first
        day = today - timedelta(days=days_ago)
        t = timezone.make_aware(datetime.combine(day, time(23, 59, 59)), tz)
        occ = _occupied_at(t)
        entries.append({"date": day.isoformat(), "occupied": occ, "free": capacity - occ})

    occ = _occupied_at(now)  # today, live
    entries.append({"date": today.isoformat(), "occupied": occ, "free": capacity - occ})
    return entries


def build_dashboard():
    capacity = Location.objects.filter(is_transfer_point=False).count()
    instock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
    occupied = instock.count()
    free = capacity - occupied
    total_quantity = instock.aggregate(total=Sum("quantity"))["total"] or 0
    occupancy_percent = round(occupied / capacity * 100, 1) if capacity else 0.0

    occupancy_by_row = []
    for row in range(1, 6):
        total = Location.objects.filter(row=row, is_transfer_point=False).count()
        occ = instock.filter(location__row=row).count()
        occupancy_by_row.append({"row": row, "occupied": occ, "total": total})

    oldest = instock.select_related("location", "loaded_by").order_by("loaded_at")[:5]
    recent = (
        StockEvent.objects.select_related("pallet", "location", "user")
        .order_by("-created_at")[:10]
    )

    return {
        "capacity": capacity,
        "occupied": occupied,
        "free": free,
        "occupancy_percent": occupancy_percent,
        "total_quantity_in_stock": total_quantity,
        "history": _history(capacity),
        "oldest_pallets": PalletSerializer(oldest, many=True).data,
        "occupancy_by_row": occupancy_by_row,
        "recent_events": StockEventSerializer(recent, many=True).data,
    }
