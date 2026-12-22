"""P0-B 목표·분쟁 후속: 04-09 승인 묶음 · 04-12 캘린더 초안 · 05-08 포기 기준.

05-09 재계획 묶음 · 05-10 내보내기.
"""

import copy
import json
from datetime import datetime

from app.approval.store import KST, now
from app.scheduler import tick
from app.tasks import lifecycle as lc
from tests.test_goal_lifecycle import _action_case, _goal, _store


# ---------------------------------------------------------------- 04-09
def test_approval_bundle_review_is_individual_approval_only(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    data = client.get("/api/approval-bundles").json()
    assert data["approve_individually_only"] is True
    bundle = next(
        b for b in data["bundles"] if b["kind"] == "goal" and b["goal_id"] == g["goal_id"]
    )
    assert len(bundle["drafts"]) == 2 and bundle["counts"]["total"] == 2
    assert bundle["approve_individually_only"] is True
    assert bundle["bulk_approve_supported"] is False
    assert bundle["review_note"]
    for d in bundle["drafts"]:
        assert d["approve_endpoint"] == f"/api/drafts/{d['draft_id']}/approve"
        assert d["reject_endpoint"] == f"/api/drafts/{d['draft_id']}/reject"

    detail = client.get(f"/api/approval-bundles/{bundle['bundle_id']}")
    assert detail.status_code == 200 and detail.json()["bundle_id"] == bundle["bundle_id"]

    bulk = client.post(f"/api/approval-bundles/{bundle['bundle_id']}/approve-all")
    assert bulk.status_code == 409
    body = bulk.json()
    assert body["error"] == "bulk_approve_not_supported"
    assert body["individual_endpoints"] == [d["approve_endpoint"] for d in bundle["drafts"]]
    # 일괄 승인 시도로는 아무 요청서도 승인되지 않는다
    assert _store().list_outbox() == []
    for d in bundle["drafts"]:
        assert client.get(f"/api/drafts/{d['draft_id']}").json()["status"] == "pending_approval"

    # 개별 승인은 기존 경로로 그대로 동작한다
    first = bundle["drafts"][0]["draft_id"]
    ok = client.post(f"/api/drafts/{first}/approve")
    assert ok.status_code in (200, 201), ok.text
    assert len(_store().list_outbox()) == 1
    after = client.get(f"/api/approval-bundles/{bundle['bundle_id']}").json()
    assert len(after["drafts"]) == 1
    assert after["drafts"][0]["draft_id"] != first
    assert client.post("/api/approval-bundles/nope/approve-all").status_code == 404
    assert client.get("/api/approval-bundles/nope").status_code == 404


# ---------------------------------------------------------------- 04-12
def test_calendar_draft_only_ics_without_calendar_write(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    gid = g["goal_id"]
    no_date = client.get(f"/api/goals/{gid}/calendar-draft")
    assert no_date.status_code == 409 and no_date.json()["error"] == "no_next_check_date"

    store = _store()
    ver, doc = lc.get_goal(store, gid)
    doc["next_check_on"] = "2027-01-10"
    store.put_doc(lc.KIND, gid, doc, expected_version=ver)

    r = client.get(f"/api/goals/{gid}/calendar-draft")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["draft_only"] is True and out["written_to_calendar"] is False
    assert out["date"] == "2027-01-10" and out["calendar"] == "all_day"
    assert out["title"].startswith("[떼돈]") and "다음 확인" in out["title"]
    ics = out["ics"]
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.rstrip().endswith("END:VCALENDAR")
    assert "DTSTART;VALUE=DATE:20270110" in ics and "DTEND;VALUE=DATE:20270111" in ics
    assert f"UID:{gid}-2027-01-10@ttedon.local" in ics
    assert "자동으로 넣지 않았어요" in out["description"]

    dl = client.get(f"/api/goals/{gid}/calendar-draft?format=ics")
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("text/calendar")
    assert "attachment" in dl.headers["content-disposition"]
    assert dl.text == ics
    assert client.get("/api/goals/nope/calendar-draft").status_code == 404


# ---------------------------------------------------------------- 05-08
def test_give_up_criteria_requires_confirmation_and_proposes_then_declines(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    gid, version = g["goal_id"], g["version"]

    no_confirm = client.put(
        f"/api/goals/{gid}/give-up-criteria",
        json={"version": version, "confirmed": False, "deadline": "2026-12-20"},
    )
    assert no_confirm.status_code == 422 and no_confirm.json()["error"] == "confirmation_required"
    empty = client.put(
        f"/api/goals/{gid}/give-up-criteria", json={"version": version, "confirmed": True}
    )
    assert empty.status_code == 422 and empty.json()["error"] == "no_criteria"
    stale = client.put(
        f"/api/goals/{gid}/give-up-criteria",
        json={"version": version + 5, "confirmed": True, "deadline": "2026-12-20"},
    )
    assert stale.status_code == 409 and stale.json()["error"] == "stale"

    saved = client.put(
        f"/api/goals/{gid}/give-up-criteria",
        json={"version": version, "confirmed": True, "deadline": "2026-12-20"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["criteria"] == {"deadline": "2026-12-20"}
    assert saved.json()["version"] == version + 1

    ev = client.post(
        f"/api/goals/{gid}/give-up/evaluate", json={"as_of": "2026-12-22T09:00:00+09:00"}
    )
    assert ev.status_code == 200, ev.text
    assert ev.json()["triggered"] is True
    assert ev.json()["reasons"][0]["code"] == "deadline_passed"
    goal = client.get(f"/api/goals/{gid}").json()
    assert goal["status"] == "paused" and goal["give_up"]["triggered"] is True

    # 사용자 확인 전에는 취소되지 않는다 (아직 waiting/paused 상태)
    declined = client.post(
        f"/api/goals/{gid}/give-up/confirm", json={"accept": False, "version": goal["version"]}
    )
    assert declined.status_code == 200, declined.text
    body = declined.json()
    assert body["status"] != "paused" and body["status"] != "cancelled"
    assert body["give_up"]["status"] == "declined" and body["give_up"]["triggered"] is False

    # 같은 이유로는 다시 제안하지 않는다
    again = client.post(
        f"/api/goals/{gid}/give-up/evaluate", json={"as_of": "2026-12-22T10:00:00+09:00"}
    ).json()
    assert again["triggered"] is False


def test_give_up_criteria_amount_threshold_accepts_and_cancels(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    gid = g["goal_id"]
    saved = client.put(
        f"/api/goals/{gid}/give-up-criteria",
        json={"version": g["version"], "confirmed": True, "stop_below_amount": 1000},
    )
    assert saved.status_code == 200

    store = _store()
    ver, doc = lc.get_goal(store, gid)
    doc["last_observed"] = {
        **(doc.get("last_observed") or {}),
        "refund": {"status": "partial", "remaining": 500},
    }
    store.put_doc(lc.KIND, gid, doc, expected_version=ver)

    ev = client.post(
        f"/api/goals/{gid}/give-up/evaluate", json={"as_of": "2026-12-22T09:00:00+09:00"}
    ).json()
    assert ev["triggered"] is True and ev["reasons"][0]["code"] == "amount_below_threshold"
    goal = client.get(f"/api/goals/{gid}").json()
    assert goal["status"] == "paused"

    accepted = client.post(
        f"/api/goals/{gid}/give-up/confirm", json={"accept": True, "version": goal["version"]}
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["status"] == "cancelled" and body["give_up"]["status"] == "accepted"
    assert body["next_check_on"] is None
    assert all(s["status"] in ("done", "skipped", "cancelled") for s in body["steps"])
    assert any("포기 기준" in h["message"] for h in body["history"])
    assert _store().list_outbox() == []

    # 끝난 목표는 다시 확인/변경할 수 없다
    again = client.post(f"/api/goals/{gid}/give-up/confirm", json={"accept": True})
    assert again.status_code == 409
    assert (
        client.get(f"/api/goals/{gid}/give-up-criteria").json()["give_up"]["status"] == "accepted"
    )
    assert client.get("/api/goals/nope/give-up-criteria").status_code == 404


def test_give_up_criteria_runs_in_scheduler_tick(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    gid = g["goal_id"]
    assert (
        client.put(
            f"/api/goals/{gid}/give-up-criteria",
            json={"version": g["version"], "confirmed": True, "deadline": "2026-12-20"},
        ).status_code
        == 200
    )
    rep = tick.tick_store(_store(), as_of=datetime(2026, 12, 23, 9, tzinfo=KST))
    assert rep["goals_give_up_proposed"] == 1
    goal = client.get(f"/api/goals/{gid}").json()
    assert goal["status"] == "paused" and goal["give_up"]["triggered"] is True


# ---------------------------------------------------------------- 05-09
def _clone_goal(
    store, goal_id, new_id, *, status="waiting_external", reason="환불 예정일이 바뀌었어요"
):
    _ver, doc = lc.get_goal(store, goal_id)
    g = copy.deepcopy(doc)
    g["goal_id"] = new_id
    g["status"] = status
    g["plan_version"] = 2
    g["replan_reasons"] = [{"at": now().isoformat(), "version": 2, "reason": reason}]
    g["triggers_seen"] = []
    store.put_doc(lc.KIND, new_id, g, expected_version=0)
    return g


def test_replan_notifications_are_bundled_and_urgent_excluded(client):
    case = _action_case(client)
    base = _goal(client, case["case_id"])
    store = _store()
    _clone_goal(store, base["goal_id"], "goal-replan-1", reason="환불 예정일이 바뀌었어요")
    _clone_goal(store, base["goal_id"], "goal-replan-2", reason="일부 환불을 확인했어요")
    _clone_goal(
        store,
        base["goal_id"],
        "goal-replan-urgent",
        status="waiting_approval",
        reason="승인이 필요한 새 요청서가 생겼어요",
    )

    r = client.post("/api/replan-bundles/dispatch")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["bundled"] == 2 and out["created"] is True
    assert out["bundle_notification_id"].startswith("ntf-replan-bundle-")
    assert [u["goal_id"] for u in out["urgent_individual"]] == ["goal-replan-urgent"]

    notes = [b for _, _, b in store.list_docs("notification") if b.get("code") == "REPLAN_BUNDLE"]
    assert len(notes) == 1
    n = notes[0]
    assert n["title"] == "여러 일의 계획이 바뀌었어요"
    assert "환불 예정일이 바뀌었어요" in n["body"] and "일부 환불을 확인했어요" in n["body"]
    assert "승인이 필요한 새 요청서" not in n["body"]  # 위험은 묶지 않고 즉시(개별)
    assert n["target"] == {"type": "replan_bundle", "goal_ids": ["goal-replan-1", "goal-replan-2"]}
    assert n["meta"]["urgent_excluded"] == ["goal-replan-urgent"]

    again = client.post("/api/replan-bundles/dispatch").json()
    assert again["bundled"] == 0 and again["created"] is False
    assert (
        len([b for _, _, b in store.list_docs("notification") if b.get("code") == "REPLAN_BUNDLE"])
        == 1
    )

    # tick에서도 자동으로 묶인다 (새 재계획 2건)
    _clone_goal(store, base["goal_id"], "goal-replan-3", reason="기한이 지났어요")
    _clone_goal(store, base["goal_id"], "goal-replan-4", reason="새 공지를 받았어요")
    rep = tick.tick_store(store, as_of=datetime(2026, 12, 23, 9, tzinfo=KST))
    assert rep["replan_bundle_created"] is True and rep["replan_bundled"] == 2
    notes2 = [b for _, _, b in store.list_docs("notification") if b.get("code") == "REPLAN_BUNDLE"]
    assert len(notes2) == 2
    assert any("기한이 지났어요" in x["body"] for x in notes2)


# ---------------------------------------------------------------- 05-10
def test_goal_export_structured_report_masks_pii(client):
    case = _action_case(client)
    g = _goal(client, case["case_id"])
    gid = g["goal_id"]

    r = client.get(f"/api/goals/{gid}/export")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["report_version"] == "1.0" and out["goal_id"] == gid
    headings = [s["heading"] for s in out["sections"]]
    assert "요약" in headings and "진행 단계" in headings and "타임라인" in headings
    assert "승인·정책" in headings
    assert out["markdown"].startswith("# ") and "## 타임라인" in out["markdown"]
    assert "<!doctype html>" in out["html"]
    assert out["privacy"]["masked"] is False

    # 기록에 개인정보가 섞여 있어도 내보내기에서 마스킹된다
    store = _store()
    ver, doc = lc.get_goal(store, gid)
    doc["history"].append(
        {
            "at": datetime(2026, 12, 22, 9, tzinfo=KST).isoformat(),
            "message": "연락처 010-1234-5678, 주민등록번호 900101-1234567",
        }
    )
    store.put_doc(lc.KIND, gid, doc, expected_version=ver)

    masked = client.get(f"/api/goals/{gid}/export").json()
    assert masked["privacy"]["masked"] is True and masked["privacy"]["mask_count"] >= 2
    blob = json.dumps(masked, ensure_ascii=False)
    for raw in ("010-1234-5678", "900101-1234567"):
        assert raw not in blob
    assert "***-****-****" in masked["markdown"]
    assert "******-*******" in masked["markdown"]

    md = client.get(f"/api/goals/{gid}/export?format=markdown")
    assert md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"]
    assert "010-1234-5678" not in md.text and "**" in md.text
    html = client.get(f"/api/goals/{gid}/export?format=html")
    assert html.headers["content-type"].startswith("text/html")
    assert "010-1234-5678" not in html.text
    assert client.get("/api/goals/nope/export").status_code == 404
