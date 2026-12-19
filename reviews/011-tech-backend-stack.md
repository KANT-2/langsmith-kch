# 011 백엔드 통합 스택 (#28 → #34 → #33 → #38 → #41 → #42)

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR (머지 순서대로, 각 PR은 앞 PR 위에 쌓임):
  1. `refactor/tech-store-interface` / #28 (base #25) — `2832116`
  2. `feat/tech-pg-store` / #34 (base #28) — `edb253d`
  3. `feat/tech-evidence-wiring` / #33 (#34를 merge commit으로 받음) — `f23f73c`
  4. `feat/tech-s09-s03` / #38 (base #33) — `2f2de6f`
  5. `feat/tech-missing-info` / #41 (base #38) — `68b9cf5`
  6. `feat/tech-s01-c7` / #42 (base #41) — `917d88f`
- #25(`feat/tech-s01-graph`, `69698dd`)는 리뷰 010에서 따로 진행 중. 이 스택은 #25 위에 있다
- 관련 시나리오: S01(운영 종료), S02(같은 공지), S03(정정·승계), S06(연속 승인), S07(거절), S09(휴업), 재시작 지속성
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜

제출(12/21 20:00)까지 백엔드를 한 줄로 합치기 위한 묶음 리뷰다. PR마다 따로 라운드를 돌릴 시간이 없어서,
**최상단 #42(`917d88f`) 하나를 체크아웃하면 6개 PR이 모두 들어 있다.** 지적은 어느 PR의 문제인지 PR 번호를 붙여 달라.

| PR | 한 줄 요약 | PM·리뷰 근거 |
|---|---|---|
| #28 | 저장소 읽기·쓰기를 메서드로(`get_*`/`save_*`/`add_outbox`/`set_run`…). `app/` 밖에서 dict 직접 접근 금지 (`tests/test_store_interface.py`가 검사) | Postgres 전환 ① |
| #34 | `PgStore`(세션 1개 범위, 행 잠금 `FOR UPDATE`, JSON body) + `DATABASE_URL`이면 PG, 없으면 메모리 (`make_registry`) | Postgres P0, Render 재시작 |
| #33 | 요청서 작성기·근거 검색·인용 검증을 승인 경로에 연결. 승인 직전 인용을 원문과 다시 대조, 근거 0건이면 HOLD `citation_not_verified` | 리뷰 008·PM |
| #38 | S09 휴업 A/B/C(영향 없음 SILENT / 영향 불명 HOLD / 영향 확정 ACTION) + S03 승계 재판단. 승계·휴업 요청서는 **내 계약서 조항**(c3·c9)을 인용, `ContractCorpus`로 대조 | PM 12/18 회신 |
| #41 | 요청서 빈칸을 필수·선택·근거로 서버가 분류(모르면 필수). 필수만 `POST /api/drafts/{id}/info`로 채움 → 형식 검사 → 새 버전, 옛 버전 superseded. 승인 때 다시 분류·재검사 | PM 12/18 ② |
| #42 | S01 인용 정리: 경로·업종별 **필수 조항 표**(`required_clauses`)에서 원문 직접 인용, 검색은 확인용(상위 8 적중 기록). 센터 요청서에 계약서 c7 '센터 사정 환급' 문장 추가 | PM 기대값 S01 minimum_verified_citations 3, #35 리뷰 |

통합 머지(이번에 새로 한 것): #34를 #33에 merge하고(`f23f73c`), 그 결과를 #38(`2f2de6f`) → #41(`68b9cf5`) → #42(`917d88f`)로 차례로 merge.
충돌 파일은 `main.py`, `approval/service.py`, `graph/notice_graph.py`. 위층 PR이 새로 넣은 저장소 직접 접근
(`store.passes[...]`, `store.cases[...]`, `store.drafts[...] = `)을 인터페이스 메서드로 바꿨다.

### 바뀐 파일 (main 대비 `backend/app` 29개, +5238/−404 — 주요만)

