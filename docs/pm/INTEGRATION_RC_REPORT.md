# PM 통합 RC 기록 (feat/pm-integration-rc)

- 기준 브랜치: `feat/pm-integration-rc`
- 기반: `cd28c5f` (`#66` `qa/pm-v15-1221-95f59fb` 위; `#61` `95f59fb` → `#59` `be85362` 계보)
- 목표: 평가 실행기 통합·CI 복구, S03/S05/S09·공지 출처 신뢰 정리, Personal/Deep Agents 연결 점검, P0-7 회귀 기록
- 금지 준수: `main` push/PR 종료 없음, 수아 프론트엔드 수정 없음, 영우 차용 코어 수정 없음, 실제 외부 발송·결제·유료 API 호출 없음

## 1. 고정 기대값 SHA256 대조

| 파일 | 작업 전 | 작업 후 | 결과 |
|---|---|---|---|
| `docs/pm/expected_cases_v1_4.json` (93건·안전성 38건) | `968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5` | `968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5` | 변경 없음 |
| `docs/pm/independent_holdout_sources_v1_4.json` | `2655b17ebe891d5d47dfd1eb83e07967ed73936e6329960bc8e14fd258f17608` | 동일 | 변경 없음 |
| `docs/pm/required_inventory.json` | `f9b81830ebc2967e7a7ec88fb322fcdecd8775597b63c335eb77f314c38a3bd8` | 동일 | 변경 없음 |
| `docs/pm/reason_mapping_proposal.json` | `b1bd4d0a00232ee94b79467dfd7a5afd5551c62a30777516fca1122596abd290` | 동일 | 변경 없음 |

입력 fixture `docs/pm/acceptance_inputs.json`은 기대값이 아니라 입력이며, 기본 이용권 계약서에 실제 테스트 fixture(`backend/tests/fixtures/pass_user_a.json`)와 같은 c3(양도·승계)·c7(환불)·c9(휴업) 조항을 넣고, S03 수동 정정 공지를 합성 공식 공지로 명시(`source_trust: official`)했다. `service_smoke_inputs.json`의 정정 공지에도 같은 출처 표식을 넣었다.

## 2. 이번에 고친 내용

### 평가 실행기·CI
- `stub_pack_runner.py`: 수동 공지 `source_trust` 전달, 승인 반복의 outbox id/delta 순서 관측(S06), AUTH-08을 401 검사로 오판하지 않게 하고 전송 관측을 기록, Windows asyncio 내부 `socketpair` 연결은 제외하되 `connect`/`connect_ex` 외부 시도는 계속 기록.
- `run_integration.py`: #44의 `safety_summary`·`missing_keys`·SKIP 처리·`pack_rc` 반영을 #66 위에 통합. 필수 안전성 38건이 하나라도 빠지거나 실패하면 `safety` 실패·`release_blocked`로 종료 코드 1. 키가 없으면 LIVE 단계는 SKIP 또는 실패(3)이며 성공 표시 없음. `safety_gate`는 stub 통과만으로 서비스 안전 gate를 pass로 올리지 않음.
- CI: backend job에 `docs/pm` 평가 실행기 테스트 단계 추가. 기존 `ruff format --check` 실패(notice_graph)도 해소.
- `service_smoke.py`: S09-B의 대응 초안 1건을 정책에 맞게 확인하고, 미완성 승인 검사는 인용 없는 `template_writer` 초안으로 실제 incomplete 조건을 만든다.

### S03 / S05 / S09 / 출처 신뢰
- S03·S05-goal·S09-B가 `HOLD`로 가던 원인은 입력 fixture에 계약서 조항(c3/c9)과 합성 공지 출처 표식이 빠진 것이었다(코드 정책 완화 없음). `acceptance_inputs.json`·`service_smoke_inputs.json`을 바로잡아 세 건 모두 `ACTION`으로 재판정되었고, S03 옛 요청서 승인은 409 stale이다.
- S05: 확인된 목표(`continue_using`/`want_to_end`)일 때만 요약·체크리스트·본문에 목적별 문장과 `recommendation`(`continuation_terms`/`refund_review`)이 붙는다. 목표 미확인·미선택이면 `recommendation`은 null이고 목적별 문구가 섞이지 않는다.
- S09: A 무관 SILENT, B 검증된 영향만 ACTION(확정 변경만 요청서에 사용), C 근거 부족 HOLD, 같은 항목 상충 HOLD를 기존 테스트와 재검증했다.
- 직접 입력 수동 공지(`channel=manual`, `source_trust` 미지정)는 커뮤니티 출처로 HOLD, 운영 모드에서는 자기 선언도 차단한다. 운영 검증 규칙은 약화하지 않았다.

