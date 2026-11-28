from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.landing, name="landing"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("admin-dashboard/farmers/<int:pk>/toggle/", views.toggle_farmer_active, name="toggle_farmer"),
]