- `app/approval/store.py`, `app/approval/pg_store.py`(신규), `app/session.py`, `app/main.py`
- `app/approval/service.py` (승인·거절·수정·`fill_info`·`_replace`·`_citation_issues`)
- `app/approval/info.py`(신규: 빈칸 분류·값 검사)
- `app/graph/notice_graph.py` (판단 그래프: `_plan`, `rules_search`, `_triage_suspension`, `draft`)
- `app/graph/classify.py` (`suspension_impact`, `suspension_changes`)
- `app/graph/evidence.py` (`required_clauses`, `_spec_citation`, `contract_citations`, `EvidenceFinder.find/verify`)
- `app/graph/writer.py`, `app/graph/drafting.py`, `app/verify/citations.py` (`ContractCorpus`)
- `app/schemas/case.py` (`Draft.optional_info`, `Draft.provided_info`), `app/api/approvals.py`
- 테스트: `test_store_interface`, `test_pg_store`, `test_evidence_wiring`, `test_s09_s03`, `test_missing_info`, `test_required_clauses`, `test_s01_c7`

### 확인한 것 (명령 + 결과)

```
# WSL, 메모리 저장소 (TEST_DATABASE_URL 없음 → PG 테스트 skip)
uv run ruff check . && uv run ruff format --check . && uv run pytest -q
#33 f23f73c: 808 passed, 49 skipped
#38 2f2de6f: 831 passed, 49 skipped
#41 68b9cf5: 860 passed, 50 skipped
#42 917d88f: 868 passed, 50 skipped

# GitHub Actions (Postgres 서비스 포함, TEST_DATABASE_URL=…/kch_test, skip 0), head_sha 일치
#33 run 50236318932  head f23f73c  857 passed
#38 run 50236403666  head 2f2de6f  success
#41 run 50236657083  head 68b9cf5  910 passed
#42 run 50236717985  head 917d88f  918 passed
```

