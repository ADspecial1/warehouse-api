"""Load/unload business logic.

Both operations run in a single `transaction.atomic()` and lock the target
Location with `select_for_update()`, so on Postgres two technicians racing for
the same cell serialise. Explicit in-lock pre-checks produce precise 409 codes.
The DB-level partial unique constraints are the real guard (they also cover
SQLite, where `select_for_update` is a no-op); any `IntegrityError` that slips
through is mapped back to the same 409 codes as a safety net.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from warehouse.models import Location, Pallet, Shuttle, StockEvent


class BusinessError(APIException):
    """Carries an explicit status code + machine code into the error envelope."""

    def __init__(self, status_code, code, detail):
        self.status_code = status_code
        self.default_code = code
        super().__init__(detail=detail, code=code)


def _conflict(code, detail):
    return BusinessError(status.HTTP_409_CONFLICT, code, detail)


def _get_locked_location(location_code):
    try:
        return Location.objects.select_for_update().get(code=location_code)
    except Location.DoesNotExist:
        raise BusinessError(
            status.HTTP_400_BAD_REQUEST,
            "location_not_found",
            f"Location '{location_code}' does not exist.",
        )


def _map_integrity_error(exc):
    """Best-effort map of a partial-unique IntegrityError to a 409 code."""
    msg = str(exc).lower()
    if "per_location" in msg or "location" in msg:
        return _conflict("location_occupied", "That location is already occupied.")
    if "pallet_number" in msg:
        return _conflict("duplicate_pallet_number", "That pallet number is already in stock.")
    if "barcode" in msg:
        return _conflict("duplicate_barcode", "That barcode is already in stock.")
    return _conflict("conflict", "The operation conflicts with existing stock.")


def _touch_shuttle():
    # Operations are instantaneous: bump updated_at, status stays IDLE.
    Shuttle.objects.update(updated_at=timezone.now())


@transaction.atomic
def load_pallet(data, user):
    location = _get_locked_location(data["location_code"])
    if location.is_transfer_point:
        raise BusinessError(
            status.HTTP_400_BAD_REQUEST,
            "transfer_point",
            "A1 is the transfer point and cannot hold stock.",
        )

    instock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
    if instock.filter(location=location).exists():
        raise _conflict("location_occupied", "That location is already occupied.")
    if instock.filter(pallet_number=data["pallet_number"]).exists():
        raise _conflict("duplicate_pallet_number", "That pallet number is already in stock.")
    if instock.filter(barcode=data["barcode"]).exists():
        raise _conflict("duplicate_barcode", "That barcode is already in stock.")

    try:
        with transaction.atomic():  # savepoint: keep outer tx usable on failure
            pallet = Pallet.objects.create(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                item_name=data["item_name"],
                quantity=data["quantity"],
                location=location,
                status=Pallet.Status.IN_STOCK,
                loaded_by=user,
            )
            StockEvent.objects.create(
                event_type=StockEvent.EventType.LOAD,
                pallet=pallet,
                location=location,
                user=user,
            )
    except IntegrityError as exc:
        raise _map_integrity_error(exc)

    _touch_shuttle()
    return pallet


@transaction.atomic
def unload_pallet(data, user):
    location = _get_locked_location(data["location_code"])
    try:
        pallet = Pallet.objects.select_for_update().get(
            location=location, status=Pallet.Status.IN_STOCK
        )
    except Pallet.DoesNotExist:
        raise _conflict("location_empty", f"No pallet is in stock at '{location.code}'.")

    pallet.status = Pallet.Status.UNLOADED
    pallet.unloaded_at = timezone.now()
    pallet.unloaded_by = user
    pallet.save(update_fields=["status", "unloaded_at", "unloaded_by"])
    StockEvent.objects.create(
        event_type=StockEvent.EventType.UNLOAD,
        pallet=pallet,
        location=location,
        user=user,
    )
    _touch_shuttle()
    return pallet
