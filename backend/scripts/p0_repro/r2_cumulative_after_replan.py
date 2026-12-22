"""2. 일부 → 새 예정일 → 추가 수령 → 전액 흐름에서 누적 수령액·잔액이 유지되는지.

기대(192만 사건): 80만 → 새 예정일 → 30만 → 다 받음  ⇒  누적 192만, 잔액 0.
중간 GET에서도 누적은 110만, 잔액 82만이어야 한다.
"""

from scripts.p0_repro._common import CLOSURE, client, due_refund, notice, verdict, won


def show(tag, j):
    print(
        f"{tag:28} status={j.get('status')} 기준={won(j.get('expected_refund_amount'))} "
        f"받은={won(j.get('received_amount'))} 남은={won(j.get('remaining_amount'))}"
    )
    return j


with client() as (c, _):
    cid = notice(c, CLOSURE)["case_id"]
    due_refund(c, cid)
    show(
        "일부 80만",
        c.post(
            f"/api/cases/{cid}/refund-check",
            json={"response": "partial", "received_amount": 800000},
        ).json(),
    )
    show(
        "새 예정일 12/20",
        c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-20"}).json(),
    )
    c.post("/api/passes/refund-checks", json={"as_of": "2026-12-21T09:00:00+09:00"})
    mid = show(
        "추가 30만",
        c.post(
            f"/api/cases/{cid}/refund-check",
            json={"response": "partial", "received_amount": 300000},
        ).json(),
    )
    end = show(
        "다 받음", c.post(f"/api/cases/{cid}/refund-check", json={"response": "received"}).json()
    )
    ok = (
        mid.get("received_amount") == 1100000
        and mid.get("remaining_amount") == 820000
        and end.get("received_amount") == 1920000
        and end.get("remaining_amount") == 0
    )
    print(
        "기대: 추가 30만 뒤 받은 1,100,000원·남은 820,000원 / 다 받음 뒤 받은 1,920,000원·남은 0원"
    )
    verdict(ok)
