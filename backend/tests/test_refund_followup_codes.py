"""A12 화면 코드 중복 점검 — 여름님 독립 검수 1항 (S17 H9 후속 조치).

A12/A13은 행동 ID가 아니라 화면 묶음 코드다(프로토타입 A12 '미수령 · 다음 행동' 화면,
A13 '카드 할부 항변 안내' 화면). 한 화면(A12)이 단계 여러 개를 담으므로 code가 여러 단계에서
같은 것은 정상이고, 단계별 유일한 식별자는 kind다. 이 테스트는 그 계약이 유지되는지 고정한다.
"""

import copy
import json
from pathlib import Path

from app.events.refund_check import (
    FOLLOWUP_SCREEN_ACTION,
    FOLLOWUP_SCREEN_CARD_DEFENSE,
    follow_up_detail,
    follow_up_steps,
)
from app.schemas import Pass

FIXTURE = Path(__file__).parent / "fixtures" / "pass_user_a.json"


def _pass(**payment_changes) -> Pass:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    data["payment"].update(payment_changes)
    return Pass.model_validate(data)


def test_screen_codes_are_single_constants():
    assert FOLLOWUP_SCREEN_ACTION == "A12"
    assert FOLLOWUP_SCREEN_CARD_DEFENSE == "A13"


def test_followup_steps_have_unique_kind_and_share_screen_code_by_design():
    steps, dispute = follow_up_detail(_pass())  # 카드 할부 6회 중 2회 납부
    assert dispute is not None
    assert [s.step for s in steps] == [1, 2, 3]
    assert [s.kind for s in steps] == ["re_request", "card_installment", "consumer_agency"]
    # 단계 ID(kind)는 서로 달라야 한다. code는 화면 묶음이라 A12가 두 번 나오는 것이 맞다.
    assert len({s.kind for s in steps}) == 3
    assert [s.code for s in steps] == ["A12", "A13", "A12"]
    assert len(follow_up_steps(_pass())) == 3


def test_non_installment_card_step_uses_action_screen_a12():
    steps, dispute = follow_up_detail(
        _pass(method="bank_transfer", installment=None, card_label=None)
    )
    assert dispute is None
    assert [s.kind for s in steps] == ["re_request", "card_dispute", "consumer_agency"]
    assert [s.code for s in steps] == ["A12", "A12", "A12"]
    assert len({s.kind for s in steps}) == 3
