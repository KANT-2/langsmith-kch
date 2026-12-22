"""핵심 기능 미완료 4건(UI·스케줄러 보완) 백엔드 회귀.

- C 트랙 예방 계획: 통합 tick이 활성 이용권의 `contract_ops.recompute`를 주기 실행하고
  바뀐 조건의 위험·임박 마감 알림만 한 번 만든다.
- E 트랙 답변 후속: award 호환 응답이 `trusted`·`status`·`warnings`를 노출하고,
  사용자가 직접 받은 답장(`source_trust=user_confirmed`)만 canonical `/api/replies/{id}/confirm`으로
  계획에 반영된다. 미신뢰(flagged) 답장은 409로 막힌다.
- B 트랙 증빙: UI가 쓰는 `/api/passes/{id}/evidence`·`/api/evidence-items*` 요약·확인 흐름.
- D 트랙 포트폴리오: 가용시간 저장 후 바뀐 경우 `changed_fields`에 `availability`.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.approval.store import InMemoryStore
from app.notifications import store as nstore
from app.scheduler import tick
from tests._v15_helpers import client_for
from tests.test_flow import notice, user

KST = ZoneInfo("Asia/Seoul")


def _sent_case(client) -> dict:
    case = notice(client)["case"]
    drafts = client.get(f"/api/cases/{case['case_id']}/drafts").json()
    d = next(x for x in drafts if x["route"] == "business")
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200
    assert client.post(f"/api/drafts/{d['draft_id']}/sent").status_code == 200
    plan = client.put(
        f"/api/cases/{case['case_id']}/refund-plan",
        json={"expected_refund_on": "2026-12-25"},
    )
    assert plan.status_code == 200, plan.text
    return case


# ---------------------------------------------------------------- C. 스케줄러 예방 계획 훅


def test_tick_recomputes_prevention_plan_once_and_only_on_change():
    store = InMemoryStore()
    store.save_pass(user("pass-a", contract__expires_on=date(2027, 1, 25)))
    first = tick.tick_store(store, as_of=datetime(2027, 1, 22, 9, 0, tzinfo=KST))
    assert first["prevention_plans_checked"] == 1
    assert first["prevention_plans_changed"] == 1
    assert first["prevention_notifications_new"] == 1
    codes = [r.code for r in nstore.list_notifications(store)]
    assert "PASS_EXPIRY" in codes
    state = store.get_doc("prevention_state", "pass-a")
    assert state is not None and state[1]["checked_on"] == "2027-01-22"

    # 같은 조건으로 다시 돌면 바뀐 것이 없어 알림 0건 (중복 방지)
    second = tick.tick_store(store, as_of=datetime(2027, 1, 22, 10, 0, tzinfo=KST))
    assert second["prevention_plans_checked"] == 1
    assert second["prevention_plans_changed"] == 0
    assert second["prevention_notifications_new"] == 0
    assert len(nstore.list_notifications(store)) == len(codes)

    # 만료일이 바뀌면 바뀐 필드를 남기고 새 위험 기준으로 알림을 다시 만든다
    p = store.get_pass("pass-a")
    store.save_pass(
        p.model_copy(
            update={"contract": p.contract.model_copy(update={"expires_on": date(2027, 2, 10)})}
        )
    )
    third = tick.tick_store(store, as_of=datetime(2027, 1, 22, 11, 0, tzinfo=KST))
    assert third["prevention_plans_changed"] == 1
    assert third["prevention_notifications_new"] == 1
    state = store.get_doc("prevention_state", "pass-a")
    assert state is not None and "expires_on" in state[1]["changed_fields"]
    assert len(nstore.list_notifications(store)) == len(codes) + 1


# ---------------------------------------------------------------- E. 답변 신뢰·확인 버튼


def test_award_reply_exposes_trust_and_user_confirmed_confirm_flow():
    with client_for([user("pass-a")]) as (c, _store):
        case = _sent_case(c)
        cid = case["case_id"]
        thread = f"pasted:{cid}"
        link = c.post("/api/award/gmail/links", json={"thread_id": thread, "case_id": cid})
        assert link.status_code == 201, link.text
        text = "사정상 30만 원만 입금해 드리겠습니다. 나머지는 다음 주에 연락드릴게요."

        # 1) 사용자 확인 없이 붙여넣은 답장 → flagged·미신뢰 경고
        r = c.post(
            "/api/award/gmail/replies",
            json={"message_id": f"{thread}:1", "thread_id": thread, "body": text},
        )
        assert r.status_code == 201, r.text
        flagged = r.json()
        assert flagged["trusted"] is False and flagged["status"] == "flagged"
        assert flagged["applied"] is False
        assert flagged["warnings"] and any("출처" in w for w in flagged["warnings"])
        # 기존 #101 계약 필드는 그대로 남는다
        assert flagged["classification"] == "partial_accept"
        assert flagged["comparison"]["baseline_amount"] == 1_920_000
        # 미신뢰 답장은 canonical confirm이 409로 막는다
        blocked = c.post(f"/api/replies/{thread}:1/confirm", json={"confirm": True})
        assert blocked.status_code == 409
        assert blocked.json()["error"] == "untrusted_source"

        # 2) "내가 직접 받은 답장" 확인(source_trust=user_confirmed)으로 넣으면 신뢰 + 확인 대기
        ok = c.post(
            "/api/award/gmail/replies",
            json={
                "message_id": f"{thread}:2",
                "thread_id": thread,
                "body": text,
                "source_trust": "user_confirmed",
            },
        )
        assert ok.status_code == 201, ok.text
        trusted = ok.json()
        assert trusted["trusted"] is True and trusted["source_trust"] == "user_confirmed"
        assert trusted["status"] == "needs_confirmation" and trusted["applied"] is False

        # 3) 사용자 확인 버튼 → canonical confirm → 합의금이 계획 기준에 반영
        conf = c.post(f"/api/replies/{thread}:2/confirm", json={"confirm": True})
        assert conf.status_code == 200, conf.text
        body = conf.json()
        assert body["status"] == "confirmed" and body["applied"] is True
        assert body["applied_detail"]["settlement"]["promised_amount"] == 300_000
        basis = c.get(f"/api/cases/{cid}/settlement").json()
        assert basis["source"] == "reply_settlement" and basis["promised_amount"] == 300_000

        # award 뷰에도 확인 상태가 그대로 보인다
        replies = c.get(f"/api/award/gmail/threads/{thread}").json()["replies"]
        row = next(x for x in replies if x["message_id"] == f"{thread}:2")
        assert row["status"] == "confirmed" and row["applied"] is True and row["trusted"] is True

        # 잘못된 source_trust 값은 422
        bad = c.post(
            "/api/award/gmail/replies",
            json={
                "message_id": f"{thread}:3",
                "thread_id": thread,
                "body": text,
                "source_trust": "official",
            },
        )
        assert bad.status_code == 422


# ---------------------------------------------------------------- B. 증빙 화면 API 요약


def test_pass_evidence_summary_confirm_and_recheck_for_ui():
    with client_for([user("pass-a")]) as (c, _store):
        # 애매한 증빙: 업체명만 맞고 금액은 달라 확인 대기(needs_confirmation) + 충돌
        add = c.post(
            "/api/evidence-items",
            json={
                "kind": "receipt",
                "filename": "receipt.txt",
                "identifiers": {"business_name": "A필라테스 연남점", "amount": 1_000_000},
                "text": "영수증 A필라테스 연남점 1,000,000원",
            },
        )
        assert add.status_code == 201, add.text
        ev = add.json()
        assert ev["status"] == "needs_confirmation" and ev["conflicts"]
        summary = c.get("/api/passes/pass-a/evidence").json()
        assert summary["count"] == 1 and summary["pending_confirmation_count"] == 1
        assert summary["conflict_count"] == 1
        assert summary["items"][0]["basis"]

        # 확인 버튼 → linked + 재검증 기록
        eid = ev["evidence_id"]
        conf = c.post(f"/api/evidence-items/{eid}/confirm", json={"pass_id": "pass-a"})
        assert conf.status_code == 200, conf.text
        assert conf.json()["status"] == "linked" and conf.json()["linked_by"] == "user"
        summary = c.get("/api/passes/pass-a/evidence").json()
        assert summary["linked_count"] == 1 and summary["pending_confirmation_count"] == 0
        recheck = c.get("/api/passes/pass-a/evidence-recheck").json()
        assert recheck["pass_id"] == "pass-a" and recheck["events"]

        # 연결 해제 → unlinked로 남고 목록에서 빠진다
        un = c.post(f"/api/evidence-items/{eid}/unlink")
        assert un.status_code == 200 and un.json()["status"] == "unlinked"
        assert c.get("/api/passes/pass-a/evidence").json()["count"] == 0


# ---------------------------------------------------------------- D. 가용시간 저장·변경 감지


def test_portfolio_availability_save_stores_weekly_and_flags_availability_change():
    with client_for([user("pass-a")]) as (c, _store):
        # 만료일이 있어야 가용 슬롯 계산이 실제로 돈다
        patch = c.patch(
            "/api/passes/pass-a",
            json={"expected_version": 1, "contract": {"expires_on": "2027-02-28"}},
        )
        assert patch.status_code == 200, patch.text
        first = c.post(
            "/api/portfolio",
            json={
                "as_of": "2026-12-22",
                "availability": [{"weekday": 0, "slots": 2}, {"weekday": 3, "slots": 1}],
                "save": True,
            },
        )
        assert first.status_code == 200, first.text
        a = first.json()
        item = next(i for i in a["items"] if i["pass_id"] == "pass-a")
        assert item["feasibility"]["computed"] is True
        assert item["feasibility"]["available_slots"] >= 1
        assert a["calendar"]["availability_confirmed"] is True
        stored = c.get("/api/portfolio").json()
        assert stored["stored"]["weekly"] == [[0, 2.0], [3, 1.0]]

        # 같은 가용시간으로 다시 계산하면 바뀐 것 없음
        same = c.post(
            "/api/portfolio",
            json={
                "as_of": "2026-12-22",
                "availability": [{"weekday": 0, "slots": 2}, {"weekday": 3, "slots": 1}],
                "save": True,
            },
        ).json()
        assert same["changed"] is False and same["changed_fields"] == []

        # 가용시간을 바꾸면 changed + availability 필드
        changed = c.post(
            "/api/portfolio",
            json={
                "as_of": "2026-12-22",
                "availability": [{"weekday": 0, "slots": 4}],
                "save": True,
            },
        ).json()
        assert changed["changed"] is True and changed["changed_fields"] == ["availability"]
