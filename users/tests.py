from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import UserSettings


class UserAPITests(APITestCase):
    password = "Wn68!saffron-moon"
    new_password = "Ls79!winter-comet"

    def setUp(self):
        cache.clear()
        self.credentials = {"username": "worker", "password": self.password}
        self.user = get_user_model().objects.create_user(email="worker@example.com", **self.credentials)

    def post(self, name, data):
        return self.client.post(reverse(name), data, format="json")

    def login(self):
        response = self.post("login", self.credentials)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_registration_validates_password_and_stores_hash(self):
        data = {"username": "new-worker", "email": "new@example.com", "password": "123"}
        self.assertEqual(self.post("register", data).status_code, 400)
        data["password"] = self.password
        response = self.post("register", data)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("password", response.data)
        user = get_user_model().objects.get(username=data["username"])
        self.assertTrue(user.check_password(self.password))
        self.assertNotEqual(user.password, self.password)
        self.assertEqual(self.post("register", data).status_code, 400)

    def test_token_rotation_and_logout(self):
        self.assertEqual(self.post("login", {**self.credentials, "password": "wrong"}).status_code, 401)
        original = self.login()["refresh"]
        response = self.post("refresh", {"refresh": original})
        self.assertEqual(response.status_code, 200, response.data)
        rotated = response.data["refresh"]
        self.assertEqual(self.post("refresh", {"refresh": original}).status_code, 401)
        self.assertEqual(self.post("logout", {"refresh": rotated}).status_code, 200)
        self.assertEqual(self.post("refresh", {"refresh": rotated}).status_code, 401)

    def test_profile_and_settings_require_access_and_only_update_own_fields(self):
        profile = reverse("profile")
        settings = reverse("user-settings")
        self.assertEqual(self.client.get(profile).status_code, 401)
        self.assertEqual(self.client.get(settings).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.login()['access']}")
        response = self.client.patch(profile, {"first_name": "Worker", "is_staff": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Worker")
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.client.get(settings).data["dark_theme"])
        self.assertFalse(UserSettings.objects.exists())
        self.assertEqual(self.client.patch(settings, {"dark_theme": True}, format="json").status_code, 200)
        self.assertTrue(self.client.get(settings).data["dark_theme"])
        self.assertEqual(UserSettings.objects.filter(user_id=self.user).count(), 1)

    def test_password_change_invalidates_access_and_refresh(self):
        pair = self.login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair['access']}")
        data = {"current_password": "wrong", "new_password": self.new_password}
        self.assertEqual(self.post("password-change", data).status_code, 400)
        data["current_password"] = self.password
        self.assertEqual(self.post("password-change", data).status_code, 204)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 401)
        self.assertEqual(self.post("refresh", {"refresh": pair["refresh"]}).status_code, 401)
        self.assertEqual(self.post("login", {**self.credentials, "password": self.new_password}).status_code, 200)

    def test_reset_sends_single_use_token_and_accepts_unknown_account(self):
        data = {"username": self.user.username, "email": "unknown@example.com"}
        self.assertEqual(self.post("password-reset", data).status_code, 204)
        self.assertEqual(len(mail.outbox), 0)
        data["email"] = self.user.email
        self.assertEqual(self.post("password-reset", data).status_code, 204)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        token = mail.outbox[0].body.splitlines()[1].split(": ", 1)[1]
        data = {"user_id": self.user.pk, "token": token, "new_password": self.new_password}
        self.assertEqual(self.post("password-reset-confirm", data).status_code, 204)
        self.assertEqual(self.post("password-reset-confirm", data).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
