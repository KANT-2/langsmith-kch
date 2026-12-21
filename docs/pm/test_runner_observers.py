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
