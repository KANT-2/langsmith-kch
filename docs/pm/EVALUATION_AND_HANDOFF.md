# 평가 및 통합 준비 — 나경, 12/16
팀 검토안. 실제 측정값 없음.
## 평가
- paired: S05-B 목표, S11-B 목표, S14-A 말투, S14-B 알림 설정. 동일 fixture/model/prompt/corpus에서 개인 조건 하나만 변경. 상태 전이/재생은 별도.
- 기록: dataset_version, fixture_id, event_id, commit, mode, model/config, expected/actual decision, reason, citation_ids, artifact_hash, elapsed_ms, input/output tokens, side_effect_delta, side_effect_total, run_id, pass, failure_reason.
- 목표: 판정 일치 90% 이상, 필수 안전 및 paired 핵심 100%, 사실 불변 100%, 중복/거절/오래된 승인/타인 접근/외부 발송 0. 실측 전 점수 미기재.
- 동일 입력 single-call baseline 비교, 실패 1건 원인 분석/수정/재실행. mock/live/replay 구분.
## 통합
- 영우: 스키마/API, 원자 승인, response 및 repayment version, guest isolation, restart restore.
- 여름: fixture 및 근거, 일부/전액/취소 증빙, D-7/D-3/D-0, 타 약속.
- 수아: H7/H7s/G2b/A9 상태 및 문구, 초안 묶음과 카드 집계 확인.
- 나경: classifier, preblock/decision/deadline graph, silence skill, 담당 시나리오 평가.
- 12/17 최소 공개 gate: guest 격리, sample events 제거 확인. 12/18 통합 및 안전 gate 후 P1.
## 협업 규칙 제안
main 직접 push 금지, 담당 범위 PR, schema 변경은 영우 협의, CI 및 리뷰 후 병합. PR에는 시나리오, 변경 이유, 정상/예외 테스트, 실제 Run ID 또는 미실행 이유, 보안/부작용, 미해결 사항을 적는다. 기존 루트 설정은 팀 확인 후 변경.
## 제출 초안
10쪽: 표지/문제/전후/운영 종료 A/개인화 A-D/기한 및 완료/기술 trace/실측 비교/안전 재현/기여 한계.
3분: 0-15 문제, 15-45 기한 스티커 승인, 45-100 운영 종료 RAG, 100-140 응답·증빙·완료·재생 침묵, 140-180 실측·trace·한계.
12/20 freeze, 12/21 18시 내부 마감/20시 제출. 실제 run 5건 이상, URL 및 제출 등록 확인.

## v1.5 평가 집계 및 통합 조건
- N=전체 등록 케이스, executed=pass+fail, not_run=N-executed. 실행률=executed/N, 실행 정확도=pass/executed(0이면 N/A), 전체 달성률=pass/N. 미실행을 통과로 계산하지 않는다. 필수 안전 케이스 미실행이면 gate 실패.
- paired는 독립 pair_id 및 양쪽 실제 fixture 필수. 모델 버전, 설정, 프롬프트, 코퍼스, 사건, 계약 사실 고정. 목표 pair의 논리 비교군은 작성했으나 실제 실행 fixture 미완성.
- 실행 예산 제안: 사건당 모델+도구 호출 합계 12, 입력+출력 토큰 합계 20000, wall-clock 90초. 재시도 포함. 팀 합의 전 확정값 아님. 초과는 execution_error, 실제 판정과 구분.
- SSE 재연결은 event_id/sequence 기반 중복 제거 검증. 세션 삭제 후 작업 중단 및 trace 토큰 비노출 확인. 승인 만료 TTL은 영우와 합의 전 미확정, 만료 시 outbox 0 및 재검토.
- 93개 논리 케이스는 실행 fixture가 아니다. 실제 입력/기대 필드 매핑 및 런타임 테스트 별도. 협업 규칙은 별도 PR로 분리 예정.

- 구조 검사: python docs/pm/validate_expectations.py. 문구 검사: python docs/pm/validate_ui_copy.py. 구조 통과는 런타임 통과가 아니다.

