from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from services import assistant_service

from .models import ChatMessage


@login_required
def assistant_page(request):
    msgs = ChatMessage.objects.filter(user=request.user).order_by("-created_at", "-id")[:60]
    return render(request, "assistant.html", {
        "messages_list": list(reversed(list(msgs))), "suggestions": assistant_service.suggested_questions(),
        "active": "assistant",
    })
