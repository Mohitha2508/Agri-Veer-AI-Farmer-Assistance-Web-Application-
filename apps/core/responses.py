"""Consistent JSON envelope used by every Agri Veer API endpoint.

Success: {"success": true, "data": ...}
Error:   {"success": false, "error": {"code": str, "message": str, "details": ...}}
"""
from rest_framework import status as http
from rest_framework.response import Response


def ok(data=None, status: int = http.HTTP_200_OK, **extra) -> Response:
    body = {"success": True, "data": data}
    body.update(extra)
    return Response(body, status=status)


def fail(code: str, message: str, status: int = http.HTTP_400_BAD_REQUEST, details=None) -> Response:
    return Response(
        {"success": False, "error": {"code": code, "message": message, "details": details}},
        status=status,
    )
