"""P0-06 결과 기반 개인화 개선 — 피드백 기록·억제, 개인화 끄기, 기억 삭제, 사실 판단 불변."""

from scripts.p0_repro._common import CLOSURE, client, notice

PASS_ID = "pass-a"


def _fb(c, **body):
    base = {"pass_id": PASS_ID, "target_kind": "route", "action": "rejected"}
    return c.post("/api/award/feedback", json={**base, **body})


def test_feedback_suppresses_repeated_recommendation_without_changing_case_facts():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        before = c.get(f"/api/cases/{case['case_id']}").json()
        recs = c.get(f"/api/award/passes/{PASS_ID}/recommendations").json()
        keys = {r["key"] for r in recs["items"]}
        assert "route:card_company" in keys and "route:business" in keys
        assert all(r["shown"] for r in recs["items"])

        created = _fb(
            c, target_id="card_company", reason="카드사는 너무 복잡해요", case_id=case["case_id"]
        )
        assert created.status_code == 201, created.text
        fb = created.json()
        assert fb["recommendation_key"] == "route:card_company"
        assert fb["applied_for_personalization"] is True

        recs = c.get(f"/api/award/passes/{PASS_ID}/recommendations").json()
        by_key = {r["key"]: r for r in recs["items"]}
        assert by_key["route:card_company"]["suppressed"] is True
        assert by_key["route:card_company"]["shown"] is False
        assert "rejected" in by_key["route:card_company"]["suppressed_reason"]
        assert by_key["route:business"]["shown"] is True
        assert recs["facts_unchanged"] is True

        # 이전 피드백이 지금 사건의 판단·금액·경로를 바꾸지 않는다
        after = c.get(f"/api/cases/{case['case_id']}").json()
        assert (after["decision"], after["money"], after["routes"], after["reasons"]) == (
            before["decision"],
            before["money"],
            before["routes"],
            before["reasons"],
        )

        summary = c.get(f"/api/award/personalization?pass_id={PASS_ID}").json()
        keys = [s["recommendation_key"] for s in summary["suppressed"]["items"]]
        assert "route:card_company" in keys
        assert summary["feedback_count"] == 1 and summary["facts_unchanged"] is True


def test_feedback_validation_and_edited_feedback():
    with client() as (c, _store):
        assert _fb(c, action="nope", target_id="x").status_code == 422
        assert _fb(c, target_kind="nope", target_id="x").status_code == 422
        assert _fb(c, action="edited", target_id="x").status_code == 422  # edited_fields 필요
        assert _fb(c, target_id="x", case_id="nope").status_code == 404
        edited = _fb(
            c,
            target_kind="recommendation",
            recommendation_key="topic:refund",
            action="edited",
            edited_fields=["label"],
            reason="문구를 짧게",
        )
        assert edited.status_code == 201
        sup = c.get(f"/api/award/personalization?pass_id={PASS_ID}").json()["suppressed"]["items"]
        assert any(
            s["recommendation_key"] == "topic:refund" and "edited" in s["actions"] for s in sup
        )


def test_rejected_draft_also_suppresses_same_route():
    with client() as (c, _store):
        case = notice(c, CLOSURE)
        drafts = c.get(f"/api/cases/{case['case_id']}/drafts").json()
        business = next(d for d in drafts if d["route"] == "business")
        assert c.post(f"/api/drafts/{business['draft_id']}/reject").status_code == 200
        items = c.get(f"/api/award/personalization?pass_id={PASS_ID}").json()["suppressed"]["items"]
        hit = next(i for i in items if i["recommendation_key"] == "route:business")
        assert "rejected_draft" in hit["source"]


def test_personalization_off_stops_applying_feedback_and_memories_can_be_deleted():
    with client() as (c, _store):
        notice(c, CLOSURE)
        assert _fb(c, target_id="card_company").status_code == 201

        off = c.put("/api/award/personalization", json={"enabled": False})
        assert off.status_code == 200 and off.json()["enabled"] is False
        assert off.json()["scope"] == "recommendations_only"
        sup = c.get(f"/api/award/personalization?pass_id={PASS_ID}").json()["suppressed"]
        assert sup["enabled"] is False and sup["items"] == []
        recs = c.get(f"/api/award/passes/{PASS_ID}/recommendations").json()
        assert all(r["shown"] for r in recs["items"])

        # 꺼진 동안 받은 피드백은 기록하되 추천에는 적용하지 않는다
        fb = _fb(c, target_id="business").json()
        assert fb["applied_for_personalization"] is False

        # 개인화를 다시 켜면 적용된다
        assert c.put("/api/award/personalization", json={"enabled": True}).json()["enabled"] is True
        sup = c.get(f"/api/award/personalization?pass_id={PASS_ID}").json()["suppressed"]
        assert {s["recommendation_key"] for s in sup["items"]} == {
            "route:card_company",
            "route:business",
        }
        assert c.put("/api/award/personalization", json={"enabled": "yes"}).status_code == 422

        # 기억 수정·삭제 — 지우면 바로 요약에서 빠진다
        mem = c.post(
            "/api/memories",
            json={
                "scope": "global",
                "kind": "preference",
                "content": "주말 오전만 이용",
                "confirmed": True,
            },
        )
        assert mem.status_code == 201, mem.text
        mem_id = mem.json()["memory_id"]
        assert c.get("/api/award/personalization").json()["memories"]["total"] == 1
        assert c.delete(f"/api/memories/{mem_id}").status_code == 204
        assert c.get("/api/award/personalization").json()["memories"]["total"] == 0
