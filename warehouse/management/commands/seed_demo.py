"""Idempotent demo seeder.

Running it twice changes nothing: locations/shuttle use get_or_create, users are
upserted only from EVAL_* env vars, and the demo stock is generated only when no
Pallet rows exist at all. All randomness is seeded with Random(42) so the history
is deterministic.
"""

import os
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from warehouse.models import Location, Pallet, Shuttle, StockEvent

User = get_user_model()

COLUMNS = ["A", "B", "C", "D", "E"]
ROWS = [1, 2, 3, 4, 5]

ROLE_ENV = {
    "ADMIN": User.Role.ADMIN,
    "AUDITOR": User.Role.AUDITOR,
    "TECHNICIAN": User.Role.TECHNICIAN,
}

ITEM_NAMES = [
    "Steel bolts",
    "Copper wire",
    "Hydraulic fluid",
    "Ceramic tiles",
    "Packing foam",
    "Circuit boards",
    "Aluminium sheets",
    "Rubber gaskets",
    "Glass panels",
    "Cardboard boxes",
]


class Command(BaseCommand):
    help = "Seed demo locations, shuttle, users and (once) a deterministic stock history."

    def handle(self, *args, **options):
        self._seed_locations()
        self._seed_shuttle()
        actor = self._seed_users()
        self._seed_stock(actor)
        self._summary()

    # --- locations & shuttle -------------------------------------------------
    def _seed_locations(self):
        created = 0
        for row in ROWS:
            for col in COLUMNS:
                code = f"{col}{row}"
                _, was_created = Location.objects.get_or_create(
                    code=code,
                    defaults={
                        "column": col,
                        "row": row,
                        "is_transfer_point": code == "A1",
                    },
                )
                created += int(was_created)
        self.stdout.write(f"Locations: {Location.objects.count()} total ({created} created).")

    def _seed_shuttle(self):
        _, created = Shuttle.objects.get_or_create(
            identifier="SH-01",
            defaults={"status": Shuttle.Status.IDLE, "battery_percent": 87},
        )
        self.stdout.write(f"Shuttle SH-01: {'created' if created else 'exists'}.")

    # --- users ---------------------------------------------------------------
    def _seed_users(self):
        """Upsert the three EVAL_* accounts. Returns a technician/admin to own stock."""
        actor = None
        for env_key, role in ROLE_ENV.items():
            # Strip whitespace so a stray space in a hosting env var can't create
            # a distinct duplicate account (e.g. " demo_admin" vs "demo_admin").
            username = (os.environ.get(f"EVAL_{env_key}_USERNAME") or "").strip()
            password = (os.environ.get(f"EVAL_{env_key}_PASSWORD") or "").strip()
            if not username or not password:
                self.stdout.write(
                    self.style.WARNING(
                        f"EVAL_{env_key}_USERNAME/PASSWORD not set; skipping {env_key} user."
                    )
                )
                continue
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"role": role, "is_active": True},
            )
            user.role = role
            user.is_active = True
            user.set_password(password)
            user.save()
            self.stdout.write(f"User {username} ({role}): {'created' if created else 'updated'}.")
            if role in (User.Role.TECHNICIAN, User.Role.ADMIN) and actor is None:
                actor = user
        return actor

    # --- stock ---------------------------------------------------------------
    @transaction.atomic
    def _seed_stock(self, actor):
        if Pallet.objects.exists():
            self.stdout.write("Stock exists, skipping.")
            return

        rng = random.Random(42)
        now = timezone.now()
        storage = list(
            Location.objects.filter(is_transfer_point=False).order_by("row", "column")
        )
        rng.shuffle(storage)

        occupied_locs = storage[:12]  # stay IN_STOCK
        churn_locs = storage[12:20]  # loaded then unloaded within the window
        counter = 0

        def make_pallet(location, loaded_delta, unloaded_delta=None):
            nonlocal counter
            counter += 1
            loaded_at = now - loaded_delta
            pallet = Pallet.objects.create(
                pallet_number=f"DEMO-{counter:04d}",
                barcode=f"DEMO-BC-{counter:04d}",
                item_name=rng.choice(ITEM_NAMES),
                quantity=rng.randint(1, 500),
                location=location,
                status=Pallet.Status.IN_STOCK,
                loaded_at=loaded_at,
                loaded_by=actor,
            )
            StockEvent.objects.create(
                event_type=StockEvent.EventType.LOAD,
                pallet=pallet,
                location=location,
                user=actor,
                created_at=loaded_at,
            )
            if unloaded_delta is not None:
                unloaded_at = now - unloaded_delta
                pallet.status = Pallet.Status.UNLOADED
                pallet.unloaded_at = unloaded_at
                pallet.unloaded_by = actor
                pallet.save(update_fields=["status", "unloaded_at", "unloaded_by"])
                StockEvent.objects.create(
                    event_type=StockEvent.EventType.UNLOAD,
                    pallet=pallet,
                    location=location,
                    user=actor,
                    created_at=unloaded_at,
                )
            return pallet

        # Currently-occupied pallets, loaded at various points in the past week.
        for loc in occupied_locs:
            days = rng.randint(0, 6)
            hours = rng.randint(0, 23)
            make_pallet(loc, timedelta(days=days, hours=hours))

        # Churn pallets: loaded earlier, unloaded before now (history variation).
        for loc in churn_locs:
            loaded_day = rng.randint(4, 6)
            unloaded_day = rng.randint(1, loaded_day - 1)
            make_pallet(
                loc,
                timedelta(days=loaded_day, hours=rng.randint(0, 23)),
                timedelta(days=unloaded_day, hours=rng.randint(0, 23)),
            )

        self.stdout.write(
            f"Stock seeded: {counter} pallets "
            f"({len(occupied_locs)} in stock, {len(churn_locs)} unloaded)."
        )

    def _summary(self):
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete: {Location.objects.count()} locations, "
                f"{in_stock} in-stock pallets, {Shuttle.objects.count()} shuttle, "
                f"{User.objects.count()} users."
            )
        )
