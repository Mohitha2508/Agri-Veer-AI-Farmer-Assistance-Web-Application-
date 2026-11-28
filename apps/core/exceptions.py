import logging

from rest_framework import exceptions as drf_exc
from rest_framework.views import exception_handler

logger = logging.getLogger("agriveer.api")


class ServiceUnavailable(drf_exc.APIException):
    status_code = 503
    default_detail = "A required service is temporarily unavailable."
    default_code = "service_unavailable"


class ModelNotAvailable(ServiceUnavailable):
    default_detail = "The required trained model is not available on this server."
    default_code = "model_not_available"


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled API error in %s", context.get("view"))
        from rest_framework.response import Response

        return Response(
            {"success": False, "error": {"code": "server_error", "message": "An unexpected error occurred.", "details": None}},
            status=500,
        )
    code = getattr(exc, "default_code", "error")
    if isinstance(exc, drf_exc.ValidationError):
        code, message, details = "validation_error", "Invalid input.", response.data
    else:
        detail = response.data.get("detail") if isinstance(response.data, dict) else response.data
        message = str(detail) if detail else str(exc)
        details = None
        codes = exc.get_codes() if hasattr(exc, "get_codes") else None
        if isinstance(codes, str):
            code = codes
    response.data = {"success": False, "error": {"code": code, "message": message, "details": details}}
    return response
