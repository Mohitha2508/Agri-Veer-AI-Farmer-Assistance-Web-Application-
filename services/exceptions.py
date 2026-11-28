"""Domain exceptions raised by the service layer (framework independent)."""


class ServiceError(Exception):
    code = "service_error"


class ModelUnavailableError(ServiceError):
    """A trained model artefact is missing or cannot be loaded."""

    code = "model_not_available"


class ExternalServiceError(ServiceError):
    """An external API (e.g. Open-Meteo) failed, timed out or returned invalid data."""

    code = "external_service_error"


class InvalidInputError(ServiceError):
    code = "invalid_input"
