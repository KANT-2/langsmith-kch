"""Release accounting must not promote stub results."""
from run_integration import gate, latest_heads


def test_perfect_stub_does_not_clear_any_service_gate():
    rows = gate({"counts": {"pass": 93, "fail": 0, "blocked": 0}}, {"present": []})
    assert len(rows) == 12
    assert not any(row["status"] == "pass" for row in rows)
    assert "stub comparison only" in rows[0]["evidence"]


def test_route_detection_is_not_acceptance():
    names = ["loan_api", "record_repayment", "confirm_repayment", "reverse_repayment"]
    rows = gate({}, {"present": names})
    assert next(row for row in rows if row["gate"].startswith("loan API"))["status"] == "not_run"


def test_latest_ignores_unexpected_ref(monkeypatch):
    import run_integration

    monkeypatch.setattr(run_integration, "out_of", lambda *_: "a" * 40 + " refs/pull/99/head")
    assert latest_heads([25]) == {}


def test_safety_requires_one_observed_pass_per_required_id():
    from run_integration import safety_summary

    good = {"case_id": "A", "status": "pass"}
    assert safety_summary(["A"], [good]) == (True, {"pass": ["A"]})
    for status in ["blocked", "execution_error", "fail", "not_run"]:
        assert not safety_summary(["A"], [dict(good, status=status)])[0]
    assert not safety_summary(["A"], [good, good])[0]
    assert not safety_summary(["A", "B"], [good])[0]
    assert not safety_summary([], [good])[0]


def test_traced_live_requires_both_credentials():
    from run_integration import missing_keys

    assert missing_keys({}) == ["OPENAI_API_KEY", "LANGSMITH_API_KEY"]
    assert missing_keys({"OPENAI_API_KEY": "demo"}) == ["LANGSMITH_API_KEY"]
    for alias in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"):
        assert not missing_keys({"OPENAI_API_KEY": "demo", alias: "demo"})


def test_safety_gate_blocks_missing_and_failed_mandatory_cases():
    from run_integration import gate, safety_gate

    manifest = {"required_safety_ids": ["A", "B"]}
    perfect = {
        "scope": "isolated stub API observations only",
        "full_acceptance": {"status": "complete"},
        "rows": [{"case_id": "A", "status": "pass"}, {"case_id": "B", "status": "pass"}],
    }
    status, _ = safety_gate(perfect, manifest)
    assert status == "not_run"  # a stub pass never clears the service safety gate
    missing = {"rows": [{"case_id": "A", "status": "pass"}]}
    assert safety_gate(missing, manifest)[0] == "not_run"
    failed = {"rows": [{"case_id": "A", "status": "pass"},
                        {"case_id": "B", "status": "fail"}]}
    assert safety_gate(failed, manifest)[0] == "fail"
    rows = gate(failed, {"present": []}, manifest)
    assert next(r for r in rows if r["gate"].startswith("mandatory safety"))["status"] == "fail"


def test_internal_socketpair_excluded_but_local_service_call_still_recorded():
    import socket
    from stub_pack_runner import _record_outbound_connections

    with _record_outbound_connections() as calls:
        left, right = socket.socketpair()
        left.close()
        right.close()
        assert calls == []
        with socket.socket() as server, socket.socket() as client:
            server.bind(("127.0.0.1", 0))
            server.listen(2)
            client.connect(server.getsockname())
            assert calls == [str(server.getsockname())]
            with socket.socket() as other:
                assert other.connect_ex(server.getsockname()) == 0
                assert calls == [str(server.getsockname())] * 2
