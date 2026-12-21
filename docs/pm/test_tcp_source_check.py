"""Exercise real local TCP without upgrading partial observations to passes."""
import json
from pathlib import Path

import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import api_acceptance_v14 as tcp


def test_tcp_quote_control(tmp_path):
    pytest.importorskip("langgraph")
    backend = Path(__file__).resolve().parents[2] / "backend"
    evidence, checks = tcp.execute(backend, tmp_path)
    ids = evidence["S01"]["actual"]["verified_citations"]
    assert len(set(ids)) >= 3
    assert checks["S01_strict"] == {"status": 409, "error": "incomplete", "outbox": 0}
    assert checks["S01-V06"]["decision"] == "HOLD"
    rows = tcp.matrix(json.loads(tcp.MANIFEST.read_text(encoding="utf-8")), evidence)
    assert next(r for r in rows if r["id"] == "S01")["status"] == "blocked"
