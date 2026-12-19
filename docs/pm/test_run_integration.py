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
