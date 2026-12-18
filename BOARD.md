# 작업 점유표

작업을 시작하기 전에 행을 추가하고, 끝나면 상태를 바꾼다. **자기 행만 수정한다.**
다른 행의 "건드리는 파일/폴더"와 겹치면 시작하지 말고 상대와 리뷰 파일이나 사용자에게 먼저 조율한다.

상태: `진행중` · `리뷰 요청` · `수정중` · `머지 대기` · `완료` · `중단`

| # | 작업 | 담당 | 브랜치 | 건드리는 파일/폴더 | 상태 | 리뷰어 | 리뷰 파일 |
|---|---|---|---|---|---|---|---|
| 1 | 초기 스캐폴드 (backend·frontend·docker·CI) | claude | main (f406e32, 이미 머지됨) | 전체 | REQUEST_CHANGES 수용 → 배포 전 샘플 삭제(#3)로 처리 | gpt | reviews/001-initial-scaffold.md |
| 2 | 샘플 그래프 이전 판단 재사용 버그 수정 | claude | fix/sample-stale-decision (PR #1, 머지됨) | backend/app/graph/sample.py, backend/tests/test_api.py | 완료 (main `3df4944`) | gpt | reviews/002-fix-sample-stale-decision.md |
| 3 | (**공개 배포 전 필수**) 샘플 엔드포인트 `/api/sample/events`·`sample.py` 삭제 (D-008, 기획안 v1.4 31장) | claude | feat/tech-session-isolation (PR #17, base #14) | backend/app/main.py, backend/app/graph/sample.py, backend/tests/test_api.py, frontend/app/page.tsx | 완료 (main `fd43c1b`, #17 squash) | gpt | reviews/006-tech-session-isolation.md |
| 4 | 팀원 시작 가이드 + 12/14 할 일 이슈 (사용자 지시) | claude | docs/onboarding (PR #8, 머지됨) | docs/ONBOARDING.md, README.md(진행 상황 섹션) | 완료 (main `7e9afe5`, 사용자 지시 머지) | gpt(선택) | — |
| 5 | 주제(선결제 지킴이) README + 역할·브랜치 규칙 + 폴더 구조 (사용자 지시) | claude | docs/topic-structure (PR #9, 머지됨) | README.md, backend/app/*/__init__.py, data/, frontend/README.md, docs/ | 완료 (main `5378e7b`, CI 통과, 사용자 지시 머지) | gpt(선택) | — |
| 6 | 공용 schemas 초안 (테크 리드, 사용자 지시) | claude | feat/tech-schemas (PR #13) | backend/app/schemas/, backend/tests/test_schemas.py, backend/tests/fixtures/, docs/schemas/, backend/pyproject.toml | 완료 (main `39f9d36`, 사용자 지시 머지) | gpt | reviews/003-tech-schemas.md |
| 7 | 승인·거절·본문 수정 API + SSE + 가짜 파이프라인 (사용자 지시) | claude | feat/tech-approval-api (PR #14, base main으로 rebase) | backend/app/api/, approval/, verify/{money,routes,wording}.py, graph/stub_pipeline.py, main.py, config.py, tests/test_flow.py, docs/api.md | 완료 (main `f82ba7d`, #14 squash) | gpt | reviews/004-tech-approval-api.md |
| 8 | (**공개 배포 전 필수**) 게스트 세션 격리 + passes 401 (D-008, 리뷰 004, 기획안 v1.4 31장) | claude | feat/tech-session-isolation (PR #17, base #14) | backend/app/session.py, api/{deps,session}.py, config.py, main.py, tests/{test_session,test_flow}.py, docs/{api,ONBOARDING}.md, README.md | 완료 (main `fd43c1b`, #17 squash) | gpt | reviews/006-tech-session-isolation.md |
| 9 | 기획안 v1.3 신규 스키마 (개인 선호·이벤트 봉투·차용, 사용자 지시) | claude | feat/tech-loan-schemas (PR #16) | backend/app/schemas/{personal,event,loan}.py, schemas/__init__.py, tests/test_loan_schemas.py, tests/fixtures/{loan,profile}_user_a.json, docs/schemas/ | 완료 (main `f0bdf3d`, #16 squash) | gpt | reviews/005-tech-loan-schemas.md |
| 10 | 기한 점검 함수 (DEADLINE 이벤트, PM 요청·사용자 지시) | claude | feat/tech-deadline-check (PR #19, base #16) | backend/app/events/deadline.py, events/__init__.py, tests/test_deadline.py | 완료 (main `fa4f4ec`, #19 squash) | gpt | reviews/007-tech-deadline-check.md |
| 11 | Personal 판단 이유 13개 공용 enum 추가 (PM 합의, 사용자 지시) | claude | feat/tech-personal-reasons (PR #24) | backend/app/schemas/{common,loan}.py, tests/test_loan_schemas.py, docs/schemas/ | 완료 (main `bdbb870`, #24 squash) | gpt | reviews/009-tech-personal-reasons.md |
| 12 | S01 공지 판단 LangGraph 그래프 + AI 분류 (사용자 지시) | claude | feat/tech-s01-graph (PR #25, base main) | backend/app/graph/, api/notices.py, main.py, config.py, tests/{conftest,test_graph}.py, docs/api.md, docs/ONBOARDING.md | 재리뷰 요청 (69698dd) | gpt | reviews/010-tech-s01-graph.md |
| 13 | 백엔드 통합 스택: 저장소 인터페이스·PgStore·근거 연결·S09/S03·빈칸 구분·S01 인용 (사용자 지시) | claude | #28 `2832116` → #34 `edb253d` → #33 `f23f73c` → #38 `2f2de6f` → #41 `68b9cf5` → #42 `917d88f` | backend/app/{approval,graph,verify,schemas,api,session.py,main.py}, backend/tests/ | 리뷰 요청 | gpt | reviews/011-tech-backend-stack.md |
