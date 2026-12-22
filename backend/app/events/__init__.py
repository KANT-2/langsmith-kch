"""공지 수신 · 장부 · 사전 차단. 담당: PM (파트 pm) — 공지 분류기 · 사전 차단.

들어갈 것 (예정):
- intake.py    공지 전달(붙여넣기)과 예제 재생 → Notice
- ledger.py    공지 해시, 계약 버전, 이전 판단·해결 기록 비교 (중복 S02, 정정 S03)
- deadline.py  기한 점검: 약속 기한·알림 선호 → DEADLINE 이벤트 (테크 리드, 구현됨)
- prepay_deadline.py  선결제 기한: 카드 할부 다음 청구일 D-3·D-0(PREPAY_DEADLINE),
  요청서 발송 후 7일 미답변 재확인(PREPAY_FOLLOWUP)
- precheck.py  모델 호출 없이 멈추는 규칙: 다른 지점, 잔여 0회, 해결 기록(S08), 단기 휴업(S09)
"""