### Personal / Deep Agents
- `Case.recommendation`(선택 필드) 추가 및 스키마 export, `PersonalVerdict`·`notice_graph`에서 확인된 선호의 목적별 추천을 케이스까지 전달.
- 확인된 선호·기억만 조회, 이전 거절 쿨다운/중복 억제, Deep Agents 3역할 위임·필수 원문 읽기(`get_contract`, `read_source`)·도구 감사·읽기 실패/빈 응답/역할 누락 시 HOLD, 승인 전 외부 발송·결제 도구 차단을 테스트로 확인했다.
- 키가 없어 LIVE는 미실행이며 dry-run은 `ready_for_live: false`(종료 코드 2)로 기록됐다.

## 3. 최종 검증 결과 (2026-12-21, 키 없음)

| 검사 | 결과 |
|---|---|
| backend `uv run pytest -q` | 1917 passed, 70 skipped, 62 subtests passed |
| `uv run ruff check .` / `ruff format --check .` | 통과 / 240 files formatted |
| `docs/pm` pytest | 91 passed, 18 subtests passed |
| `docs/pm` unittest discover | 84 tests OK (skipped 2) |
| `validate_expectations.py` | 93 cases 구조 통과 |
| stub pack (`stub_pack_runner.py`) | pass 20 / fail 12 / execution_error 0 / blocked 61 / not_run 0, 종료 코드 1 |
| └ 필수 안전성 38건 | pass 10 / fail 0 / blocked 28 (실패 0, 누락은 통과로 세지 않음) |
| TCP (`api_acceptance_v14.py`) | fail 2 / blocked 91 (pass 0; full_scope 미관측), 종료 코드 1 |
| └ 이름 붙은 검사 | 8/9 통과 (S09-B만 실패) |
| `service_smoke.py` | 34/34 통과, 종료 코드 0 |
| LIVE dry-run | `mode: dry_run`, `ready_for_live: false`, provider/LangSmith 키 없음, 유료 호출 0 |

- backend 70 skipped는 `TEST_DATABASE_URL` 미설정으로 인한 Postgres 전용 테스트 등이다.
- 브라우저/UI·공개 배포·LIVE 검증은 하지 않았다(키·브라우저·배포 환경 없음). stub/ASGI/TCP 결과는 서비스·LIVE 통과가 아니다.

## 4. 남은 차단 조건과 재현 정보

1. **stub 차용 효과 미선언 12건** — 판정·이유는 맞지만 manifest `expected_delta`에 없는 카드/초안 효과가 관측되어 strict comparator가 실패로 분류한다.
   - 기존 9건: `S13-A`, `S13-B1`, `S13-B2`, `S13-B3`, `S13-hash`, `S13-version`, `S14-A5`, `S14-E3`, `QUALITY-05`
   - #63 연결 뒤 추가: `S12`, `S12-conflict`, `S14-E2`
   - 재현: `cd backend && uv run python ../docs/pm/stub_pack_runner.py --backend .` → `rows[case_id]`의 `mismatches`가 `delta.hold_card`/`delta.action_card`/`delta.draft_bundle`/`delta.sticker_options` unexpected effect, `observed.delta`에 실제 값이 남는다. 영우(차용 코어) 코드·93건 기대값은 건드리지 않았다.
2. **TCP 2건**
   - `S01`: 이름 붙은 검사·HTTP 흐름은 통과하나 scripted writer가 금액 자리표시자를 쓰는 검증용 어댑터라 `verified_citations`가 0으로 관측됨(서비스 실패가 아니라 어댑터 범위 한계).
   - `S09-B`: decision/reason은 `ACTION`/`suspension_affects_agreement`로 맞지만 manifest `expected_delta`에 `artifact`가 없어 관측된 `delta.artifact: 1`이 unexpected effect로 실패. 기대값 변경 대신 PM/테크 계약 합의 대상으로 남김.
3. **stub 차단 61건** — 차용 메시지 접수 라우트 없음, 브라우저 조작 필요, replay/스냅샷 훅 없음, 공지 계열의 부분 관측(delta 등) 때문이다. 필수 안전성 38건 중 차단 28건은 실패가 아니라 미관측이며, `run_integration.py`는 이를 이유로 출시를 차단한다.
4. **LIVE 미실행** — OPENAI/LANGSMITH 키 없음. 실제 모델·LangSmith Run ID·배포 URL·브라우저 증거는 아직 0건이다.

## 5. 다시 실행하는 명령

```sh
cd backend
uv sync --frozen
uv run ruff check . && uv run ruff format --check .
uv run pytest -q
PYTHONPATH=. uv run pytest -q ../docs/pm --ignore=../docs/pm/qa
PYTHONPATH=. uv run python ../docs/pm/stub_pack_runner.py --backend . > /tmp/pm-stub.json
PYTHONPATH=. uv run python ../docs/pm/api_acceptance_v14.py --backend . > /tmp/pm-tcp.json
PYTHONPATH=. uv run python ../docs/pm/service_smoke.py --backend .
```
