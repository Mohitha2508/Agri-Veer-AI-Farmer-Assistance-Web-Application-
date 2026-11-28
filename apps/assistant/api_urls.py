from django.urls import path

from . import api_views

urlpatterns = [
    path("chat/", api_views.ChatAPI.as_view(), name="api-assistant-chat"),
    path("history/", api_views.ChatHistoryAPI.as_view(), name="api-assistant-history"),
]
