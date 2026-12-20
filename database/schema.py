"""Slim orchestrator for database schema modules."""

from database.schema_modules import (
    ads,
    core,
    meta_hierarchy,
    providers,
    system,
    whatsapp_web,
)


TABLES: dict[str, dict[str, object]] = {}
for module in (core, providers, ads, whatsapp_web, system, meta_hierarchy):
    TABLES.update(module.TABLES)
