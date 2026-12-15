"""Tests for classified Meta extraction and historical snapshot APIs."""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import database.snapshots_repo as snapshots_repo
from backend.main import app
from providers.meta import ads
from providers.meta.client import MetaAPIError


def test_date_preset_validation_happens_before_meta_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ads.config, "reload_config", lambda: None)
    with pytest.raises(MetaAPIError, match="Unsupported date preset"):
        ads.fetch_ad_account({"id": "act_1"}, "all_time")


def test_provider_extracts_all_classified_levels_and_separate_breakdowns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ads.config, "reload_config", lambda: None)
    monkeypatch.setattr(ads.config, "META_ADS_TOKEN", "synthetic-read-token")
    monkeypatch.setattr(ads, "check_and_record", lambda *_: None)
    monkeypatch.setattr(
        ads,
        "meta_get",
        lambda *_args, **_kwargs: {
            "id": "act_1",
            "name": "Test",
            "currency": "USD",
        },
    )
    calls: list[tuple[str, dict[str, object]]] = []

    def get_all(
        endpoint: str,
        *_args: object,
        params: dict[str, object],
        **_kwargs: object,
    ) -> list[dict[str, object]]:
        calls.append((endpoint, params))
        if endpoint.endswith("/campaigns"):
            return [{
                "id": "campaign_1",
                "name": "Sales",
                "status": "ACTIVE",
                "objective": "OUTCOME_SALES",
            }]
        if endpoint.endswith("/adsets"):
            return [{
                "id": "set_1",
                "campaign_id": "campaign_1",
                "name": "Women",
                "status": "ACTIVE",
                "optimization_goal": "OFFSITE_CONVERSIONS",
                "daily_budget": "2500",
                "targeting": {
                    "age_min": 25,
                    "age_max": 44,
                    "genders": [2],
                    "publisher_platforms": ["facebook"],
                    "geo_locations": {"countries": ["US"]},
                },
            }]
        if endpoint.endswith("/ads"):
            return [
                {
                    "id": "image_ad",
                    "adset_id": "set_1",
                    "campaign_id": "campaign_1",
                    "name": "Still",
                    "creative": {
                        "id": "image_creative",
                        "object_type": "PHOTO",
                        "title": "Image title",
                        "image_url": "https://cdn.example/image.jpg",
                    },
                },
                {
                    "id": "video_ad",
                    "adset_id": "set_1",
                    "campaign_id": "campaign_1",
                    "name": "Video",
                    "creative": {
                        "id": "video_creative",
                        "object_type": "VIDEO",
                        "video_id": "video_1",
                        "call_to_action_type": "SHOP_NOW",
                    },
                },
            ]
        if params.get("breakdowns") == "age,gender":
            return [{
                "campaign_id": "campaign_1",
                "age": "25-34",
                "gender": "female",
                "spend": "3",
                "impressions": "30",
                "clicks": "2",
                "reach": "20",
                "cpc": "1.5",
                "cpm": "100",
                "ctr": "6.67",
                "actions": [{"action_type": "purchase", "value": "1"}],
            }]
        if params.get("breakdowns") == "publisher_platform,device_platform":
            return [{
                "campaign_id": "campaign_1",
                "publisher_platform": "facebook",
                "device_platform": "mobile",
                "spend": "4",
                "impressions": "40",
                "clicks": "3",
                "reach": "35",
                "cpc": "1.33",
                "cpm": "100",
                "ctr": "7.5",
                "actions": [{"action_type": "purchase", "value": "2"}],
            }]
        if params.get("time_increment") == 1:
            return []
        if params.get("level") == "campaign":
            return [{
                "campaign_id": "campaign_1",
                "spend": "10",
                "impressions": "100",
                "clicks": "5",
                "reach": "80",
                "cpc": "2",
                "cpm": "100",
                "ctr": "5",
                "actions": [{"action_type": "purchase", "value": "2"}],
            }]
        if params.get("level") == "adset":
            return [{
                "adset_id": "set_1",
                "campaign_id": "campaign_1",
                "spend": "6",
                "impressions": "60",
                "clicks": "3",
                "reach": "50",
                "cpc": "2",
                "cpm": "100",
                "ctr": "5",
                "actions": [{"action_type": "purchase", "value": "1"}],
            }]
        if params.get("level") == "ad":
            return [
                {
                    "ad_id": "image_ad",
                    "campaign_id": "campaign_1",
                    "adset_id": "set_1",
                    "spend": "4",
                    "impressions": "40",
                    "clicks": "2",
                    "reach": "32",
                    "cpc": "2",
                    "cpm": "100",
                    "ctr": "5",
                    "actions": [{"action_type": "purchase", "value": "1"}],
                },
                {
                    "ad_id": "video_ad",
                    "campaign_id": "campaign_1",
                    "adset_id": "set_1",
                    "spend": "6",
                    "impressions": "60",
                    "clicks": "3",
                    "reach": "48",
                    "cpc": "2",
                    "cpm": "100",
                    "ctr": "5",
                    "actions": [{"action_type": "purchase", "value": "1"}],
                    "video_p25_watched_actions": [{"action_type": "video_view", "value": "30"}],
                    "video_p50_watched_actions": [{"action_type": "video_view", "value": "20"}],
                    "video_p75_watched_actions": [{"action_type": "video_view", "value": "10"}],
                },
            ]
        return []

    monkeypatch.setattr(ads, "meta_get_all", get_all)
    result = ads.fetch_ad_account({"id": "act_1"}, "yesterday")

    assert result["date_preset"] == "yesterday"
    assert result["classified"]["campaigns"][0]["campaign_id"] == "campaign_1"
    assert result["classified"]["adsets"][0]["countries"] == ["US"]
    classified_ads = {
        ad["ad_id"]: ad for ad in result["classified"]["ads"]
    }
    assert classified_ads["image_ad"]["creative_type"] == "IMAGE"
    assert classified_ads["video_ad"]["creative_type"] == "VIDEO"
    assert classified_ads["video_ad"]["video_p75"] == 10
    assert {params["breakdowns"] for _, params in calls if "breakdowns" in params} == {
        "age,gender",
        "publisher_platform,device_platform",
    }
    assert all(params.get("date_preset") == "yesterday" for _, params in calls if params.get("level"))


