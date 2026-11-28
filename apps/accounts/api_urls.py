from django.urls import path

from . import api_views

urlpatterns = [
    path("register/", api_views.RegisterAPI.as_view(), name="api-register"),
    path("login/", api_views.LoginAPI.as_view(), name="api-login"),
    path("logout/", api_views.LogoutAPI.as_view(), name="api-logout"),
    path("me/", api_views.MeAPI.as_view(), name="api-me"),
]
