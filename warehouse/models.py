from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Location(models.Model):
    """A single storage cell in the 5x5 grid. A1 is the transfer point."""

    code = models.CharField(max_length=4, unique=True)  # e.g. "B2"
    column = models.CharField(max_length=1)  # A-E
    row = models.PositiveSmallIntegerField()  # 1-5
    is_transfer_point = models.BooleanField(default=False)  # True only for A1

    class Meta:
        ordering = ["row", "column"]

    def __str__(self) -> str:
        return self.code


class Pallet(models.Model):
    """A pallet of stock. Stays linked to its last location after unload.

    Uniqueness (pallet_number, barcode, one-per-location) is enforced only
    among IN_STOCK pallets via partial unique constraints, so an identifier
    can be reused once its pallet has been unloaded.
    """

    class Status(models.TextChoices):
        IN_STOCK = "IN_STOCK", "In stock"
        UNLOADED = "UNLOADED", "Unloaded"

    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    location = models.ForeignKey(
        Location, on_delete=models.PROTECT, related_name="pallets"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.IN_STOCK
    )
    # default (not auto_now_add) so seed_demo can backdate history.
    loaded_at = models.DateTimeField(default=timezone.now)
    unloaded_at = models.DateTimeField(null=True, blank=True)
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loaded_pallets",
    )
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unloaded_pallets",
    )

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["location"],
                condition=Q(status="IN_STOCK"),
                name="uniq_instock_pallet_per_location",
            ),
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(status="IN_STOCK"),
                name="uniq_instock_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"],
                condition=Q(status="IN_STOCK"),
                name="uniq_instock_barcode",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.pallet_number} @ {self.location_id} ({self.status})"


class StockEvent(models.Model):
    """Append-only audit log of load/unload operations."""

    class EventType(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    event_type = models.CharField(max_length=10, choices=EventType.choices)
    pallet = models.ForeignKey(
        Pallet, on_delete=models.CASCADE, related_name="events"
    )
    location = models.ForeignKey(
        Location, on_delete=models.PROTECT, related_name="events"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_events",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.event_type} {self.pallet_id} @ {self.location_id}"


class Shuttle(models.Model):
    """The warehouse shuttle. Seed creates exactly one row (SH-01)."""

    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        CHARGING = "CHARGING", "Charging"
        OFFLINE = "OFFLINE", "Offline"

    identifier = models.CharField(max_length=20, unique=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.IDLE
    )
    battery_percent = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    updated_at = models.DateTimeField(default=timezone.now)

    def __str__(self) -> str:
        return f"{self.identifier} ({self.status}, {self.battery_percent}%)"
