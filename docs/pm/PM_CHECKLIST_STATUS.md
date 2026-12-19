# PM 독립 개발 체크리스트 상태 (12/17 10시 기준)

이 문서는 나경 담당 범위(#18 · #20)만 다룬다. 팀원 브랜치와 main은 수정하지 않는다. 커밋 해시는 PR 화면에서 확인한다(이 문서와 같은 커밋이 #18의 최종 커밋이다).

상태 표기는 다음과 같다.

| 상태 | 뜻 |
|---|---|
| 구현 완료 | 코드가 있음 |
| 독립 검증 | 결정형 · 합성 데이터 테스트를 통과함 |
| LIVE 검증 | 실제 모델 + LangSmith Run ID가 있음. **현재 0건** |
| 서비스 통합 | 실제 API · DB · UI에서 확인함 |
| 외부 의존 | 키 또는 팀원 작업이 있어야 진행 가능 |

## 0. 현재 수치 (실제 실행 로그)

| 검사 | 결과 | 범위 |
|---|---|---|
| #20 backend 테스트(브랜치 단독) | 221 passed, 57 subtests | 독립 검증 |
| #18 PM 단위 테스트 | 46 tests OK, 기대값 구조 검사 93개 통과 | 독립 검증 |
| 최신 팀 PR 로컬 병합 | 충돌 0, backend 415 passed, ruff · format · 프론트 build 통과 | 독립 검증 |
| 병합 기준 | #17 3e1602c(#14 포함) · #19 9d764e7(#16 포함) · #15 a69b315 · #21 a886593 | |
| 독립 정책 그래프 | 46/46, 개인화 비교 묶음 5/5 | 독립 검증 |
| #19 기한 점검 연동 / #16 완료 판정 | 6/6 / 6/6 | 독립 검증 |
| 서비스 93건(stub API) | 실행 22건 중 19 통과 · 3 실패, 차단 71 | 서비스 통합 미완료 |
| └ 판정 | 전체 acceptance `failed`, 종료 코드 1 | |
| └ 필수 안전 케이스 | 실패 0, 차단 26 | |
| LIVE 분류 · 파이프라인 · Single-call · Run ID | **미측정**(키 없음) | 외부 의존 |

## 1. 기획 및 Personal 정책

| 항목 | 상태 | 근거 |
|---|---|---|
| 기획안 v1.4 ↔ 정책 v1.5 불일치 | 독립 검증 | `TRACEABILITY.md`, `PM_FINAL_PACKAGE.md` 2장 |
| S01~S15 정상 · 예외 · 경계 | 독립 검증 · 팀 합의 필요 | 기대값 93개, #20 `PERSONAL_POLICY_MATRIX.md` 21개 항목(근거 테스트 존재를 테스트로 검사) |
| 개인화 기억 생성 · 수정 · 삭제 · 충돌 | 독립 검증(저장은 호스트) | `test_preference_lifecycle` |
| 선호와 이전 결정이 다를 때 | 독립 검증 | `test_changed_preference_does_not_override_earlier_decision_or_approval` |
| 공용 ReasonCode | 결정 요청 완료 · 팀 필요 | `decision_request_1217`, 새 코드 12개 |
| 정책 변경 시 승인 무효화 | 독립 검증(원자적 재확인은 호스트) | `approval_current` |

## 2. LangChain

| 항목 | 상태 | 근거 |
|---|---|---|
| 한국어 분류 데이터 | 독립 검증 | 개발용 38 + 별도 평가용(holdout) 16, 태그 10여 종, 두 세트는 겹치지 않음(테스트) |
| 구조화 출력 실패 · 재시도 | 독립 검증 | 형식 오류만 1회 재시도, 그 뒤에는 uncertain → HOLD |
| 프롬프트 인젝션 | 독립 검증(구조) · LIVE 필요(모델) | 원문 밖 근거 차단, 사실 · 권한을 만들 수 없음 |
| 모델 교체 호환 | 독립 검증(네트워크 없이) | 실제 ChatOpenAI · ChatAnthropic 객체로 확인. 토큰 상한은 로컬에서 계산 |
| 실제 모델 정확도 · 사용량 | 미측정 | 콜백 계측 준비 완료, 보고되지 않은 사용량은 null |

## 3. LangGraph

| 항목 | 상태 | 근거 |
|---|---|---|
| 도달 가능성 · 비순환 · 종료 | 독립 검증 | `test_notice_graph_all_paths_reachable`, `test_personal_graphs_are_acyclic_and_terminate` |
| 실패 · 타임아웃 · 예산 | 독립 검증 | 권한 오류만 예외로 올리고, 나머지는 HOLD `execution_failed` |
| 순서 · 동시 · 정정 | 독립 검증(원자적 저장은 호스트) | 순서 섞기 200회, 동시 실행 16개 스레드, 무작위 2,000개 조합 불변식 |
| 메인 그래프 상태 충돌 | 독립 검증 · 실제 연결은 팀 필요 | `personal` 키만 씀, 다음 이벤트가 오면 결과를 통째로 교체(`test_personal_entry.py`) |

## 4. Deep Agents

| 항목 | 상태 | 근거 |
|---|---|---|
| 위임 · 상한 · 재위임 금지 | 독립 검증(실제 런타임) | `test_personal_deep_agents.py` |
| 하위 에이전트 예산 포함 | 독립 검증 | 수정 전 3회 · 30토큰 → 수정 후 4회 · 45 |
| 오류 · 잘못된 응답 · 재시도 | 독립 검증 | `run_skill_agent`: HOLD로 처리, 연결 오류만 1회 재시도 |
| 쓰기 · 권한 우회 차단 | 독립 검증 | 쓰기 거부, 권한 없는 사실은 에이전트 생성 전에 차단 |
| 메인 그래프 실제 위임 | 팀 필요 | 연결 계약은 `personal_entry.py` |

## 5. Advanced RAG 연결

| 항목 | 상태 | 근거 |
|---|---|---|
| 근거 필요 여부 | 독립 검증 | **서버가 판단 사유로 결정**한다. 사유가 `closure_with_remaining` · `suspension_affects_agreement` · `succession_notice`이면 호출자 플래그(`unresolved_legal_question`)와 상관없이 근거가 필요하다. 근거가 검증되지 않으면 HOLD이고 `allows_draft`는 False다 |
| 인용 원문 · 출처 · 버전 · 시행 기간 · 폐지 | 독립 검증 | 기준 날짜 필수, 메타데이터 필수, 문서 수 기준 |
| 근거와 판단의 관련성 · 상충 · 인젝션 | 독립 검증(규칙 기반, 합성 근거) | `test_personal_grounding.py` |
| 검색 모듈 어댑터 · 선택기 | 독립 검증 · 실제 연결은 팀 필요 | `from_search_results`, 규칙 기반 선택기 `rules_selector` |
| **의미 · 법적 정확성** | **미완료(외부 의존)** | 아래 '한계' 참고 |

**근거 검증의 한계.** 지금 검증은 단어(근거 단어 · 부정 표현)와 메타데이터(근거 유형 · 적용 대상 · 시행 기간)를 기준으로 한다. 관련 없는 근거, 뒤집힌 근거, 충돌하는 근거, 기한이 지난 근거, 지시문이 섞인 근거는 걸러낸다. 하지만 **법적 의미는 이해하지 못한다.** 맞는 단어와 주석만 갖춘 문단은 해석이 틀려도 통과한다.

그래서 통과의 뜻은 '합성 규칙과 일치한다'이다. 보고서에도 `assurance: rules_only`로 표시한다. 여름님 실제 코퍼스를 연결하고 주석을 검토하기 전까지 **의미 검증 완료나 법적 정확성 완료로 보지 않는다.** 판정 모델(judge)을 붙여도 거절만 늘릴 수 있고, 통과를 만들 수는 없다.

## 6. 평가 프레임워크

| 항목 | 상태 | 근거 |
|---|---|---|
| 완전성(빈 결과 · 누락 · 중복 · 추가) | 독립 검증 | `completeness` |
| 품질 게이트 | 독립 검증 | 정확도, 인젝션 신뢰 0, 불필요한 ACTION · 필요한 ACTION 누락 0, 정책 100%, 개인화 비교 묶음 100%, 에이전트와 Single-call 오류율 각각 |
| 공식 실행 | 독립 검증 | `--official`에는 `--trace --verify-runs`가 필수다. 커밋을 알고 작업 트리가 깨끗해야 한다(`docs/pm/runs` 결과물은 제외). 평가한 모든 행에 Run ID가 있고 전부 LangSmith에서 조회돼야 한다. 하나라도 빠지면 실패 |
| Single-call 공정성 | 독립 검증 | 같은 원문 · 검증 사실 · 정책 문서 · 검색 근거 · 출력 범위 · 판정 함수. 기대값은 프롬프트에 들어가지 않음(테스트) |
| 반복 편차 · 개선 전후 · 보고서 | 독립 검증 | `--repeat`, `--compare`(픽스처가 같을 때만), `personal_report.py`(측정하지 않은 값은 '미측정') |
| 서비스 93건 판정 | 독립 검증 | `stub_pack_runner.py`는 부분 실행과 전체 acceptance를 나눈다. 종료 코드: 0은 93건 전부 통과, 1은 실패 · 실행 오류, 3은 실패 없이 차단 · 미실행이 남음 |

## 7. 외부 리뷰 반영 이력

| 리뷰 | 처리 |
|---|---|
| 12/17 09시 (17건) | 16건 반영. P1-05는 규칙 기반 의미 검증까지만 했고, 실제 코퍼스는 외부 의존 |
| 12/17 10시 (6건) | 공식 실행의 Run ID 필수, 근거 필요 여부를 서버가 결정, stub 종료 코드 분리, 이 문서 현행화, 근거 검증 한계 명시, 회귀 · 병합 · CI 재확인 |

## 8. LIVE 실행 순서

`PM_FINAL_PACKAGE.md` 8장(PowerShell)을 따른다. 공식 실행 명령은 아래와 같다.

```
uv run python scripts/run_personal_live_eval.py --model openai:<모델> --trace --verify-runs --official --repeat 3 --out ..\docs\pm\runs\personal_live.json
```

`passed: false`이면 `gates`와 `mandatory_safety_failures`를 먼저 확인한다.

## 9. 후속 통합 검증 기준

기존 415 passed는 위 병합 기준의 과거 로컬 결과이며 최신 전체 팀 검증 결과가 아니다.

현재 확인한 PR head: #14 `1879d54` · #17 `70b21da` · #19 `9d764e7` · #22 `321feda` · #20 `cce949f`.

#22 화면 PR 및 변경된 #17을 포함한 통합 재실행은 미실행이다. 최신 통합 커밋에서 테스트, 브라우저, S01/S09 및 안전 게이트를 재검증하기 전에는 완료로 표시하지 않는다.

지점 매칭 수용 기준: 다른 지점임이 검증되면 SILENT, 지점 식별 또는 혼합 공지의 계약 영향이 불명확하면 HOLD, 실제 계약 영향이 확인된 경우에만 ACTION 후보. SILENT/HOLD에서는 초안 생성 0건. 공용 정책 합의 및 실제 API 회귀는 대기 상태다.

## 10. Pinned integration snapshot

Read-only CI merge simulation: #14 `1879d54d1eb92e6f9e7a02c0e33b3ef7b4b9b980` · #17 `70b21dac6a56ed58184e2cedb7698606c8b04878` · #15 `17c881c7ef3c8d33ebbf9f5609afd78a8805f9ff` · #16 `c783c4a017bbf92b35292243b3f0bb065e73ab3c` · #19 `9d764e7595900212683f15e2c018339d24cea4ad` · #20 `3a44e190f4222afce0066b44056168980b6e0c3c` · #21 `a88659384fc5930e3ef44871c4f0b17b4fafd576` · #22 `321feda92704eb5a93ea514c6990b06bd930a27c`. Verified CI run 49950710549: all eight pinned heads merged without conflict; backend 478 passed, 57 subtests passed; ruff, format, frontend lint/build passed. Temporary merge commit `14d727c1c1de425d577c21731eef2c6d7db61402`. PM head `6366da5f3454f1035768a58ab7494cd6b7cbeb6e`. This is a snapshot, not full 93-case acceptance or LIVE evidence. No branch is merged remotely.

## 11. Branch matching review (#17 70b21dac)

Source inspection: stub_pipeline._branch_match returns MINE when normalized own branch is a substring of body; _classify then classifies the entire body by closure keywords. Therefore both mixed branch notice and similar branch name can reach ACTION, even though verified impact is unknown. This is a code-path finding, not an executed HTTP result.

| Synthetic notice | Expected PM acceptance | Current code path |
|---|---|---|
| 강남점 운영 종료, 연남점 정상 운영 | HOLD until scoped impact verified; SILENT if verified unaffected | MINE → CLOSURE |
| 신연남점 운영 종료 | HOLD absent structured identity | MINE → CLOSURE |
| 연남점과 강남점 모두 운영 종료 | ACTION candidate only after verified impact and grounding | MINE → CLOSURE |
| explicit branch_text 강남점 | SILENT, zero drafts | OTHER → SILENT |

Owner: Tech fixes host matching; PM verifies scoped impact and no drafts on HOLD/SILENT. Do not modify team branch without agreement. Existing pending drafts must not be invalidated by an unrelated or ambiguous notice.

## Latest verified evidence (12/17)

#20 `444f42b`: CI 49951367492, 324 backend tests and 57 subtests passed; synthetic legal counterexamples 16/16. #18 `580d28e`: CI 49951121409 / 49951121374 / 49951121482 passed; backend 117, pinned integration 478 + 57 subtests. The 478 snapshot excludes #20 444f42b; refreshed integration passed 495 tests and 57 subtests (CI 49952396000, PM head 36988d45). Earlier counts 221/415 are historical, not current. LIVE and full service acceptance remain unverified.
