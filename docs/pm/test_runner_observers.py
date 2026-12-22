"""Self-tests for the 1222 runner observers: they must detect real calls and writes,
so an observed 0 means 'nothing happened', not 'nothing was measured'."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import stub_pack_runner as runner  # noqa: E402


def test_model_call_counter_counts_real_chat_model_calls():
    from langchain_core.language_models.fake_chat_models import FakeListChatModel

    model = FakeListChatModel(responses=["a", "b", "c"])
    with runner._ModelCallCounter() as counter:
        model.invoke("x")
        model.invoke("y")
    assert counter.calls == 2
    model.invoke("z")  # restored after the window
    assert counter.calls == 2


def test_store_fingerprint_changes_on_write_and_not_on_read():
    from app.approval.store import InMemoryStore
    from app.schemas import RecordKind

    st = InMemoryStore()
    before = runner._fp_store(st)
    st.list_docs("k")
    assert runner._fp_store(st) == before
    st.record(RecordKind.NOTICE_RECEIVED, "x")
    assert runner._fp_store(st) != before
    mid = runner._fp_store(st)
    st.put_doc("k", "d", {"a": 1})
    st.put_doc("k", "d", {"a": 2})
    assert runner._fp_store(st) != mid


def test_loan_message_adapter_refuses_unknown_correction_target():
    fixture = {"input": {"operations": [
        {"operation": "submit_loan_message", "args": {"body": "x", "occurred_at": "t",
                                                      "corrects": "some_other_event"}}]}}
    assert runner.loan_missing(fixture) == ["submit_loan_message.corrects=some_other_event"]


def test_trace_collector_sees_run_inputs_so_absence_is_meaningful():
    from langchain_core.runnables import RunnableLambda

    col = runner._trace_collector()
    start = len(col.runs)
    RunnableLambda(lambda x: x).invoke({"cookie": "SECRET-COOKIE-123"})
    dumped = "".join(r.model_dump_json() for r in col.runs[start:])
    assert "SECRET-COOKIE-123" in dumped  # 들어 있으면 찾는다 → AUTH-07의 False는 실제 부재


def test_business_route_resolution_uses_refund_evidence_route_without_amount(tmp_path, monkeypatch):
    """S08-A: the business route is settled only through refund-plan → due tick → 'received',
    with no amount sent by the adapter (the product computes the expected refund)."""
    import json
    import os

    monkeypatch.setattr(runner, "PRODUCTION_APPROVAL", True)
    for key, value in {"STUB_STEP_DELAY_S": "0", "LANGSMITH_TRACING": "false",
                       "ALLOW_INCOMPLETE_APPROVAL": "false", "OPENAI_API_KEY": ""}.items():
        monkeypatch.setitem(os.environ, key, value)
    assert runner.pass_missing({"input": {"operations": [
        {"operation": "record_route_resolution", "args": {"route": "business"}}]}}) == []
    assert runner.pass_missing({"input": {"operations": [
        {"operation": "record_route_resolution", "args": {"route": "other"}}]}}) == [
        "record_route_resolution.route=other"]
    from app.main import app

    pack = json.loads((runner.ROOT / "acceptance_inputs.json").read_text())
    ids = json.loads((runner.ROOT / "required_inventory.json").read_text())["cases"]
    fixture = runner.materialize(pack, ids)["S08-A"]
    sent = []
    from fastapi.testclient import TestClient

    original = TestClient.post

    def spy(self, url, *args, **kwargs):
        if str(url).endswith("/refund-check"):
            sent.append(kwargs.get("json"))
        return original(self, url, *args, **kwargs)

    monkeypatch.setattr(TestClient, "post", spy)
    actual = runner.execute(fixture, app, tmp_path)
    assert actual["business_refund_check"] == "resolved"
    assert sent == [{"response": "received"}]  # no adapter-supplied amount
    assert actual["effects"]["external_send"] == 0 and actual["effects"]["outbox"] == 0


def test_restart_service_blocked_without_database(monkeypatch):
    monkeypatch.delenv("RUNNER_DATABASE_URL", raising=False)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    fixture = {"input": {"operations": [{"operation": "restart_service", "args": {}}]}}
    assert runner.pass_missing(fixture) == ["restart_service"]


def test_restart_service_rebuilds_registry_from_postgres(tmp_path, monkeypatch):
    """EXEC-02: the restart drops the in-process registry/pool; the session and the
    notice dedup survive only because they are in Postgres."""
    import json
    import os

    import pytest

    if not runner.runner_database_url():
        pytest.skip("Postgres 없음")
    monkeypatch.setattr(runner, "PRODUCTION_APPROVAL", True)
    for key, value in {"STUB_STEP_DELAY_S": "0", "LANGSMITH_TRACING": "false",
                       "ALLOW_INCOMPLETE_APPROVAL": "false", "OPENAI_API_KEY": ""}.items():
        monkeypatch.setitem(os.environ, key, value)
    from app.main import app
    from app.session import PgSessionRegistry

    built = []
    original = PgSessionRegistry.__init__

    def spy(self, *a, **kw):
        built.append(self)
        original(self, *a, **kw)

    monkeypatch.setattr(PgSessionRegistry, "__init__", spy)
    pack = json.loads((runner.ROOT / "acceptance_inputs.json").read_text())
    ids = json.loads((runner.ROOT / "required_inventory.json").read_text())["cases"]
    actual = runner.execute(runner.materialize(pack, ids)["EXEC-02"], app, tmp_path)
    assert actual["restarted"] is True and len(built) == 2 and built[0] is not built[1]
    assert built[0].pool is not built[1].pool and built[0].pool.closed
    assert actual["http_statuses"] == [202, 202]  # same cookie accepted after restart
    assert actual["decisions"] == ["ACTION", "SILENT"]
    assert actual["effects"]["outbox"] == 0 and actual["effects"]["external_send"] == 0
