"""Slim orchestrator for database schema modules."""

from database.schema_modules import (
    ads,
    core,
    data_noyau,
    meta_hierarchy,
    providers,
    system,
    whatsapp_web,
)


TABLES: dict[str, dict[str, object]] = {}
for module in (core, providers, ads, whatsapp_web, system, meta_hierarchy, data_noyau):
    TABLES.update(module.TABLES)
