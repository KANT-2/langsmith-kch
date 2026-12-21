# Personal 정책 v1.5 (기획안 v1.4 최종안 정합)
PM 검토안. 팀 합의 및 실행 검증 전. 이 문서가 정책 기준이며 REVIEW_V1_5는 검토 이력이다.

## 계약 및 판단
- #16 EventEnvelope: owner_id, ref.kind/ref_id/owner_id, kind, source_kind, source_ref, payload_hash, occurred_at, received_at, as_of, sequence, replay_id. owner와 sequence는 서버 부여. #17 세션 검증 실패는 401/404, Case 판정이나 모델 호출 없음. 세션 토큰 원문은 trace 금지.
- 순서: 권한/입력 → 유효 정정·증빙 취소 → 정확/의미 중복 → 관련성·경로별 해결 → 기한 선호·거절·응답 → 증빙 → 개인화 결과물. 유효 정정은 기존 승인 무효화 후 재판단. sequence는 처리 경쟁 방지, occurred_at은 사건 선후 판단; 모호하면 HOLD. 다른 약속이나 사건 종류는 중복 아님.
- S08-B: 기존 미해결 센터 업무 유지, 새 사실 없는 재생은 SILENT 및 신규 카드 0; 새 관련 사실이 있으면 해당 경로만 재판단.
- S05-B 완납은 카드 경로 제외, 센터/분쟁 검토(기획안 상충 문구 팀 확인 필요). 목표 paired는 승계 공지 별도 실험. C 보험 미기재는 확인 필요.
- HOLD는 checklist 필수, artifact_ids 비어 있음. ACTION/SILENT/HOLD는 Case 판정이며 승인/확인/완료는 별도 상태 전이. S06 반복 승인은 새 Case를 만들지 않음.
- LoanAgreement 잔액은 서버 계산. 확인된 증빙과 배분만 반영. 완료는 잔액 0, 이자 확정, 유효 증빙, 양측 동일 target_version 및 target_hash 확인. 취소 시 완료 표시 무효화, 이력 보존.
- LoanSnapshot의 terms_version, repayment_version, profile_version, latest_event_sequence, artifact_hash, recipient_ref를 승인/확인 전 재검증. 선호 변경은 profile_version 증가 및 대기 결과물 재검토. 실제 발송 금지, artifact_id별 mock outbox 원자적 1회.
## 기한 및 개인화
- kind=deadline, source_kind=internal(실제 서버 tick), replay는 replay_id 필수. 중복 키 owner/ref/due_on/terms_version/알림 시점. as_of는 시간대 포함, 날짜 계산 KST.
- reminder_enabled null/false는 자동 알림 없음, true이면 reminder_days 0 또는 3. D-3 설정의 D0 일반 tick은 SILENT; 별도 미확인 상환 응답은 HOLD. 거절 범위 owner/ref/due_on/terms_version/cycle, 전역 선호 불변. 예정 응답 후 동일 주기 반복 금지.
- goal은 continue_using/want_to_end 또는 deadline_matters/flexible. required_by는 계약 due_on과 별개. 명시 확인된 선호만 사용. 약속별 tone 우선, 없으면 명시 설정된 default_tone, 둘 다 없으면 plain 및 선택지. warm=가볍게 톡, plain=일정 확인, coordinating=편하게 조율. 사실 불변.
- 이유 코드는 #16 LoanReasonCode 우선. 매칭/순서 불확실, 지급 미확인 등 미지원 이유는 팀 합의 전 임의 enum 추가 금지.
## 화면 및 실행
- ACTION 카드, HOLD 카드, 초안 묶음, 스티커 선택지, outbox, 도장 각각 delta/누적 집계. HOLD에는 발송용 artifact 없음.
- SSE 제안: event.received → precheck.done → terms.read → balance.done → personal.check → draft.ready → case.done. 실제 실행 단계만 emit, 초안 없으면 draft.ready 생략. HOLD/SILENT 정상 종료, 오류만 case.error. UI는 세션 시작 후 credentials include, SSE withCredentials true.
- 실행 상한 12회/20k 토큰/90초는 검토 기준이며 팀 확정 및 실측 필요. 예산 초과는 실행 오류로 별도 기록, 임의 판정 금지.

## 추가 예외 처리
- 승인 만료는 서버 정책으로 결정하며 TTL 미확정 상태에서 임의 시간값을 적용하지 않는다. 만료 또는 snapshot 불일치 시 발송 0, 재검토 요청. 승인 재시도는 기존 outbox 반환.
- 말투·목표 변경만으로 이미 처리하거나 거절한 동일 기한 주기를 재개하지 않는다. 알림 시점 변경은 새 설정의 미래 시점에만 적용하며 과거 tick 소급 발송 금지. 같은 기한에서 이미 발송한 경우 추가 자동 알림 금지(팀 검토안).
- default_tone은 사용자 직접 설정 경로에서만 기록한다. 현재 스키마에 기본 말투 확인 출처 필드가 없으므로 저장 서비스의 검증 계약 필요.
- SSE 재연결 시 기존 사건/단계 식별자로 UI 중복 제거. 실제 재생 커서 계약은 영우·수아 합의 필요.

