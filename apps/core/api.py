"""Helpers that translate service-layer exceptions into API errors."""
from rest_framework import exceptions as drf_exc

from apps.core.exceptions import ModelNotAvailable, ServiceUnavailable
from services.exceptions import ExternalServiceError, InvalidInputError, ModelUnavailableError


class InvalidInput(drf_exc.APIException):
    status_code = 400
    default_detail = "Invalid input."
    default_code = "invalid_input"


class ExternalServiceFailed(ServiceUnavailable):
    default_code = "external_service_error"


def call_service(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except InvalidInputError as exc:
        raise InvalidInput(str(exc))
    except ModelUnavailableError as exc:
        raise ModelNotAvailable(str(exc))
    except ExternalServiceError as exc:
        raise ExternalServiceFailed(str(exc))
