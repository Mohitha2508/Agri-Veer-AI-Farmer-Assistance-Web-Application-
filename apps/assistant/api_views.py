from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from apps.core.responses import ok
from services import assistant_service

from .models import ChatMessage


class ChatInputSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=1000, trim_whitespace=True)


class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ["id", "role", "content", "grounded", "confidence", "sources", "created_at"]


class ChatAPI(APIView):
    throttle_scope = "assistant"

    @extend_schema(responses=OpenApiTypes.OBJECT, request=ChatInputSerializer, tags=["assistant"], summary="Ask the agricultural assistant")
    def post(self, request):
        ser = ChatInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        q = ser.validated_data["message"]
        history = list(ChatMessage.objects.filter(user=request.user).order_by("-created_at")
                       .values("role", "content")[:6])[::-1]
        ans = assistant_service.get_provider().answer(q, history)
        ChatMessage.objects.create(user=request.user, role="user", content=q)
        msg = ChatMessage.objects.create(user=request.user, role="assistant", content=ans.text, grounded=ans.grounded,
                                         confidence=ans.confidence, sources=ans.sources)
        return ok({"message_id": msg.id, **ans.as_dict()}, status=201)


class ChatHistoryAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["assistant"], summary="Conversation history (latest 100 messages)")
    def get(self, request):
        msgs = ChatMessage.objects.filter(user=request.user).order_by("-created_at", "-id")[:100]
        return ok({"messages": ChatMessageSerializer(reversed(list(msgs)), many=True).data,
                   "suggested_questions": assistant_service.suggested_questions()})

    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["assistant"], summary="Clear conversation history")
    def delete(self, request):
        n, _ = ChatMessage.objects.filter(user=request.user).delete()
        return ok({"deleted": n})