## 화면 계약 v1 연동 (PM 방향 승인, 공용 API 합의 전)
- 12/17 S01 우선. 차용/S14는 12/18 이후 API 연결, 현재 mock 및 독립 테스트.
- G2b 제목: 상대 화면 미리보기. 시연용 안내, 실제 전달 주장 금지. 금지어 전역 예외 없음.
- 이번엔 안 보내기: 활성 홈 카드 제외, 처리 기록 유지, 해당 기한 주기만 거절. 전체 선호 불변.
- 선호 PUT expected_profile_version 충돌 409: 최신 설정 확인 후 명시적 재저장, 자동 덮어쓰기 금지.
- 데이터 초기화 확인 후 세션 삭제: 진행 중 작업의 추가 저장/발송 차단 필요. 401 후 조회만 새 세션에서 제한 재시도, 이전 승인/수정 자동 재실행 금지.
- source_kind 출처 배지(기획안 v1.4 08-1 · #19 기준): internal → '약속씨가 먼저 확인했어요', replay → '예제 재생', manual → '내가 전달한 소식'. 내부 enum은 UI 문구로 노출하지 않음. 실제 수신과 예제 재생은 항상 구분 표시(KANT STEP 1).
- S01 192만원 미이용 단순 환산과 160만원 남은 할부 원금 분리, 합계 및 확정 환급 표현 금지. null은 확인 필요. 요청서 정확한 원 단위.
- missing_info는 사용자 입력의 구조적 검증 후에만 해소; 본문 수정만으로 자동 해소한다고 가정하지 않음. 인용/필수 정보 누락 승인 차단 유지. GET /api/cases 및 수정 계약은 영우 확인 필요.
- SSE balance.done은 실제 계산 시만, personal.check 유지. 120초 화면 대기 종료는 서버 취소와 별개. 재연결 중복 제거.

## 화면 문구 v1.1 검토 (12/16)
- 수아 v1.1 초안의 미리보기 고지, 최신 선호 비교 후 명시 저장, 회차 거절 성공 후 홈 카드 제외 및 실패 시 유지 방향 승인.
- 동일 상환일의 거절 범위는 owner/ref/due_on/terms_version으로 제한; 말투 변경으로 해제하지 않는다. 다른 약속과 다음 상환일에는 영향 없음.
- 초기화 범위에 목표·선호가 포함되는지 및 진행 중 작업의 초기화 후 재저장 방지는 영우와 확인. 실제 삭제 범위를 확인하기 전 화면에서 완료를 주장하지 않는다.
- SSE A안, personal.check 유지. 실제 수행한 단계만 표시하고 SILENT/HOLD는 case.done으로 종료. 세부 순서는 API 계약 합의 후 확정.

## 기획안 v1.4 최종안 정합 (12/16)
기획안 v1.4가 기준이다. 아래는 v1.4와 이 정책의 대조 결과이며, 표시가 없는 항목은 그대로 일치한다. 근거 표는 TRACEABILITY.md.
- 출처 배지: 위 화면 계약 문구를 v1.4 표현으로 통일했다(이전 '직접 입력/재생한 소식/자동 점검' 폐기).
- 기한 당일(D0): #19는 알림 설정과 무관하게 D0 이벤트 1건을 만든다. 호스트가 잔액 > 0이고 확인된 상환이 없으면 `payment_check_required=true`를 넘기고, 정책은 HOLD(입금 확인 카드, 발송 0)를 낸다. 확인된 상환이 있거나 잔액 0이면 일반 D0 tick이며, D-3 선택자에게는 SILENT. 알림 끔은 D-3 사전 알림만 끈다(v1.4 08-1 S14 표).
- 개인화 대표 순서(v1.4 09 · 12-A): ① 같은 운영 종료 공지에 A~D 이력별 행동 차이(manifest `history-pass`, D는 SILENT) → ② 목표만 변경(S05-B · S11-B) → ③ 알림 · 거절 · 응답(S14-B/C/D). 말투는 결과물 품질 보조 지표.
- 말투 추천 정책(나경 담당, v1.4 09-2): 약속별 말투 > 확인된 기본 말투 > 담백하게. 결과에 이유 한 줄(`tone_reason`)을 붙여 H7 · H7s에 표시. AI는 사용자 · 상대의 기분 · 성격을 추정하지 않는다. 말투별 문구 규칙 예시는 여름 초안(12/17) → 수아 작성 스킬 반영.
- 범위 제외: 선결제 '카드 할부 청구일 알림'은 pass 이벤트가 NOTICE만 허용되어 이번 범위에서 제외(로드맵).
- passes 세션 범위 · 401: v1.4 11-E의 '배포 전 추가'는 #17 세션별 store로 충족 경로가 생겼다(병합 대기). 12/17 공개 배포 전 #17 병합이 조건.
- 실행 상한 12회 · 20k · 90초와 재작성 최대 2회는 v1.4 10-1 임시값과 같다. 12/19 실측 후 확정.
