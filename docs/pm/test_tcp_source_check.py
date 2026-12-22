"""Exercise real local TCP without upgrading partial observations to passes."""
import json
from pathlib import Path

import sys


sys.path.insert(0, str(Path(__file__).parent))
import api_acceptance_v14 as tcp


def test_tcp_quote_control(tmp_path):
    backend = Path(__file__).resolve().parents[2] / "backend"
    evidence, checks = tcp.execute(backend, tmp_path)
    ids = evidence["S01"]["actual"]["verified_citations"]
    assert len(set(ids)) >= 3
    assert checks["S01_strict"] == {"status": 409, "error": "incomplete", "outbox": 0}
    assert checks["S01-V06"]["decision"] == "HOLD"
    rows = tcp.matrix(json.loads(tcp.MANIFEST.read_text(encoding="utf-8")), evidence)
    # 1222 하네스 보완: 요청서·사건·발송함 스냅샷으로 전체 효과를 관측하고 외부 소켓을 계측하면
    # S01이 부분 관측 차단이 아니라 실제 관측값으로 판정된다 (동결 기대값은 변경 없음).
    s01 = next(r for r in rows if r["id"] == "S01")
    assert s01["status"] == "pass", s01
    assert evidence["S01"]["actual"]["delta"]["external_send"] == 0
    assert evidence["S01"]["actual"]["delta"]["action_card"] == 1
    # 관측하지 못한 값은 여전히 blocked다 (AUTH-01은 data_exposed·model_calls·writes 미관측)
    assert next(r for r in rows if r["id"] == "AUTH-01")["status"] == "blocked"
    # 1222 여름 검수 반영: S05-D(전회 이용 완료)·S06(승인 반복)이 TCP에서 관측·통과한다.
    assert next(r for r in rows if r["id"] == "S05-D")["status"] == "pass"
    s06 = next(r for r in rows if r["id"] == "S06")
    assert s06["status"] == "pass", s06
    assert checks["S06"] == {"outbox": 1, "statuses": [200, 200, 200]}
    assert checks["S09-B"]["delta"]["artifact"] == 1
