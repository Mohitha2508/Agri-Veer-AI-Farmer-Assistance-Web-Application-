"""Cross-cutting API behaviour: auth, permissions, privacy, CRUD, search, pagination, reports, schema."""
import pytest
from django.urls import reverse

from apps.crop_recommendation.models import CropRecommendation
from apps.farmers.models import SoilRecord
from apps.fertilizer.models import FertilizerRecommendation
from apps.reports.models import SavedReport

pytestmark = pytest.mark.django_db

PROTECTED = [
    ("post", "/api/crop/recommend/"), ("get", "/api/crop/model/"), ("post", "/api/disease/predict/"),
    ("get", "/api/price/options/"), ("post", "/api/price/forecast/"), ("post", "/api/fertilizer/recommend/"),
    ("get", "/api/weather/forecast/"), ("post", "/api/irrigation/recommend/"), ("post", "/api/assistant/chat/"),
    ("get", "/api/farmer/profile/"), ("get", "/api/farmer/history/"), ("get", "/api/farmer/soil-records/"),
    ("get", "/api/reports/"), ("get", "/api/admin/stats/"),
]


def make_crop(user, crop="rice"):
    return CropRecommendation.objects.create(user=user, nitrogen=90, phosphorus=40, potassium=40, ph=6.5, temperature=22,
                                             humidity=80, rainfall=200, recommended_crop=crop, confidence=0.9,
                                             alternatives=[], explanation={"narrative": "x"}, model_name="XGBoost")


@pytest.mark.parametrize("method,url", PROTECTED)
def test_endpoints_require_authentication(anon_api, method, url):
    r = getattr(anon_api, method)(url)
    assert r.status_code in (401, 403)
    assert r.json()["success"] is False


def test_admin_stats_requires_staff(api, admin_user):
    assert api.get("/api/admin/stats/").status_code == 403
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(admin_user)
    d = c.get("/api/admin/stats/").json()["data"]
    assert "usage" in d["stats"] and "crop_recommendation" in d["models"]


def test_admin_dashboard_page_staff_only(client, user, admin_user):
    client.force_login(user)
    assert client.get(reverse("core:admin_dashboard")).status_code == 302
    client.force_login(admin_user)
    assert client.get(reverse("core:admin_dashboard")).status_code == 200


class TestPrivacy:
    def test_farmers_cannot_see_or_delete_each_others_records(self, api, other_api, user, other_user):
        mine = make_crop(user)
        theirs = make_crop(other_user, "maize")
        items = api.get("/api/farmer/history/").json()["data"]
        assert [i["id"] for i in items] == [mine.id]
        assert api.get(f"/api/farmer/history/crop/{theirs.id}/").status_code == 404
        assert api.delete(f"/api/farmer/history/crop/{theirs.id}/").status_code == 404
        assert CropRecommendation.objects.filter(pk=theirs.id).exists()
        assert other_api.get(f"/api/farmer/history/crop/{theirs.id}/").status_code == 200

    def test_web_history_detail_isolated(self, client, user, other_user):
        theirs = make_crop(other_user)
        client.force_login(user)
        assert client.get(reverse("farmers:history_detail", args=["crop", theirs.id])).status_code == 404
        assert client.post(reverse("farmers:history_delete", args=["crop", theirs.id])).status_code == 404

    def test_soil_record_crud_and_isolation(self, api, other_api):
        r = api.post("/api/farmer/soil-records/", {"label": "North plot", "nitrogen": 250, "phosphorus": 12,
                                                   "potassium": 140, "ph": 6.8, "soil_type": "loamy"}, format="json")
        assert r.status_code == 201
        rid = r.json()["data"]["id"]
        assert api.patch(f"/api/farmer/soil-records/{rid}/", {"ph": 7.1}, format="json").json()["data"]["ph"] == 7.1
        assert other_api.get(f"/api/farmer/soil-records/{rid}/").status_code == 404
        assert other_api.delete(f"/api/farmer/soil-records/{rid}/").status_code == 404
        assert api.get("/api/farmer/soil-records/?search=north").json()["pagination"]["count"] == 1
        assert api.get("/api/farmer/soil-records/?soil_type=clay").json()["pagination"]["count"] == 0
        assert api.post("/api/farmer/soil-records/", {"label": "x", "nitrogen": 1, "phosphorus": 1, "potassium": 1, "ph": 20},
                        format="json").status_code == 400
        assert api.delete(f"/api/farmer/soil-records/{rid}/").status_code == 200
        assert SoilRecord.objects.count() == 0


