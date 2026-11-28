from django.urls import path

from . import views

app_name = "fertilizer"
urlpatterns = [path("", views.fertilizer_page, name="page")]
