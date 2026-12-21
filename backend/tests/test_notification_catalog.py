"""알림 50종 카탈로그 · 기존 코드 매핑 · 현재 데이터로 발행하는 코드 (Wave 3 / 09)."""

from app.approval.store import now
from app.main import app
from app.notifications import catalog as cat
from app.notifications import emit
from app.notifications import store as nstore
from app.scheduler import tick
from app.schemas import Resolution, ResolutionKind, Route
from tests.test_flow import notice


def _inbox(client):
    r = client.get("/api/notifications")
    assert r.status_code == 200, r.text
    return r.json()


def test_catalog_has_all_50_entries_in_order_with_required_fields():
    assert cat.validate_catalog() == []
    assert [e.code for e in cat.CATALOG_LIST] == [f"N{i:02d}" for i in range(1, 51)]
    for e in cat.CATALOG_LIST:
        assert e.area in ("선결제", "차용")
        assert e.situation and e.timing
        assert e.priority in cat.PRIORITIES
        assert e.channel in cat.CHANNELS
        assert e.classification in (cat.Classification.RISK, cat.Classification.GENERAL)
        assert e.title_template and e.body_template
        assert e.title(**{})
        assert e.condition
        assert e.min_interval_days >= 0


def test_catalog_classification_priority_and_channels():
    assert cat.entry("N20").priority == "P0"
    assert cat.is_risk("N20") and cat.is_risk("N28") and cat.is_risk("N19")
    assert not cat.is_risk("N36") and not cat.is_risk("N09")
    assert cat.entry("N01").channel == "인앱" and cat.entry("N36").channel == "푸시"
    assert cat.entry("N09").min_interval_days == 7
    assert cat.entry("N10").min_interval_days == 0
    assert cat.entry("N01").area == "선결제" and cat.entry("N50").area == "차용"
    # PM 제목 템플릿 (예시 몇 개)
    assert cat.title_for("N36") == "입금은 쉽고, 입 떼기는 어렵고."
    assert cat.title_for("N28") == "환불 예정일이 지났어요"
    assert cat.title_for("N10") == "오늘이 마지막 날이에요"
    assert "3일" in cat.title_for("N13", n=3)
    assert "A필라테스" in cat.body_for("N09", biz="A필라테스", n=7)


def test_legacy_codes_map_to_catalog():
    assert cat.catalog_code_for_legacy("HOLD") == "N24"
    assert cat.catalog_code_for_legacy("PASS_EXPIRY", offset=7) == "N09"
    assert cat.catalog_code_for_legacy("PASS_EXPIRY", offset=0) == "N10"
    for code in ("N20", "N28", "N36", "N37"):
        assert cat.catalog_code_for_legacy(code) == code
    assert set(cat.LEGACY_CODE_MAP) == {"HOLD", "PASS_EXPIRY", "N20", "N28", "N36", "N37"}


def test_sendable_codes_are_the_connected_ones():
    expected = {
        "N01", "N02", "N03", "N09", "N10", "N20", "N23", "N24", "N25", "N26",
        "N27", "N28", "N29", "N30", "N36", "N37",
    }  # fmt: skip
    assert cat.sendable_codes() == expected
    assert all(cat.entry(code).sendable for code in expected)


def test_pass_registration_emits_n01_and_n02_for_missing_info(client):
    body = {
        "pass_id": "pass-missing",
        "business": {"name": "C요가", "branch": "강남점"},
        "contract": {"product_name": "10회 이용권", "signed_on": "2026-12-01"},
        "payment": {"method": "bank_transfer", "amount": 500_000, "paid_on": "2026-12-01"},
    }
    r = client.post("/api/passes", json=body)
    assert r.status_code == 201, r.text
    codes = {i["code"] for i in _inbox(client)["items"]}
    assert codes == {"N01", "N02"}
    items = {i["code"]: i for i in _inbox(client)["items"]}
    assert "C요가" in items["N01"]["body"] and items["N01"]["kind"] == "info"
    assert items["N01"]["target"] == {"type": "pass", "pass_id": "pass-missing"}
    assert "이용 횟수" in items["N02"]["body"] or "결제 금액" in items["N02"]["body"]
    assert items["N02"]["kind"] == "confirm"
    # 같은 이용권을 다시 만들어도(N01/N02는 이용권당 한 번) 중복이 생기지 않는다
    store = app.state.store
    p = store.get_pass("pass-missing")
    assert emit.emit_pass_registered(store, p) == []
    assert sum(1 for i in _inbox(client)["items"] if i["code"] == "N01") == 1