def test_snapshot_save_records_date_and_all_four_classified_levels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Cursor:
        lastrowid = 41

        def __init__(self) -> None:
            self.statements: list[tuple[str, object]] = []

        def execute(self, query: str, params=()) -> None:
            self.statements.append((query, params))

    cursor = Cursor()
    connection = Mock()
    monkeypatch.setattr(snapshots_repo, "_connect", lambda: connection)
    monkeypatch.setattr(snapshots_repo, "_cursor", lambda *_args, **_kwargs: cursor)
    monkeypatch.setattr(snapshots_repo, "_close_cursor", lambda _: None)
    monkeypatch.setattr(snapshots_repo, "_close_connection", lambda _: None)

    classified = {
        "campaigns": [{"campaign_id": "c1", "name": "Campaign"}],
        "adsets": [{"adset_id": "s1", "campaign_id": "c1", "genders": [2]}],
        "ads": [{"ad_id": "a1", "creative_type": "VIDEO", "video_p50": 4}],
        "breakdowns": [{
            "breakdown_type": "age_gender",
            "dimension_1": "25-34",
            "dimension_2": "female",
        }],
    }
    snapshot_id = snapshots_repo.create_snapshot(
        "act_1",
        [],
        date_preset="today",
        classified_data=classified,
    )

    assert snapshot_id == 41
    snapshot_insert = cursor.statements[0]
    assert "date_preset" in snapshot_insert[0]
    assert "today" in snapshot_insert[1]
    inserted_tables = [
        query.split("INSERT INTO ")[1].split(" ")[0]
        for query, _ in cursor.statements[1:]
    ]
    assert inserted_tables == [
        "snapshot_campaigns",
        "snapshot_adsets",
        "snapshot_ads",
        "snapshot_breakdowns",
    ]


def test_creative_summary_groups_creative_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        snapshots_repo,
        "get_classified_rows",
        lambda *_args: [
            {"creative_type": "IMAGE", "spend": 2, "clicks": 2, "impressions": 40,
             "ctr": 4, "cpc": 1, "cpm": 10, "conversions": 1, "roas": 2},
            {"creative_type": "IMAGE", "spend": 3, "clicks": 3, "impressions": 60,
             "ctr": 6, "cpc": 2, "cpm": 20, "conversions": 2, "roas": 4},
            {"creative_type": "VIDEO", "spend": 5, "clicks": 1, "impressions": 50,
             "ctr": 2, "cpc": 5, "cpm": 100, "conversions": 1, "roas": 3},
        ],
    )

    result = snapshots_repo.get_creative_summary(10)

    assert result[0] == {
        "creative_type": "IMAGE",
        "spend": 5.0,
        "clicks": 5,
        "impressions": 100,
        "avg_ctr": 5.0,
        "avg_cpc": 1.5,
        "avg_cpm": 15.0,
        "conversions": 3.0,
        "roas": 3.2,
    }
    assert result[1]["creative_type"] == "VIDEO"
    assert result[2]["creative_type"] == "CAROUSEL"
    assert result[2]["impressions"] == 0


def test_classified_snapshot_get_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = {
        "snapshot": {"id": 41, "date_preset": "today"},
        "compare_snapshot": None,
        "creative_summary": [],
        "campaigns": [],
        "adsets": [],
        "ads": [],
        "breakdowns": [],
    }
    classified = Mock(return_value=expected)
    monkeypatch.setattr("backend.routers.snapshots.classified_snapshot", classified)

    response = TestClient(app).get(
        "/api/snapshots/classified",
        params={
            "snapshot_id": 41,
            "campaign_id": "c1",
            "date_preset": "today",
        },
    )

    assert response.status_code == 200
    assert response.json() == expected
    classified.assert_called_once_with(
        snapshot_id=41,
        compare_snapshot_id=None,
        campaign_id="c1",
        date_preset="today",
    )
    invalid_preset = TestClient(app).get(
        "/api/snapshots/classified",
        params={"date_preset": "all_time"},
    )
    assert invalid_preset.status_code == 422
