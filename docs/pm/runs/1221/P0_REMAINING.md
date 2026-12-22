# P0 남은 항목 검증 (2026-12-21)

기준: #59 `d3a178b` 위 #64 워크트리(로컬 #64 워크트리, 백엔드는 #59와 동일) · 키 없음 규칙 모드 · `pass_user_a.json`
스크립트: `docs/pm/runs/1221/scripts/` (정리본은 `backend/scripts/p0_repro`) (`_p0_s09.py`, `_p0_s8n.py`, `_p0_s8m.py`, `_p0_trust.py`) — 12/22에 이 폴더로 커밋

## 1. S09-B 기대값 ↔ 최신 정책

정책 근거: `PERSONAL_POLICY.md`(v1.5)에는 S09-B 조항이 따로 없음. 적용되는 규칙은
- `PM_FINAL_PACKAGE.md`: `suspension_affects_agreement` ACTION은 검증된 근거 필수, 없으면 HOLD
- `PERSONAL_POLICY.md` S08-B: 새 사실 없는 재생은 SILENT, 신규 카드 0

| 경우 | 실제 결과 | 정책과 |
|---|---|---|
| 공식 휴업 공지(예약 취소·기한 단축 확정) | ACTION `suspension_affects_agreement`, 업체 경로만, 계약서 c9 인용 | 일치 (기대값 ACTION 그대로) |
| 같은 공지 재생 | SILENT `duplicate_notice` | 일치 |
| 예약 취소만 확정 | ACTION, 요청서에서 기한 단축 문장 빠짐 | 일치 (공지 내용만 반영) |
| 계약서에 휴업 조항(c9) 없음 | HOLD `citation_not_verified` | 일치 (근거 필수 규칙) |
| 남은 횟수 0 | SILENT `no_remaining_sessions` | 일치 |

→ 기존 기대값(ACTION)과 최신 정책 사이에 **차이 없음**.
→ 문서 정리 필요: `PM_FINAL_PACKAGE.md` 95행은 "S09-B · C 판정(stub 분류기)"을 실패로 적고 있지만, 지금은 규칙 모드에서 통과함.
→ 미확인: AI 키가 있는 모드는 돌리지 않음.

## 2. S8 A12·A13 ↔ 알림함·처리 기록

흐름: 공지 → 예정일 적기(12/10) → 점검 tick(12/11) → 일부 80만 → 못 받음 → 다시 요청서 → 나중에 → 다 받음

| 단계 | 알림함 | 처리 기록 |
|---|---|---|
| 공지 ACTION | N20 | 받음·분류·판정·초안 2건 |
| 예정일 적기 | 없음 | **없음** |
| 예정일 경과 tick | N28 (target에 예정일) | **없음** |
| 일부 80만 | N29 "80만 받음, 남은 112만" | 있음 |
| 못 받음 (A12/A13 안내) | 없음 | 있음 |
| 다시 요청서 (A12) | 승인 전: **409 `no_sent_draft`** / 승인 후: 201 + N25 | — |
| 나중에 | 없음 | 있음 (12/24 다시 여쭤봄) |
| 다 받음 | N30 "1,920,000원" | 있음 |

발견
- (확인) 예정일 적기와 예정일 경과 tick은 처리 기록에 남지 않아요. 알림함에는 N28이 있는데 기록에는 없음.
- (확인) A12 "다시 요청서"는 첫 요청서를 승인(모의 발송)해야만 돼요. 데모에서 승인 단계를 건너뛰면 409.
- (확인) next_steps 코드가 `A12, A13, A12`로 A12가 두 번 나와요. 세 번째는 1372 상담 단계로 보임(추정) — 코드 라벨 확인 필요.
- (확인) **1원 반례 재현**: `received` + `received_amount: 1` → 200 `resolved`, 받은 1원 · 남은 0원. 나경님 QA 결과와 같음.
- 금액 문구(N29·N30)는 화면 값과 일치.

## 3. P1 출처 신뢰도 (공식·문자·수동·커뮤니티)

코드: `SourceTrust` official 3 > sms 2 > community 1. community만 있으면 HOLD(N24). 수동 입력·단톡·메일은 출처 미지정 시 official, 문자 채널은 sms.

| 경우 | 결과 |
|---|---|
| 폐업 공지 · manual / group_chat / sms / email | 모두 ACTION + N20 |
| 같은 공지 · community 표시 | HOLD `missing_notice_source` + N24 |
| community 뒤 공식 | HOLD → ACTION (공식이 우선) |
| 공식 뒤 community | ACTION → SILENT 중복 |
| community 같은 글 2번 | HOLD → SILENT |
| "문 닫는다는 얘기가 있던데 맞나요?" (manual) | HOLD `classification_uncertain` |
| "맘카페 글 보니 … 종료한대요" (manual) | HOLD `missing_notice_source` (문장으로 판별) |

발견
- (확인) 프런트엔드는 `source_trust`를 보내지 않아요. 화면에서 직접 붙여 넣은 글은 모두 공식 취급이고, community 경로는 API·Gmail에서만 쓰여요.
- (위험) 커뮤니티 글을 출처 표현 없이 공지 문장 그대로 붙여 넣으면 ACTION이 될 수 있어요. 지금은 "맘카페 글 보니" 같은 표현이 있을 때만 막혀요.
- (정책 일치) 문자(sms)는 공식과 같은 판정을 받아요. 정책 문서도 "community만 있을 때 HOLD"만 정해 둠.
- 출처 배지 문구(manual → '내가 전달한 소식')는 정책대로이지만, 판정 신뢰도는 official과 같아요. 의도인지 PM 확인 필요.
