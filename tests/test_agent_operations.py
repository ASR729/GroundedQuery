from agent import operations


def test_operations_sections_are_explicitly_unavailable_without_connection(monkeypatch):
    monkeypatch.delenv("OPS_READONLY_DATABASE_URL", raising=False)
    operations._ops_engine.cache_clear()
    result = operations.operations_snapshot()
    assert set(result) == {"pipeline_runs", "promotions", "drift_checks"}
    assert all(section["status"] == "not configured" for section in result.values())
    assert all(section["rows"] == [] for section in result.values())
    operations._ops_engine.cache_clear()


def test_operations_engine_escapes_password_from_component_settings(monkeypatch):
    captured = {}
    monkeypatch.delenv("OPS_READONLY_DATABASE_URL", raising=False)
    monkeypatch.setenv("OPS_RO_PASSWORD", "p@ss:/word")
    monkeypatch.setenv("POSTGRES_HOST", "db.example")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "grounded")
    monkeypatch.setenv("POSTGRES_SSLMODE", "require")
    monkeypatch.setattr(
        operations,
        "create_engine",
        lambda url, **kwargs: captured.update(url=url, kwargs=kwargs) or object(),
    )
    operations._ops_engine.cache_clear()

    operations._ops_engine()

    assert captured["url"].username == "ops_ro"
    assert captured["url"].password == "p@ss:/word"
    assert captured["url"].query["sslmode"] == "require"
    operations._ops_engine.cache_clear()


def test_promotions_snapshot_uses_canonical_audit_columns(monkeypatch):
    promotion = {
        "decided_at": "2026-12-11T00:00:00+00:00",
        "candidate_version": "3",
        "champion_version": "3",
        "candidate_mae": 12.5,
        "champion_mae": 13.0,
        "naive_mae": 20.0,
        "promoted": True,
        "reason": "passed all checks",
    }
    queries = []

    def fake_read_rows(query):
        queries.append(query)
        return [promotion] if "ops.model_promotion_log" in query else []

    monkeypatch.setattr(operations, "_read_rows", fake_read_rows)
    result = operations.operations_snapshot()

    assert "ORDER BY decided_at DESC" in queries[1]
    assert "logged_at" not in queries[1]
    assert result["promotions"] == {"status": "ok", "rows": [promotion]}
