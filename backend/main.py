"""FastAPI application for the supported Meta Lab API."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncGenerator
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import config
from backend.routers import (
    ads,
    ai_agent,
    ai_connections,
    auth,
    connections,
    gateway,
    health,
    info,
    messaging,
    pages,
    providers_registry,
    sandbox,
    settings,
    snapshots,
    system,
    vault,
    whatsapp_web,
)
from backend.schemas import ErrorResponse
from backend.services.auth import require_auth
from backend.services.scheduler import auto_sync_loop
from backend.services.sandbox import SandboxAdsDisabledError
from backend.services.pages import PageWriteDisabledError
from backend.services.sync_service import EmergencyStopError
from backend.services.error_tracker import record_service_error, request_id_context
from backend.services.gateway import (
    EmergencyStopError as GatewayEmergencyStopError,
    GatewayBlockedError,
    GatewayRateLimitError,
)
from database import DatabaseError
from database.users_repo import ensure_admin_from_env
from logger import ErrorCode, log_error
from providers.meta.client import MetaProviderError
from providers.deepseek.client import DeepSeekProviderError
from providers.whatsapp_web import WhatsAppWebBridgeError

config.reload_config()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    ensure_admin_from_env()
    scheduler_task = asyncio.create_task(auto_sync_loop())
    try:
        yield
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Meta Lab API",
    description="Meta ads data, operational safety controls, and isolated sandbox tools.",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.CORS_ORIGINS) or [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    supplied_id = request.headers.get("X-Request-ID", "")
    try:
        request_id = str(UUID(supplied_id))
    except (ValueError, AttributeError):
        request_id = uuid4().hex
    request.state.request_id = request_id
    token = request_id_context.set(request_id)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        request_id_context.reset(token)


app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(gateway.router, prefix="/api")
app.include_router(ads.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(pages.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(messaging.router, prefix="/api")
app.include_router(whatsapp_web.router, prefix="/api")
app.include_router(settings.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(snapshots.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(sandbox.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(info.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(ai_agent.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(connections.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(ai_connections.router, prefix="/api")
app.include_router(vault.router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(
    providers_registry.router,
    prefix="/api",
    dependencies=[Depends(require_auth)],
)
app.include_router(
    system.router,
    prefix="/api",
    dependencies=[Depends(require_auth)],
)


def _error_response(
    request: Request,
    error_code: ErrorCode,
    message: str,
    layer: str,
) -> dict[str, str]:
    response = ErrorResponse(
        error_code=error_code.value,
        message=message,
        layer=layer,
        endpoint=request.url.path,
        timestamp=datetime.now(timezone.utc),
    )
    return response.model_dump(mode="json")


def _request_layer(request: Request) -> str:
    if request.url.path == "/api/ads/sync":
        return "backend.sync"
    if request.url.path.startswith("/api/pages"):
        return "backend.pages"
    if request.url.path.startswith("/api/messaging"):
        return "backend.messaging"
    if request.url.path.startswith("/api/whatsapp-web"):
        return "backend.whatsapp_web"
    if request.url.path.startswith("/api/sandbox/"):
        return "backend.sandbox"
    if request.url.path.startswith("/api/connections"):
        return "backend.connections"
    if request.url.path.startswith("/api/ai-connections"):
        return "backend.ai_connections"
    if request.url.path == "/api/info":
        return "backend.info"
    return "backend"


@app.exception_handler(DatabaseError)
async def database_error_handler(request: Request, error: DatabaseError) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    log_error(error_code, "backend", error.message)
    return JSONResponse(
        status_code=500,
        content=_error_response(request, error_code, error.message, "database"),
    )


@app.exception_handler(MetaProviderError)
async def meta_error_handler(request: Request, error: MetaProviderError) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    status_code = 403 if error_code == ErrorCode.META_AUTH_200 else 502
    log_error(error_code, "backend", error)
    return JSONResponse(
        status_code=status_code,
        content=_error_response(request, error_code, str(error), "providers.meta"),
    )


@app.exception_handler(DeepSeekProviderError)
async def deepseek_error_handler(request: Request, error: DeepSeekProviderError) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    status_code = 403 if error_code == ErrorCode.META_AUTH_200 else (
        422 if error_code == ErrorCode.CONFIG_ERR else 502
    )
    log_error(error_code, "backend.deepseek", error)
    return JSONResponse(
        status_code=status_code,
        content=_error_response(request, error_code, str(error), "providers.deepseek"),
    )


@app.exception_handler(WhatsAppWebBridgeError)
async def whatsapp_web_bridge_error_handler(
    request: Request,
    error: WhatsAppWebBridgeError,
) -> JSONResponse:
    error_code = ErrorCode(error.error_code)
    log_error(error_code, "backend.whatsapp_web", error)
    return JSONResponse(
        status_code=error.status_code if error.status_code in {409, 429} else 502,
        content=_error_response(
            request,
            error_code,
            str(error),
            "providers.whatsapp_web",
        ),
    )


@app.exception_handler(EmergencyStopError)
async def emergency_stop_error_handler(request: Request, error: EmergencyStopError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", error)
    return JSONResponse(
        status_code=423,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            str(error),
            _request_layer(request),
        ),
    )


@app.exception_handler(GatewayEmergencyStopError)
async def gateway_emergency_stop_handler(
    request: Request,
    error: GatewayEmergencyStopError,
) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend.gateway", str(error))
    return JSONResponse(
        status_code=423,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            str(error),
            "backend.gateway",
        ),
    )


@app.exception_handler(GatewayBlockedError)
async def gateway_blocked_error_handler(
    request: Request,
    error: GatewayBlockedError,
) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR if error.status == 403 else ErrorCode.META_API_ERR,
              "backend.gateway", str(error))
    return JSONResponse(
        status_code=error.status,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR if error.status == 403 else ErrorCode.META_API_ERR,
            str(error),
            "backend.gateway",
        ),
    )


@app.exception_handler(GatewayRateLimitError)
async def gateway_rate_limit_error_handler(
    request: Request,
    error: GatewayRateLimitError,
) -> JSONResponse:
    log_error(ErrorCode.META_API_ERR, "backend.gateway", str(error))
    return JSONResponse(
        status_code=429,
        content=_error_response(
            request,
            ErrorCode.META_API_ERR,
            str(error),
            "backend.gateway",
        ),
    )


@app.exception_handler(SandboxAdsDisabledError)
async def sandbox_disabled_error_handler(
    request: Request,
    error: SandboxAdsDisabledError,
) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend.sandbox", error)
    return JSONResponse(
        status_code=403,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            str(error),
            "backend.sandbox",
        ),
    )


@app.exception_handler(PageWriteDisabledError)
async def page_write_disabled_error_handler(
    request: Request,
    error: PageWriteDisabledError,
) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend.pages", error)
    return JSONResponse(
        status_code=403,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            str(error),
            "backend.pages",
        ),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, __: RequestValidationError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", "API request validation failed.")
    return JSONResponse(
        status_code=422,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            "API request validation failed.",
            _request_layer(request),
        ),
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, error: StarletteHTTPException) -> JSONResponse:
    error_code = ErrorCode.CONFIG_ERR if error.status_code < 500 else ErrorCode.INTERNAL_ERR
    log_error(error_code, "backend", "API request failed.")
    message = (
        str(error.detail)
        if error.status_code == 429
        and request.url.path.startswith("/api/whatsapp-web")
        else "API request failed."
    )
    return JSONResponse(
        status_code=error.status_code,
        content=_error_response(
            request,
            error_code,
            message,
            _request_layer(request),
        ),
        headers=error.headers,
    )


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, __: ValueError) -> JSONResponse:
    log_error(ErrorCode.CONFIG_ERR, "backend", "API setting or filter is invalid.")
    return JSONResponse(
        status_code=422,
        content=_error_response(
            request,
            ErrorCode.CONFIG_ERR,
            "API setting or filter is invalid.",
            _request_layer(request),
        ),
    )


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, error: Exception) -> JSONResponse:
    log_error(ErrorCode.INTERNAL_ERR, "backend", "An unexpected API error occurred.")
    request_id = getattr(request.state, "request_id", None) or uuid4().hex
    record_service_error(
        "backend",
        "unhandled_exception",
        error,
        request_id=request_id,
    )
    content = _error_response(
        request,
        ErrorCode.INTERNAL_ERR,
        "An unexpected API error occurred.",
        _request_layer(request),
    )
    content["request_id"] = request_id
    return JSONResponse(
        status_code=500,
        content=content,
        headers={"X-Request-ID": request_id},
    )
