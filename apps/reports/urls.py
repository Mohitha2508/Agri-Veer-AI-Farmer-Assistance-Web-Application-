from django.urls import path

from . import views

app_name = "reports"
urlpatterns = [
    path("", views.reports_page, name="page"),
    path("create/", views.report_create, name="create"),
    path("<int:pk>/download/", views.report_download, name="download"),
    path("<int:pk>/delete/", views.report_delete, name="delete"),
]
