"""S09 휴업: 항목(예약·이용 기한·남은 횟수)마다 따로 본다 (나경 QA 12/18 recheck-44).

- 같은 항목이 '바뀜'과 '유지'·'미정'으로 함께 적히면 CONFLICT → HOLD, 초안·모의 발송 0
- 서로 다른 항목('예약 취소 + 기한 유지')은 상충이 아니다 → 확정된 항목만 쓴 요청서 1건
"""

import pytest

from app.graph.classify import (
    SuspensionImpact,
    suspension_changes,
    suspension_conflicts,
    suspension_impact,
)
from app.main import app
from tests.test_flow import drafts, notice

# 나경 QA td38-edge.py와 같은 입력
QA = {
    "reservation_only": ("휴업합니다. 기존 예약이 모두 취소되었습니다.", "affected", ["예약 취소"]),
    "deadline_only": (
        "휴업합니다. 이용 기한이 단축되기로 확정되었습니다.",
        "affected",
        ["이용 기한 단축"],
    ),
    "sessions_only": (
        "휴업합니다. 남은 이용 횟수가 차감되기로 확정되었습니다.",
        "affected",
        ["남은 횟수 차감"],
    ),
    "possibility": ("휴업합니다. 이용 기한이 단축될 수 있습니다.", "unknown", []),
    "no_impact": ("하루 휴업합니다. 기존 예약과 이용 기한에 영향 없습니다.", "none", []),
    "contradiction": (
        "휴업합니다. 기존 예약은 유지됩니다. 기존 예약이 모두 취소되었습니다.",
        "conflict",
        [],
    ),
}


@pytest.mark.parametrize("key", list(QA))
def test_pm_qa_inputs(key):
    body, impact, changes = QA[key]
    assert suspension_impact(body) == impact
    assert suspension_changes(body) == changes


@pytest.mark.parametrize(
    ("body", "conflicts"),
    [
        ("휴업합니다. 기존 예약이 모두 취소되었습니다. 예약은 그대로 유지됩니다.", ["예약"]),
        ("휴업합니다. 예약이 취소되었습니다. 예약 취소 여부는 확인 중입니다.", ["예약"]),
        ("휴업합니다. 이용 기한이 단축됩니다. 이용 기한은 변동 없습니다.", ["이용 기한"]),
        ("휴업합니다. 남은 횟수가 차감됩니다. 남은 횟수 차감은 없습니다.", ["남은 횟수"]),
    ],
)
def test_same_item_conflict_is_conflict(body, conflicts):
    assert suspension_conflicts(body) == conflicts
    assert suspension_impact(body) == SuspensionImpact.CONFLICT
    assert suspension_changes(body) == []


@pytest.mark.parametrize(
    ("body", "changes"),
    [
        ("휴업합니다. 예약은 취소되고 이용 기한은 그대로입니다.", ["예약 취소"]),
        ("휴업합니다. 예약이 취소되었으나 이용 기한에는 영향이 없습니다.", ["예약 취소"]),
        ("휴업합니다. 예약 취소 외에는 영향이 없습니다.", ["예약 취소"]),
        ("휴업합니다. 기존 예약은 유지됩니다. 이용 기한이 단축되었습니다.", ["이용 기한 단축"]),
    ],
)
def test_different_items_are_not_conflict(body, changes):
    assert suspension_conflicts(body) == []
    assert suspension_impact(body) == SuspensionImpact.AFFECTED
    assert suspension_changes(body) == changes


def test_conflict_notice_is_hold_without_drafts(client):
    body = "A필라테스 연남점 휴업합니다. 기존 예약은 유지됩니다. 기존 예약이 모두 취소되었습니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD"
    assert case["reasons"] == ["impact_unknown"]
    assert "예약" in case["summary"] and "서로 다르게" in case["summary"]
    assert case["draft_ids"] == []
    assert any("서면" in c for c in case["checklist"])
    assert client.get("/api/outbox").json() == []


def test_single_item_notice_writes_only_that_item(client):
    app.state.allow_incomplete = False
    body = "A필라테스 연남점 휴업합니다. 예약은 취소되고 이용 기한은 그대로입니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "ACTION"
    ds = drafts(client, case["case_id"])
    assert list(ds) == ["business"]
    text = ds["business"]["body"]
    assert "예약 취소" in text and "기한 단축" not in text and "이용 기한을 줄이는" not in text


# 리뷰 011 #38: 영향이 의심되는 휴업 공지는 SILENT가 아니라 HOLD (잘못된 SILENT가 가장 나쁨)
REVIEW_011 = [
    ("휴업합니다. 예약은 자동 연기됩니다.", "HOLD"),
    ("휴업합니다. 기존 예약은 재예약이 필요합니다.", "HOLD"),
    ("휴업 기간 동안 회원권 정지 처리됩니다.", "HOLD"),
    ("휴업합니다. 기존 예약은 모두 무효입니다.", "ACTION"),
    ("휴업합니다. All bookings are cancelled.", "HOLD"),
    ("Temporary closure. All bookings are cancelled.", "HOLD"),
    ("휴업합니다. 예약은 전부 취소됩니다.", "ACTION"),
    ("휴업합니다. 예약 취소 여부는 미정입니다.", "HOLD"),
    ("휴업합니다. 예약은 취소될 수 있습니다.", "HOLD"),
]


@pytest.mark.parametrize(("body", "decision"), REVIEW_011)
def test_review_011_suspension_wording(client, body, decision):
    case = notice(client, body=f"A필라테스 연남점 {body}")["case"]
    assert case["decision"] == decision, (body, case["reasons"], case["summary"])


def test_expiry_kept_on_expiring_pass_is_hold(client):
    store = app.state.store
    p = store.get_pass("pass-a")
    p.contract.expires_on = __import__("datetime").date(2027, 3, 31)
    store.save_pass(p)
    body = "A필라테스 연남점 휴업합니다. 잔여 횟수는 유지되나 유효기간은 그대로입니다."
    case = notice(client, body=body)["case"]
    assert case["decision"] == "HOLD" and case["reasons"] == ["impact_unknown"]
    assert "기간" in case["summary"]


def test_expiry_kept_on_count_pass_stays_silent(client):
    body = "A필라테스 연남점 하루 휴업합니다. 잔여 횟수는 유지되나 유효기간은 그대로입니다."
    assert notice(client, body=body)["case"]["decision"] == "SILENT"
