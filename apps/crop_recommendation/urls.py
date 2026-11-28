from django.urls import path

from . import views

app_name = "crop"
urlpatterns = [path("", views.crop_page, name="page")]
