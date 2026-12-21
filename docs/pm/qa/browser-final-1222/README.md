# 최종 후보 브라우저 회귀 — 2026-12-22 (`release/v15-final-candidate`)

환경: 백엔드 stub(키 없음, `data/fixtures`, ALLOW_INCOMPLETE_APPROVAL=false) · `next build`+`next start` · headless Chrome 390×860

| 확인 | 결과 |
|---|---|
| `/` `/agent` `/passes` `/notifications` `/settings` `/notices/new` `/lab`(#91) 가로 넘침 | 0 |
| 공지 입력: 출처 선택지 | 선택 안내 + 잘 모르겠어요·센터 공식·공유 문자·커뮤니티 (#76 기능과 동일, `docs/pm/qa/pr76-equivalence/`) |
| 주 버튼(#62 26d2431 수정) | `sj-btn` 진녹색 그라디언트·흰 글자 (`notice_primary_button.png`) |
| 공지 → 사건 → '맡기기' → 맡긴 일 화면 | 승인 대기, "승인 전에는 아무것도 보내지 않아요" (`goal.png`) |
| 맡긴 일 시작 직후 모의 발송함 | 0건 |
| 페이지 오류 | 0 |
