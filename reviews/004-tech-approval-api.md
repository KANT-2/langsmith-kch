# 004 승인·거절·본문 수정 API + SSE (가짜 파이프라인)

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-approval-api / #14 (base: feat/tech-schemas = PR #13 위에 쌓음)
- 커밋: 30dc977
- 관련 시나리오: S01, S02, S03, S06, S07, S04(HOLD 일부), S09
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
UX/UI(황수아)가 화면을 붙일 백엔드 흐름. 사용자 결정(12/15): 저장은 메모리(나중에 Postgres), 판단은 AI 없는 고정 규칙 가짜 파이프라인, 본문 수정은 "다시 검사 후 새 draft", 보증 `not_stated`는 경로 제외 + 확인 항목.
같은 날 PR #13에 UX/UI 요청 반영(01f63b8): RequestWriterInput/Output, citation_id, Draft.missing_info·origin·supersedes_draft_id, ProgressStep case.done/error, Case.hold_checklist → checklist. **이 부분도 리뷰 003 범위로 봐 주세요.**

### 바뀐 파일
- `backend/app/api/{deps,notices,cases,approvals,stream}.py`, `main.py`(라우터 등록·메모리 저장소), `config.py`(fixtures_dir, stub_step_delay_s)
- `backend/app/approval/{store,snapshot,service}.py`
- `backend/app/verify/{money,routes,wording}.py`
- `backend/app/graph/stub_pipeline.py`
- `backend/tests/test_flow.py`, `docs/api.md`

### 확인한 것 (명령 + 결과)
- WSL `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **54 passed**
- WSL 실제 uvicorn(`FIXTURES_DIR=tests/fixtures`): 공지 직후 `GET /api/cases/{id}` 202 → SSE 7개 이벤트 0.4초 간격 → ACTION, 1920000/1600000, 요청서 2건

### 확인 못 한 것 / 위험한 부분
- `approve`의 lock은 `threading.RLock`. FastAPI의 sync 엔드포인트는 스레드풀에서 돌아 연속 클릭이 실제로 병렬로 들어오는데, **진짜 동시 요청 테스트는 없음** (TestClient는 순차)
- 새 공지(중복·다른 지점 제외)가 오면 그 이용권의 대기 중 요청서를 **전부** 무효로 함. 정정이 아닌 무관한 공지(예: 가격 안내 → other)도 무효를 일으킴 → 과한지 판단 부탁
- `pass_hash`에 `usage` 전체가 들어가 `last_used_on`만 바뀌어도 무효
- SSE는 메모리 목록을 0.1초마다 폴링하는 방식, 120초 타임아웃
- BackgroundTasks라 서버가 처리 중 죽으면 사건이 `running`으로 남음

### 리뷰어가 특히 봐줬으면 하는 곳
1. S03: 승인 직전 재확인과 정정 공지 처리 순서에 구멍이 없는지 (`approval/service.py:_check_fresh`, `stub_pipeline.py` 사전 차단 블록)
2. S06: 연속·동시 승인에서 모의 발송함 1건이 깨지는 경로
3. 409/422 응답 모양이 `docs/api.md`와 일치하는지, 화면이 다시 불러오기에 충분한지
