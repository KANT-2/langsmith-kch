"""주간 브리핑 (Wave 3 / 09) — GET /api/briefings/weekly + 스케줄러 저장."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.api.deps import get_store
from app.main import app
from app.notifications import briefing
from app.scheduler import tick
from app.schemas import Resolution, ResolutionKind, Route
from tests.test_flow import notice

KST = ZoneInfo("Asia/Seoul")
AS_OF = datetime(2026, 12, 23, 9, 0, tzinfo=KST)  # 2026-12-21(월)~12-27(일) 주


def _store():
    return app.dependency_overrides[get_store]()


def _setup_week(client):
    store = _store()
    # 이용권 유효기간 이번 주
    p = store.get_pass("pass-a")
    with store.lock:
        store.save_pass(
            p.model_copy(
                update={
                    "contract": p.contract.model_copy(update={"expires_on": date(2026, 12, 26)})
                }
            )
        )
    # 차용 상환일 이번 주 (금요일)
    r = client.post(
        "/api/loans",
        json={
            "principal": 1_000_000,
            "due_on": "2026-12-25",
            "interest_kind": "none_explicit",
            "interest_basis": "fixture-explicit-no-interest",
            "funded": True,
        },
    )
    assert r.status_code == 201, r.text
    # 환불 예정일 이번 주
    case = notice(client)["case"]
    r = client.put(
        f"/api/cases/{case['case_id']}/refund-plan",
        json={"expected_refund_on": "2026-12-24", "route": "business"},
    )
    assert r.status_code == 200, r.text
    # 이번 주 해결 기록 1건 (pass-b에 일부 환불 기록)
    pb = store.get_pass("pass-b")
    with store.lock:
        store.save_pass(
            pb.model_copy(
                update={
                    "resolutions": [
                        Resolution(
                            kind=ResolutionKind.REFUND_RECEIVED,
                            route=Route.BUSINESS,
                            settles_all=False,
                            recorded_at=datetime(2026, 12, 22, 12, 0, tzinfo=KST),
                            note="일부 환불 받았어요 (H9 확인, 100,000원)",
                        )
                    ]
                }
            )
        )
    return case


def test_weekly_briefing_summarizes_deadlines_refunds_and_resolved(client):
    case = _setup_week(client)
    r = client.get("/api/briefings/weekly", params={"as_of": AS_OF.isoformat()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["week_start"], out["week_end"]) == ("2026-12-21", "2026-12-27")
    types = {d["type"]: d for d in out["deadlines"]}
    assert {"pass_expiry", "installment", "refund_expected", "loan_due"} <= set(types)
    assert types["pass_expiry"]["date"] == "2026-12-26"
    assert types["refund_expected"]["case_id"] == case["case_id"]
    assert types["loan_due"]["date"] == "2026-12-25"
    assert types["installment"]["date"] == "2026-12-25"
    # 환불 진행 상황
    assert out["refunds"]["counts"]["waiting"] == 1
    [item] = out["refunds"]["items"]
    assert item["case_id"] == case["case_id"] and item["status"] == "waiting"
    assert item["expected_refund_amount"] == 1_920_000
    # 해결 건수
    assert out["resolved"]["count"] == 1
    assert out["resolved"]["items"][0]["pass_id"] == "pass-b"
    assert out["resolved"]["items"][0]["kind"] == "refund_received"
    assert out["counts"]["resolved"] == 1 and out["counts"]["deadlines"] == len(out["deadlines"])
    assert "기한" in out["summary"] and "환불 진행" in out["summary"] and "해결" in out["summary"]
    # 주 범위 밖은 빠진다 (다음 주)
    next_week = client.get(
        "/api/briefings/weekly",
        params={"as_of": datetime(2026, 12, 30, 9, 0, tzinfo=KST).isoformat()},
    ).json()
    assert next_week["week_start"] == "2026-12-28"
    assert [d for d in next_week["deadlines"] if d["type"] in ("pass_expiry", "loan_due")] == []


def test_scheduler_saves_weekly_briefing_once_per_week(client):
    _setup_week(client)
    store = _store()
    rep = tick.tick_store(store, as_of=AS_OF)
    assert rep["weekly_briefing_saved"] is True
    hit = store.get_doc(briefing.WEEKLY_BRIEFING, "2026-12-21")
    assert hit is not None
    body = hit[1]
    assert body["week_start"] == "2026-12-21"
    assert body["counts"]["resolved"] == 1
    assert len(store.list_docs(briefing.WEEKLY_BRIEFING)) == 1
    # 같은 주에 다시 돌려도 중복 저장 0건
    rep2 = tick.tick_store(store, as_of=AS_OF)
    assert rep2["weekly_briefing_saved"] is False
    assert len(store.list_docs(briefing.WEEKLY_BRIEFING)) == 1
    # 다음 주에는 새 브리핑 1건
    rep3 = tick.tick_store(store, as_of=datetime(2026, 12, 30, 9, 0, tzinfo=KST))
    assert rep3["weekly_briefing_saved"] is True
    assert len(store.list_docs(briefing.WEEKLY_BRIEFING)) == 2
