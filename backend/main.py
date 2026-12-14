"""FastAPI application for the supported Meta Lab API."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import config
from backend.routers import ads, health, settings
from backend.services.sync_service import EmergencyStopError
from database import DatabaseError
from logger import ErrorCode, log_error
from providers.meta.client import MetaProviderError

config.reload_config()

app = FastAPI(
    title="Meta Lab API",
    description="Read-only Meta ads data and operational safety controls.",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.CORS_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["Content-Type"],
)
app.include_router(health.router, prefix="/api")
app.include_router(ads.router, prefix="/api")
app.include_router(settings.router, prefix="/api")


@app.exception_handler(DatabaseError)
async def database_error_handler(_: Request, error: DatabaseError) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    log_error(error_code, "backend", error.message)
    return JSONResponse(status_code=500, content=error.as_dict())


@app.exception_handler(MetaProviderError)
async def meta_error_handler(_: Request, error: MetaProviderError) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    status_code = 403 if error_code == ErrorCode.META_AUTH_200 else 502
    log_error(error_code, "backend", error)
    return JSONResponse(
        status_code=status_code,
        content={"error_code": error_code.value, "message": str(error)},
    )


@app.exception_handler(EmergencyStopError)
async def emergency_stop_error_handler(_: Request, error: EmergencyStopError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", error)
    return JSONResponse(
        status_code=423,
        content={"error_code": ErrorCode.CONFIG_ERR.value, "message": str(error)},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, __: RequestValidationError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", "API request validation failed.")
    return JSONResponse(
        status_code=422,
        content={
            "error_code": ErrorCode.CONFIG_ERR.value,
            "message": "API request validation failed.",
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_: Request, error: StarletteHTTPException) -> JSONResponse:
    error_code = ErrorCode.CONFIG_ERR if error.status_code < 500 else ErrorCode.INTERNAL_ERR
    log_error(error_code, "backend", "API request failed.")
    return JSONResponse(
        status_code=error.status_code,
        content={"error_code": error_code.value, "message": "API request failed."},
        headers=error.headers,
    )


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, __: ValueError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", "API setting or filter is invalid.")
    return JSONResponse(
        status_code=422,
        content={
            "error_code": ErrorCode.CONFIG_ERR.value,
            "message": "API setting or filter is invalid.",
        },
    )


@app.exception_handler(Exception)
async def internal_error_handler(_: Request, __: Exception) -> JSONResponse:
    log_error(ErrorCode.INTERNAL_ERR, "backend", "An unexpected API error occurred.")
    return JSONResponse(
        status_code=500,
        content={
            "error_code": ErrorCode.INTERNAL_ERR.value,
            "message": "An unexpected API error occurred.",
        },
    )
