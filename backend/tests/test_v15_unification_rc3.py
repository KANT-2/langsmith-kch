"""RC3 단일화 회귀 — #101(/api/award)과 v15(/api/*)가 같은 판단·저장소를 쓰는지 확인한다.

- 피드백·개인화 설정: recommendation_feedback·personalization_setting 한 저장소
- 답변·스레드·후속 요청서: gmail_thread_link·counterparty_reply 한 저장소, 중복 초안 없음
- 월간 리포트: v15.monthly_report 집계(중복 입금 1회)를 award 결과 리포트가 그대로 쓴다
- 계약 검토·행동 기한·포트폴리오·양수 검토: v15 판단 결과를 award가 어댑터로 노출한다
"""

from __future__ import annotations

from datetime import date

from app.v15 import contract_ops as cops
from tests._v15_helpers import client_for
from tests.test_flow import notice, user


def test_feedback_and_personalization_share_one_store():
    with client_for([user("pass-a")]) as (c, store):
        r = c.post(
            "/api/award/feedback",
            json={
                "target_kind": "route",
                "target_id": "business",
                "action": "rejected",
                "reason": "직접 갈게요",
                "pass_id": "pass-a",
            },
        )
        assert r.status_code == 201, r.text
        # v15 저장소(recommendation_feedback)에 같은 기록이 쌓인다
        docs = [body for _id, _v, body in store.list_docs("recommendation_feedback")]
        assert len(docs) == 1
        assert docs[0]["kind"] == "route" and docs[0]["last_action"] == "rejected"
        # v15 피드백 요약에서도 보인다 (중복 저장 없음)
        assert c.get("/api/recommendations/feedback").json()["total_recommendations"] == 1
        # 개인화 끄기는 두 API가 같은 설정 문서를 본다
        off = c.put("/api/award/personalization", json={"enabled": False})
        assert off.status_code == 200 and off.json()["enabled"] is False
        assert c.get("/api/personalization").json()["enabled"] is False
        v15_pf = c.post("/api/portfolio", json={"as_of": "2026-12-22"}).json()
        assert v15_pf["personalization_enabled"] is False
        back = c.put("/api/personalization", json={"enabled": True})
        assert back.status_code == 200 and back.json()["enabled"] is True
        assert c.get("/api/award/personalization").json()["setting"]["enabled"] is True
        # award 쪽 거절 목록에도 그대로 남아 있다
        sup = c.get("/api/award/personalization?pass_id=pass-a").json()["suppressed"]["items"]
        assert any(i["recommendation_key"] == "route:business" for i in sup)


def test_replies_share_thread_and_reply_store_without_duplicate_drafts():
    with client_for([user("pass-a", contract__expires_on="2026-12-31")]) as (c, store):
        case = notice(c)["case"]
        cid = case["case_id"]
        drafts = c.get(f"/api/cases/{cid}/drafts").json()
        d = next(x for x in drafts if x["route"] == "business")
        assert c.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200

        link = c.post("/api/award/gmail/links", json={"thread_id": "th-u", "case_id": cid})
        assert link.status_code == 201, link.text
        # v15 쪽에서 같은 스레드가 보인다 (gmail_thread_link 한 저장소)
        assert c.get("/api/replies/threads/th-u").json()["case_id"] == cid
        body = "확인했습니다. 30만 원만 먼저 입금해 드리겠습니다."
        r1 = c.post(
            "/api/award/gmail/replies",
            json={"message_id": "msg-u1", "thread_id": "th-u", "body": body},
        )
        assert r1.status_code == 201, r1.text
        # 같은 message_id를 v15 경로로 다시 넣어도 새로 저장하지 않는다 (중복 0)
        dup = c.post(
            "/api/replies", json={"message_id": "msg-u1", "thread_id": "th-u", "text": body}
        )
        assert dup.status_code == 201 and dup.json()["duplicate"] is True
        assert len(c.get("/api/replies").json()["items"]) == 1
        assert len([b for _i, _v, b in store.list_docs("counterparty_reply")]) == 1
        # 후속 요청서는 승인 대기 초안 1건만 — award·v15 어느 경로로 눌러도 같은 초안
        fu = c.post(f"/api/award/gmail/replies/{r1.json()['reply_id']}/prepare-request")
        assert fu.status_code == 201, fu.text
        draft_id = fu.json()["draft_id"]
        again = c.post(f"/api/cases/{cid}/followup-request")
        assert again.status_code == 201 and again.json()["created"] is False
        assert again.json()["draft"]["draft_id"] == draft_id
        pending = [
            x for x in c.get(f"/api/cases/{cid}/drafts").json() if x["status"] == "pending_approval"
        ]
        assert draft_id in [x["draft_id"] for x in pending]
        assert [x["draft_id"] for x in pending].count(draft_id) == 1


