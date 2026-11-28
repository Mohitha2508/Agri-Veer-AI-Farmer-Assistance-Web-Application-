from django.urls import path

from . import views

app_name = "farmers"
urlpatterns = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile_view, name="profile"),
    path("profile/soil/", views.soil_create, name="soil_create"),
    path("profile/soil/<int:pk>/delete/", views.soil_delete, name="soil_delete"),
    path("history/", views.history_view, name="history"),
    path("history/<str:rtype>/<int:pk>/", views.history_detail, name="history_detail"),
    path("history/<str:rtype>/<int:pk>/delete/", views.history_delete, name="history_delete"),
]
