from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

User = get_user_model()


class AuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "alice", password="AlicePass12345", role=User.Role.TECHNICIAN
        )

    def test_login_success_returns_token_and_user(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "alice", "password": "AlicePass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("token", resp.data)
        self.assertEqual(resp.data["user"]["username"], "alice")
        self.assertEqual(resp.data["user"]["role"], "TECHNICIAN")

    def test_bad_password_is_401(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "alice", "password": "wrong"},
            format="json",
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data["code"], "invalid_credentials")

    def test_inactive_user_is_401_same_message(self):
        self.user.is_active = False
        self.user.save()
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "alice", "password": "AlicePass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data["code"], "invalid_credentials")

    def test_me_requires_auth(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_me_returns_current_user(self):
        self.client.force_authenticate(self.user)
        resp = self.client.get("/api/auth/me/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["username"], "alice")

    def test_logout_deletes_token(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.user).exists())


class UserAdminTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            "admin", password="x", role=User.Role.ADMIN
        )
        self.other_admin = User.objects.create_user(
            "admin2", password="x", role=User.Role.ADMIN
        )
        self.tech = User.objects.create_user(
            "tech", password="x", role=User.Role.TECHNICIAN
        )
        self.client.force_authenticate(self.admin)

    def test_create_technician(self):
        resp = self.client.post(
            "/api/users/",
            {"username": "newbie", "role": "TECHNICIAN", "password": "StrongPass1234"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["role"], "TECHNICIAN")

    def test_cannot_create_admin_role(self):
        resp = self.client.post(
            "/api/users/",
            {"username": "boss", "role": "ADMIN", "password": "StrongPass1234"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("role", resp.data["errors"])

    def test_short_password_rejected(self):
        resp = self.client.post(
            "/api/users/",
            {"username": "x", "role": "AUDITOR", "password": "short"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("password", resp.data["errors"])

    def test_whitespace_password_rejected(self):
        resp = self.client.post(
            "/api/users/",
            {"username": "x", "role": "AUDITOR", "password": "has space 1234"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("password", resp.data["errors"])

    def test_cannot_modify_self(self):
        resp = self.client.patch(
            f"/api/users/{self.admin.pk}/", {"is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["code"], "admin_protected")

    def test_cannot_modify_other_admin(self):
        resp = self.client.patch(
            f"/api/users/{self.other_admin.pk}/", {"role": "AUDITOR"}, format="json"
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["code"], "admin_protected")

    def test_deactivate_deletes_tokens(self):
        token = Token.objects.create(user=self.tech)
        resp = self.client.patch(
            f"/api/users/{self.tech.pk}/", {"is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["is_active"])
        self.assertFalse(Token.objects.filter(key=token.key).exists())

    def test_set_password_on_managed_user(self):
        resp = self.client.post(
            f"/api/users/{self.tech.pk}/set-password/",
            {"password": "BrandNewPass123"},
            format="json",
        )
        self.assertEqual(resp.status_code, 204)
        self.tech.refresh_from_db()
        self.assertTrue(self.tech.check_password("BrandNewPass123"))

    def test_set_password_on_admin_forbidden(self):
        resp = self.client.post(
            f"/api/users/{self.other_admin.pk}/set-password/",
            {"password": "BrandNewPass123"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["code"], "admin_protected")

    def test_non_admin_cannot_list_users(self):
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
