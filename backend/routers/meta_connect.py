"""Meta OAuth and one-token asset discovery endpoints."""

import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from urllib.parse import urlencode, urlsplit

from backend.services import meta_connect
from backend.services.auth import require_auth
from backend.services.meta_connect import (
    OAuthConfigurationError,
    OAuthStateError,
)
from database import DatabaseError
from providers.meta.client import MetaProviderError


router = APIRouter(prefix="/meta-connect", tags=["Meta onboarding"])


def _request_origin(request: Request) -> str:
    forwarded_protocol = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip()
    forwarded_host = request.headers.get("x-forwarded-host", "").split(",", 1)[0].strip()
    if forwarded_protocol and forwarded_host:
        forwarded_origin = meta_connect.clean_oauth_return_origin(
            f"{forwarded_protocol}://{forwarded_host}"
        )
        if forwarded_origin:
            return forwarded_origin
    request_origin = meta_connect.clean_oauth_return_origin(
        str(request.base_url).rstrip("/")
    )
    return request_origin or str(request.base_url).rstrip("/")


def _frontend_return_origin(request: Request) -> str | None:
    origin = meta_connect.clean_oauth_return_origin(request.headers.get("origin"))
    if origin:
        return origin
    referer = request.headers.get("referer", "")
    try:
        parsed_referer = urlsplit(referer)
    except ValueError:
        return None
    if not parsed_referer.scheme or not parsed_referer.netloc:
        return None
    return meta_connect.clean_oauth_return_origin(
        f"{parsed_referer.scheme}://{parsed_referer.netloc}"
    )


class DiscoverRequest(BaseModel):
    access_token: str = Field(..., min_length=1, max_length=4096)
    api_version: str = Field(default="v26.0", min_length=2, max_length=16)


class SaveRequest(BaseModel):
    connection_name: str = Field(default="My Meta App", min_length=1, max_length=120)
    access_token: str = Field(..., min_length=1, max_length=4096)
    selected_business_ids: list[str] = Field(default_factory=list)
    selected_ad_account_ids: list[str] = Field(default_factory=list)
    selected_page_ids: list[str] = Field(default_factory=list)
    selected_waba_ids: list[str] = Field(default_factory=list)


@router.get("/oauth/status")
def get_oauth_status(
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    return meta_connect.oauth_status(int(current_user["id"]))


@router.get("/oauth/start", response_model=None)
def start_oauth(
    request: Request,
    response: Response,
    include_whatsapp: bool = Query(default=False),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any] | JSONResponse:
    result = meta_connect.build_oauth_url(
        int(current_user["id"]),
        include_whatsapp=include_whatsapp,
        request_origin=_request_origin(request),
        return_origin=_frontend_return_origin(request),
    )
    if not result["configured"]:
        return JSONResponse(
            status_code=400,
            content={
                "error_code": "oauth_not_configured",
                "message": "Meta OAuth is not configured.",
                "missing": result["missing"],
            },
        )
    forwarded_protocol = request.headers.get("x-forwarded-proto", "")
    forwarded_https = forwarded_protocol.split(",", 1)[0].strip().lower() == "https"
    response.set_cookie(
        "meta_oauth_state",
        str(result["state"]),
        max_age=600,
        httponly=True,
        secure=request.url.scheme == "https" or forwarded_https,
        samesite="lax",
        path="/api/meta-connect/oauth/callback",
    )
    return {
        "auth_url": result["auth_url"],
        "state_expires_in": 600,
    }


@router.get("/oauth/callback")
def oauth_callback(
    request: Request,
    code: str | None = Query(default=None, max_length=4096),
    state: str | None = Query(default=None, max_length=4096),
    error: str | None = Query(default=None, max_length=128),
) -> RedirectResponse:
    request_origin = _request_origin(request)
    owner_user_id: int | None = None
    return_origin: str | None = None
    cookie_state = request.cookies.get("meta_oauth_state", "")
    state_verified = False

    if state and cookie_state and hmac.compare_digest(cookie_state, state):
        try:
            owner_user_id, return_origin = meta_connect.verify_oauth_state_details(state)
            state_verified = True
        except (OAuthConfigurationError, OAuthStateError):
            pass

    def redirect(
        destination: str,
        owner_user_id: int | None = None,
        return_origin: str | None = None,
    ) -> RedirectResponse:
        return_url = meta_connect.frontend_return_base_url(
            owner_user_id,
            request_origin,
            return_origin,
        )
        result = RedirectResponse(f"{return_url}{destination}", status_code=303)
        result.delete_cookie(
            "meta_oauth_state",
            path="/api/meta-connect/oauth/callback",
        )
        return result

    if not code or not state or error:
        return redirect(
            "/ads-configuration?meta_connect=error&reason=oauth_cancelled",
            owner_user_id,
            return_origin,
        )
    if not cookie_state or not hmac.compare_digest(cookie_state, state):
        return redirect(
            "/ads-configuration?meta_connect=error&reason=invalid_state",
            owner_user_id,
            return_origin,
        )
    try:
        if not state_verified:
            owner_user_id, return_origin = meta_connect.verify_oauth_state_details(state)
        meta_connect.handle_oauth_callback(
            code,
            state,
            request_origin=request_origin,
        )
    except OAuthStateError:
        reason = "invalid_state"
    except OAuthConfigurationError:
        reason = "oauth_not_configured"
    except ValueError:
        reason = "oauth_failed"
    except MetaProviderError:
        reason = "oauth_failed"
    except (DatabaseError, RuntimeError):
        reason = "oauth_failed"
    else:
        return redirect(
            "/ads-configuration?meta_connect=success",
            owner_user_id,
            return_origin,
        )
    return redirect(
        "/ads-configuration?"
        + urlencode({"meta_connect": "error", "reason": reason}),
        owner_user_id,
        return_origin,
    )


@router.post("/discover")
def discover_meta_assets(
    request: DiscoverRequest,
    _current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        return meta_connect.discover_assets_from_token(
            request.access_token,
            api_version=request.api_version,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except MetaProviderError:
        raise HTTPException(
            status_code=502,
            detail="Meta asset discovery failed.",
        ) from None


@router.post("/save")
def save_meta_assets(
    request: SaveRequest,
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        return meta_connect.save_discovered_connection(
            int(current_user["id"]),
            request.connection_name,
            request.access_token,
            request.model_dump(
                exclude={"connection_name", "access_token"},
            ),
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except MetaProviderError:
        raise HTTPException(
            status_code=502,
            detail="Meta assets could not be saved because Meta returned an error.",
        ) from None
