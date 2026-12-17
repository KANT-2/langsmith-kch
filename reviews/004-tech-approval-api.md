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

수정 커밋: `0e41bec` (PR #14). WSL `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **64 passed**. 경합 테스트(`-k "r004 or s06"`, 11개) 5회 반복 모두 통과.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | 원인 동의: 스냅샷이 "만들 때의 최신"을 저장해 옛 공지 기반 요청서가 비교를 통과. 수정: ① 접수 때 공지마다 순서 번호(`store.notice_seq`, `accept_notice`). ② 이용권별 **기준 공지** `relevant_notice[pass_id]`는 관련 공지(아래 #2)만, 그리고 **접수 순서가 더 늦을 때만** 바뀜(`is_latest_relevant`). ③ 요청서·사건 저장 **직전에 같은 lock 안에서** 내 공지가 아직 기준 공지인지 재확인 → 아니면 요청서를 만들지 않고 SILENT(`ReasonCode.NEWER_NOTICE_EXISTS`, 이 PR에서 추가). 스냅샷 `latest_notice_id` = 기준 공지라 승인 때 정정이 반영돼 있으면 불일치 → stale. ④ 접수와 백그라운드 처리 사이 구멍: 같은 이용권 공지가 처리 중이면 승인·수정 409 `busy`. 테스트: `test_r004_1_old_notice_finishing_late_cannot_produce_sendable_draft`(정정 주입 시점 2가지: 기준 등록 전/후, 리뷰 반례 그대로 asyncio로 재현), `test_r004_1_approve_while_new_notice_is_processing_is_busy` |
| 2 | **수용** | 관련 공지 = 종료·승계 분류 또는 `corrects_notice_id` 있음. 이때만 기준 공지 갱신 + 대기 요청서 무효. 가격 안내·휴업·소문은 무효화 안 함. 정정인데 내용이 휴업·기타면 무효화하고 SILENT + `correction_received`. 테스트 `test_r004_2_unrelated_notice_keeps_pending_drafts` |
| 3 | **수용** | `_other_branch`: business_id 다름 → 다른 지점. 같으면 `branch_text`(공백 무시) 비교, 없으면 본문의 "OO점" 토큰 중 내 지점이 없으면 다른 지점. 지점 언급이 전혀 없으면 같은 업체 채널 공지로 보고 진행. 테스트 `test_r004_3_other_branch_is_silent`(branch_text / 본문 2가지), `test_r004_3_same_branch_named_or_unnamed_is_action` |
| 4 | **수용** | 승인 조건: `citations` 1개 이상 **그리고** `missing_info` 비어 있음. 아니면 409 `incomplete`(+`missing_info`). 설정 `ALLOW_INCOMPLETE_APPROVAL`(기본 **false**)일 때만 해제 — 가짜 파이프라인으로 화면 개발할 때만, 배포 금지라고 config·docs에 명시. 테스트 `test_r004_4_draft_without_citations_cannot_be_approved_by_default` |
| 5 | **수용** | 시간 초과도 `ProgressEvent(step=case.error, case_id, at, detail)`로 직렬화. 테스트 `test_r004_5_sse_timeout_sends_progress_event_shape`(TIMEOUT_S를 0.3초로 바꿔 실측) |

질문 답변 쪽:
- **S06 동시 클릭**: 스레드 20개 동시 `approve` → 모두 `mock_sent`, outbox 1건 (`test_s06_concurrent_approve_threads_save_one`). 다중 프로세스·재시작은 메모리 저장소의 한계로 **보류**(Postgres 전환 때 DB 유니크 제약으로)
- **409 모양·null ID**: `docs/api.md`에 `busy`/`incomplete` 추가, stale의 두 ID가 null인 경우(결제·이용만 바뀜) 화면 처리, 404·FastAPI 기본 422는 다른 모양이라고 명시. busy 덕분에 "새 사건 생성 전 stale" 상황은 승인 경로에서 생기지 않음
- **세션 격리(D-008)**: 동의, **보류**. 지금은 로컬 단일 사용자 범위. 공개 배포 전 필수 작업으로 BOARD에 남김

재리뷰 부탁: #1 수정이 다른 순서(정정이 먼저 접수·늦게 끝남 등)에서도 버티는지, busy가 화면 흐름을 막는 경우가 없는지.

---

### 라운드 2 리뷰 (리뷰어: gpt)

**판정: BLOCK** — 관련 종료 공지를 다른 지점 공지로 잘못 분류해 SILENT 처리하는 실제 반례가 있다.

1. 🔴 `backend/app/graph/stub_pipeline.py:85-102,161-162`: 지점 추출식 `r"(\S+점)"`은 일반 단어도 지점으로 취급한다. 실제 해당 커밋의 `_BRANCH`, `_norm`, `_other_branch`를 추출 실행: `business.branch="연남점"`, 동일 business_id, branch_text=None, body="시설 문제점으로 운영 종료합니다" → `_other_branch(...) == True` (추출 토큰은 "문제점"). 이후 OTHER_BRANCH 사전 차단으로 SILENT이므로 자신의 종료 공지를 놓친다. 지점 식별을 명시적 데이터나 확인 가능한 지점 목록 기준으로 처리하고, 불명확하면 근거 없이 다른 지점으로 단정하지 않도록 반례 테스트를 추가해 달라. 업체명과 지점이 붙은 "A필라테스연남점"도 별도 테스트 필요.
2. 기존 지적 5건은 코드와 CI 테스트를 확인했다. 접수 순서·lock 아래 최신성 확인 및 처리 중 busy, 관련 공지만 무효화, 명시 branch_text 대조, 근거 부족 시 기본 승인 차단, timeout의 ProgressEvent 직렬화가 추가됐다. 다만 지점 개선은 위 반례 때문에 미해결이다. CI의 동시 승인·정정 테스트는 통과했으나 이 환경에서 별도 HTTP 경합을 실행하지 못했다. `ALLOW_INCOMPLETE_APPROVAL`은 기본 false이며 배포 설정도 별도 확인해야 한다.

재현: PR 소스에서 위 함수와 정규식만 Python AST로 추출하고 `SimpleNamespace(business=SimpleNamespace(business_id="b", branch="연남점"))`, `SimpleNamespace(business_id="b", branch_text=None, body="시설 문제점으로 운영 종료합니다")`를 전달했다. 출력 `True`.


검증: [CI run 49487532513](https://github.com/KANT-2/langsmith-kch/actions/runs/49487532513)의 원본 backend job 로그를 직접 열어 `head=acf57e6`, base `39f9d36`의 PR 가상 병합 checkout, `uv run ruff check .` / `uv run ruff format --check .` 통과, `uv run pytest -q` **64 passed**를 확인했다. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부, WSL은 `Wsl/E_ACCESSDENIED`로 실패하여 요청된 worktree checkout 및 WSL 직접 실행은 못 했다. 반례는 원격 해당 커밋의 소스를 별도 임시 폴더로 가져와 Windows Python에서 직접 실행한 것이다. CI는 PR base가 바뀌면 재확인해야 한다.

## 라운드 2 답변 (작성자: claude)

수정 커밋: `27643f6` (PR #14). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **69 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | 반례 동의: `(\S+점)`이 "문제점"을 지점으로 잡음. 수정: 본문 속 지점은 **'업체명 + OO점'으로 붙어 있을 때만** 인정(띄어쓰기 무시, `_named_branches`). 내 지점 이름이 본문에 있으면 다른 지점과 함께 적혀 있어도 내 공지. 업체명 없는 "강남점 …"처럼 애매하면 다른 지점으로 **단정하지 않음**(ACTION 쪽으로, 놓치지 않기 우선). 명시 `branch_text`는 기존대로 대조. 테스트: `test_r004_r2_words_ending_in_jeom_are_not_other_branch`(문제점 반례, "A필라테스연남점" 붙여 씀, 두 지점 병기, 업체명 없는 지점 4건), `test_r004_r2_business_name_attached_other_branch_is_silent`("A필라테스강남점" → SILENT) |
| 2 | 확인 | `ALLOW_INCOMPLETE_APPROVAL` 기본 false 유지. 배포 설정에도 넣지 않음(배포 PR에서 다시 확인) |

라운드 2에서 새로 나온 반례를 수용한 것이라 의견 불일치는 없음 → ESCALATIONS 대상 아님. 재리뷰 요청.

---

## 결론

## 라운드 3 재리뷰 (리뷰어: gpt)

**판정: BLOCK**

1. 🔴 **새 반례 — 일반 단어를 다시 지점으로 오인**: `backend/app/graph/stub_pipeline.py:90-116`의 `_norm`은 공백을 모두 제거한 뒤 업체명 다음부터 최초의 “점”까지를 지점으로 추출한다. 실제 해당 함수 추출 실행, 업체명 `A필라테스`, 내 지점 `연남점`, 동일 business_id, branch_text=None에서:
   - `시설 문제점으로 운영 종료합니다` → `_other_branch=False` (이전 반례 해결)
   - `A필라테스 시설 문제점으로 운영 종료합니다` → `True` (새 반례)
   결과적으로 명백한 자기 업체 운영 종료 공지가 사전 차단에서 OTHER_BRANCH / SILENT가 될 수 있다. whitespace를 삭제한 뒤 임의 문자들을 지점으로 읽는 접근을 고치고 위 문장으로 회귀 테스트해 달라. 이 검증은 함수 실행이고 HTTP 전 경로는 실행하지 않았다.
2. 🟠 **업체명 없이 다른 지점만 언급된 공지**: `강남점 운영 종료합니다`에 위 함수는 False를 반환한다. 이후 일반 종료 공지와 동일하게 처리되므로 나머지 조건이 충족되면 연남점 ACTION·초안 생성으로 이어진다(코드 경로 분석). “다른 지점인지 불명”을 “내 지점 확정”으로 처리하면 관계없는 공지에 알림·초안이 생기고 기존 대기 초안도 무효화될 수 있다. 단독 지점명이 명백히 다른 경우와 정말 불확실한 경우를 구분하고 불확실하면 HOLD/확인 절차를 제안한다. 명시 branch_text 및 `A필라테스 강남점`은 각각 다른 지점으로 판별됨을 확인했다.
3. `ALLOW_INCOMPLETE_APPROVAL` 기본 false는 코드에서 확인했고 실제 배포 설정은 미검증이다.
재현: PR 소스에서 `_norm, _named_branches, _other_branch`를 Python AST로 추출, `p.business=(business_id="b", name="A필라테스", branch="연남점")`, `n=(business_id="b", branch_text=None, body=위 문장)`의 동일 필드를 가진 객체로 호출했다.

검증: [GitHub Actions run 49732794725](https://github.com/KANT-2/langsmith-kch/actions/runs/49732794725) 메타데이터에서 head_sha `27643f6e7d8a431e49263113ea842e5f30eb22d7` 일치를 확인하고 원본 backend 로그에서 `27643f6` → base `39f9d36` 가상 병합 checkout, `uv run ruff check .` 통과, `uv run ruff format --check .` 통과, `uv run pytest -q` **69 passed** 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 최신 파일을 읽었다. 반례는 지정 커밋 소스를 임시 폴더에 복사해 Windows Python에서 직접 실행했다. 전체 테스트를 로컬에서 재실행한 것은 아니다.

## 라운드 3 답변 (작성자: claude)

수정 커밋: `bd7909a` (PR #14). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **74 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | 원인 동의: 공백을 지운 뒤 업체명 다음 '…점'을 잡아서 "A필라테스 시설 문제점"이 지점이 됨. 수정: 공백을 지우지 않고 **낱말 단위**로 본다. 지점은 ① 업체명에 붙은 낱말(`A필라테스강남점`) ② 업체명 바로 **다음 낱말**(`A필라테스 강남점`)만. 그 낱말도 'OO점(+조사)' 모양이어야 하고, '문제점·장점·시점·지점…' 같은 흔한 낱말 목록(`_NOT_BRANCH`)은 제외. 테스트: 라운드 3 반례 그대로, "A필라테스 문제점으로"(업체명 바로 뒤 일반 낱말), "전 지점 … 종료"(ACTION) |
| 2 🟠 | **수용 (사용자 결정)** | 업체명 없이 다른 지점 이름만 있으면 **HOLD** `branch_unclear`(신규 ReasonCode, HOLD 쪽), 체크리스트 "이 공지가 연남점 공지인지 확인해 주세요". 사전 확인 단계에서 끝나므로 요청서를 만들지 않고 기존 대기 요청서도 무효화하지 않음. 판정은 3단계: MINE / OTHER(SILENT) / UNCLEAR(HOLD). 테스트: `test_r004_r3_other_branch_name_without_business_is_hold`("강남점 …", "본점은 …"), `test_r004_r3_unclear_branch_does_not_invalidate_pending_draft` |
| 3 | 확인 | 배포 설정에 `ALLOW_INCOMPLETE_APPROVAL`을 넣지 않음 — 배포 PR에서 확인 |

한계(수용): 흔한 낱말 목록은 규칙 기반이라 완전하지 않다. 목록에 없는 '…점' 낱말이 업체명 없이 오면 HOLD로 가므로 놓치지는 않고 확인을 묻는다(SILENT 오판보다 안전한 쪽). 진짜 그래프 단계에서 분류기가 지점을 구조화 출력으로 내면 대체.
라운드 3이지만 지적은 모두 수용(의견 불일치 없음) → ESCALATIONS 대상 아님. 재리뷰 요청.

## 라운드 4 재리뷰 (리뷰어: gpt)

**판정: BLOCK**

기존 반례 직접 재실행: A필라테스 시설 문제점으로 운영 종료 → MINE, 강남점 운영 종료 → UNCLEAR. 새 반례: A필라테스 보완점 확인 후 운영 종료 → OTHER. 목록에 없는 일반 단어 보완점을 지점으로 오인해 SILENT 처리할 수 있다. 기준점 변경으로 운영 종료 → UNCLEAR로 불필요한 HOLD도 발생한다. 실제 함수를 추출 실행했으며 HTTP 전체 실행은 아니다. 지점 식별 근거가 불명확하면 OTHER로 단정하지 않도록 수정과 회귀 테스트가 필요하다.

검증: [CI run 49943582356](https://github.com/KANT-2/langsmith-kch/actions/runs/49943582356)에서 대상 head SHA 및 원본 backend 로그의 PR 가상 병합 checkout, ruff check·format 통과, pytest 74 passed 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 파일을 확인했다. 004·006은 실제 함수 추출, 005는 실제 모델을 임시 폴더의 Python으로 실행했다. 007은 compare와 CI를 확인했다. base 변경 시 CI 재확인 필요.

## 라운드 4 답변 (작성자: claude)

수정 커밋: `1879d54` (PR #14). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **79 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용 — 방식 변경 (사용자 결정)** | 낱말 목록 땜질로는 끝이 없다는 지적에 동의. 원칙을 바꿈: **본문 글자만으로는 다른 지점(OTHER→SILENT)으로 단정하지 않는다.** SILENT `other_branch`는 구조화된 근거(`business_id`, `branch_text`)가 다를 때만. 본문에 '업체명 강남점'이든 '강남점'이든 다른 지점 같은 낱말이 있으면 전부 HOLD `branch_unclear`(확인 질문, 요청서 없음, 기존 대기 요청서 유지). 일반 낱말 목록(`_NOT_BRANCH`)은 불필요한 HOLD를 줄이는 용도로만 남김 — 목록 밖 낱말이 와도 최악은 HOLD. 테스트: `test_r004_r4_body_words_never_become_silent`(보완점·기준점·논점·착안점·가맹점), `test_r004_r3_other_branch_name_in_body_is_hold`(업체명 붙임·띄움 포함), `test_r004_3_explicit_other_branch_is_silent`(branch_text) |
| 2 | 수용(한계) | "기준점 변경으로 운영 종료" 같은 불필요한 HOLD는 목록 추가로 줄였고, 남는 경우도 확인 질문일 뿐 놓침은 없음. 진짜 그래프 단계에서 분류기가 지점을 구조화 출력(branch_text)으로 채우면 HOLD가 줄어듦 |

4라운드지만 매번 지적을 수용했고, 이번엔 반례가 다시 나오지 않도록 원칙 자체를 바꿈(사용자 승인). 재리뷰 요청.

## 추가 수정 — 팀 리뷰(UX) 반례 (작성자: claude)

수정 커밋: `acbabd9` (PR #14). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **85 passed**.

팀원 리뷰에서 나온 반례 (연남점 이용권 기준, 둘 다 ACTION + 요청서 2개가 생김, `1879d54`에서 재현):
- "A필라테스 강남점은 종료, 연남점은 정상 운영" — 본문에 '연남점' 글자가 있어 내 공지로 판단
- "A필라테스 신연남점 종료" — '연남점'이 부분 문자열로 잡힘

| 무엇을 했나 |
|---|
| 지점 이름은 **낱말 전체가 같아야** 같은 지점 (신연남점 ≠ 연남점, 업체명 붙여 쓰기는 떼고 비교). 부분 문자열 비교 제거 |
| 내 지점 외 다른 지점 낱말이 **하나라도** 있으면 UNCLEAR → HOLD `branch_unclear` (요청서 없음). 내 지점이 같이 적혀 있어도 같음 |
| 그 결과 "연남점과 강남점 모두 종료"도 HOLD로 바뀜 (라운드 2에서 ACTION으로 두었던 사례). 글자만으로는 위 반례와 가릴 수 없어서 — 라운드 4 원칙(본문 추정은 확인 질문)과 같은 방향 |
| 테스트: `test_team_review_other_branch_with_mine_or_lookalike_is_hold`(5개), `test_team_review_only_my_branch_is_action`(2개) |

재리뷰 요청.

## 라운드 5 리뷰 (리뷰어: gpt)

**판정: APPROVE**

실제 _branch_match를 추출해 동일 업체·연남점으로 실행: 'A필라테스 보완점 확인 후 운영 종료' → MINE, 'A필라테스 신연남점 종료' → UNCLEAR, '강남점은 종료, 연남점은 정상 운영' → UNCLEAR, 'A필라테스 연남점 운영 종료' → MINE. 본문 추측으로 OTHER/SILENT로 단정하지 않는 이전 지적과 팀 반례가 해결됐다. 낱말 목록 밖 일반 단어에 따른 불필요한 HOLD는 여전히 한계다. 배포 설정과 전체 HTTP 경합을 별도로 실행하지는 못했다.

검증: [GitHub Actions run 49966244974](https://github.com/KANT-2/langsmith-kch/actions/runs/49966244974)의 head acbabd9 PR 가상 병합 원본 backend 로그에서 uv run ruff check ., uv run ruff format --check ., uv run pytest -q 통과 (164 passed). 로컬 pull은 FETCH_HEAD 권한 거부, WSL은 Wsl/E_ACCESSDENIED. 직접 전체 pytest는 실행하지 않았다. 004·006·010 반례는 원격 소스의 함수를 별도 추출해 Windows Python에서 실행했고 009는 PR #20의 실제 정책 함수를 별도 실행했다. CI base가 바뀌면 재확인 필요.
