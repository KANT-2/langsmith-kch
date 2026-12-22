# 재개 지점 — 2026-12-22 (최종 지시 01:48 이어서)

브랜치 `release/v15-final-candidate` (PR #92, base main, Draft). main 병합 금지(나경 승인 필요). #36·#65 제외.

## 끝난 것 (커밋 기준)
- #91 최신 305ef6f까지 Merge Commit, #62 26d2431 반영
- 평가 실행기 어댑터(차용 대화·목표·권한·세션 삭제), CI 회귀 관문(`docs/pm/regression_gate.py`)
- 제품 결함 수정: 닫힌 세션 쓰기, 최신 사건 동률 정렬(c1/c3), 법령 미래 판본 재조회
- 차용 대화 입력 API·확인된 차용 목표·정정 카드 갱신
- LangSmith 조회 강화, gpt-6-luna 기본값

## 다음 순서
1. ~~PR 정리~~ 완료(02:05): 37건 종료(댓글에 #92·SHA a9a237b, 브랜치 유지), 남은 열린 PR #92·#36·#65
2. 독립 QA: 필수 환불 회귀(192만→80만→예정일 변경→30만→1원 전액 거부→82만→재전송), 부분 승인, 31일 무응답 next_check_on, 금액 미확인 완료 차단
3. PowerShell 명령서 `docs/pm/RUN_WINDOWS_1222.md`
4. 백로그 88 상태표 `docs/pm/BACKLOG_88_STATUS_1222.md` (첨부 CSV 미수신 → FOLLOWUP_80_CONTRACT·PRIORITIES 기준)
5. 차용 화면 말 꺼낼 문구 미리보기 → 실제 API 연결(#48 잔여)
6. 최종 회귀(backend PG·PM·frontend·브라우저·stub)·최종 보고

## 02:20~03:00 진행 (커밋 순)
- 독립 QA: 금액 미확인 완료 차단, 비교군 어휘 gold 비의존, #89 반례·필수 환불 회귀 고정
- PR 37건 종료 → 열린 PR #92·#36·#65
- 목표 전 과정·차용 화면 브라우저 검증, 위임 권한 세분화(N03), 후속 2·3차·정책 설정(05-05), 판단 변경 조건(N04)
- MCP 기본 차단·JSON-RPC 엄격·annotations·탐색, 로컬 음성 Windows 호환·CER 지표
- 문서: RUN_WINDOWS_1222.md, BACKLOG_88_STATUS_1222.md, EVAL_FAILURE_CAUSES_1222.md

## 다음에 이어서 할 것 (우선순위)
1. N07 화면 연결(API는 75ca673 완료)·N05 우선순위 가중 (N06 완료)
2. 05-07 차용 장기 목표 라이프사이클(목표 엔진에 차용 연결)
3. ~~CONTRIBUTIONS 갱신~~ 완료(f8f41ef)
4. RAG 임계값(dev 조정·holdout 검증), 무근거 오반환 정의·분리 측정
5. 남은 평가 차단: browser_action 12건 어댑터, restart_service·advance_approval_clock·inspect_sanitized_trace
6. 최종 회귀 후 최종 보고 갱신

## 03:30~05:10 진행 (PM 03:30 지시)
- 평가: S06 총계, AUTH-04/06 세션 종료 후 관측, AUTH-07 추적 원문 검사, S08-B 경로 해결 API, 기대값 개정판 rev1(EXEC-01·06만) 분리 실행
  → v1.4 45/25/23·안전성 28/2/8 (AUTH-07 반영 후 29/2/7), rev1 안전성 30/0/8→(AUTH-07 반영 후 재측정 필요)
- 제품: 차용 장기 목표(05-07), 여러 사건 우선순위(N05)+홈, 출처별 주장 화면(N07), 4폭 화면 회귀(N04/N06/N07 확인)
- #92 main 병합 **보류**: 필수 안전성 38건 중 차단 7(AUTH-07 해결 후 기준: EXEC-02·EXEC-04·S08-A·UI-02·UI-03·UI-04·UI-08)·v1.4 실패 2

## #92 병합 관문까지 남은 것 (정확한 재개 지점)
1. EXEC-04 승인 만료: 제품에 승인 유효기간 정책 없음 → PM 결정(기간·복구 경로) 후 approve에 만료 검사 + 실행기 advance_approval_clock(초안 시각 되감기)
2. EXEC-02 재시작: 실행기를 PgSessionRegistry로 돌리는 restart_service 어댑터(TEST_DATABASE_URL 필요)
3. S08-A: 센터 경로 '해결'= 환불 입금 → 실행기가 refund-plan→refund-check(received, 금액)로 기록하는 어댑터
4. UI-02(차용 선호 버전 충돌 — 제품 PUT에 version 없음, 제품 기능 필요)·UI-03·UI-04·UI-08: 브라우저 조작 어댑터(playwright로 실제 서버 대상)
5. v1.4에서 EXEC-01·06은 효과 미선언으로 실패 유지(rev1에서 통과) — PM이 rev1 채택 여부 결정

## 06:30~07:10 진행 (예약 재개)
- S08-A 해결: 실행기 센터 경로 어댑터(제품 환불 증빙 경로 그대로, 금액 미주입) → 통과. 단, 관측 사유는 duplicate_notice(같은 본문) — eval/results/2026-12-22/final-0700/README.md
- UI-02 제품 기능: 차용 선호 expected_version → 409 version_conflict(선호 불변), 화면이 version·말투 함께 전송(알림 변경이 말투 지우던 결함 수정), 브라우저 두 탭 확인
- 평가(43838b0): v1.4 47/25/21·안전성 30/2/6, rev1 49/23/21·안전성 32/0/6
- #92 병합 여전히 보류: 안전성 차단 6(EXEC-02·EXEC-04·UI-02·03·04·08), v1.4 실패 2(EXEC-01·06)
- 07:30 EXEC-02 해결(Postgres 재시작 어댑터) → v1.4 안전성 31/2/5, rev1 33/0/5. 남은 차단: EXEC-04, UI-02·03·04·08
- 08:50 실제 브라우저 하네스(docs/pm/ui_safety_browser.mjs)로 **UI-08 안전성 결함 발견·수정**(필수 금액 빠진 고친 본문이 승인·모의 발송됨 → 원래 본문 금액 대조로 409). UI-02·04 브라우저 통과, UI-03 관측 불가
  - 93건 실행기 집계는 그대로(UI 4건 차단). 브라우저 증빙을 관문에 어떻게 셀지는 PM 결정
  - 남은 PM 결정: EXEC-04 승인 유효기간 정책, rev1 채택, 브라우저 증빙 인정 범위
