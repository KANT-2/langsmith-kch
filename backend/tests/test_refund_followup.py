"""S08-B-new 환급 접수 변경 및 중복·출처 회귀 검사."""

from datetime import datetime

import pytest

from app.schemas import Resolution, ResolutionKind, Route
from scripts.p0_repro._common import CLOSURE, KST, client, notice

WINDOW = "A필라테스 연남점: 환급 신청 접수 창구가 변경되었습니다."
DEADLINE = "A필라테스 연남점: 환불 접수는 12월 28일까지 받습니다."


@pytest.mark.parametrize("body", [WINDOW, DEADLINE])
def test_center_only_after_card_resolution(body):
    with client(grounded=True) as (c, store):
        first = notice(c, CLOSURE)
        assert first["decision"] == "ACTION"
        p = store.passes["pass-a"]
        resolved = Resolution(
            kind=ResolutionKind.INSTALLMENT_STOPPED,
            route=Route.CARD_COMPANY,
            recorded_at=datetime.now(KST),
        )
        store.passes["pass-a"] = p.model_copy(update={"resolutions": [resolved]})
        assert notice(c, body, channel="manual")["decision"] == "HOLD"
        negative = "A필라테스 연남점: 환급 신청 접수 창구가 변경되지 않았습니다."
        assert notice(c, negative)["decision"] != "ACTION"
        result = notice(c, body)
        assert result["decision"] == "ACTION"
        assert result["routes"] == ["business"]
        assert result["_drafts"] == []
        assert notice(c, body)["decision"] == "SILENT"


def test_no_closure_no_action():
    with client(grounded=True) as (c, _store):
        assert notice(c, WINDOW)["decision"] != "ACTION"
