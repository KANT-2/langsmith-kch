"""안전성 회귀 테스트 — 승인 만료·재검증 우회 사례 (영우님 독립 코드 리뷰 1·2번).

이 파일은 동결된 38개 안전성 평가셋(expected_cases_v1_4.json)과 **별도**로 둔다.
#106(영우님 승인 만료·재검증 수정, 10508c5d)이 RC3 통합본에 반영되어 xfail 을 제거하고
일반 회귀 테스트로 전환했다. 두 사례 모두 정상 통과한다.

- 1) 만료된 요청서를 고친 뒤 재검증 없이 승인 → 409 (approval_expired 등) 로 막힌다
- 2) 목표를 '계속 이용'으로 바꾼 뒤 옛 해지 요청서 승인 → 409 로 막힌다
- 3) 만료 안내·재검증 버튼(UI)은 화면 영역(Claude·수아님)
- 4) 알림 날짜만 바뀐 것은 '목표 변경'이 아니다, 5) PostgreSQL 무효 처리 롤백 방지는
  #106 에서 함께 고쳤다 (아래 CONTRACT_NOTES·#106 PG16 테스트)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.approval import service
from tests.test_flow import client, drafts, notice, user  # noqa: F401 — fixture 재사용

CONTRACT_NOTES = (
    "3) 만료 요청서에는 만료 안내 + 재검증 버튼이 보여야 한다 (UI: Claude·수아님)",
    "4) 알림 날짜만 바뀐 것은 '목표 변경'이 아니다 (#106: goal·goal_confirmed_at만 비교)",
    "5) PostgreSQL 에서 무효 처리된 요청서는 승인 대기로 롤백되지 않는다 (#106: PG16 확인)",
)


@pytest.fixture(autouse=True)
def _real_approval_clock():
    service.set_approval_clock(None)
    yield
    service.set_approval_clock(None)


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(UTC)


def test_edited_expired_draft_requires_reverification_before_approval(client):  # noqa: F811
    app_allow = client.app.state.allow_incomplete
    client.app.state.allow_incomplete = False
    try:
        case = notice(client)["case"]
        d = drafts(client, case["case_id"])["business"]
        created = _at(d["created_at"])
        later = created + timedelta(hours=25)
        service.set_approval_clock(lambda: later)

        # 만료된 요청서는 그대로는 승인 불가
        assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 409

        # 본문을 아주 조금 고쳐 새 버전을 만든다 (수정하면 새 created_at 이 붙는다)
        edited = client.put(f"/api/drafts/{d['draft_id']}", json={"body": d["body"] + "\n"})
        assert edited.status_code == 201, edited.text
        new = edited.json()
        assert new["status"] == "pending_approval"
        # #106: 수정본의 verified_at 은 원본 검증 시각 그대로다 (만료를 다시 주지 않는다).
        # 고친 시점(later)에서 1시간 뒤로 승인 시계를 둔다 — 실제 시계의 흐름과 같다
        # (store.now() 로 찍히는 created_at 은 실제 시각이라 승인 시계를 되돌리지 않는다).
        service.set_approval_clock(lambda: later + timedelta(hours=1))

        # 기대(안전 계약): 만료된 원본을 고친 것뿐이므로 재검증 없이 승인되면 안 된다
        res = client.post(f"/api/drafts/{new['draft_id']}/approve")
        assert res.status_code == 409 and res.json().get("error") in {
            "approval_expired",
            "stale",
            "reverify_required",
        }
        assert client.get("/api/outbox").json() == []
    finally:
        client.app.state.allow_incomplete = app_allow


def test_goal_change_to_continue_using_blocks_old_termination_draft(client):  # noqa: F811
    app_allow = client.app.state.allow_incomplete
    client.app.state.allow_incomplete = False
    try:
        case = notice(client)["case"]
        d = drafts(client, case["case_id"])["business"]
        # 사용자가 확인한 목표를 '계속 이용'으로 바꾼다 (해지·환불 요청서와 충돌)
        pref = client.put(
            "/api/passes/pass-a/preference",
            json={
                "goal": "continue_using",
                "confirmed_at": "2026-12-22T09:00:00+09:00",
                "expected_version": 0,
            },
        )
        assert pref.status_code == 200, pref.text

        # 기대(안전 계약): 확인된 목표가 바뀌었으므로 옛 해지 요청서는 재검증 없이 승인 불가
        res = client.post(f"/api/drafts/{d['draft_id']}/approve")
        assert res.status_code == 409
        assert client.get("/api/outbox").json() == []
    finally:
        client.app.state.allow_incomplete = app_allow


def test_contract_notes_present():
    """3·4·5번(UI·문구·PG 롤백)은 이 작업 범위 밖 계약 메모로 남긴다."""
    assert len(CONTRACT_NOTES) == 3
    assert all(note[:2] in ("3)", "4)", "5)") for note in CONTRACT_NOTES)
