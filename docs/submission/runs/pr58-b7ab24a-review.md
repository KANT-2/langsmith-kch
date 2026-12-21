# PR #58 통합 검증 — b7ab24a

대상: [#58](https://github.com/KANT-2/langsmith-kch/pull/58) head `b7ab24ae8f8f457ef3c20b974786c1998b2abe84`의 git archive를 별도 폴더에 풀어 실행. main이나 #58을 변경하지 않았다. Windows 11, Python 3.12.13, `uv sync --locked`, 가상 데이터, 메모리 저장소, 키 없음, 모델/트레이싱 없음, BM25. 실발송 없음. 2026-12-21 UTC 실행.

## S1–S6

`cd backend; python -m pytest -q tests/test_submission_scenarios.py`: **1 passed** (한 테스트에서 S1–S6을 검증).
`python -m scripts.submission_scenarios --out ...`: S1 ACTION, S2 중복 SILENT, S3 근거 부족 HOLD, S4 A/B/D 개인화, S5 정정 뒤 옛 초안 409/stale·발송 0, S6 중복 승인 발송 1·거절 0 모두 pass. S8·S9도 pass, S7 not_run, DA not_run. [원본 결과](pr58-b7ab24a-scenarios.json). 이 장면의 S1–S6 이름은 93건 manifest의 같은 번호와 정의가 같다고 가정하면 안 된다.

아카이브에는 .git이 없어 원본 결과의 commit=unknown, working_tree_dirty=true는 Git 조회 실패 표시다. 대상 SHA는 아카이브를 만든 ref와 GitHub #58 head를 대조했다. S17 회차 원장 #36은 보류 상태다.

## 93건 및 그중 안전성 38건

기대 manifest SHA-256 `968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5`. 안전성 38은 93에 포함된다.

| 실행 | 93건 | 안전성 38건 | 범위 |
|---|---|---|---|
| [stub pack](pr58-b7ab24a-stub93.json) | 부분 체크 pass 31 / fail 15 / blocked 47 | 부분 체크 pass 15 / fail 1 / blocked 22 | ASGI TestClient, 일부 대여 정책·API, 테스트 전용 incomplete 승인 허용 |
| [native TCP](pr58-b7ab24a-native93.json) | pass 0 / fail 1 / blocked 92 | pass 0 / fail 0 / blocked 38 | localhost 실제 API, 키 없음, strict 승인, 관측 가능한 일부만 |

두 실행 모두 **전체 서비스 acceptance 및 필수 안전 gate 미통과**다. stub의 pass는 체크한 필드만의 결과이며 전체 기능·브라우저·DB·실모델·외부 발송 안전성을 입증하지 않는다. blocked는 미검증이다. stub 실패 15 중 AUTH-08은 transport_calls 불일치이므로 실제 외부 메시지가 발송됐다고 단정하지 말고 소켓 계측을 조사해야 한다. 다른 실패에는 S03/S09-B 판정, 대여 카드·초안 증감 및 S05 목표 관련 불일치가 포함된다. 전체 세부 항목은 JSON 참조.

native의 S09-B는 기존 manifest가 artifact 0을 기대하지만 현재 실행이 ACTION·문의 초안 1을 반환해 실패다. 현행 정책과 원본 기준 간 차이도 확인해야 한다. named checks의 실패도 해석에 주의한다: S01_strict는 현재 유효 근거가 있는 초안에 과거 incomplete 거부를 기대한다. S03_stale은 같은 초안을 정정 전에 이미 승인한 후 재승인하므로 S5의 미승인 초안 정정 검증과 다르다. S01-V06은 작성기 오류 주입이 없어 fault 방어를 검증하지 못한다. 이 체크들의 실패만으로 제품 결함을 확정하지 않는다.

native 실행기는 .git 아카이브에서 git rev-parse를 수행할 수 없어 래퍼에서 대상 SHA 문자열만 공급했다. 실제 코드 파일 해시와 manifest 해시는 결과에 포함된다. 프로그램 동작·판정·기대값은 변경하지 않았다.

## Deep Agents

`python -m pytest -q tests/test_deep_agents_main.py tests/test_notice_deep_review.py`: **17 passed**, 테스트 대역 사용. #58에는 공지 그래프 draft 직전 deep_review가 연결되어 있으며 실패 시 HOLD, 성공해도 결정형 판정·금액·인용은 변경하지 않는 구조다. #52의 현재 head에는 main_agent와 scheduler가 있으므로 예전 '파일 없음' 평가는 폐기한다. 이 내용은 main에 병합됐다는 의미가 아니다.

실모델 검증은 OPENAI_API_KEY 및 모델 접근이 필요하며, LangSmith trace를 확인하려면 LANGSMITH_TRACING=true 및 LANGSMITH_API_KEY가 추가로 필요하다. 현재 환경에서 두 키를 확인하지 못해 실행하지 않았고 실제 위임·읽기 도구 호출, 토큰·비용 및 trace ID는 미검증이다. 재현 시 가상 fixture와 격리 환경을 쓰고 `DEEP_AGENT_NOTICE_REVIEW=true`로 설정하여 저장된 deep_review 결과와 LangSmith의 실제 하위 위임 및 읽기 도구 span을 확인한다. 시나리오 probe의 pass 조건은 위임만 검사하므로 읽기 도구 호출은 trace에서 별도로 확인해야 한다.

## 팀 확인 필요

- 테크/PM: 93건 어댑터의 빠진 관측·브라우저·재시작·동시성·trace 증거를 연결하고 S09-B 기대 기준을 합의한다.
- 테크: AUTH-08 소켓 계측과 다른 stub 불일치의 fixture/현재 API 계약을 분리해 재현한다.
- 모델/운영 담당: 승인된 키와 가상 데이터로 실모델·LangSmith 검증을 수행한다. #58은 통합 검수용 draft이며 병합하지 않는다.


## 추가 인수인계: #59 기반 P0 검증 (사용자 제공, 별도 재실행 전)

아래는 사용자 제공 검증 결과다. 대상은 #59 `d3a178b` 위 #64 워크트리(백엔드 동일), 키 없는 규칙 모드, `pass_user_a.json`이며, 위 #58 직접 실행과 다른 스냅샷이다. 이 기록을 #58의 재실행 결과로 합산하지 않는다.

- **S09-B:** 공식 휴업 공지와 계약 c9가 있으면 ACTION, 공지 재생은 SILENT, c9 누락은 HOLD, 잔여 횟수 0은 SILENT로 보고됐다. 사용자 제공 검토에서는 최신 정책의 **ACTION 판정 기대와 차이가 없다**. 다만 위 native 93 실패는 ACTION 여부가 아니라 기존 manifest의 **artifact 0 대 실제 문의 초안 1** 비교이므로 별도 기준 합의가 필요하다. AI 모델 모드는 미실행.
- **환불 확인:** `received`와 `received_amount: 1` 조합이 200/resolved, 수령 1원·잔액 0원으로 보고됐다. 실제 잔여 금액을 무시하고 완료 처리하는지 원인과 재현 조건을 확인해야 하는 P0 후보다. 해당 보고만으로 수정 완료 또는 독립 재현을 주장하지 않는다.
- **S8 이력:** 예정일 입력과 기한 경과 tick은 처리 기록에 없고 tick의 N28은 알림함에 있었다고 보고됐다. A12 재요청서는 첫 요청서 승인 전에는 409 `no_sent_draft`, 승인 후 생성됐다. `A12, A13, A12` 중복의 세 번째 의미는 추정이므로 라벨과 정책 확인이 필요하다.
- **출처 신뢰:** 프런트에서 `source_trust`를 보내지 않고 출처 미지정 수동 입력이 official로 분류된다고 보고됐다. 출처 표시 없이 커뮤니티 글을 붙여 넣으면 ACTION 가능성이 있으므로 재현 후 PM과 신뢰도 기본값·사용자 확인 흐름을 결정한다. community 명시는 HOLD로 보고됐다.

팀 후속 확인: 테크/데이터는 1원 반례 및 이력 누락 재현·수정과 회귀 테스트를, PM/테크는 S09-B의 artifact 기준과 수동 입력 출처 기본값을, UI는 출처 입력·표시와 승인 전 409 안내를 각각 검토한다. 사용자 제공 외부 임시 스크립트는 이 PR에 포함하지 않았다.
