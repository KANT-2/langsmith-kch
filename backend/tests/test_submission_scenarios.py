"""심사 장면 S1~S6을 배포 설정(근거 필수, 키 없음 = 규칙 모드)으로 CI에서 다시 돌린다.

기록 파일은 scripts/submission_scenarios.py --out 으로 만든다. 여기서는 통과 여부만 본다.
S7(환불 수령 취소)·Deep Agents 확인은 제출 후보에 해당 기능이 없어 통과로 세지 않는다.
"""

from scripts.submission_scenarios import run_all


def test_submission_scenarios_s1_to_s6_pass(tmp_path):
    results = {r.id: r for r in run_all(tmp_path)}
    failed = {
        k: r.actual
        for k, r in results.items()
        if r.id.startswith("S") and r.id != "S7" and r.status != "pass"
    }
    assert not failed, failed
    assert results["S7"].status == "not_run"
    assert results["DA"].status in ("blocked", "not_run")  # 성공으로 표시하지 않는다
