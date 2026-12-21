# P0 재현 스크립트 (12/21 · 여름)

나경님 12/21 결정 1~4번 + QA 1원 반례 + H9 처리 기록을 실제 API(TestClient)로 재현해요.
연습용 자료 `tests/fixtures/pass_user_a.json`만 쓰고, AI 키 없이 규칙 모드로 돌아요. 실제 사용자 데이터·키 없음.

## 실행 (backend 폴더에서)
```
OPENAI_API_KEY= PYTHONUTF8=1 uv run python -m scripts.p0_repro.run_all
OPENAI_API_KEY= PYTHONUTF8=1 uv run python -m scripts.p0_repro.r1_partial_keeps_business   # 하나만
```
각 스크립트 마지막 줄이 `재현됨 (버그 있음)` → 백엔드 수정 후 `고쳐짐`으로 바뀌면 돼요.

| 파일 | 내용 | 기대 (나경님 결정 기준) |
|---|---|---|
| r1_partial_keeps_business | 일부 80만 뒤 새 폐업 공지 | 업체 경로 유지 |
| r2_cumulative_after_replan | 80만 → 새 예정일 → 30만 → 다 받음 | 누적 110만·잔액 82만 → 누적 192만·잔액 0 |
| r3_goal_changes_output | 승계 공지 · 목표 3가지 | 화면 결과는 다르고, 인용은 같음 |
| r4_s08b_new_refund_window | 카드 해결 뒤 환불 접수 창구·기한 변경 공지 | 업체 경로 ACTION |
| r5_one_won_received | 다 받았어요 + 1원 | 완료 처리 안 함 |
| r6_followups_inbox_records | A12·A13 ↔ 알림함 ↔ 처리 기록 | 모든 단계 처리 기록 남음 (확인 필요 항목) |

## 실행 결과 (#59 be85362 기준)
```
######## r1_partial_keeps_business
일부 80만 → partial 남은 1,120,000원
저장된 해결 기록: [(<ResolutionKind.REFUND_RECEIVED: 'refund_received'>, <Route.BUSINESS: 'business'>, False)]
새 폐업 공지 → ACTION ['closure_with_remaining'] routes= ['card_company'] excluded= [('guarantor', '계약서에 선수금 보증 기재가 없어요'), ('business', '이미 해결됐어요')]
=> 재현됨 (버그 있음)
######## r2_cumulative_after_replan
일부 80만                       status=partial 기준=1,920,000원 받은=800,000원 남은=1,120,000원
새 예정일 12/20                  status=waiting 기준=1,120,000원 받은=800,000원 남은=1,120,000원
추가 30만                       status=partial 기준=1,120,000원 받은=300,000원 남은=820,000원
다 받음                         status=resolved 기준=1,120,000원 받은=1,120,000원 남은=0원
기대: 추가 30만 뒤 받은 1,100,000원·남은 820,000원 / 다 받음 뒤 받은 1,920,000원·남은 0원
=> 재현됨 (버그 있음)
######## r3_goal_changes_output
goal=continue_using: ACTION ['succession_notice'] 초안 1건 · 요약='A필라테스 연남점 회원권 승계 안내, 승계 조건 확인 요청서 1건 준비'
goal=want_to_end: ACTION ['succession_notice'] 초안 1건 · 요약='A필라테스 연남점 회원권 승계 안내, 승계 조건 확인 요청서 1건 준비'
goal=None: ACTION ['succession_notice'] 초안 1건 · 요약='A필라테스 연남점 회원권 승계 안내, 승계 조건 확인 요청서 1건 준비'
화면 결과 종류 수: 1 (1이면 세 목표가 글자까지 같음) / 인용 종류 수: 1
=> 재현됨 (버그 있음)
######## r4_s08b_new_refund_window
A필라테스 연남점: 환급 신청 접수 창구가 변경되었습니다. → SILENT ['not_relevant'] routes=[]
A필라테스 연남점: 환불 접수는 12월 28일까지 받습니다. → SILENT ['not_relevant'] routes=[]
=> 재현됨 (버그 있음)
######## r5_one_won_received
received + 1원 → 200 resolved 받은 1원 남은 0원
=> 재현됨 (버그 있음)
######## r6_followups_inbox_records
공지 ACTION              알림=['N20'] 기록=7건
예정일 적기                 알림=[] 기록=0건
예정일 경과 tick            알림=['N28'] 기록=0건
   next_steps: ['A12:re_request', 'A13:card_installment', 'A12:consumer_agency']
일부 80만                 알림=['N29'] 기록=1건
못 받음                   알림=[] 기록=1건
   A12 다시 요청서(첫 요청서 미승인) → 409 no_sent_draft
다 받음                   알림=['N30'] 기록=1건
처리 기록이 없는 단계: ['예정일 적기', '예정일 경과 tick']
=> 재현됨 (버그 있음)
```
