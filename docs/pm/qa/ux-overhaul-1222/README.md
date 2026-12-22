# UX 개편 브라우저 검사 (2026-12-22)

환경: `feat/v15-rc2-final`(#105, dbaf70e)을 합친 개편 브랜치 a39e5ee, 백엔드 대역 모드(키 없음), Next.js production build, Chromium. 유료 호출·외부 발송 0건.
서버를 거치지 않고 응답을 바꾼 화면은 `mock-`으로 시작하는 5개(빈 화면·서버 오류)뿐이에요.

| 검사 | 파일 | 결과 |
|---|---|---|
| 55개 상태 × 320·390·768·1280px | `frontend/e2e/ux-tour.mjs` → `tour.json` | 220장, 가로 넘침 0 · 이름 없는 버튼 0 · 콘솔 오류 0 |
| 23개 경로 바로 열기, axe WCAG 2 A·AA, 키보드·초점·뒤로 가기·입력 유지·오프라인 (390·1280px) | `ux-access.mjs` → `access.json` | 70/70 |
| 접힌 기능·특정 상황 22가지 | `ux-deep.mjs` → `deep.json` | 22/22 |
| 선결제 전체 흐름·동시 승인 409·세션 만료 | `u05.mjs` | 통과 |
| 필수 안전성 화면 UI-02·03·04·08 (PostgreSQL 16) | `docs/pm/ui_safety_browser_v2.py` → `ui-safety.json` | 4/4 (단추 이름만 새 화면에 맞춤, 기대값 그대로) |
| 93건 평가(대역) | `stub_pack_runner.py` → `stub-counts.json` | v1.4 통과 53·실패 25·차단 15 / rev1 55·23·15. `regression_gate.py` 회귀 0 |

하지 않은 것: 실제 휴대폰, 실제 화면 낭독기 청취, 실제 AI·OCR·Google·카카오·음성·웹 푸시, 사람이 쓰는 사용성 시험.
44px보다 작은 단추로 남은 것: 320px 환불 달력의 날짜 칸(35x54, 한 줄 7칸), `/design`(팀용) 견본.

합친 뒤 화면 점검에서 찾은 서버 오류: 만료일이 없는 이용권에 확인일이 잡힌 맡긴 일이 있으면 `GET /api/award/passes/{id}/deadline-impact`가 500이었어요. `app/award/deadlines.py`에서 고치고 회귀 테스트를 넣었어요.
승인 24시간 만료 화면은 실제로 24시간을 기다릴 수 없어, 승인·재검증 응답만 계약 §15.1 모양으로 바꿔서 봤어요. 서버 쪽 만료는 EXEC-04와 백엔드 테스트가 확인해요.
백엔드 테스트: 2,571 통과·115 건너뜀(DB 없음). DB를 쓰는 테스트 파일은 PostgreSQL 16에서 따로 돌려 135 통과.
