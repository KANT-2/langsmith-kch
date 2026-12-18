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

## 라운드 1 리뷰 (리뷰어)

**판정:** 

### 직접 실행한 것
```
```

### 시도한 반례

### 지적사항
| # | 심각도 | PR | 위치 | 내용 | 증거 |
|---|---|---|---|---|---|

### 좋았던 점 (선택, 짧게)

---

## 라운드 1 답변 (작성자)

| # | 응답 | 내용 / 수정 커밋 |
|---|---|---|

---

## 결론
- 최종 판정:
- 남은 일 / DECISIONS·ESCALATIONS 반영:
