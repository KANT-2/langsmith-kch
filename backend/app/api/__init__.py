"""HTTP API 라우터. 담당: 테크 리드 (파트 tech), SSE 화면 연결은 UX/UI와 함께.

들어갈 것 (예정):
- notices.py    POST /api/notices (공지 전달)
- cases.py      GET  /api/cases, /api/cases/{id}
- approvals.py  POST /api/drafts/{id}/approve | reject
- stream.py     SSE 진행 단계. 이벤트 이름 = 화면 문구 키
                (event.received, precheck.done, contract.read,
                 rules.search, verify.done, draft.ready)
"""
