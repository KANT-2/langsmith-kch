# 통합 브랜치 브라우저 확인 — 2026-12-22 (PR #90)

환경: 백엔드 stub(키 없음, `data/fixtures`) 127.0.0.1:18106 · `next build`+`next start` 127.0.0.1:13106 · headless Chrome(playwright-core)

| 확인 | 결과 |
|---|---|
| 설정 → 메일·캘린더·드라이브 각각 '읽기 전용' 줄과 '하지 않는 일' 문구 | 3줄 모두 표시, 키 없음 상태 정직 표시 (`settings_360.png`, `settings_430.png`) |
| 법령 근거 줄 | "API 키가 없어 확인해 둔 법령 사본 6개만 써요" |
| 360·390·430px 가로 넘침 | 0 |
| `/`, `/agent`, `/passes`, `/notifications`, `/settings`, `/notices/new` 페이지 오류 | 0 |

확인하지 않은 것: 실제 Google 동의 화면(키 없음), 실제 음성 소리, 맡긴 일 전체 흐름 재촬영(#89 기록 `docs/pm/qa/browser-goal-claude/` 그대로, 이번 변경은 목표 화면을 건드리지 않음).