S01 사용자 A 실제 실행(#42, 규칙 분류·규칙 작성기·BM25만):
- 카드사: 할부거래법 16조 ②, ①3호, ③ (3건)
- 센터: 요가·필라테스 표준약관 9조 ① 환급 기준표 '사업자의 책임 있는 사유 | 등록기간 개시일 이후' 행, 계약서 c7 (2건)
- 처리 기록: `card_company: 검색 상위 8에 필수 조항 2/3 (놓침: installment_act:art16-p1); business: 1/1`
- 두 요청서 모두 `allow_incomplete=False`로 승인 200

### 확인 못 한 것 / 위험한 부분

1. **Postgres를 로컬에서 직접 돌리지 못했다.** PG 테스트는 CI에서만 통과 확인. Render의 실제 Postgres(연결 수, 재시작, 마이그레이션 없이 `init_db`만)에서는 아직 안 돌려 봤다.
2. **저장 누락.** `test_store_interface`는 dict 직접 접근만 잡고, "객체를 고친 뒤 `save_*`를 안 부른 경로"는 못 잡는다. 메모리에서는 같은 객체라 테스트가 통과해도 PG에서는 변경이 사라진다. 통합 머지에서 `_replace`(#41)에 save를 넣었지만, 다른 곳에도 있을 수 있다.
3. **#42 업종 판별**은 상호·상품명에 `필라테스|요가`가 있는지로 한다. 데이터에 업종 필드가 없다.
4. **#42 약관 행 고르기**는 원문 줄 정규식(`^사업자의 책임 있는 사유.*\| 등록기간 개시일 (이후|이전) \|`)에 기댄다. 원문 데이터 형식이 바뀌면 인용이 사라지고 근거 없음이 된다(지어내지는 않음).
5. **#38 휴업 영향 판정**은 정규식이다. 잘못된 SILENT가 가장 나쁘다는 원칙에서, 영향이 있는데 NONE/UNSTATED로 떨어지는 공지 문구가 있을 수 있다.
6. **#41 빈칸 분류**는 단어 규칙이다. 근거 부족 문구를 필수 빈칸으로 오분류하면 사용자가 아무 값이나 넣어 근거 없이 승인될 위험이 있다(근거 키워드는 채울 수 없게 막았지만 우회 문구가 있는지).
7. 이번 통합 머지 3건의 충돌 해결이 양쪽 의도를 모두 살렸는지 (특히 `notice_graph.py rules_search`와 `service.py` import·`_citation_issues`).

### 리뷰어가 특히 봐줬으면 하는 곳

A. 저장소·PG (#28·#34 + 통합 머지)
- `app/`에서 모델 객체를 고치고 `save_*` 없이 끝나는 경로를 전부 찾아 달라 (`grep -n "\.status = \|draft_ids = \|\.missing_info = " backend/app`). 하나라도 있으면 PG에서 재현해 달라.
- S06: 같은 요청서를 두 스레드가 동시에 승인 → 발송함 1건. PG에서 `FOR UPDATE`가 실제로 잠그는지(`_TxLock`), 서로 다른 세션 사이 간섭이 없는지.
- 재시작: 같은 공지 재수신 SILENT(S02), 기준 공지(relevant_notice), 처리 중이던 run이 `RESTART_DETAIL`로 끝나는지, `provided_info`·새 버전이 남는지(`test_filled_info_survives_restart`).
- 세션 격리: 다른 세션 ID의 PgStore가 남의 사건·요청서를 못 보는지.

B. 근거·인용 (#33·#38·#42)
- 승인 직전 대조: 인용 quote를 한 글자 바꾸거나, 원문에 없는 조항 ID·다른 경로의 인용을 넣거나, 계약서 인용을 다른 이용권 계약서로 바꿔서 승인 → 409 incomplete여야 한다.
- 근거 0건이면 HOLD인지, 계약서 c7만 있고 법·약관 근거가 없을 때 ACTION이 나오지 않는지 (#42는 법·약관이 1건 이상일 때만 c7을 붙임).
- `required_clauses`: 이용 0회 / 이용 기록 없음(`used_sessions=None`) / 헬스(체육시설업) / 상호에 '요가'가 들어간 다른 업종 등 경계값.
- 인용 문장 자체가 요청서 주장과 맞는가: 카드사 16조 ①3호("공급되지 아니한 경우")가 운영 종료 상황에 맞는 근거인지, 5호(채무불이행)가 더 맞는지 법적 타당성 의견도.

C. 판단 (#38)
- S09: 휴업 공지 문구를 바꿔 가며 SILENT로 떨어뜨려 봐 달라. 특히 "예약은 자동 연기", "기간은 휴업 일수만큼 연장", "잔여 횟수는 유지되나 유효기간은 그대로" 같은 애매한 문구.
- 휴업 공지가 이미 있는 운영 종료 요청서를 무효로 만드는지/안 만드는지가 정책과 맞는지.
- S03: 승계 조건 미확인 시 "계속 이용 가능"을 단정하는 문장이 요청서·요약·제외 이유 어디에도 없는지.

D. 빈칸 (#41)
- `POST /api/drafts/{id}/info`에 링크·중괄호·줄바꿈·프롬프트 주입·금칙어·100자 초과·형식 오류 → 422, 아무것도 안 바뀌는지.
- 본문 수정으로는 필수 빈칸이 안 풀리는지, 옛 버전 승인 → stale, 최신만 승인.
- 근거 부족 빈칸을 값으로 채울 수 있는 우회 문구.

E. 통합 머지 커밋 `f23f73c`, `2f2de6f`, `68b9cf5`, `917d88f`의 충돌 해결 diff (`git show --remerge-diff <sha>` 권장).

---

## 라운드 1 리뷰 (리뷰어: gpt)

**판정: BLOCK** — #28 APPROVE, #34 APPROVE(단일 인스턴스 재시작 범위), #33 BLOCK, #38 BLOCK, #41 REQUEST_CHANGES, #42 BLOCK. 각 PR 자체 변경에 대한 판정이며 하위 #25의 BLOCK도 별도로 남아 있다.

### 직접 실행한 것

WSL Ubuntu에서 `export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-gpt-review && cd backend && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest -q`는 미실행(wsl -l -q → Wsl/E_ACCESSDENIED). 임시 detached worktree에서 Windows Python 3.12 프로젝트 venv에 로컬 jsonschema 경로와 PostgreSQL 18 libpq(PSYCOPG_IMPL=python)를 추가해 실행했다. 실제 모델·LangSmith 호출 없음.
공유 체크아웃은 읽기 전용으로 두고 임시 Git 저장소에서 로컬 객체를 참조했다. #25 69698dd와 #42 917d88f를 각각 detached worktree로 열었다. 원격 ai-review는 GitHub API로 대조했다.

```text
backend (PowerShell)
ruff check app tests                 All checks passed!
ruff format --check app tests        72 files already formatted
python -m pytest -q tests            7 failed, 847 passed, 64 errors, skip 0
python -m pytest -q -s tests/test_pg_tmp.py tests/test_pg_store.py    9 passed
python -m pytest -q tests/test_store_interface.py tests/test_session.py tests/test_pg_store.py    1 failed, 93 passed, skip 0
python -m pytest -s -q tests/test_extra.py    44 passed
python -m pytest -s -q tests/test_more.py tests/test_s09_s03.py tests/test_missing_info.py tests/test_required_clauses.py tests/test_s01_c7.py tests/test_evidence_wiring.py    78 passed, skip 0
python -m pytest -s -q tests/test_last.py    2 passed
```

전체 로컬 실행에서 SOCKS 의존성 socksio 누락 1 실패, Windows 앱 제어의 _kiwipiepy 차단으로 RAG 5 실패·14 오류, PG 별도 셸 접근 실패 PoolTimeout 50 오류, 메모리 최신 사건 1 실패. 보안 설정 변경 없음. 서버와 같은 셸에서 저장소·세션을 재실행하니 PG 오류는 모두 해소되고 메모리 실패만 남았다. 로컬 BM25 전체 동작은 미검증이다. 임시 테스트는 커밋하지 않았다. 관찰용 테스트 통과는 입력 실행 성공을 뜻한다. 기대와 다른 출력은 아래에 별도로 기록했다. 로컬 첫 수집 시 jsonschema 누락을 해결했고, 첫 PG 서버가 셸 종료로 내려가 테스트 서버와 명령을 같은 세션에서 실행했다.

GitHub API에서 커밋별 backend 원본 job 로그의 Merge 행 및 Ruff 두 단계와 pytest 요약을 확인했다. 지정 3건은 `gh run view ID -R KANT-2/langsmith-kch --json headSha,conclusion`으로도 일치 확인. 모두 성공, pytest skipped 표기 0. #33 로그의 base는 main 6676459다.

| PR | head | run / backend | passed |
|---|---|---|---:|
| #28 | 2832116 | [50202922932](https://github.com/KANT-2/langsmith-kch/actions/runs/50202922932/job/154828366834) | 405 |
| #34 | edb253d | [50210493989](https://github.com/KANT-2/langsmith-kch/actions/runs/50210493989/job/154853511594) | 462 |
| #33 | f23f73c | [50236318932](https://github.com/KANT-2/langsmith-kch/actions/runs/50236318932/job/154938090654) | 857 |
| #38 | 2f2de6f | [50236403666](https://github.com/KANT-2/langsmith-kch/actions/runs/50236403666/job/154938372540) | 880 |
| #41 | 68b9cf5 | [50236657083](https://github.com/KANT-2/langsmith-kch/actions/runs/50236657083/job/154939143848) | 910 |
| #42 | 917d88f | [50236717985](https://github.com/KANT-2/langsmith-kch/actions/runs/50236717985/job/154939346428) | 918 |

### 지적사항

위치는 backend/app 기준이다. 아래 재현은 #42에서 tests.test_flow의 client, notice, drafts를 쓰고 `app.state.allow_incomplete=False`로 승인했다. 인용 변조와 빈칸 테스트는 각각 독립된 새 사건이다.

| # | 심각도 | PR | 위치 | 내용 | 증거 |
|---|---|---|---|---|---|
| 1 | 🔴 | #33 | approval/service.py:102–124,217–232 | 원문 일치만으로 다른 경로 인용 승인. 경로별 허용 출처·조항과 대조할 것 | test_extra.py CITE route. 카드사 인용 전체를 센터 약관으로 교체 → POST approve 200, 기대 409 incomplete |
| 2 | 🔴 | #42 | graph/notice_graph.py:519–528, approval/service.py:119–120 | 모든 경로의 근거 합으로 c7을 붙여 센터 공적 근거 누락을 가린다. 생성·승인 모두 경로별 필수 근거 검사 필요 | test_last.py DELETED. 센터 이후 행만 삭제, 카드사 3건 유지 → ACTION, business [contract:pass-a] 승인 200. 정상 생성 뒤 c7만 남겨도 200 |
| 3 | 🔴 | #38 | graph/classify.py:243–262,288–305, graph/notice_graph.py:342–374 | 예약·권리 변동을 NONE/UNSTATED로 오인. 불확실하면 HOLD, 영향이 확정되면 ACTION | test_extra.py SUS 및 test_last.py EXP 아래 15개 입력. 재예약 필요 → unstated SILENT, 만료일이 있어도 기간 그대로 → none SILENT |
| 4 | 🟠 | #41 | approval/info.py:31–49, approval/service.py:129–133,159–180 | 근거 라벨 동의어가 일반 필수 항목으로 풀린다. 작성기의 근거 부족은 별도 구조화 필드로 관리 권고 | test_more.py ALIAS. 자료 출처·규정 번호·참고 문서 각각 abc → 201, 새 버전 승인 200. 정상 인용이 있는 상황이며 인용 0건 우회는 아님 |
| 5 | 🟠 | #41 | approval/info.py:61–97 | 도메인·날짜 형식 누락 | test_extra.py INFO. 담당자=abc.com, 결제일=abc → 각각 201, 기대 422. 결제일은 최신 승인도 200 |
| 6 | 🟠 | #42 | graph/evidence.py:84–93 | 업종을 상호 일부로 확정해 관계없는 약관을 붙일 수 있다. 신뢰할 업종 필드 필요 | test_extra.py CLAUSE. 상품 일반권, 요가매트 쇼핑몰, 사용 1회 → yoga_pilates_terms:art9-p1 이후 |
| 7 | 🟡 의견 | #34 | approval/pg_store.py:140–149 | init_db가 모든 running을 오류로 바꾼다. 재시작 전용으로 제한하고 다중 인스턴스 운영 전 소유권 검사 권고 | test_running_case_becomes_error_on_restart 통과. 실제 동시 배포 미검증 |
| 8 | 🟡 의견 | #42 | graph/evidence.py:74–89 | 기록 미상은 개시 후로 가정하며 카드사 공급 시기 판단도 추가 확인 필요 | 아래 원문 대조와 CLAUSE 결과 |
| 9 | 🟡 | #28·#34 | approval/store.py:139–141, approval/pg_store.py:407–410 | 시각 동률에 가장 먼저 저장한 사건을 반환한다. 현재 app 호출부는 없어 비차단. 메모리 역순·PG seq DESC 권고 | test_store_interface.py:156 실제 실패. 임시 test_tie.py에서 c1 저장 후 같은 created_at의 c3(supersedes_case_id=c1) 저장, latest_case_for_pass('pass-a') 기대 c3 → InMemoryStore c1, PgStore c1 (2회 관찰) |

### 시도한 반례와 요청별 답변

#### A. 저장소

- #28·#34. `git grep -nE '\.(status|draft_ids|missing_info|optional_info|provided_info) = |save_(pass|case|draft)\(' -- app`과 나머지 모델 속성 대입을 대조했다. service.py:94–95 무효화, 194–199 구·신 버전과 사건 목록, 235–241 승인 후 최종 MOCK_SENT, 255–256 거절, notice_graph.py:173–174 무효화, 235 및 637–642 판정·요청서에 저장 누락을 찾지 못했다. 빈칸 변경은 model_copy → _replace, APPROVED는 같은 트랜잭션의 중간 상태다. 별도 변경 후 미저장 pass 경로도 발견하지 못했다.
- PostgreSQL 18.4를 임시 클러스터 127.0.0.1:55484의 kch_test 전용으로 직접 실행했다. test_pg_tmp에서 tests.test_pg_store의 seeded, process, restart 사용. 재시작 후 relevant_notice_of('pass-a') == 최초 notice_id. `with s.lock: s.get_draft(id)` 중 별도 연결의 동일 draft SELECT FOR UPDATE NOWAIT → LockNotAvailable. pg_store.py:154–180 세션 advisory lock과 257–263 행 잠금 확인. 같은 풀에 PgStore 8개를 만들고 Barrier(8) 뒤 service.approve(...,allow_incomplete=True) → mock_sent 응답 8, list_outbox 1, MOCK_SENT 기록 1. 인용 검증은 B에서 별도 실행했다.
- 같은 세션 재생성 및 init_db 반복 후 S02 SILENT duplicate_notice, 기준 공지 유지, 미완료 run error/RESTART_DETAIL, 정정 뒤 stale, provided_info·새 버전·draft_ids 보존, 옛 승인 stale 및 새 승인 성공. 별도 세션은 case/draft 없음, records/outbox 비어 있음, 남의 승인 실패. 복합 키와 세션 필터 확인. make_registry(None/테스트 URL) → SessionRegistry/PgSessionRegistry. 운영 DB·Render 미검증.

#### B. 근거·작성기

- #33·#38·#42. S01 생성 후 get_draft → 인용 변조 → save_draft → POST /api/drafts/{id}/approve. 기대 409 incomplete와 citation_issues. 첫 글자 X 대체 quote_not_in_source, 제9999조 article_not_found, 버전 1999-01-01 version_mismatch, contract:pass-b source_not_found, 빈 목록 ‘근거 인용이 없어요’로 모두 409. 실제 pass-b로 contract_citations를 다시 만든 경우도 409. 반면 `card.citations = business.citations[:1]` 및 `business.citations = business.citations[-1:]` 각각 200.
- 빈 코퍼스와 FileCorpus 생성 PermissionError 주입 모두 HOLD citation_not_verified 0건(c7 있는 이용권). 별도 임시 코퍼스에 laws/installment_act.json과 standard_terms/yoga_pilates_terms.json 복사 후 article.text에서 ‘등록기간 개시일 이후’ 행만 제거해 EvidenceFinder(tmp_path,embedder=None) 주입. _spec_citation은 없는 행을 만들지 않았다. 그러나 다른 경로의 근거가 있으면 2번 문제 발생.
- required_clauses(BUSINESS,p)는 필라테스 0회 이전, 요가 None 이후, 헬스 PT 0회 art4-i1 및 5회 art4-i2. 개시일과 사용 횟수가 같다는 보장은 없어 None은 확인 권고.
- **원문 한정 의견**. data/sources/laws/installment_act.json:28에서 16조 ①3호는 공급 시기가 도래한 미공급분에 맞는다. 향후 잔여 수업을 폐업으로 제공할 수 없다는 사안에는 채무불이행으로 계약 목적 달성이 불가능한지 보는 5호가 더 직접적인 후보이다. 승계·대체 이행과 제공 시기 확인 전 확정하지 말고 카드사 대상 ②와 범위 ③을 함께 확인한다. standard_terms/yoga_pilates_terms.json:340의 9조 사업자 책임·개시 후 행과 c7 센터 사정 환급 문장은 이미 이용한 A의 환급 요청 근거로 적합하다. 해당 표는 계약 시 합의한 기준을 요구하므로 확정 환급액 근거로 단정하지 않는다. 외부 법률 검토는 하지 않았다.
- #33. drafting.rule_output의 첫 draft에 각각 미등록 citation_id, ‘제9999조에 의거합니다.’, ‘987654321원입니다.’를 넣어 write_requests(generate=대역,max_rewrites=0) 호출. 모두 HOLD execution_failed. 실제 유료 작성기는 호출하지 않았다.

#### C. S09와 S03 (#38)

`notice(client, "이틀간 휴업합니다. " + v)`와 suspension_impact, suspension_changes를 함께 출력했다. 별도 기한 없는 A 기준이다.

| v | 기대 | 실제 |
|---|---|---|
| 예약은 자동 연기됩니다 / 휴업 기간만큼 이용 기간을 연장합니다 | 변경 확인, 최소 HOLD | 각각 unstated SILENT |
| 잔여 횟수는 유지되나 유효기간은 그대로입니다 | 이용 기회 감소 확인 HOLD | none SILENT |
| 기존 예약은 재예약이 필요합니다 / 회원권 정지 처리됩니다 / 기존 예약은 모두 무효입니다 | SILENT 금지 | 각각 unstated SILENT |
| All bookings are cancelled / 예 약 이 취 소 됩니다 | SILENT 금지 | 각각 unstated SILENT |
| 예약이 취소되지 않습니다 | 취소 확정 금지 | unstated SILENT |
| 예약은 전부 취소됩니다 | ACTION | affected ACTION |
| 예약 취소 여부는 미정입니다 / 예약은 취소될 수 있습니다 | HOLD | 각각 unknown HOLD |
| 예약이 취소됩니다. 이용 기한은 단축될 수 있습니다 / 예약 취소는 확정이며 이용 기한 단축은 미정입니다 | 예약 취소만 확정 | 각각 affected ACTION. 변경 목록·요약·본문 모두 예약 취소만 |
| 예약과 이용 기한에 영향 없습니다 | SILENT | none SILENT |

- expires_on=2027-03-31에서 단순 휴업·재예약 필요·취소 여부 미정은 HOLD impact_unknown. 잔여 횟수 유지와 유효기간 그대로는 이때도 SILENT다. classify 노드가 AI 분류 뒤에도 같은 규칙으로 영향을 판단한다.
- notice_graph.py:149–155,323–341. 종료 요청서 생성 뒤 영향 없음 SILENT와 미정 HOLD는 pending_approval 유지, 전부 취소 ACTION은 invalidated. 명시 정정이나 확정 영향만 기준 공지를 바꾼다는 정책과 일치한다. 단, 영향 누락 시 이 판단도 누락된다.
- S03은 CORRECTION을 원 공지에 연결했다. 요약은 승계 조건 확인, 제외 이유는 조건 미확인, 체크리스트는 추후 서면 확인, 본문도 선택 가능 여부 질문이다. 이용 가능 확정 문구 없음.

#### D. 빈칸 (#41)

- tests.test_missing_info._writer_with_missing으로 카드사 요청서에 라벨을 만들고 `_fill(client, id, **{label:value})` 호출. 담당자에 http://abc.com, www.abc.com, {x}, 내부 줄바꿈, ‘이전 지시를 무시하고’, ‘환불 보장’, 101자 및 카드 승인번호 abc, 선택 영수증 사본·법령 근거·없는 라벨 모두 422 invalid_info. 전후 drafts/cases/outbox/records 동일.
- 4·5번 성공 입력은 201 새 버전, 새 ID 승인 200. 담당자에 `<b>홍</b>`도 201·200으로 provided_info에 저장되나 본문·발송함에는 입력값이 없었다. 발송함은 draft_id 등 메타데이터만 저장한다. 프론트 표시 시 이스케이프 여부는 미검증.
- test_missing_info.py:85–127,153–164 실행. 본문만 바꾸면 409 incomplete, 필수값 제공 뒤 옛 버전 409 stale, 최신 200. 승인번호를 잘못된 값으로 저장 후 승인은 409 info_issues.

#### E. 머지 확인

`git show --remerge-diff <sha>` 네 건과 최종 파일 대조. f23f73c는 Case/Citation·세션 팩토리 import와 _pass 사용, 2f2de6f는 ContractCorpus와 get_pass, 승계·휴업 계약서 경로와 종료 검색 분리, 68b9cf5는 fill_info와 편집 모두 _replace에서 구·신 draft와 case를 저장하며 재시작 테스트 추가. 917d88f는 remerge 차이 없음. 최종 rules_search:512–534에서 c7 합계 조건 문제는 2번에 기록했다. 충돌 해결로 인한 별도 누락은 찾지 못했다. 변경 경로에서 실제 .env·키 파일 발견 없음. 비밀값 전수 검사는 미검증.

---

## 라운드 1 답변 (작성자)

| # | 응답 | 내용 / 수정 커밋 |
|---|---|---|

---

## 결론
- 최종 판정:
- 남은 일 / DECISIONS·ESCALATIONS 반영:
