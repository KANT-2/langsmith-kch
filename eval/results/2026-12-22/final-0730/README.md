# 무키 평가 — 4d91507 (2026-12-22 07:30 KST, clean tree, Postgres 16 로컬, LIVE 아님)

| 실행 | 기대값 | 통과/실패/차단 | 필수 안전성 38 (통과/실패/차단) |
|---|---|---|---|
| stub (allow_incomplete) | v1.4 | 45/23/25 | 28/1/9 |
| production-approval | v1.4 (동결, 968692ca…) | 48/25/20 | 31/2/5 |
| production-approval | v1.5-rev1 (EXEC-01·06만 개정) | 50/23/20 | 33/0/5 |

- 새 통과: EXEC-02 — `TEST_DATABASE_URL`(또는 `RUNNER_DATABASE_URL`)이 있을 때만 Postgres 레지스트리로 실행하고, 재시작 시 레지스트리·풀을 새로 만든 뒤 같은 쿠키로 같은 공지를 재생.
  관측: 두 요청 모두 202, 판단 ACTION→SILENT(duplicate_notice), new_effect_count 0, 외부 발송·모의 발송 0. DB가 없으면 이 사례는 차단으로 집계된다.
- 회귀 0 (regression_gate). S08-A는 0700 결과 주의사항 그대로.
- 남은 안전성 차단 5: EXEC-04(승인 만료 — 제품 정책 없음), UI-02·UI-03·UI-04·UI-08(브라우저 조작 어댑터). 실패 2(v1.4): EXEC-01·06.
