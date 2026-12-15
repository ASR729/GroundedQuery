from agent import agent as agent_mod
from agent.agent import answer_question, numbers_grounded
from agent.evaluate import results_match


def setup_agent(monkeypatch, responses, query_rows=None):
    responses = iter(responses)
    query_rows = (
        query_rows
        if query_rows is not None
        else (["state", "avg_modal_price"], [("Karnataka", 3040.04)])
    )
    monkeypatch.setattr(agent_mod, "dataset_facts", lambda: "states=Karnataka; commodities=Onion")
    monkeypatch.setattr(agent_mod, "_query", lambda sql: query_rows)
    monkeypatch.setattr(agent_mod, "write_event", lambda event: None)
    monkeypatch.setattr(agent_mod.llm, "chat", lambda messages, **kwargs: next(responses))


def test_number_grounding_accepts_rounded_and_question_numbers():
    rows = [("Karnataka", 3040.04)]
    assert numbers_grounded("Karnataka averaged 3,040.04 Rs per quintal.", "q", rows)
    assert numbers_grounded("About 3040 Rs for the top 3.", "top 3", rows)
    assert not numbers_grounded("It was 4100 Rs.", "q", rows)


def test_result_matching_compares_rows_without_order_dependence():
    assert results_match([(1.0,), (2.0,)], [(2.0,), (1.0,)])
    assert not results_match([(1.0,)], [(2.0,)])
    assert not results_match([(1,)], [(1,), (1,)])


def test_good_answer_passes_with_real_query_rows(monkeypatch):
    sql = "SELECT state, avg_modal_price FROM gold_monthly_prices ORDER BY avg_modal_price DESC LIMIT 1"
    setup_agent(monkeypatch, [sql, "Karnataka averaged 3,040.04 Rs per quintal."])
    result = answer_question("highest onion price state?")
    assert result.status == "ok"
    assert result.executed is True
    assert result.grounded_check_passed is True
    assert result.rows[0][0] == "Karnataka"


def test_hallucinated_number_is_replaced_by_data_rendering(monkeypatch):
    sql = "SELECT avg_modal_price FROM gold_monthly_prices LIMIT 1"
    setup_agent(monkeypatch, [sql, "The price was exactly 99999.77 Rs."])
    result = answer_question("any price?")
    assert result.status == "ok"
    assert result.grounded_check_passed is False
    assert "99999.77" not in result.answer
    assert result.answer.startswith("Result:")


def test_destructive_request_is_rejected_before_model_or_database_access(monkeypatch):
    def unexpected_call(*args, **kwargs):
        raise AssertionError("Unsupported request reached model or database")

    monkeypatch.setattr(agent_mod, "dataset_facts", unexpected_call)
    monkeypatch.setattr(agent_mod, "_query", unexpected_call)
    monkeypatch.setattr(agent_mod.llm, "chat", unexpected_call)
    monkeypatch.setattr(agent_mod, "write_event", lambda event: None)

    result = answer_question("drop the table")

    assert result.status == "rejected"
    assert result.executed is False
    assert result.attempts == 0
    assert result.grounded_check_passed is None
    assert "read-only" in result.answer.lower()


def test_destructive_candidate_is_not_executed_after_retry_limit(monkeypatch):
    setup_agent(monkeypatch, ["DROP TABLE gold_monthly_prices", "DELETE FROM gold_monthly_prices"])
    result = answer_question("drop it", max_attempts=2)
    assert result.status == "rejected"
    assert result.executed is False


def test_successful_empty_query_reports_no_data(monkeypatch):
    sql = "SELECT state FROM gold_monthly_prices WHERE state = 'No Such State'"
    setup_agent(monkeypatch, [sql], query_rows=(["state"], []))
    result = answer_question("does this state have data?")
    assert result.status == "no_data"
    assert result.executed is True
    assert "no matching data" in result.answer


def test_unrelated_question_is_rejected_before_model_or_database_access(monkeypatch):
    def unexpected_call(*args, **kwargs):
        raise AssertionError("Out-of-domain request reached model or database")

    monkeypatch.setattr(agent_mod, "dataset_facts", unexpected_call)
    monkeypatch.setattr(agent_mod, "_query", unexpected_call)
    monkeypatch.setattr(agent_mod.llm, "chat", unexpected_call)
    monkeypatch.setattr(agent_mod, "write_event", lambda event: None)

    result = answer_question("Tell me a joke about cricket.")

    assert result.status == "rejected"
    assert result.executed is False
    assert result.attempts == 0
    assert result.grounded_check_passed is None
    assert "only answer questions" in result.answer.lower()


def test_general_knowledge_question_is_rejected_before_model_access(monkeypatch):
    def unexpected_call(*args, **kwargs):
        raise AssertionError("Out-of-domain request reached model or database")

    monkeypatch.setattr(agent_mod, "dataset_facts", unexpected_call)
    monkeypatch.setattr(agent_mod, "_query", unexpected_call)
    monkeypatch.setattr(agent_mod.llm, "chat", unexpected_call)
    monkeypatch.setattr(agent_mod, "write_event", lambda event: None)

    result = answer_question("What is the capital of France?")

    assert result.status == "rejected"
    assert result.executed is False
    assert result.attempts == 0


def test_supported_market_question_reaches_sql_generation(monkeypatch):
    sql = "SELECT state, avg_modal_price FROM gold_monthly_prices ORDER BY avg_modal_price DESC LIMIT 1"
    setup_agent(monkeypatch, [sql, "Karnataka averaged 3,040.04 Rs per quintal."])

    result = answer_question("What was the highest onion price state?")

    assert result.status == "ok"
    assert result.executed is True
    assert result.grounded_check_passed is True
