"""One error format for the whole API."""

from flask import jsonify


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []


def error_response(status, code, message, details=None):
    body = {"error": {"code": code, "message": message, "status": status}}
    if details:
        body["error"]["details"] = details
    return jsonify(body), status


def validation_error(details, message="Some fields are missing or invalid."):
    return ApiError(422, "validation_error", message, details)
