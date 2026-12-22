"""D. 여러 이용권 + 개인 일정 통합 — 우선순위·가용 시간 비교·일정 충돌·대안·재검토·거절 반영."""

from __future__ import annotations

import pytest

from tests._v15_helpers import client_for
from tests.test_flow import user


def _yoga():
    return user(
        "pass-yoga",
        business__name="C요가",
        business__branch="망원점",
        business__biz_reg_no="000-00-00003",
        contract__product_name="10회 수강권",
        contract__total_sessions=10,
        contract__price=500000,
        contract__signed_on="2026-11-01",
        contract__expires_on="2027-01-31",
        contract__clauses=[
            {"clause_id": "y1", "title": "환불", "text": "중도 해지 시 남은 금액을 환급한다."},
            {"clause_id": "y2", "title": "연장", "text": "만료 7일 전까지 연장을 신청할 수 있다."},
        ],
        payment__method="bank_transfer",
        payment__amount=500000,
        payment__paid_on="2026-11-01",
        payment__installment=None,
        usage__used_sessions=9,
        usage__last_used_on="2026-11-20",
    )


@pytest.fixture
def ctx():
    pass_a = user(
        "pass-a",
        contract__expires_on="2026-12-31",
        usage__used_sessions=8,
        usage__last_used_on="2026-11-22",
    )
    with client_for([pass_a, _yoga()]) as (c, store):
        yield c, store


def _log(client, pass_id: str, rows: list[tuple[int, str]]) -> None:
    for used, on in rows:
        r = client.post(f"/api/passes/{pass_id}/usage", json={"used_sessions": used, "on": on})
        assert r.status_code == 200, r.text


def _seed_logs(client) -> None:
    # pass-a: 21일 동안 2회 → 만료까지 29회 남음 (만료 위험)
    _log(client, "pass-a", [(6, "2026-11-01"), (8, "2026-11-22")])
    # pass-yoga: 19일 동안 9회 → 곧 회차 소진
    _log(client, "pass-yoga", [(0, "2026-11-01"), (9, "2026-11-20")])


