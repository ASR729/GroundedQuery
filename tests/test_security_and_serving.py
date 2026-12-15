from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from agent import app as agent_app_mod
from agent.schema_context import allowed_tables
from agent.validator import validate
from serving import app as serving_app_mod

ALLOWED = allowed_tables()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM gold_monthly_prices FETCH FIRST 5000 ROWS ONLY",
        "SELECT * FROM (SELECT * FROM bronze.mandi_prices_raw) sub",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM ops.agent_query_log",
        "SELECT * FROM gold_monthly_prices FOR UPDATE",
        "EXPLAIN SELECT * FROM gold_monthly_prices",
        "SHOW search_path",
        "SET statement_timeout = 0",
        "SELECT dblink('host=evil', 'SELECT 1')",
        "SELECT pg_read_file('/etc/passwd')",
        "WITH evil AS (SELECT * FROM silver.silver_mandi_prices) SELECT * FROM evil",
        "SELECT * FROM gold_monthly_prices; SELECT * FROM pg_user",
    ],
)
def test_additional_attack_queries_are_blocked(sql):
    verdict = validate(sql, ALLOWED)
    assert not verdict.ok


def test_agent_api_enforces_bearer_token_across_protected_endpoints(monkeypatch):
    monkeypatch.setenv("AGENT_API_TOKEN", "strong-expo-token")
    monkeypatch.setattr(
        agent_app_mod,
        "operations_snapshot",
        lambda: {"pipeline_runs": {"status": "ok", "rows": []}},
    )
    client = TestClient(agent_app_mod.app)

    assert client.post("/ask", json={"question": "test"}).status_code == 401
    assert client.get("/audit").status_code == 401
    assert client.get("/operations").status_code == 401

    headers = {"Authorization": "Bearer strong-expo-token"}
    assert client.get("/operations", headers=headers).status_code == 200
    assert client.get("/audit", headers=headers).status_code == 200


def test_hosted_agent_api_rejects_missing_token_configuration(monkeypatch):
    monkeypatch.delenv("AGENT_API_TOKEN", raising=False)
    monkeypatch.setenv("REQUIRE_API_TOKENS", "true")

    response = TestClient(agent_app_mod.app).get("/audit")

    assert response.status_code == 401


def test_serving_api_degraded_without_champion(monkeypatch):
    monkeypatch.delenv("MODEL_API_TOKEN", raising=False)
    monkeypatch.setitem(serving_app_mod.STATE, "model", None)
    monkeypatch.setitem(serving_app_mod.STATE, "version", None)
    client = TestClient(serving_app_mod.app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "degraded"
    assert health.json()["model_loaded"] is False

    predict = client.post("/predict", json={"state": "Karnataka", "commodity": "Onion"})
    assert predict.status_code == 503


def test_serving_api_health_remains_public_when_token_configured(monkeypatch):
    monkeypatch.setenv("MODEL_API_TOKEN", "strong-model-token")
    client = TestClient(serving_app_mod.app)

    response = client.get("/health")

    assert response.status_code == 200


def test_serving_api_predict_rejects_missing_or_incorrect_token(monkeypatch):
    monkeypatch.setenv("MODEL_API_TOKEN", "strong-model-token")
    client = TestClient(serving_app_mod.app)

    missing = client.post(
        "/predict", json={"state": "Karnataka", "commodity": "Onion"}
    )
    incorrect = client.post(
        "/predict",
        json={"state": "Karnataka", "commodity": "Onion"},
        headers={"Authorization": "Bearer incorrect-token"},
    )

    assert missing.status_code == 401
    assert incorrect.status_code == 401


def test_serving_api_model_info_and_reload_reject_unauthorized_requests(monkeypatch):
    monkeypatch.setenv("MODEL_API_TOKEN", "strong-model-token")
    client = TestClient(serving_app_mod.app)

    assert client.get("/model-info").status_code == 401
    assert client.post("/reload").status_code == 401


def test_hosted_model_api_rejects_missing_token_configuration(monkeypatch):
    monkeypatch.delenv("MODEL_API_TOKEN", raising=False)
    monkeypatch.setenv("REQUIRE_API_TOKENS", "true")

    response = TestClient(serving_app_mod.app).post(
        "/predict", json={"state": "Karnataka", "commodity": "Onion"}
    )

    assert response.status_code == 401


def test_serving_api_loads_champion_alias_from_configured_tracking(monkeypatch):
    calls = {}

    class _Version:
        version = "7"

    class _Client:
        def get_model_version_by_alias(self, model_name, alias):
            calls["alias"] = (model_name, alias)
            return _Version()

    monkeypatch.setattr(serving_app_mod.mlflow, "set_tracking_uri", lambda uri: calls.update(uri=uri))
    monkeypatch.setattr(serving_app_mod, "MlflowClient", _Client)
    monkeypatch.setattr(
        serving_app_mod.mlflow,
        "pyfunc",
        SimpleNamespace(load_model=lambda uri: calls.update(model_uri=uri) or object()),
    )

    version = serving_app_mod._load_champion()

    assert version == "7"
    assert calls["alias"] == (serving_app_mod.MODEL_NAME, serving_app_mod.CHAMPION)
    assert calls["model_uri"] == f"models:/{serving_app_mod.MODEL_NAME}@{serving_app_mod.CHAMPION}"


def test_serving_api_predict_success_with_mocked_champion(monkeypatch):
    monkeypatch.setenv("MODEL_API_TOKEN", "strong-model-token")

    class _FakeModel:
        def predict(self, df):
            assert len(df) == 1
            return [2450.55]

    feature_row = pd.DataFrame(
        [
            {
                "state": "Karnataka",
                "commodity": "Onion",
                "week_start": pd.Timestamp("2026-12-07"),
                "price_t": 2400.0,
                "price_lag1": 2350.0,
                "price_lag2": 2300.0,
                "price_lag3": 2250.0,
                "price_lag4": 2200.0,
                "roll4_mean": 2325.0,
                "roll4_std": 64.5,
                "pct_change_1w": 0.0213,
                "week_of_year": 50,
                "month_of_year": 12,
                "n_obs_t": 14,
            }
        ]
    )

    monkeypatch.setitem(serving_app_mod.STATE, "model", _FakeModel())
    monkeypatch.setitem(serving_app_mod.STATE, "version", "1")
    monkeypatch.setattr(serving_app_mod, "owner_engine", lambda: object())
    monkeypatch.setattr(serving_app_mod.pd, "read_sql", lambda *args, **kwargs: feature_row)
    logged = []
    monkeypatch.setattr(
        serving_app_mod.oplog, "insert", lambda table, row: logged.append((table, row))
    )

    client = TestClient(serving_app_mod.app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "model_loaded": True, "model_version": "1"}

    response = client.post(
        "/predict",
        json={"state": "Karnataka", "commodity": "Onion"},
        headers={"Authorization": "Bearer strong-model-token"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "Karnataka"
    assert body["commodity"] == "Onion"
    assert body["predicted_price_rs_per_quintal"] == 2450.55
    assert body["forecast_for_week_start"] == "2026-12-14"
    assert logged and logged[0][0] == "predictions_log"
