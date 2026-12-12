from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler as drf_handler


class ApiError(APIException):
    """Business-rule error with a stable machine-readable code."""

    def __init__(self, http_status, code, message, details=None):
        super().__init__(message)
        self.status_code = http_status
        self.code = code
        self.message = message
        self.details = details


def bad_request(code, message, details=None):
    return ApiError(status.HTTP_400_BAD_REQUEST, code, message, details)


def not_found(message="Not found"):
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found", message)


def conflict(code, message, details=None):
    return ApiError(status.HTTP_409_CONFLICT, code, message, details)


def exception_handler(exc, context):
    if isinstance(exc, ApiError):
        body = {"error": {"code": exc.code, "message": exc.message}}
        if exc.details is not None:
            body["error"]["details"] = exc.details
        from rest_framework.response import Response
        return Response(body, status=exc.status_code)
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        code, message, details = "validation_error", "Invalid request", response.data
    else:
        detail = response.data.get("detail", "") if isinstance(response.data, dict) else ""
        code = getattr(getattr(exc, "detail", None), "code", None) or "error"
        message, details = str(detail) or "Request failed", None
    response.data = {"error": {"code": code, "message": message, **({"details": details} if details else {})}}
    return response
