"""S17 환불 후속 추적 — 서비스 계층.

- models.py  API 입출력과 저장소 기록(OwnerLedger). 공용 schemas(RefundPromise 등)는 바꾸지 않는다
- amount.py  금액 인용 → 원(int). 모델이 뽑은 숫자는 쓰지 않고 원문 인용을 서버가 다시 읽는다
- store.py   저장소 인터페이스 + 메모리 구현 (사용자별 lock · 작업 사본 · 성공 시에만 반영)
- service.py 상태 전이 함수. RefundStatus.COMPLETED는 여기의 _settle만 만든다
- api.py     FastAPI 라우터 (/api/cases/{case_id}/refund-replies, /api/refunds/...)

판단 규칙 자체는 app/events/refund.py(evaluate_refund · check_refund_deadlines)에 있다.
"""