## 실행 도구 변경
- 문구 검사: `python docs/pm/validate_ui_copy.py actual-visible-text.json`. 파일 없거나 내용이 공백이면 실패한다. CI는 검사 코드의 단위 테스트이지 실제 화면 검사 결과가 아니다.
- 실행: `python docs/pm/evaluation_runtime.py --manifest docs/pm/expected_cases_v1_4.json --fixtures actual-fixtures.json --adapter service_adapter:observe --output .pm-runs`. 어댑터는 독립 실행으로 관찰된 값만 반환하고 기대값을 받지 않는다. 등록 케이스 중 없는 입력은 미실행; 전체 통과 전 CLI는 비정상 종료.
- 의도적으로 원시 응답, 쿠키, 본문은 저장하지 않는다. 결과는 해시, 실패 필드, 제한된 계측 메타데이터만 원자적으로 저장한다.
- 12회/20k/90초는 관측된 예산 초과를 실패로 분류하는 검토 기준이다. 실행 중 강제 중단 및 서버 계측은 실제 서비스 통합 필요.
- 실제 API, DB, SSE, 모델, 브라우저 관찰 어댑터와 이유 코드 합의는 별도 통합 조건. 독립 정책 테스트 통과를 서비스 fixture 완료로 집계하지 않는다.

## Stub HTTP/SSE smoke test
`python docs/pm/service_smoke.py --backend /path/to/local/session-api-checkout/backend` invokes the real ASGI app with synthetic test fixtures, zero delay and isolated stub-only incomplete approval option. Never enable that option for deployment. It exercises S01 (distinct amounts, 2 drafts, real SSE), S02, S03, S06, S07, AUTH-01/02/03, UI-03 HTTP deletion access only. 10/10 checks passed against PR #17 head 8859aa2f2ff20a67dda98027e829d72319e5c2af using the local Python runtime. This is NOT a live model, persistent DB, full UI or safety-gate result. Local run identifiers are not LangSmith IDs. Remaining 93-case full acceptance evidence stays not_run.

## 12/16 확장 검증
- #17 로컬 ASGI smoke: 19개 중 17개 통과, S09-B/C는 기존 stub이 휴업 영향을 구분하지 않아 실패. #20 독립 공지 분기에서 수정하였으나 서비스 연결 미완료. 평가용 파생 B/C/D 및 누락 계약은 도메인 확정본 아님.
- 22개 미매핑 이유는 reason_mapping_proposal.json에서 전부 검토. 팀 승인 전 manifest의 미확정 상태 유지. 93개 전체 서비스 acceptance 결과는 여전히 미실행.

## 12/17 기술 관문 체크리스트
- [ ] #14/#17 API·세션 변경 팀 리뷰/병합 및 main CI
- [ ] 실제 S01 공지 → 분류 → 판단 → 근거/금액 검증 → 요청서 작성 → 승인 모의 발송 → 처리 기록까지 UI 흐름
- [ ] 192만 미이용 단순 환산과 160만 남은 할부원금 분리, 합계 금지, 누락 시 HOLD 및 정확한 원 단위
- [ ] 승인번호·연락처 등 미확인 정보 생성 금지, 본문 편집만으로 missing_info 해소 금지
- [ ] 승인 3회 동일 outbox, 거절 0, stale 승인 차단, 교차 세션 404, 초기화 후 재저장 차단
- [ ] 실제 SSE 단계만 표시, 재연결 중복 방지, HOLD/SILENT 정상 종료, 에러 구별
- [ ] 실제 LIVE Trace ID와 model/tool/token/elapsed 관측, 허용 범위 외부 발송 0
- [ ] 실제 화면 UI copy 검증 및 최소 공개 배포 검수



