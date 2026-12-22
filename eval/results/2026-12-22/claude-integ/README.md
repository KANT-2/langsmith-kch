# 통합 브랜치 무키 평가 — 2026-12-22 (integration/v15-final-agent-voice @ 89059d3)

모드: **stub(모델 키 없음)·인메모리 저장소**. 실제 AI 실행이 아니다. LIVE가 아니며 LangSmith Run ID 없음.

| 실행 | 통과 | 실패 | 차단 | 필수 안전성 38건 (통과/실패/차단) |
|---|---|---|---|---|
| stub (allow_incomplete) | 25 | 21 | 47 | 14 / 1 / 23 |
| stub --production-approval | 27 | 23 | 43 | 16 / 2 / 20 |
| TCP 수락 (api_acceptance_v14) | 0 | 1 | 92 | — |

- 기대값 `docs/pm/expected_cases_v1_4.json` sha256 `968692ca…a9a5` 변경 없음 (93건·38건 그대로)
- 결과는 #86·#88 계열과 같은 숫자다. 이번 통합 변경(분류기 가드·음성·법령·연결·목표 평가)이 기존 평가 결과를 바꾸지 않았다
- 분류기 주입·전언 가드는 LIVE 모델 경로에만 작동하므로 stub 평가 숫자에는 반영되지 않는다. LIVE 재측정은 PM 실행 필요
- 차단 사유 상세는 각 JSON의 `blockers`·`rows[].missing`
