from django.urls import path

from . import views

app_name = "disease"
urlpatterns = [
    path("", views.disease_page, name="page"),
    path("image/<int:pk>/", views.disease_image, name="image"),
]
