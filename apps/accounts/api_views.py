from django.contrib.auth import authenticate, login, logout
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.authtoken.models import Token
from rest_framework.views import APIView

from apps.core.responses import fail, ok

from . import security
from .serializers import LoginSerializer, RegisterSerializer, UserSerializer


class RegisterAPI(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    @extend_schema(request=RegisterSerializer, responses={201: UserSerializer}, tags=["auth"])
    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = ser.save()
        token, _ = Token.objects.get_or_create(user=user)
        return ok({"user": UserSerializer(user).data, "token": token.key}, status=status.HTTP_201_CREATED)


class LoginAPI(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    @extend_schema(request=LoginSerializer, responses={200: UserSerializer}, tags=["auth"])
    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"].lower()
        ip = security.client_ip(request)
        if security.is_locked(email, ip):
            return fail("locked", "Too many failed attempts. Try again later.", status=429)
        user = authenticate(request, email=email, password=ser.validated_data["password"])
        if user is None:
            security.record_failure(email, ip)
            return fail("invalid_credentials", "Invalid email or password.", status=401)
        security.reset(email, ip)
        login(request, user)
        token, _ = Token.objects.get_or_create(user=user)
        return ok({"user": UserSerializer(user).data, "token": token.key})


class LogoutAPI(APIView):
    @extend_schema(request=None, responses={200: None}, tags=["auth"])
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        logout(request)
        return ok({"message": "Logged out."})


class MeAPI(APIView):
    @extend_schema(responses={200: UserSerializer}, tags=["auth"])
    def get(self, request):
        return ok(UserSerializer(request.user).data)
