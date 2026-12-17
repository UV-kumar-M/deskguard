"""Centralized RFC 9457 Problem Details error handling."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"

# RFC 9457: "about:blank" is the default type when no specific type is defined.
_DEFAULT_TYPE = "about:blank"

_DEFAULT_TITLES: dict[int, str] = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    409: "Conflict",
    422: "Unprocessable Content",
    429: "Too Many Requests",
    503: "Service Unavailable",
}

_DEFAULT_CODES: dict[int, str] = {
    400: "bad_request",
    401: "auth_required",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    503: "unhealthy",
}


def problem_details(
    *,
    status: int,
    detail: str,
    request: Request | None = None,
    title: str | None = None,
    code: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    retry_after_seconds: int | None = None,
    headers: dict[str, str] | None = None,
    type_: str | None = None,
    instance: str | None = None,
) -> JSONResponse:
    """Build an RFC 9457 Problem Details JSON response."""
    body: dict[str, Any] = {
        "type": type_ or _DEFAULT_TYPE,
        "title": title or _DEFAULT_TITLES.get(status, HTTPStatus(status).phrase),
        "status": status,
        "detail": detail,
        "instance": instance or (request.url.path if request is not None else ""),
        "code": code or _DEFAULT_CODES.get(status, "error"),
    }
    if errors is not None:
        body["errors"] = errors
    if retry_after_seconds is not None:
        body["retry_after_seconds"] = retry_after_seconds
    response = JSONResponse(status_code=status, content=body, media_type=PROBLEM_MEDIA_TYPE)
    if headers:
        for key, value in headers.items():
            response.headers[key] = value
    if retry_after_seconds is not None and "Retry-After" not in response.headers:
        response.headers["Retry-After"] = str(retry_after_seconds)
    return response


def _validation_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for err in exc.errors():
        loc = err.get("loc", [])
        # Strip top-level "body"/"query"/"path" noise? keep full location for clarity.
        errors.append(
            {
                "field": ".".join(str(part) for part in loc),
                "message": err.get("msg", "Invalid value."),
                "type": err.get("type", "validation_error"),
            }
        )
    return errors


def _is_malformed_json(exc: RequestValidationError) -> bool:
    # FastAPI reports JSON decode issues as body/json_invalid or with ctx error.
    for err in exc.errors():
        err_type = str(err.get("type", ""))
        loc = err.get("loc", [])
        if err_type in {"json_invalid", "json_type"} and "body" in loc:
            return True
        if err_type == "value_error.jsondecode":
            return True
        if loc == ("body",) and "JSON" in str(err.get("msg", "")):
            return True
    return False


def _http_exception_detail(
    exc: HTTPException | StarletteHTTPException,
) -> tuple[str, str | None, list[dict[str, Any]] | None, int | None]:
    detail = exc.detail
    if isinstance(detail, dict):
        message = str(
            detail.get("detail")
            or detail.get("message")
            or _DEFAULT_TITLES.get(exc.status_code, "Error")
        )
        code = detail.get("code")
        errors = detail.get("errors")
        retry_after = detail.get("retry_after_seconds")
        return (
            message,
            str(code) if code else None,
            errors if isinstance(errors, list) else None,
            int(retry_after) if isinstance(retry_after, int) else None,
        )
    if isinstance(detail, str) and detail:
        return detail, None, None, None
    return _DEFAULT_TITLES.get(exc.status_code, "Request failed."), None, None, None


async def http_exception_handler(
    request: Request,
    exc: HTTPException | StarletteHTTPException,
) -> JSONResponse:
    detail, code, errors, retry_after = _http_exception_detail(exc)
    headers = dict(exc.headers or {})
    # Normalize 401 to include auth challenge when appropriate.
    if exc.status_code == 401 and "WWW-Authenticate" not in headers:
        headers["WWW-Authenticate"] = "Bearer"
    retry_after_seconds = retry_after
    if "Retry-After" in headers and retry_after_seconds is None:
        try:
            retry_after_seconds = int(headers["Retry-After"])
        except ValueError:
            retry_after_seconds = None
    return problem_details(
        status=exc.status_code,
        detail=detail,
        request=request,
        code=code,
        errors=errors,
        retry_after_seconds=retry_after_seconds,
        headers=headers,
    )


async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    if _is_malformed_json(exc):
        return problem_details(
            status=400,
            detail="Malformed JSON request body.",
            request=request,
            code="bad_request",
        )
    return problem_details(
        status=422,
        detail="Request validation failed.",
        request=request,
        code="validation_error",
        errors=_validation_errors(exc),
    )


async def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    # Do not leak internal details.
    return problem_details(
        status=500,
        detail="An unexpected error occurred.",
        request=request,
        title="Internal Server Error",
        code="internal_error",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register RFC 9457 Problem Details handlers on the app."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(HTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
