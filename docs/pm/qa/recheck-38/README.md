# 떼돈 v1.4 · #38 최신 임시 통합과 릴리스 관문 재검증

**판정: 릴리스 차단.** 테스트 초록과 출시 요구 충족을 구분한다. S16/S17은 제외했다. 팀원 브랜치, main, 외부 발송, 유료 모델/Render는 변경·실행하지 않았다.

## 고정 참조

- main `6676459`; #15/#23 `5d8bdb2`(#23은 #15로 병합); #25 `69698dd`; #29 `e735e1c`; #30 `503313e`; #32 `15509eb`는 #33 `fc59ff0`에 포함되며 #38 `59819e4`가 그 위에 있다.
- #31 `cf8592e` + #35 `e99b232`(정상/반례 fixture 및 평가일 분리), #22 `8d260b7`(main 대비 UI delta), #21 `037703e`(문서만), #18 `e78a8dd`. #37 `8bdc60f`는 참고만 했다.
- 메모리 API 기준 `debcf47af8ad5174e8108980361db2436a9fcbc7`; #20 P04–P06 반영 후 임시 HEAD `15f7a69b78c8e87734b5f9bec2dfcbca6c890252`. 해당 #20 차이는 Personal 모듈뿐이고 아래 localhost 수치의 notice/writer 코드와 동일하다. #28 `2832116`, #34 `edb253d`는 별도 PostgreSQL 후보. #28/34를 #38에 단순 병합하면 `approval/service.py`, `graph/notice_graph.py`, `main.py`가 충돌한다.
- GitHub CI: 당시 #18(e78a8dd) 3/3 green, #20 이전 head green, #21/#33/#34/#38 green. **#35 backend CI 실패**: `tests/test_data_fixtures.py:103` Ruff E501 109>100. 맞춤 읽기 전용 pytest에서 #35 데이터 테스트 37개는 통과했다. 팀 브랜치는 수정하지 않았다.

## A. 나경 범위 구현

