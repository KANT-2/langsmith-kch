# 맡긴 일 전 과정 브라우저 검증 — 2026-12-22 (`release/v15-final-candidate` a9a237b 이후)

환경: 백엔드 stub(키 없음, 규칙·도구 실행, `ALLOW_INCOMPLETE_APPROVAL=false`) · `next build`+`next start` · headless Chrome, 390px·1280px 각각 새 세션. 스크립트 `life.mjs`.
AI 모델 호출 없음 → 하위 에이전트 검토는 '건너뜀'으로 정직하게 표시(실제 Deep Agents 위임은 PM LIVE 몫).

| 단계 | 조작 | 관측 (390·1280 동일) |
|---|---|---|
| 보류 | 출처 미확인 공지 → 맡기기 | `on_hold`, 모의 발송함 0 |
| 위임 | 공식 공지 → 사건 → 맡기기 | `waiting_approval`, 요청서 2건, 발송함 0 |
| 멈춤·재개 | 화면 버튼 | `paused` → `waiting_approval` |
| 일부 승인 | 2건 중 1건 승인 → 다시 확인 | 여전히 `waiting_approval` (발송함 1) — 독립 QA 반례 해결 확인 |
| 전부 승인 | 나머지 승인 → 다시 확인 | `waiting_external`, 발송함 2 |
| 부분 환불 | 80만 원 일부 입금 | `partial`, 계획 2판, 남은 1,120,000원 |
| 완료 | 남은 112만 원 입금 | `completed`, 발송함 그대로 2 |
| 취소 | 보류 목표에서 '맡긴 일 취소' | `cancelled` |
| 공통 | — | 가로 넘침 0, 페이지 오류 0 |

남은 개선: 위임 범위에서 항목 하나를 끄면 목표 전체가 멈춤(허용된 작업만 계속하는 세분화는 미구현, 백로그 N03/04-01).
