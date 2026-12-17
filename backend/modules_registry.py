"""Plug-and-play registry for backend feature modules."""

from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter

from backend.routers import (
    ads,
    ai_agent,
    ai_connections,
    auth,
    connections,
    data_noyau,
    gateway,
    health,
    info,
    meta_hierarchy,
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


@dataclass(frozen=True)
class ServiceModuleManifest:
    key: str
    name: str
    router: APIRouter
    requires_auth: bool
    enabled: bool = True
    version: str = "1.0.0"
    description: str = ""


MODULES: tuple[ServiceModuleManifest, ...] = (
    ServiceModuleManifest("health", "Health", health.router, False),
    ServiceModuleManifest("auth", "Authentication", auth.router, False),
    ServiceModuleManifest("gateway", "Gateway", gateway.router, False),
    ServiceModuleManifest("ads", "Ads", ads.router, True),
    ServiceModuleManifest("pages", "Meta Pages", pages.router, True),
    ServiceModuleManifest(
        "meta_hierarchy",
        "Meta Hierarchy",
        meta_hierarchy.router,
        True,
    ),
    ServiceModuleManifest(
        "data_noyau",
        "Data Noyau",
        data_noyau.router,
        True,
    ),
    ServiceModuleManifest("messaging", "Messaging", messaging.router, False),
    ServiceModuleManifest("whatsapp_web", "WhatsApp Web", whatsapp_web.router, False),
    ServiceModuleManifest("settings", "Settings", settings.router, True),
    ServiceModuleManifest("snapshots", "Snapshots", snapshots.router, True),
    ServiceModuleManifest("sandbox", "Sandbox", sandbox.router, True),
    ServiceModuleManifest("info", "Application Info", info.router, True),
    ServiceModuleManifest("ai_agent", "AI Agent", ai_agent.router, True),
    ServiceModuleManifest("connections", "Meta Connections", connections.router, True),
    ServiceModuleManifest("ai_connections", "AI Connections", ai_connections.router, False),
    ServiceModuleManifest("vault", "Vault", vault.router, True),
    ServiceModuleManifest("providers", "Provider Registry", providers_registry.router, True),
    ServiceModuleManifest("system", "System", system.router, True),
)


def get_enabled_modules() -> tuple[ServiceModuleManifest, ...]:
    return tuple(module for module in MODULES if module.enabled)


def list_registered_modules() -> list[dict[str, Any]]:
    return [
        {
            "key": module.key,
            "name": module.name,
            "enabled": module.enabled,
            "version": module.version,
            "description": module.description,
            "route_count": len(module.router.routes),
            "requires_auth": module.requires_auth,
        }
        for module in MODULES
    ]
