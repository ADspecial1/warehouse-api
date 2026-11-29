import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from warehouse.dashboard import _occupied_at, build_dashboard
from warehouse.models import Location, Pallet, Shuttle, StockEvent

User = get_user_model()
COLUMNS = "ABCDE"

SEED_ENV = {
    "EVAL_ADMIN_USERNAME": "seed_admin",
    "EVAL_ADMIN_PASSWORD": "SeedAdminPass123",
    "EVAL_AUDITOR_USERNAME": "seed_auditor",
    "EVAL_AUDITOR_PASSWORD": "SeedAuditPass123",
    "EVAL_TECHNICIAN_USERNAME": "seed_tech",
    "EVAL_TECHNICIAN_PASSWORD": "SeedTechPass1234",
}


def create_grid():
    for row in range(1, 6):
        for col in COLUMNS:
            code = f"{col}{row}"
            Location.objects.create(
                code=code, column=col, row=row, is_transfer_point=(code == "A1")
            )


class BaseWarehouseTest(APITestCase):
    def setUp(self):
        create_grid()
        Shuttle.objects.create(identifier="SH-01", battery_percent=87)
        self.admin = User.objects.create_user("admin", password="x", role=User.Role.ADMIN)
        self.auditor = User.objects.create_user("auditor", password="x", role=User.Role.AUDITOR)
        self.tech = User.objects.create_user("tech", password="x", role=User.Role.TECHNICIAN)

    def load(self, **overrides):
        body = {
            "pallet_number": "P-1",
            "barcode": "BC-0001",
            "item_name": "Widgets",
            "quantity": 5,
            "location_code": "B2",
        }
        body.update(overrides)
        return self.client.post("/api/operations/load/", body, format="json")


class PermissionTests(BaseWarehouseTest):
    def test_unauthenticated_is_401(self):
        self.assertEqual(self.client.get("/api/locations/").status_code, 401)

    def test_all_roles_can_read_locations(self):
        for user in (self.admin, self.auditor, self.tech):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/locations/").status_code, 200)

    def test_auditor_cannot_load_or_unload(self):
        self.client.force_authenticate(self.auditor)
        self.assertEqual(self.load().status_code, 403)
        resp = self.client.post(
            "/api/operations/unload/", {"location_code": "B2"}, format="json"
        )
        self.assertEqual(resp.status_code, 403)

    def test_technician_cannot_read_dashboard_events_users(self):
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/api/events/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)


class LoadUnloadTests(BaseWarehouseTest):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.tech)

    def test_load_success_marks_occupied_and_logs_event(self):
        resp = self.load()
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "IN_STOCK")
        self.assertTrue(
            Pallet.objects.filter(
                location__code="B2", status=Pallet.Status.IN_STOCK
            ).exists()
        )
        self.assertEqual(
            StockEvent.objects.filter(event_type="LOAD").count(), 1
        )

    def test_load_into_transfer_point_is_400(self):
        resp = self.load(location_code="A1")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "transfer_point")

    def test_load_into_occupied_is_409(self):
        self.load()
        resp = self.load(pallet_number="P-2", barcode="BC-0002")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["code"], "location_occupied")

    def test_duplicate_pallet_number_is_409(self):
        self.load()
        resp = self.load(location_code="C3", barcode="BC-0002")  # same pallet_number
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["code"], "duplicate_pallet_number")

    def test_duplicate_barcode_is_409(self):
        self.load()
        resp = self.load(location_code="C3", pallet_number="P-2")  # same barcode
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["code"], "duplicate_barcode")

    def test_invalid_pallet_number_is_400_validation(self):
        resp = self.load(pallet_number="bad id!")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "validation_error")
        self.assertIn("pallet_number", resp.data["errors"])

    def test_unknown_location_is_400(self):
        resp = self.load(location_code="Z9")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["code"], "location_not_found")

    def test_unload_empty_is_409(self):
        resp = self.client.post(
            "/api/operations/unload/", {"location_code": "B2"}, format="json"
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["code"], "location_empty")

    def test_unload_frees_location_and_allows_reuse(self):
        self.load()
        resp = self.client.post(
            "/api/operations/unload/", {"location_code": "B2"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "UNLOADED")
        self.assertFalse(
            Pallet.objects.filter(
                location__code="B2", status=Pallet.Status.IN_STOCK
            ).exists()
        )
        # pallet_number + barcode reusable after unload
        self.assertEqual(self.load().status_code, 201)

    def test_operations_bump_shuttle_updated_at(self):
        before = Shuttle.objects.get(identifier="SH-01").updated_at
        self.load()
        after = Shuttle.objects.get(identifier="SH-01").updated_at
        self.assertGreater(after, before)
        self.assertEqual(Shuttle.objects.get(identifier="SH-01").status, "IDLE")


class DashboardMathTests(BaseWarehouseTest):
    def test_occupied_at_respects_load_unload_window(self):
        now = timezone.now()
        b2 = Location.objects.get(code="B2")
        c3 = Location.objects.get(code="C3")
        # A: in stock since 10 days ago.
        Pallet.objects.create(
            pallet_number="A", barcode="BCA-1", item_name="x", quantity=1,
            location=b2, loaded_at=now - timedelta(days=10),
        )
        # B: loaded 8 days ago, unloaded 3 days ago.
        Pallet.objects.create(
            pallet_number="B", barcode="BCB-1", item_name="x", quantity=1,
            location=c3, status=Pallet.Status.UNLOADED,
            loaded_at=now - timedelta(days=8), unloaded_at=now - timedelta(days=3),
        )
        self.assertEqual(_occupied_at(now), 1)  # only A remains
        self.assertEqual(_occupied_at(now - timedelta(days=5)), 2)  # A and B both in
        self.assertEqual(_occupied_at(now - timedelta(days=9)), 1)  # only A loaded yet

    def test_history_shape_and_today_matches_live(self):
        self.client.force_authenticate(self.auditor)
        data = self.client.get("/api/dashboard/").data
        self.assertEqual(data["capacity"], 24)
        history = data["history"]
        self.assertEqual(len(history), 7)
        dates = [h["date"] for h in history]
        self.assertEqual(dates, sorted(dates))  # oldest first
        self.assertEqual(history[-1]["occupied"], data["occupied"])  # today == live
        for h in history:
            self.assertEqual(h["free"], data["capacity"] - h["occupied"])


class SeedIdempotencyTests(APITestCase):
    @mock.patch.dict(os.environ, SEED_ENV, clear=False)
    def test_seed_twice_is_stable(self):
        call_command("seed_demo", stdout=StringIO())
        snapshot = (
            Location.objects.count(),
            Pallet.objects.count(),
            Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count(),
            Shuttle.objects.count(),
            User.objects.count(),
            StockEvent.objects.count(),
        )
        call_command("seed_demo", stdout=StringIO())
        again = (
            Location.objects.count(),
            Pallet.objects.count(),
            Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count(),
            Shuttle.objects.count(),
            User.objects.count(),
            StockEvent.objects.count(),
        )
        self.assertEqual(snapshot, again)
        self.assertEqual(snapshot[0], 25)  # locations
        self.assertEqual(snapshot[2], 12)  # in-stock
        self.assertEqual(snapshot[3], 1)  # shuttle
        self.assertEqual(snapshot[4], 3)  # users

    def test_seed_without_env_warns_and_skips_users(self):
        for key in SEED_ENV:
            os.environ.pop(key, None)
        call_command("seed_demo", stdout=StringIO())  # must not raise
        self.assertEqual(Location.objects.count(), 25)
        self.assertEqual(User.objects.count(), 0)