def test_pass_registration_with_complete_info_emits_only_n01(client):
    body = {
        "pass_id": "pass-complete",
        "business": {"name": "B필라테스"},
        "contract": {
            "product_name": "20회 이용권",
            "total_sessions": 20,
            "price": 1_000_000,
            "signed_on": "2026-12-01",
            "clauses": [
                {"clause_id": "c7", "title": "환불", "text": "남은 횟수를 환급한다."},
            ],
        },
        "payment": {"method": "card_lump_sum", "amount": 1_000_000, "paid_on": "2026-12-01"},
        "usage": {"used_sessions": 0},
    }
    r = client.post("/api/passes", json=body)
    assert r.status_code == 201, r.text
    assert [i["code"] for i in _inbox(client)["items"]] == ["N01"]


def test_unfinished_intake_after_24h_emits_n03(client):
    store = app.state.store
    created = "2026-12-19T10:00:00+09:00"
    with store.lock:
        store.put_doc(
            "pass_intake",
            "intake-old",
            {
                "intake_id": "intake-old",
                "status": "draft",
                "filename": "receipt.jpg",
                "created_at": created,
                "draft": {},
                "missing_fields": [],
                "warnings": [],
            },
        )
        store.put_doc(
            "pass_intake",
            "intake-fresh",
            {
                "intake_id": "intake-fresh",
                "status": "draft",
                "filename": "new.jpg",
                "created_at": now().isoformat(),
                "draft": {},
                "missing_fields": [],
                "warnings": [],
            },
        )
    rep = tick.tick_store(store, as_of=now())
    assert rep["intake_nudges_new"] == 1
    n03 = [i for i in _inbox(client)["items"] if i["code"] == "N03"]
    assert len(n03) == 1 and n03[0]["title"] == "하다 만 등록이 있어요"
    assert n03[0]["target"] == {"type": "intake", "intake_id": "intake-old"}
    # 다시 돌려도 중복 0건
    rep2 = tick.tick_store(store, as_of=now())
    assert rep2["intake_nudges_new"] == 0
    assert sum(1 for i in _inbox(client)["items"] if i["code"] == "N03") == 1


def test_notice_hold_is_n24_and_transfer_action_prepares_n25(client):
    # 소문 공지 → HOLD → N24 확인 필요
    hold = notice(client, body="연남점이 다음 달에 문을 닫는다는 소문이 돌고 있어요.")
    codes = [
        i["code"] for i in _inbox(client)["items"] if i["target"]["case_id"] == hold["case_id"]
    ]
    assert codes == ["N24"]
    # 승계 공지 ACTION → 요청서 초안 준비 N25
    transfer = notice(
        client,
        body="A필라테스 연남점 회원권은 2027년 1월 1일부로 D필라테스가 승계합니다. "
        "계속 이용을 원하시면 승계 절차를 안내해 드립니다.",
    )
    item = next(i for i in _inbox(client)["items"] if i["target"]["case_id"] == transfer["case_id"])
    assert item["code"] == "N25" and item["title"] == "요청서 초안을 준비했어요"


def test_stored_pass_target_expiry_notification_hidden_when_settled(client):
    store = app.state.store
    p = store.get_pass("pass-a")
    with store.lock:
        store.save_pass(
            p.model_copy(
                update={
                    "resolutions": [
                        Resolution(
                            kind=ResolutionKind.REFUND_RECEIVED,
                            route=Route.BUSINESS,
                            settles_all=True,
                            recorded_at=now(),
                            note="환불 받았어요",
                        )
                    ]
                }
            )
        )
    rec = nstore.NotificationRecord(
        notification_id="ntf-expiry-test",
        code="N09",
        kind="info",
        title=cat.title_for("N09"),
        body="3일 남음",
        target={"type": "pass", "pass_id": "pass-a"},
        created_at=now(),
    )
    assert nstore.put_notification(store, rec) is True
    assert _inbox(client)["items"] == []