def test_portfolio_prioritizes_expiry_risk_and_does_not_write_calendar(ctx):
    client, store = ctx
    _seed_logs(client)
    r = client.post("/api/portfolio", json={"as_of": "2026-12-01"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [i["pass_id"] for i in out["items"]] == ["pass-a", "pass-yoga"]
    first = out["items"][0]
    assert first["priority"] == 1 and first["risk"]["kind"] == "expiry_unused"
    assert first["risk"]["severity"] == "high"
    assert first["remaining_sessions"] == 32 and first["days_left"] == 30
    assert first["projected_unused_value"] and first["projected_unused_value"] > 0
    second = out["items"][1]
    assert second["risk"]["kind"] == "exhaust_soon" and second["remaining_sessions"] == 1
    # 가용 시간 입력이 없으면 소진 가능성을 지어내지 않는다
    assert first["feasibility"]["computed"] is False
    # 외부 일정 생성 없음
    assert out["calendar"]["written_to_calendar"] is False
    # 확인된 목표가 없으면 한쪽을 단정하지 않는다
    rec = out["recommendations"][0]
    assert rec["pass_id"] == "pass-a" and rec["suggestion"] == "pause_or_extension"
    assert "확인된 목표가 없어" in rec["why"]
    # 대안 4가지가 조항 근거와 함께
    alts = {a["option"]: a for a in first["alternatives"]}
    assert set(alts) == {"pause", "extension", "transfer", "refund"}
    assert alts["refund"]["available"] == "possible"
    assert alts["refund"]["estimated_amount"] == 1_920_000
    assert alts["transfer"]["available"] == "needs_confirmation"  # 계약서 양도 조항 있음
    assert alts["pause"]["available"] == "clause_missing"


def test_confirmed_goal_changes_recommendation_and_current_fact_wins(ctx):
    client, store = ctx
    _seed_logs(client)
    r = client.put(
        "/api/passes/pass-a/preference",
        json={"goal": "continue_using", "confirmed_at": "2026-11-30T10:00:00+09:00"},
    )
    assert r.status_code == 200, r.text
    out = client.post("/api/portfolio", json={"as_of": "2026-12-01"}).json()
    rec = out["recommendations"][0]
    assert rec["pass_id"] == "pass-a" and rec["suggestion"] == "pause_or_extension"
    assert "계속 이용" in rec["why"]
    assert out["items"][0]["goal_confirmed"] is True
    assert out["items"][0]["confirmed_goal"] == "continue_using"

    # 확인된 생활 패턴 기억(확인된 것만)이 반영된다
    mem = client.post(
        "/api/memories",
        json={"content": "평일 저녁에 운동을 몰아서 해요", "kind": "pattern", "confirmed": True},
    )
    assert mem.status_code == 201, mem.text
    out2 = client.post("/api/portfolio", json={"as_of": "2026-12-01"}).json()
    assert [p["content"] for p in out2["confirmed_patterns"]] == ["평일 저녁에 운동을 몰아서 해요"]

    # 현재 확인된 사실(환불 다 받아 해결)이 과거 선호보다 먼저다
    from app.v15 import feedback as fb

    p = store.get_pass("pass-a")
    from app.schemas import Resolution, ResolutionKind

    p.resolutions.append(
        Resolution(
            kind=ResolutionKind.REFUND_RECEIVED,
            route="business",
            settles_all=True,
            recorded_at="2026-12-02T10:00:00+09:00",
            note="전액 환불 받음",
        )
    )
    store.save_pass(p)
    resolved = fb.resolve_preferences(store, store.get_pass("pass-a"))
    assert resolved["effective_goal"] == "want_to_end"
    assert (
        resolved["source"] == "current_fact"
        and resolved["superseded_preference"] == "continue_using"
    )
    assert "현재 확인된 사실" in resolved["reason"]


def test_availability_calendar_conflicts_and_feasibility(ctx):
    client, store = ctx
    _seed_logs(client)
    body = {
        "as_of": "2026-12-01",
        "availability": [
            {"weekday": 0, "slots": 2, "confirmed": True},
            {"weekday": 3, "slots": 2, "confirmed": True},
        ],
        "calendar_events": [
            {
                "title": "병원 예약",
                "start": "2026-12-07T10:00:00+09:00",
                "end": "2026-12-07T11:00:00+09:00",
            },
            {
                "title": "연말 일정",
                "start": "2026-12-31T18:00:00+09:00",
                "end": "2026-12-31T20:00:00+09:00",
            },
        ],
    }
    out = client.post("/api/portfolio", json=body).json()
    first = out["items"][0]
    f = first["feasibility"]
    assert f["computed"] is True and f["possible_to_exhaust"] is False
    assert f["remaining_sessions"] == 32
    assert f["busy_days"] == ["2026-12-07", "2026-12-31"]  # 월·목 가용 시간 중 겹친 날
    assert f["available_slots"] < 32 and f["shortfall"] == 32 - f["available_slots"] > 0
    assert "주당 4회 가용" in f["basis"]
    # 만료일(12/31)이 개인 일정과 겹침 → 일정 충돌 표시
    assert any(c["date"] == "2026-12-31" for c in first["schedule_conflicts"])
    assert out["calendar"]["events_read"] == 2

    # 일정이 바뀌면 다시 검토 (changed=True · calendar)
    body2 = {**body, "calendar_events": body["calendar_events"][:1]}
    out2 = client.post("/api/portfolio", json=body2).json()
    assert out2["changed"] is True and "calendar" in out2["changed_fields"]
    # 같은 입력으로 다시 → 바뀐 것 없음
    out3 = client.post("/api/portfolio", json=body2).json()
    assert out3["changed"] is False


def test_rejected_recommendation_not_reexposed_and_edited_value_shown(ctx):
    client, store = ctx
    _seed_logs(client)
    out = client.post("/api/portfolio", json={"as_of": "2026-12-25"}).json()
    rec = out["recommendations"][0]
    assert rec["pass_id"] == "pass-a"

    # 거절 → 7일 동안 다시 노출하지 않는다
    r = client.post(
        "/api/recommendations/feedback",
        json={
            "recommendation_id": rec["recommendation_id"],
            "pass_id": "pass-a",
            "kind": rec["kind"],
            "action": "rejected",
            "note": "휴회는 안 해요",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["consecutive_rejections"] == 1 and r.json()["hidden_until"]

    hidden = client.post("/api/portfolio", json={"as_of": "2026-12-25"}).json()
    assert hidden["recommendations"] == []
    assert hidden["hidden_recommendations"][0]["hidden_reason"] == "rejected_cooldown"

    # 쿨다운이 지나면 다시 보인다
    later = client.post("/api/portfolio", json={"as_of": "2027-01-05"}).json()
    assert [r["pass_id"] for r in later["recommendations"]] == ["pass-a"]

    # 수정 → 수정한 내용으로 보여 준다
    r2 = client.post(
        "/api/recommendations/feedback",
        json={
            "recommendation_id": rec["recommendation_id"],
            "pass_id": "pass-a",
            "kind": rec["kind"],
            "action": "edited",
            "edited_value": "이번 주에 업체에 휴회 대신 연장 문의하기",
        },
    )
    assert r2.status_code == 201
    edited = client.post("/api/portfolio", json={"as_of": "2027-01-05"}).json()
    shown = edited["recommendations"][0]
    assert shown["edited"] is True
    assert shown["suggestion"] == "이번 주에 업체에 휴회 대신 연장 문의하기"
    assert shown["suggestion_original"] == "pause_or_extension"

    # 수락하면 이미 처리한 추천으로 다시 노출하지 않는다
    client.post(
        "/api/recommendations/feedback",
        json={
            "recommendation_id": rec["recommendation_id"],
            "pass_id": "pass-a",
            "action": "accepted",
        },
    )
    done = client.post("/api/portfolio", json={"as_of": "2027-01-06"}).json()
    assert done["recommendations"] == []
    assert done["hidden_recommendations"][0]["hidden_reason"] == "already_accepted"


def test_personalization_pause_and_resume(ctx):
    client, store = ctx
    _seed_logs(client)
    client.put(
        "/api/passes/pass-a/preference",
        json={"goal": "want_to_end", "confirmed_at": "2026-11-30T10:00:00+09:00"},
    )
    on = client.post("/api/portfolio", json={"as_of": "2026-12-01"}).json()
    assert on["recommendations"][0]["suggestion"] == "refund"
    assert on["personalization_enabled"] is True

    r = client.put("/api/personalization", json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    off = client.post("/api/portfolio", json={"as_of": "2026-12-01"}).json()
    assert off["personalization_enabled"] is False
    assert off["recommendations"] == []
    assert off["hidden_recommendations"][0]["hidden_reason"] == "personalization_paused"
    assert off["confirmed_patterns"] == []
    assert off["items"][0]["goal_confirmed"] is False

    back = client.put("/api/personalization", json={"enabled": True})
    assert back.json()["enabled"] is True
    resumed = client.post("/api/portfolio", json={"as_of": "2026-12-01"}).json()
    assert resumed["recommendations"][0]["suggestion"] == "refund"
    setting = client.get("/api/personalization").json()
    assert [h["action"] for h in setting["history"]] == ["pause", "resume"]
