"""Uniform API error envelope: {"detail": str, "code": str, "errors"?: {field: [msgs]}}."""

from rest_framework.views import exception_handler as drf_exception_handler


def api_exception_handler(exc, context):
    """Normalise DRF exceptions into the documented error envelope.

    - `detail`: a human-readable message.
    - `code`: a short machine code (DRF's default_code, or a view-supplied one).
    - `errors`: field -> [messages], present only for validation errors.
    """
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    code = getattr(exc, "default_code", "error")

    # Field validation errors arrive as a dict of field -> [messages].
    if isinstance(data, dict) and not {"detail", "code"} & set(data.keys()):
        response.data = {
            "detail": "Validation failed.",
            "code": "validation_error",
            "errors": data,
        }
        return response

    detail = data.get("detail") if isinstance(data, dict) else data
    envelope = {"detail": str(detail), "code": code}
    if isinstance(data, dict) and "errors" in data:
        envelope["errors"] = data["errors"]
    response.data = envelope
    return response
