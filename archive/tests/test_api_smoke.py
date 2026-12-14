"""FastAPI contract smoke tests that do not require MySQL or Meta credentials."""

import hashlib
import hmac
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import config
from ai.analyst import build_anonymized_payload
from api.main import app


class ApiSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reload_patch = patch("config.reload_config")
        self.reload_patch.start()
        self.original_secret = config.META_APP_SECRET
        self.original_verify_token = config.META_WHATSAPP_VERIFY_TOKEN
        self.original_stop_override = config._emergency_stop_override
        config.META_APP_SECRET = "test-app-secret"
        config.META_WHATSAPP_VERIFY_TOKEN = "test-verify-token"
        config.set_emergency_stop(False)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        config.META_APP_SECRET = self.original_secret
        config.META_WHATSAPP_VERIFY_TOKEN = self.original_verify_token
        config.set_emergency_stop(self.original_stop_override)
        self.reload_patch.stop()

    def test_health_and_read_only_status(self) -> None:
        health = self.client.get("/api/health")
        status = self.client.get("/api/status")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["safety_mode"], "READ_ONLY")

    def test_ai_request_contract_has_no_free_text_field(self) -> None:
        schema = self.client.get("/openapi.json").json()
        properties = schema["components"]["schemas"]["AIAnalysisRequest"]["properties"]
        self.assertNotIn("prompt", properties)
        self.assertNotIn("message", properties)

    def test_ai_payload_discards_names_ids_and_message_text(self) -> None:
        report = {
            "date_preset": "last_7d",
            "campaign_count": 1,
            "campaign_rows": [{"name": "Example Campaign", "account_id": "act_example"}],
            "campaigns": {"spend": 10.0, "impressions": 100, "clicks": 5, "reach": 90},
        }
        alerts = [{
            "kind": "WASTED_SPEND",
            "name": "Customer Example",
            "message": "Contact at example@example.invalid",
            "spend": 10.0,
        }]
        payload = build_anonymized_payload(report, alerts)
        serialized = json.dumps(payload)
        self.assertNotIn("Example Campaign", serialized)
        self.assertNotIn("act_example", serialized)
        self.assertNotIn("Customer Example", serialized)
        self.assertNotIn("example@example.invalid", serialized)

    def test_emergency_stop_can_only_be_activated(self) -> None:
        response = self.client.post("/api/emergency-stop")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["emergency_stop"])
        self.assertEqual(response.json()["safety_mode"], "READ_ONLY")

    def test_webhook_verification_and_signature(self) -> None:
        verification = self.client.get(
            "/api/webhooks/whatsapp",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "test-verify-token",
                "hub.challenge": "challenge-value",
            },
        )
        self.assertEqual(verification.status_code, 200)
        self.assertEqual(verification.text, "challenge-value")

        body = json.dumps({"object": "whatsapp_business_account", "entry": []}).encode()
        signature = "sha256=" + hmac.new(
            config.META_APP_SECRET.encode(), body, hashlib.sha256
        ).hexdigest()
        accepted = self.client.post(
            "/api/webhooks/whatsapp",
            content=body,
            headers={"x-hub-signature-256": signature},
        )
        rejected = self.client.post(
            "/api/webhooks/whatsapp",
            content=body,
            headers={"x-hub-signature-256": "sha256=invalid"},
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(rejected.status_code, 403)


if __name__ == "__main__":
    unittest.main()
