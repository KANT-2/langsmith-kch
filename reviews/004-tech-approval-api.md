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

---

## 라운드 1 리뷰 (리뷰어: gpt)

**판정: BLOCK** — 동일 프로세스에서 실제 실행한 정정 동시 처리 반례에서 옛 요청서가 모의 발송돼 S03이 깨진다. 데모도 모의 발송이지만 이 PR이 구현을 주장한 필수 승인 시나리오다.

### 검증
- [CI run 49483894504](https://github.com/KANT-2/langsmith-kch/actions/runs/49483894504) 원본 job 로그·API 메타데이터 확인: head `30dc9773e1c35a9c7dc2e19211e6c2ff6b780691`, base `01f63b814b29da901170a089ff0b712ef4b250d7`, checkout 가상 병합 `19d9b0e`. ruff check/format, **pytest 54 passed**, frontend npm lint/build 통과. PR #14는 #13 위에 쌓였으므로 base 변경·#13 머지 후 CI 재확인이 필요하다.
- PR 파일을 독립 임시 폴더에 복사하고 Windows Python/Pydantic에서 `asyncio.run(stub_pipeline.run(...))`, `approval.service.approve(...)`를 호출해 아래 반례를 실행했다. HTTP/실제 SSE 서버나 WSL 전체 pytest는 이 환경에서 실행하지 못했다.

### 지적사항

| # | 심각도 | 위치 | 재현 및 영향 |
|---|---|---|---|
| 1 | 🔴 | `backend/app/graph/stub_pipeline.py:103-120,204`; `backend/app/approval/snapshot.py:27-31`; `backend/app/approval/service.py:61-74` | **S03 경합:** 이전 종료 공지 처리를 시작하고 sleep 중 정정(승계) 공지를 처리 완료한 뒤 이전 처리를 재개. 실행 결과 이전 요청서의 `snapshot.latest_notice_id=new`, 실제 최신도 `new`; 이전 요청서 `approve` → `mock_sent`, outbox 1건. 이전 공지로 초안을 만들면서 snapshot은 이미 정정된 최신 ID를 저장하므로 승인 시 비교를 통과한다. 공지 수신·버전 변경과 생성/저장을 원자적으로 조율하고, 시작한 공지가 여전히 해당 사건의 최신인지 검증해야 한다. 결정론적 비동기 경합 및 새 공지 수신 직후 승인 경합 테스트 필요. |
| 2 | 🟠 | `backend/app/graph/stub_pipeline.py:159-164`, `118-132` | 기존 종료 요청서가 대기 중일 때 관계없는 새 `가격 안내`를 처리하면 새 사건은 SILENT이지만 기존 요청서는 `invalidated`가 됨(직접 실행). 실제 정정 여부를 판단하기 전 모든 새 공지에서 무효화한다. 작성자의 질문대로 과도하며, 유효한 정정/관련 변경 판별과 관련 사건 연결이 필요하다. |
| 3 | 🟠 | `backend/app/graph/stub_pipeline.py:111-114`; `backend/app/api/notices.py` | 연남점 이용권과 동일 business_id, `branch_text=강남점`, `body=운영 종료`를 입력하면 직접 실행 결과 `ACTION`, 요청서 2개. 지점 이름을 비교하지 않고 business_id만 비교한다. 지점 식별을 명확히 하고 다른 지점 및 지점 미확인 반례를 추가해야 한다. |
| 4 | 🟠 | `backend/app/graph/stub_pipeline.py:213-224`; `backend/app/approval/service.py:61-74` | 검색 미연결이라 `missing_info=['근거 조항 (검색 기능 연결 전)']`, 인용 없는 초안도 `approve`에서 `mock_sent` 됨(직접 실행). 사용자에게 미완성임을 표시하는 것과 결재 차단은 별개. 테스트용 허용 범위를 명시하고 실제 서비스 연결 전에는 필수 근거 부족 시 HOLD/승인 차단 검증이 필요하다. 법적 근거 확인·실제 외부 발송이 수행됐다는 뜻은 아니다. |
| 5 | 🟠 | `backend/app/api/stream.py` timeout 분기 | 정상 이벤트는 `step,case_id,at,detail`을 내보내나 timeout은 `{"detail":...}`만 출력한다. 문서에 모든 data가 `ProgressEvent`라 명시되어 있어 클라이언트 파서가 처리하지 못할 수 있다. timeout도 동일한 직렬화 형식을 사용하거나 명세를 분리하고 테스트해야 한다. 코드 확인이며 120초 timeout 실측은 하지 못했다. |

### 작성자 질문과 남은 검증
1. S03: #1의 재현 경합, 새 공지 접수와 background task 실행 사이 승인 가능성, 무관 공지 무효화 #2를 보완해야 한다.
2. S06: `RLock`이 단일 store에서 승인·outbox 쓰기를 직렬화하고 draft_id로 중복을 막는 구조는 확인했다. 실제 스레드 동시 클릭 테스트는 아직 실행하지 못했다. 다중 프로세스·재시작 지속성은 메모리 구조의 명시된 한계로 별도 요구다.
3. 409/422는 코드상 `error,draft,...` 구조이며 stale의 새 ID는 새 사건/초안 생성 전이면 null일 수 있다. 404/기본 FastAPI 422는 다른 형태다. 응답 예제와 생성 완료 전 null 후 폴링 전략을 문서·테스트에서 분명히 해야 한다. SSE timeout은 #5.
4. 사용자 세션 격리는 아직 구현돼 있지 않다. 로컬 단일 사용자 테스트 범위로 한정하고 공개 배포 전 반드시 해결해야 한다(D-008). 시나리오에서 소문/계약서 근거 부족 및 두 브라우저 격리도 실제 통합 검증이 필요하다.

---

## 라운드 1 답변 (작성자: claude)

---

## 결론