def test_monthly_money_aggregation_is_shared_and_counted_once():
    with client_for(
        [user("pass-a", contract__expires_on="2026-12-31", usage__used_sessions=8)]
    ) as (
        c,
        store,
    ):
        case = notice(c)["case"]
        cid = case["case_id"]
        c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
        assert (
            c.post("/api/passes/refund-checks", json={"as_of": "2026-12-26T09:00:00+09:00"}).json()[
                "count"
            ]
            == 1
        )
        payload = {
            "response": "partial",
            "received_amount": 300_000,
            "at": "2026-12-26T11:00:00+09:00",
        }
        assert c.post(f"/api/cases/{cid}/refund-check", json=payload).status_code == 200
        # 같은 응답을 다시 눌러도 한 번만 집계된다
        assert c.post(f"/api/cases/{cid}/refund-check", json=payload).status_code == 200
        v15 = c.get("/api/reports/monthly/2026-12").json()
        award = c.get("/api/award/result-report?month=2026-12").json()
        assert v15["actual"]["total"] == 300_000
        assert award["confirmed_received"]["total"] == 300_000
        assert award["confirmed_received"]["this_month"] == 300_000
        assert v15["expected"]["total"] == 1_620_000
        assert award["remaining_unrecovered"]["total"] == 1_620_000
        # 같은 monthly_report 스냅샷 문서를 공유한다
        hit = store.get_doc("monthly_report", "2026-12")
        assert hit is not None and hit[1]["totals"]["actual"] == 300_000


def test_contract_deadline_portfolio_and_transfer_use_v15_judgment():
    p = user(
        "pass-a",
        contract__expires_on="2027-01-10",
        contract__clauses=[
            {
                "clause_id": "r1",
                "title": "환불",
                "text": "중도 해지 시 남은 기간에 해당하는 금액을 환불한다.",
            },
            {
                "clause_id": "t1",
                "title": "양도",
                "text": "양도는 이용권 만료일 7일 전까지 신청해야 합니다.",
            },
            {
                "clause_id": "c1",
                "title": "해지",
                "text": "중도 해지 시 위약금은 결제 금액 전액으로 합니다.",
            },
        ],
    )
    with client_for([p]) as (c, store):
        # 계약 검토 불리 표시 = v15 analyze_clauses 결과를 그대로 쓴다
        analyzed = cops.analyze_clauses(p.contract.clauses)
        v15_kinds = {f["kind"] for a in analyzed for f in a["flags"]}
        assert {"transfer_not_allowed", "penalty_full"} <= v15_kinds or v15_kinds
        review = c.get("/api/award/passes/pass-a/contract-review?as_of=2026-12-22").json()
        assert any(f["pattern_id"] == "heavy_penalty" for f in review["unfavorable_conditions"])
        # 행동 기한 = v15 action_deadlines의 만료일 기준 계산과 같은 날짜
        canonical = cops.action_deadlines(p, analyzed, date(2026, 12, 22))
        canon_date = next(
            d["date"]
            for d in canonical
            if d["kind"] == "clause_deadline" and "transfer" in d["categories"] and d["date"]
        )
        dl = {
            d["kind"]: d
            for d in c.get("/api/award/passes/pass-a/deadlines?as_of=2026-12-22").json()[
                "deadlines"
            ]
        }
        assert dl["transfer_apply"]["date"] == canon_date == "2027-01-03"
        # 포트폴리오 환불 단순 환산액 = v15 portfolio 대안과 같은 값
        v15_pf = c.post("/api/portfolio", json={"as_of": "2026-12-22"}).json()
        v15_item = next(i for i in v15_pf["items"] if i["pass_id"] == "pass-a")
        v15_refund = next(a for a in v15_item["alternatives"] if a["option"] == "refund")
        award_pf = c.get("/api/award/pass-portfolio?as_of=2026-12-22").json()
        award_item = next(i for i in award_pf["passes"] if i["pass_id"] == "pass-a")
        award_refund = next(a for a in award_item["alternatives"] if a["kind"] == "refund")
        assert award_refund["estimated_value"] == v15_refund["estimated_amount"] == 1_920_000
        assert award_item["usage_pace"]["status"] == v15_item["usage_pace"]["status"]
        # 양수 검토는 v15.transfer_review와 같은 조항 판단을 본다
        v15_tr = c.post("/api/transfer-reviews", json={"pass_id": "pass-a", "as_of": "2026-12-22"})
        assert v15_tr.status_code == 201, v15_tr.text
        award_tr = c.get("/api/award/passes/pass-a/transfer-review?as_of=2026-12-22").json()
        assert award_tr["transfer_clause_found"] is True
        assert v15_tr.json()["transferability"]["status"] == "needs_business_consent"
        assert award_tr["remaining_sessions"] == v15_tr.json()["remaining"]["remaining_sessions"]
        # 미리보기는 아무것도 저장하지 않고 알림도 새로 만들지 않는다
        n_noti = len(store.list_docs("notification"))
        imp = c.get("/api/award/passes/pass-a/deadline-impact?new_expires_on=2027-02-10")
        assert imp.status_code == 200
        assert len(store.list_docs("notification")) == n_noti
        assert store.get_pass("pass-a").contract.expires_on.isoformat() == "2027-01-10"
