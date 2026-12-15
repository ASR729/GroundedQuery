from __future__ import annotations

import pytest

from agent import db as agent_db
from common.db import postgres_url
from ml import config as ml_config
from ml.config import mlflow_settings
from ui.config import UIConfig, api_headers, resolve_ui_config


class _Secrets(dict):
    pass


def test_ui_config_prefers_environment_over_streamlit_secrets():
    secrets = _Secrets(
        {
            "AGENT_API_URL": "https://secret-agent.example",
            "MODEL_API_URL": "https://secret-model.example",
            "AGENT_API_TOKEN": "secret-agent-token",
            "MODEL_API_TOKEN": "secret-model-token",
        }
    )
    environment = {
        "AGENT_API_URL": "https://env-agent.example/",
        "MODEL_API_URL": "https://env-model.example/",
        "AGENT_API_TOKEN": "env-agent-token",
        "MODEL_API_TOKEN": "env-model-token",
    }

    config = resolve_ui_config(secrets, environ=environment)

    assert config.agent_api_url == "https://env-agent.example"
    assert config.model_api_url == "https://env-model.example"
    assert config.agent_api_token == "env-agent-token"
    assert config.model_api_token == "env-model-token"


def test_ui_config_uses_streamlit_secrets_and_handles_missing_secrets():
    secrets = _Secrets(
        {
            "AGENT_API_URL": "https://agent.example",
            "MODEL_API_URL": "https://model.example",
            "AGENT_API_TOKEN": "agent-token",
            "MODEL_API_TOKEN": "model-token",
        }
    )

    config = resolve_ui_config(secrets, environ={})

    assert config.agent_api_url == "https://agent.example"
    assert config.model_api_token == "model-token"

    class _MissingSecrets:
        def get(self, *_args, **_kwargs):
            raise FileNotFoundError

    local = resolve_ui_config(_MissingSecrets(), environ={})
    assert local == UIConfig(
        agent_api_url="http://127.0.0.1:8002",
        model_api_url="http://127.0.0.1:8001",
        agent_api_token="",
        model_api_token="",
    )


def test_ui_api_headers_route_only_the_matching_token():
    config = UIConfig(
        agent_api_url="https://agent.example",
        model_api_url="https://model.example",
        agent_api_token="agent-token",
        model_api_token="model-token",
    )

    assert api_headers("https://agent.example/ask", config) == {
        "Authorization": "Bearer agent-token"
    }
    assert api_headers("https://model.example/predict", config) == {
        "Authorization": "Bearer model-token"
    }
    assert api_headers("https://model.example.evil/predict", config) == {}
    assert api_headers("https://model.example/health", config) == {}


def test_ui_hosted_configuration_requires_tokens_and_https():
    with pytest.raises(RuntimeError, match="AGENT_API_TOKEN"):
        resolve_ui_config(
            _Secrets(),
            environ={
                "REQUIRE_API_TOKENS": "true",
                "AGENT_API_URL": "https://agent.example",
                "MODEL_API_URL": "https://model.example",
                "MODEL_API_TOKEN": "model-token",
            },
        )

    with pytest.raises(RuntimeError, match="MODEL_API_TOKEN"):
        resolve_ui_config(
            _Secrets(
                {
                    "AGENT_API_URL": "https://agent.example",
                    "MODEL_API_URL": "https://model.example",
                    "AGENT_API_TOKEN": "agent-token",
                    "REQUIRE_API_TOKENS": "true",
                }
            ),
            environ={},
        )

    with pytest.raises(RuntimeError, match="AGENT_API_URL"):
        resolve_ui_config(
            _Secrets(),
            environ={
                "REQUIRE_HTTPS_BACKEND_URLS": "true",
                "AGENT_API_URL": "http://agent.example",
                "MODEL_API_URL": "https://model.example",
            },
        )


def test_readonly_database_url_precedence_and_legacy_fallback(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        agent_db,
        "create_engine",
        lambda url, **kwargs: captured.update(url=url, kwargs=kwargs) or object(),
    )
    monkeypatch.setenv("READONLY_DATABASE_URL", "postgresql://canonical")
    monkeypatch.setenv("DATABASE_URL", "postgresql://legacy")
    agent_db.readonly_engine.cache_clear()

    agent_db.readonly_engine()

    assert captured["url"] == "postgresql://canonical"

    monkeypatch.delenv("READONLY_DATABASE_URL")
    agent_db.readonly_engine.cache_clear()
    agent_db.readonly_engine()
    assert captured["url"] == "postgresql://legacy"
    agent_db.readonly_engine.cache_clear()


def test_postgres_url_escapes_password_and_configures_ssl(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "db.example")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "grounded")
    monkeypatch.setenv("POSTGRES_SSLMODE", "require")

    url = postgres_url("agent_ro", "p@ss:/word")

    assert url.host == "db.example"
    assert url.password == "p@ss:/word"
    assert url.query["sslmode"] == "require"


def test_mlflow_settings_are_independent_and_environment_driven(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example")
    monkeypatch.setenv("MLFLOW_BACKEND_STORE_URI", "postgresql://metadata.example")
    monkeypatch.setenv("MLFLOW_ARTIFACTS_DESTINATION", "s3://artifacts/model")

    settings = mlflow_settings()

    assert settings == {
        "tracking_uri": "https://mlflow.example",
        "backend_store_uri": "postgresql://metadata.example",
        "artifacts_destination": "s3://artifacts/model",
    }


def test_mlflow_docker_hostname_is_rewritten_only_for_native_execution(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
    monkeypatch.setattr(ml_config, "_running_in_container", lambda: False)
    assert ml_config.mlflow_tracking_uri() == "http://127.0.0.1:5000"

    monkeypatch.setattr(ml_config, "_running_in_container", lambda: True)
    assert ml_config.mlflow_tracking_uri() == "http://mlflow:5000"
