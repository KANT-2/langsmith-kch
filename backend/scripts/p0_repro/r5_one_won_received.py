"""(QA 반례) 192만 사건에서 '다 받았어요'에 1원을 넣으면 전액 완료가 되는지.

기대: 완료로 처리하지 않는다 (422 또는 일부 수령으로 처리, 남은 1,919,999원).
"""

from scripts.p0_repro._common import CLOSURE, client, due_refund, notice, verdict, won

with client() as (c, _):
    cid = notice(c, CLOSURE)["case_id"]
    due_refund(c, cid)
    r = c.post(
        f"/api/cases/{cid}/refund-check", json={"response": "received", "received_amount": 1}
    )
    j = r.json()
    print(
        "received + 1원 →",
        r.status_code,
        j.get("status"),
        "받은",
        won(j.get("received_amount")),
        "남은",
        won(j.get("remaining_amount")),
    )
    verdict(not (r.status_code == 200 and j.get("status") == "resolved"))
