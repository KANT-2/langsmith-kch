"""배포 시연용 이용권(data/demo)이 형식에 맞고 서로 구분되는지 확인."""

import json
from pathlib import Path

from app.approval.store import InMemoryStore
from app.schemas.pass_ import Pass

DEMO = Path(__file__).resolve().parents[2] / "data" / "demo"


def _passes() -> list[Pass]:
    return [
        Pass.model_validate(json.loads(p.read_text(encoding="utf-8")))
        for p in sorted(DEMO.glob("[0-9]*.json"))
    ]


def test_demo_passes_are_valid_and_distinct():
    ps = _passes()
    assert len(ps) >= 8
    assert len({p.pass_id for p in ps}) == len(ps)
    assert len({p.business.name for p in ps}) == len(ps)  # 같은 가게 이름이 겹치지 않음
    assert len({p.member.member_id for p in ps}) == 1  # 한 사람의 이용권


def test_demo_fills_the_calendar():
    ps = _passes()
    bills = [p for p in ps if p.payment.installment and p.payment.installment.next_billing_on]
    expires = [p for p in ps if p.contract.expires_on]
    assert len(bills) >= 3 and len(expires) >= 5


def test_store_loads_every_demo_pass():
    assert InMemoryStore().load_passes(DEMO) == len(_passes())
