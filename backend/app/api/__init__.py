"""HTTP API 라우터. 담당: 테크 리드 (파트 tech), SSE 화면 연결은 UX/UI와 함께. 설명: docs/api.md

- notices.py    POST /api/notices (공지 전달 → 사건 만들기, 처리는 뒤에서)
- cases.py      GET /api/cases/{id}, /drafts, /api/passes, /api/records, /api/outbox
- approvals.py  POST /api/drafts/{id}/approve | reject, PUT /api/drafts/{id} (본문 수정)
- stream.py     GET /api/cases/{id}/stream — SSE 진행 단계 (ProgressStep)
"""
