import pytest
from django.urls import reverse

from apps.farmers.models import FarmerProfile

pytestmark = pytest.mark.django_db


class TestRegistration:
    def test_web_registration_creates_user_profile_and_logs_in(self, client, django_user_model, password):
        r = client.post(reverse("accounts:register"), {
            "full_name": "Asha Patil", "email": "Asha@Example.com", "phone": "+91 98765 43210",
            "location": "Nashik", "password1": password, "password2": password})
        assert r.status_code == 302 and r.url == reverse("farmers:profile")
        u = django_user_model.objects.get(email="asha@example.com")  # normalised to lower case
        assert u.check_password(password) and u.password != password  # hashed, never plain text
        assert u.profile.location_name == "Nashik" and u.profile.phone == "+91 98765 43210"
        assert client.get(reverse("farmers:dashboard")).status_code == 200

    def test_password_mismatch_and_weak_password_rejected(self, client, django_user_model):
        r = client.post(reverse("accounts:register"), {"full_name": "A", "email": "a@example.com",
                                                      "password1": "12345678", "password2": "12345679"})
        assert r.status_code == 200
        assert not django_user_model.objects.filter(email="a@example.com").exists()
        r = client.post(reverse("accounts:register"), {"full_name": "A", "email": "a@example.com",
                                                      "password1": "12345678", "password2": "12345678"})
        assert "numeric" in r.content.decode().lower() or "common" in r.content.decode().lower()

    def test_duplicate_email_rejected(self, client, user, password):
        r = client.post(reverse("accounts:register"), {"full_name": "X", "email": "FARMER@example.com",
                                                      "password1": password, "password2": password})
        assert r.status_code == 200 and "already exists" in r.content.decode()

    def test_api_registration_returns_token(self, anon_api, password):
        r = anon_api.post("/api/auth/register/", {"full_name": "Api Farmer", "email": "api@example.com", "password": password}, format="json")
        assert r.status_code == 201
        body = r.json()
        assert body["success"] is True and body["data"]["token"] and body["data"]["user"]["email"] == "api@example.com"
        assert "password" not in body["data"]["user"]

    def test_api_registration_validation_error_envelope(self, anon_api):
        r = anon_api.post("/api/auth/register/", {"full_name": "", "email": "bad", "password": "123"}, format="json")
        assert r.status_code == 400
        body = r.json()
        assert body["success"] is False and body["error"]["code"] == "validation_error"
        assert {"email", "password"} & set(body["error"]["details"])


class TestLogin:
    def test_login_success_redirects_to_dashboard(self, client, user, password):
        r = client.post(reverse("accounts:login"), {"email": "farmer@example.com", "password": password})
        assert r.status_code == 302 and r.url == reverse("farmers:dashboard")

    def test_login_failure(self, client, user):
        r = client.post(reverse("accounts:login"), {"email": "farmer@example.com", "password": "wrong-password"})
        assert r.status_code == 200 and "Invalid email or password" in r.content.decode()

    def test_lockout_after_repeated_failures(self, client, user, password, settings):
        settings.LOGIN_MAX_ATTEMPTS = 3
        for _ in range(3):
            client.post(reverse("accounts:login"), {"email": "farmer@example.com", "password": "nope-nope"})
        r = client.post(reverse("accounts:login"), {"email": "farmer@example.com", "password": password})
        assert r.status_code == 200 and "Too many failed attempts" in r.content.decode()

    def test_open_redirect_blocked(self, client, user, password):
        r = client.post(reverse("accounts:login") + "?next=https://evil.example.com/", {"email": "farmer@example.com", "password": password})
        assert r.status_code == 302 and "evil" not in r.url

    def test_staff_redirected_to_admin_dashboard(self, client, admin_user, password):
        r = client.post(reverse("accounts:login"), {"email": "admin@example.com", "password": password})
        assert r.url == reverse("core:admin_dashboard")

    def test_api_login_and_logout(self, anon_api, user, password):
        r = anon_api.post("/api/auth/login/", {"email": "farmer@example.com", "password": password}, format="json")
        assert r.status_code == 200
        token = r.json()["data"]["token"]
        anon_api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        assert anon_api.get("/api/auth/me/").json()["data"]["email"] == "farmer@example.com"
        assert anon_api.post("/api/auth/logout/").status_code == 200
        anon_api.logout()
        anon_api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        assert anon_api.get("/api/auth/me/").status_code in (401, 403)  # token revoked

    def test_api_login_invalid(self, anon_api, user):
        r = anon_api.post("/api/auth/login/", {"email": "farmer@example.com", "password": "bad"}, format="json")
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"

    def test_logout_requires_post(self, client, user):
        client.force_login(user)
        assert client.get(reverse("accounts:logout")).status_code == 405
        assert client.post(reverse("accounts:logout")).status_code == 302


class TestProfile:
    def test_profile_created_by_signal(self, user):
        assert FarmerProfile.objects.filter(user=user).exists()

    def test_pages_require_login(self, client):
        for name in ["farmers:dashboard", "farmers:profile", "crop:page", "disease:page", "price:page",
                     "fertilizer:page", "weather:page", "irrigation:page", "assistant:page", "farmers:history", "reports:page"]:
            r = client.get(reverse(name))
            assert r.status_code == 302 and reverse("accounts:login") in r.url, name

    def test_profile_update_api(self, api, user):
        r = api.patch("/api/farmer/profile/", {"full_name": "Ravi K", "location_name": "Raipur", "latitude": 21.25,
                                               "longitude": 81.63, "land_area_acres": "2.5", "preferred_crops": "rice, wheat",
                                               "soil_type": "black"}, format="json")
        assert r.status_code == 200, r.json()
        user.refresh_from_db()
        assert user.full_name == "Ravi K" and user.profile.soil_type == "black"
        assert user.profile.preferred_crop_list == ["rice", "wheat"]

    def test_profile_rejects_half_coordinates_and_bad_values(self, api):
        assert api.patch("/api/farmer/profile/", {"latitude": 20}, format="json").status_code == 400
        assert api.patch("/api/farmer/profile/", {"latitude": 120, "longitude": 10}, format="json").status_code == 400
        assert api.patch("/api/farmer/profile/", {"phone": "<script>"}, format="json").status_code == 400

    def test_profile_web_form(self, client, user):
        client.force_login(user)
        r = client.post(reverse("farmers:profile"), {"full_name": "Ravi", "location_name": "Durg", "latitude": "21.19",
                                                     "longitude": "81.28", "soil_type": "loamy"})
        assert r.status_code == 302
        user.profile.refresh_from_db()
        assert user.profile.location_name == "Durg" and user.profile.has_coordinates