class TestHistory:
    def test_search_filter_and_pagination(self, api, user):
        for i in range(12):
            make_crop(user, "rice" if i % 2 else "maize")
        FertilizerRecommendation.objects.create(user=user, crop="wheat", growth_stage="vegetative", nitrogen=1,
                                                phosphorus=1, potassium=1, ph=7, result={"summary": "s"})
        body = api.get("/api/farmer/history/").json()
        assert body["pagination"]["count"] == 13 and len(body["data"]) == 10 and body["pagination"]["next"]
        assert api.get("/api/farmer/history/?page=2").json()["pagination"]["page"] == 2
        assert api.get("/api/farmer/history/?type=fertilizer").json()["pagination"]["count"] == 1
        assert api.get("/api/farmer/history/?type=crop&q=maize").json()["pagination"]["count"] == 6
        assert api.get("/api/farmer/history/?type=bogus").status_code == 400
        assert api.get("/api/farmer/history/?date_from=not-a-date").status_code == 400

    def test_dashboard_api_and_page(self, api, client, user):
        make_crop(user)
        d = api.get("/api/farmer/dashboard/").json()["data"]
        assert d["counts"]["crop"] == 1 and d["recent"][0]["type"] == "crop"
        client.force_login(user)
        html = client.get(reverse("farmers:dashboard")).content.decode()
        assert "Recommended Rice" in html

    def test_all_pages_render(self, client, user):
        make_crop(user)
        client.force_login(user)
        for name in ["farmers:dashboard", "farmers:profile", "crop:page", "disease:page", "price:page", "fertilizer:page",
                     "weather:page", "irrigation:page", "assistant:page", "farmers:history", "reports:page"]:
            assert client.get(reverse(name)).status_code == 200, name
        assert client.get(reverse("core:landing")).status_code == 200


class TestReports:
    def test_generate_pdf_from_own_records(self, api, user, other_user):
        mine = make_crop(user)
        make_crop(other_user, "maize")
        r = api.post("/api/reports/", {"title": "Season plan"}, format="json")
        assert r.status_code == 201, r.json()
        d = r.json()["data"]
        assert d["includes"] == {"crop": mine.id}
        rep = SavedReport.objects.get(pk=d["id"])
        with rep.file.open("rb") as f:
            assert f.read(5) == b"%PDF-"
        dl = api.get(f"/api/reports/{rep.id}/download/")
        assert dl.status_code == 200 and dl["Content-Type"] == "application/pdf"

    def test_cannot_use_or_download_other_farmers_data(self, api, other_api, other_user):
        theirs = make_crop(other_user)
        assert api.post("/api/reports/", {"crop_id": theirs.id}, format="json").status_code == 404
        rid = other_api.post("/api/reports/", {}, format="json").json()["data"]["id"]
        assert api.get(f"/api/reports/{rid}/download/").status_code == 404
        assert api.delete(f"/api/reports/{rid}/").status_code == 404

    def test_web_report_flow(self, client, user):
        rec = make_crop(user)
        client.force_login(user)
        r = client.post(reverse("reports:create"), {"title": "Web report", "crop_id": str(rec.id), "price_id": "none"})
        assert r.status_code == 302
        rep = SavedReport.objects.get(user=user)
        assert rep.includes == {"crop": rec.id}
        resp = client.get(reverse("reports:download", args=[rep.id]))
        assert resp.status_code == 200 and b"".join(resp.streaming_content)[:5] == b"%PDF-"


def test_openapi_schema_generates(api):
    r = api.get("/api/schema/")
    assert r.status_code == 200
    text = r.content.decode()
    for path in ["/api/crop/recommend/", "/api/disease/predict/", "/api/price/forecast/", "/api/weather/forecast/",
                 "/api/irrigation/recommend/", "/api/assistant/chat/", "/api/farmer/profile/", "/api/farmer/history/"]:
        assert path in text


def test_media_not_publicly_served(client):
    assert client.get("/media/reports/anything.pdf").status_code == 404
