"""Environment and Streamlit-secrets resolution for the frontend."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class UIConfig:
    agent_api_url: str
    model_api_url: str
    agent_api_token: str
    model_api_token: str


def _resolve(
    name: str,
    *,
    secrets: Any,
    environ: Mapping[str, str],
) -> str:
    environment_value = environ.get(name)
    if environment_value:
        return environment_value
    try:
        return str(secrets.get(name, "") or "")
    except (FileNotFoundError, KeyError):
        return ""


def _resolve_flag(
    name: str,
    *,
    secrets: Any,
    environ: Mapping[str, str],
) -> bool:
    return _resolve(name, secrets=secrets, environ=environ).strip().lower() in {
        "1",
        "true",
        "yes",
    }


def resolve_ui_config(
    secrets: Any,
    *,
    environ: Mapping[str, str] | None = None,
) -> UIConfig:
    values = os.environ if environ is None else environ
    config = UIConfig(
        agent_api_url=_resolve(
            "AGENT_API_URL", secrets=secrets, environ=values
        ).rstrip("/")
        or "http://127.0.0.1:8002",
        model_api_url=_resolve(
            "MODEL_API_URL", secrets=secrets, environ=values
        ).rstrip("/")
        or "http://127.0.0.1:8001",
        agent_api_token=_resolve("AGENT_API_TOKEN", secrets=secrets, environ=values),
        model_api_token=_resolve("MODEL_API_TOKEN", secrets=secrets, environ=values),
    )

    if _resolve_flag("REQUIRE_API_TOKENS", secrets=secrets, environ=values):
        missing = [
            name
            for name, value in (
                ("AGENT_API_TOKEN", config.agent_api_token),
                ("MODEL_API_TOKEN", config.model_api_token),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(f"Missing required API configuration: {', '.join(missing)}")

    if _resolve_flag("REQUIRE_HTTPS_BACKEND_URLS", secrets=secrets, environ=values):
        insecure = [
            name
            for name, url in (
                ("AGENT_API_URL", config.agent_api_url),
                ("MODEL_API_URL", config.model_api_url),
            )
            if not url.lower().startswith("https://")
        ]
        if insecure:
            raise RuntimeError(
                f"Hosted backend URLs must use HTTPS: {', '.join(insecure)}"
            )

    return config


def endpoint_matches(url: str, base_url: str) -> bool:
    return url == base_url or url.startswith(f"{base_url}/")


def api_headers(
    url: str,
    config: UIConfig,
) -> dict[str, str]:
    if url.rstrip("/") in {
        f"{config.agent_api_url}/health",
        f"{config.model_api_url}/health",
    }:
        return {}
    if endpoint_matches(url, config.model_api_url):
        token = config.model_api_token
    elif endpoint_matches(url, config.agent_api_url):
        token = config.agent_api_token
    else:
        return {}
    return {"Authorization": f"Bearer {token}"} if token else {}