[#20 `a98bc53`](https://github.com/KANT-2/langsmith-kch/commit/a98bc53840ba29bc2e9f733af4f61ae354810666): 이전 임시 패치의 P04–P06 중 Personal 코드와 검증만 담당 브랜치에 반영했다.
- `personal_policy.evaluate`: D0 입금 미확인 전에 동일 약속·기한·버전의 거절·응답·기존 발송 확인. 단순 말투 변경은 재알림을 열지 않는다. 확인이 필요한 입금은 연체 확정/발송이 아니라 HOLD. 완료된 상환과 충돌하는 검증된 새 증빙만 재검토로 되돌린다.
- `personal_contract.deadline_facts`: 확인된 기본 말투는 `is True`일 때만 반영. 양측 상환 확인 조건은 그대로.
- 별도 `tests/test_personal_policy_p04_p06.py`. 소유 브랜치 로컬 **794 passed + 62 subtests**. 현재 전체 메모리 통합 **1,455 passed + 62 subtests**. 이 숫자는 서비스 93과 다르다.
- 분리된 #20에는 역할·소유권 확인, 근거 화이트리스트, 예산, 구조화 출력 실패 HOLD, 이전 결정/기한·상환 로직이 있다. 하지만 최신 호스트에는 `draft_gate`, `decide_notice`, `personal_node` 및 `evaluate_repayment_snapshot` 호출이 없다. #38 자체 작성기/RAG 호스트 경로를 #20 연결로 집계하지 않는다. 차용 런타임 API, 주기 스케줄러, 사용자별 다른 실제 호스트 결과 및 이전 결정의 영속성 검증은 대기.

## B. 62건과 93/38

- [기존 62건 ID 대조](legacy-rerun.csv): 정확히 **61건 복구**, **1건 기존 기대 불일치**, 외부 차단 0(테스트 ID 기준). 신규 수집에서는 마지막 1건이 예전 ACTION 그룹에서 제거되어 새 HOLD 그룹으로 옮겨갔다. 원래 테스트 assertion을 그대로 따로 실행하니 `test_graph.py::test_r010b_closure_wordings_are_action`의 `assert not classify.negated(body)`에서 실패. 입력 “종료 예정이며 환불 계획은 없습니다”는 종료 대상 불명이라 #25 최신은 HOLD. 93개 기본 기대값 수정 없음.
- [네이티브 93 분류표](tdfinal-native93.json): 통과 **0**, 실패 **1**, 차단 **8**, 미실행 **84**(기존 표기에서는 8+84=92 차단); [필수 안전성](tdfinal-native93.json) **0 통과 / 0 실패 / 5 차단 / 33 미실행**. 동작을 전혀 실행하지 못한 ID와 일부만 관측한 ID는 JSON의 `reason,unobserved,full_scope`에 분리했다. S09-B는 원본 manifest 산출물 0과 PM의 최신 좁은 요청서 1이 충돌해서 원본 그대로 실패. 각 결과의 PASS를 기존 기준보다 낮추지 않는다.
- [스크립트 작성기 비교](tdfinal-scripted.json): 93 **0 / 2 / 91**, 안전 38 **0 / 0 / 38**. S01-V06 의도적 오류는 따로 실제 TCP 경로에서 **HOLD execution_failed, 초안·모의 발송 0**. 백테스트/목업 통과로 출시 승인하지 않는다.

## C. 실제 HTTP/API 증빙

- [네이티브 정상·경계](td38-native.json): S01 192만원·160만원 분리, 초안 2, 모의 발송 증가 0. 문서/조항 값이 응답에 있어도 S01 환급 본문에 계약 c7이 연결되지 않았고, 출처의 의미/대상 검증 및 최소 근거 조건을 모두 증명하지 않았다. 세션 격리 401/404, 수정 201, 거절 및 승인 200, 승인 후 모의 기록 1은 별도 실제 smoke로 확인했다.
- **S03**: 승계 확인서 1(c3), 예전 초안 승인 409 stale 2건, 새 초안 승인 재시도에도 모의 발송 1. “같은 조건인지” 문의하고 확정하지 않는다. [동일 정정 재생](td38-edge.json)은 SILENT·새 초안 0. 이전 #18의 '검증된 정정이 원래 공지보다 먼저 처리됨' 경쟁 조건 및 신뢰된 정정 source 계약까지 #38에 연결했다고 주장하지 않는다.
- **S09**: 표준 A SILENT, B ACTION(횟수 유지 문의 1, c9, 환급·카드사 요청 없음), C HOLD. [7개 반례](td38-edge.json)에서 4건 실패: 예약만 취소/기한만 단축/횟수만 차감인 입력 3종에 예약 취소와 기한 단축을 동시에 써 버린다. 상충 공지도 ACTION. 가능성만 HOLD, 명시 영향 없음 SILENT, c9 누락 HOLD 확인. 원래 제출 화면의 텍스트만 읽는 루트라 실제 검증된 예약/계약 영향에 대한 통과 아님.
- [Playwright](tdfinal-ui.json): 실제 keyless API, #22 UI, S09-B 승인 모달 8회 Tab 포커스 갇힘, 승인 200·모의 발송 1. 320·390·1440px 수평 오버플로 없음, main/h1, 기록 탭 ArrowRight/Home/End 및 ARIA 확인. S09 반례 및 Render/Vercel 결과를 대신하지 않는다.

## D. PostgreSQL과 팀원 인계 · 발송하지 않음

실제 격리 PostgreSQL 16.2: #34 원본 **462 passed**. #38과 합친 로컬 후보 `1acdc113c5a146669e9efdb67c9851a28c455a9f`는 저장소·세션 **93건**, [근거 필수 HTTP c3/c9](test_pg_contract_approval_integration.py) **2건 통과**. 이미 존재하는 초안과 공지 중복 장부가 DB 데몬 재시작 후 유지됐고, 별도 승인 프로세스 4개 중복 승인에도 모의 발송과 감사 기록이 각 1건. 프로세스 4개 시험은 저장소 중복성만 분리해 구 데모 승인 설정을 사용했으며, 별도의 c3/c9는 엄격 모드였다. 예상하지 못한 Python 예외가 앞선 DB 쓰기를 되돌리지 않는 사례와, 시작 시 다른 워커의 실행 중 행도 오류 표시할 수 있는 위험이 남아 운영 영속성 완료 아님. Render/Vercel 및 사용자 Personal 결정의 재시작 유지 미검증.

| 우선 / 담당 | 위치 및 재현과 완료 조건 |
| --- | --- |
| P0 영우 | `graph/notice_graph.py::classify/_triage_suspension`, `graph/writer.py`. 반례 JSON의 세 가지 단일 영향에 존재하지 않는 영향이 쓰임. 서버에서 검증한 계약·예약·횟수의 각 필드만 사용해 c9 문의 1건. 상충/미확정 HOLD·0, 환급/카드사 0. |
| P0 영우 | `graph/notice_graph.py::precheck/order`. 정정 포인터와 검증된 정정을 분리하고 사전 본문 중복보다 유효 정정 우선. 이전 #18의 접수 인덱스 시험을 유지. 구 초안 409, 최근 기준 보존, 동일 정정 재생 0건. |
| P0 영우 | #34/#38 충돌 세 파일. `approval/service.py::_citation_issues`, `graph/notice_graph.py::_triage_suspension/rules_search`의 직접 맵 접근을 `get_pass`로 바꾸고 확인 실패는 HOLD/거부. 양쪽 Case/근거 import 및 `main.make_registry`와 writer/evidence 모두 보존. 예외 롤백·워커 복구 범위를 검증하기 전 운영 병합 금지. |
| P0 영우 + 여름 | S01 `graph/evidence.py::EvidenceFinder` 단계에서 #35 정상 계약 c7 및 해당 날짜의 경로별 조항을 연결. ID·원문·버전·효력과 의미 검증 분리. 최소 근거 미달이면 사실 안내만, 초안/승인 없음. 실제 운영 종료와 예약 영향의 소유자·약속·출처를 호스트에서 확인 후 #20 전달. |
| P1 여름 | `tests/test_data_fixtures.py:103` Ruff E501 정리 및 CI 재통과. BM25 no-evidence 오반환 5/6에서 후보를 근거로 승격하지 말 것. |
| P1 수아 | c3/c9 표시, 영향의 단일 항목만 렌더, 409 stale/incomplete 이후 재조회·복구, 법적 결과 확정 문구 없음. #22의 실제 Playwright를 수정 후보에서 재실행. |
| P0 나경 | #20 P04–P06 확보. 호스트에서 인증된 이벤트/차용/이전 결정을 `PersonalNoticeInput` (또는 기존 차용 변환 계약)에 채우고 `draft_gate` 결과를 작성기 전에 준수하도록 연결 요청. 93 기준 고정과 S09-B 신규 정책을 별도로 유지하며 과거 값을 몰래 덮지 않음. |

## E. 제출용 확인 자료와 Windows 재현

검증 가능한 로컬 데모 사례는 S01 두 금액 및 경로 분리, S03 구버전 409, S09-A 침묵, S09-C 보류, 정상 S09-B 모의 승인 1건이다. S09-B 반례와 S01 c7은 제한으로 먼저 공개해야 한다. **공식 LIVE 실행 ID 0**, 호스트 개인화와 배포 시연 미검증. RAG의 BM25 20/30(Hit@3), MRR 0.544, 무근거 질문 5/6 반환, 시행일 위반 0, gold 누락 4개. Dense/Hybrid는 미측정. Raw 후보와 검증 근거가 다르다는 사례가 발표에 적합하다. 단일 호출 대비 Deep Agents 품질, 위임 및 실제 latency/토큰/도구 수는 LIVE 없이는 주장하지 않는다.

동일 격리 후보 재현: 위 SHA로 #38에 #18, #20, #21, #35를 합치고 #22를 main 대비 델타로 적용한다. #34는 별도 작업 경로, #37은 참고만, S16/S17 없음. ZIP/DB 백업이나 실제 고객 데이터는 필요 없다.

```powershell
# 임시 통합 checkout의 backend에서만. 실제 DB / 외부 Endpoint에 실행하지 말 것.
$env:PYTHONPATH = (Get-Location).Path
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:ALLOW_INCOMPLETE_APPROVAL = 'false'
$env:NO_PROXY = '127.0.0.1,localhost'
Remove-Item Env:OPENAI_API_KEY, Env:ANTHROPIC_API_KEY, Env:LANGSMITH_API_KEY, Env:LANGCHAIN_API_KEY, Env:DATABASE_URL, Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
uv sync --locked
uv run --locked python -m pytest -q --junitxml=.\v14-junit.xml
uv run --locked python ..\docs\pm\qa\recheck-38\recheck_legacy.py .\v14-junit.xml .\v14-legacy-rerun.csv
uv run --locked python ..\docs\pm\qa\recheck-38\td38-probe.py .. > .\v14-native.json
uv run --locked python ..\docs\pm\qa\recheck-38\td38-edge.py .. > .\v14-edge.json
uv run --locked python scripts/run_personal_live_eval.py --model openai:gpt-4o-mini --split all --repeat 1 --dry-run --max-cost-usd 5 --out .\personal-dry.json
```

마지막 명령은 216회 상한(분류 108 / 파이프라인 에이전트 40 / 비교 호출 20+48), 코드에 저장된 가격표 기준 최대 약 $0.71을 계산만 한다. 실제 비용과 호출은 0. 별도 승인 전에는 `--dry-run`을 제거하거나 트레이스/데이터셋 업로드를 켜지 않는다. 공용 스냅샷 외 팀 개인 WBS나 일지는 저장하지 않았다.

### 12개 릴리스 관문

| # | 관문 | 판정 |
|---|---|---|
| 1 | 93개 서비스 평가 | 실패/미실행 잔존 |
| 2 | 실제 Personal Agent | 호스트 미연결 |
| 3 | RAG와 S01 인용 | 로컬 일부, 필수 계약 c7·의미 검증 부족 |
| 4 | S01-V06 실제 배포 API | 로컬 오류 재생만 통과, 배포 미실행 |
| 5 | S09 A/B/C #20 검증된 영향 | 실패: 거짓 문구 및 상충 ACTION, #20 미연결 |
| 6 | 폐업 철회·정정 | S03 양성 검증, 원본 처리 경합·검증 입력 연동 미완료 |
| 7 | 차용 API 4종 | 기본 앱 미연결 |
| 8 | S14/S15 실제 서비스 | 미실행 |
| 9 | 필수 안전성 38 | 전체 통과 0 |
| 10 | 브라우저 | #22 일부 로컬 통과, 전체 운영 화면 미검증 |
| 11 | 공개 배포 | 미실행 |
| 12 | Postgres | 로컬 물리 재시작·동시성 확인, 예외 롤백/배포 차단 |
