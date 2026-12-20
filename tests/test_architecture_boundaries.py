"""Architecture boundary checks for the Phase D modular layout."""

from pathlib import Path
import ast

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.main import app
from backend.modules_registry import MODULES
import database.providers_repo as providers_repo
import database.schema as schema
import backend.schemas as schemas


ROOT = Path(__file__).resolve().parents[1]


def test_registered_module_manifests_are_valid() -> None:
    keys: list[str] = []
    for manifest in MODULES:
        assert manifest.key
        assert manifest.name
        assert isinstance(manifest.requires_auth, bool)
        assert manifest.router is not None
        assert len(manifest.router.routes) > 0
        keys.append(manifest.key)
    assert len(keys) == len(set(keys))


def test_redundant_ads_and_data_noyau_routes_are_unregistered() -> None:
    module_keys = {manifest.key for manifest in MODULES}
    assert not {"ads", "sandbox", "data_noyau"} & module_keys

    client = TestClient(app)
    for path in ("/api/ads/campaigns", "/api/sandbox/status", "/api/data-noyau/snapshots"):
        assert client.get(path).status_code == 404


def test_system_modules_route_returns_registered_modules() -> None:
    client = TestClient(app)
    response = client.get("/api/system/modules")
    assert response.status_code == 200
    payload = response.json()
    assert "modules" in payload
    returned_keys = {item["key"] for item in payload["modules"]}
    assert returned_keys == {manifest.key for manifest in MODULES}
    for item in payload["modules"]:
        manifest = next(value for value in MODULES if value.key == item["key"])
        assert item["enabled"] is manifest.enabled
        assert item["version"] == manifest.version
        assert item["route_count"] == len(manifest.router.routes)


def test_no_direct_mysql_connector_imports_outside_database() -> None:
    for folder in ("backend", "providers", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert all(alias.name != "mysql.connector" for alias in node.names), str(path)
                if isinstance(node, ast.ImportFrom):
                    assert node.module != "mysql.connector", str(path)


def test_split_public_symbols_remain_available() -> None:
    assert "external_providers" in schema.TABLES
    assert "wa_messages" in schema.TABLES
    assert callable(providers_repo.list_providers)
    assert callable(providers_repo.create_provider)
    assert callable(providers_repo.rotate_provider_variable)
    assert callable(providers_repo.import_env_providers)
    for name in (
        "HealthResponse",
        "LoginRequest",
        "SyncProgressResponse",
        "ProviderCreate",
        "WhatsAppWebWebhookRequest",
        "ErrorResponse",
        "AIAgentChatRequest",
    ):
        assert hasattr(schemas, name), name