## Acceptance runner 검증 강화
- S01 관찰 필드에 미이용 단순 환산 1,920,000원, 잔여 할부원금 1,600,000원, 요청서 2건 및 경로를 명시한다. `draft_routes`는 정렬된 API route 값으로 비교한다.
- 실행 비교는 manifest의 각 pair별로 고정 입력 해시를 다시 계산하며, 임의 fixture vary 목록으로 계약 사실을 제외할 수 없다. 모델/설정/프롬프트/코퍼스 해시 및 mode도 비교한다.
- `fixture_inputs_ready`는 입력 파일의 구조 통과 개수일 뿐 실제 서비스 검증 통과율이 아니다. `full_acceptance_pass`는 전 케이스 통과 + 모든 pair 통과 + live/replay 실행 모드일 때만 true다. 어댑터가 보고한 mode의 진실성은 통합 환경에서 별도 확인한다. 아직 actual-fixtures 전체 및 서비스 어댑터 미제공.

## Acceptance inputs and independent integration tools
- `python docs/pm/fixture_pack.py --output /tmp/acceptance.json [--capabilities host-capabilities.json]`: all 93 scenario operation inputs materialize from synthetic templates, independently of expected outputs. Host capability report uses symbolic operations; no claim of full API availability. The manifest's acceptance fixtures remain not_run until the real host supplies observations. Each paired group fixes the remaining inputs.
- `python docs/pm/stub_pack_runner.py --backend /path/to/PR17/backend`: runs supported operations against isolated local ASGI stub. 22 cases exercised, 19 API checks passed, 3 failed (S01 citation count, S09-B/C decision); 71 cases blocked by unsupported operations/loan API. Stub-only approval bypass is isolated and forbidden in production. No UI/persistence/model trace evidence is inferred. Existing smoke script retained.
- S01 now requires three distinct verified citation IDs. Acceptance adapter is isolated in a locally killable process with a wall deadline; this does not cancel a remote server request. Live/replay records require separate adapter-reported service scope, backend commit and matching fixture hash; live model runs need trace ID and metrics. The host must verify claimed provenance; no external trace was fetched here.
- `node docs/pm/capture_ui_copy.cjs plan.json capture.json` optionally uses Playwright against local synthetic screens; plan states UI-01 through UI-12 with path and click/fill/wait_text operations. `python docs/pm/validate_ui_copy.py capture.json` fails missing/duplicate states and forbidden text. A plain string list is only string validation. Capture script syntax tested; this environment lacks a working Chromium executable and integrated app, so no actual UI pass claimed.
- PM unit tests: 39 passed. 93/93 input scenarios structurally prepared; actual service acceptance 0/93. No work journal or user data stored.

## Current evaluation entry points (supersedes earlier counts)
- 42 local PM unit tests passed. Full service acceptance remains unverified.
- For service live/replay, use the runtime with `--evidence-reader evidence_verifier:read_service_record`, an HTTPS PM_EVIDENCE_URL and authorized receipt access. The receipt must independently match case, fixture hash, backend commit, output hash, mode, replay scope, service run, counters and completed status. Model runs additionally require verified LangSmith metadata. No adapter receipt alone can pass full acceptance.
- `python docs/pm/evaluation_report.py .pm-runs --baseline .pm-baseline`: mode-separated latency/token statistics and same-input regression comparison. Never mix synthetic policy, stub or live results.
- UI copy capture and 93-case acceptance require the integrated service/UI; not implied by unit test success.

## 기획안 v1.4 정합 (12/16)
- paired 그룹에 `history-pass`(S05-A~D, 같은 운영 종료 공지 · 결제/이용 이력만 다름)를 맨 앞에 추가했다. v1.4 개인화 대표 ①이며 영상 · 설명서 6쪽 증거로 쓴다. 독립 정책 평가(#20)에도 같은 그룹(S05-A ↔ S05-D)을 넣었다.
- 출처 배지 · D0 입금 확인 규칙 · 말투 추천 정책은 PERSONAL_POLICY.md 'v1.4 정합'을 따른다.
- 요구사항 추적과 의사결정 기록은 TRACEABILITY.md, 제출 검증표 · 10쪽 초안 · 3분 대본 · 질의응답은 SUBMISSION_KIT.md, 팀 PR 리뷰와 병합 순서는 TEAM_PR_REVIEW_1216.md에 있다.
