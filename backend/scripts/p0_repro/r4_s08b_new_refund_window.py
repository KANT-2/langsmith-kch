"""4. S08-B-new: 카드 경로 해결 뒤,
업체 경로에 새 사실(환불 접수 창구·기한 변경)이 오면 재판단하는지.

기대: ACTION (업체 경로만 재판단). 실제가 SILENT not_relevant면 재현.
"""

from datetime import datetime

from app.schemas import Resolution, ResolutionKind, Route
from scripts.p0_repro._common import CLOSURE, KST, client, notice, verdict

ok = True
for new in [
    "A필라테스 연남점: 환급 신청 접수 창구가 변경되었습니다.",
    "A필라테스 연남점: 환불 접수는 12월 28일까지 받습니다.",
]:
    with client(grounded=True) as (c, store):
        notice(c, CLOSURE)
        cur = store.passes[
            "pass-a"
        ]  # 카드 경로 해결 (acceptance_inputs 와 같이 저장소에 직접 기록 · API 없음)
        store.passes["pass-a"] = cur.model_copy(
            update={
                "resolutions": [
                    *cur.resolutions,
                    Resolution(
                        kind=ResolutionKind.INSTALLMENT_STOPPED,
                        route=Route.CARD_COMPANY,
                        recorded_at=datetime.now(KST),
                    ),
                ]
            }
        )
        k = notice(c, new)
    print(f"{new} → {k.get('decision')} {k.get('reasons')} routes={k.get('routes')}")
    ok &= k.get("decision") == "ACTION" and "business" in (k.get("routes") or [])
verdict(ok)
