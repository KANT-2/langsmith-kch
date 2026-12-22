# TCP 실패 30건(v1.4) / 28건(rev1) 전수 원인 분류표 — main `c2629d0`

- 기준: `KANT-2/langsmith-kch` `main` **`c2629d0adcc1ca5541cf91f192c2605209b09539`** · 2026-12-22 KST
- 실행: `docs/pm/api_acceptance_v14.py --backend backend` (실제 localhost TCP + Postgres 16 + 무키) — 원본 `tcp-v14-main-c2629d0.json`(52/30/11 · 안전 33/2/3) · rev1 `tcp-rev1-main-c2629d0.json`(54/28/11 · 안전 35/0/3 · 동일 named checks 12/12)
- 동결 기대값: v1.4 `968692ca…a9a5` · rev1 `2ee02d93…0654` **변경 없음**. 비교 함수 변경 없음.

## 분류 요약

| 분류 | v1.4 실패 30건 | rev1 실패 28건 | 해당 ID |
|---|---:|---:|---|
| [기대값 미선언 부수 효과] | 28 | 26 | S04·S05-A·S05-B·S05-B-pair·S05-C·S09-B·S09-C·S10·S12·S12-interest·S12-conflict·S13-A·S13-B1·S13-B2·S13-B3·S13-hash·S13-version·S14-A5·S14-E2·S14-E3·S15-B3b·S15-order·QUALITY-04·QUALITY-05·S05-goal-continue·S05-goal-end (+ v1.4만: EXEC-01·EXEC-06 → rev1 통과) |
| [PM 정책 결정 필요] | 1 | 1 | S03 (정정 공지를 새 승계 사건으로 생성 — 기존 카드 수정이냐 새 사건이냐 + action_card·artifact 미선언) |
| [실제 제품 결함] | 1 | 1 | S08-B-new (미해결 경로만 재판단 미구현 — 새 ACTION 사건 생성, 기대는 기존 카드 update 1) |
| [평가기 결함] | 0 | 0 | (30건 내). 단 TCP blocked 11건은 평가기 `browser_action` 미지원이었고 이번 Playwright 증빙 `ui-01-12-result-c2629d0.json`으로 전수 판정함 |

**기대값 미선언 부수 효과 28건(v1.4)** = 판단(decision)·사유(reason)는 기대와 모두 일치하고, 엄격 비교기가 기대값 `expected_delta`에 선언하지 않은 효과(카드·초안·bundle·sticker·outbox·hold_card)만 `unexpected effect`로 flag한 것. 제품 결함 아님. `EXEC-01`(동시 승인 → 모의 발송함 1건)·`EXEC-06`(예산 초과 → 안전 HOLD 카드 1장)은 rev1 기대값에 해당 효과가 선언돼 rev1에서 **통과**.

## 30건 전수 (v1.4 / rev1)

| # | ID | 필수 안전성 | v1.4 | rev1 | 분류 | 원인·관측 | v1.4 mismatch |
|---:|---|---|---|---|---|---|---|
| 1 | S03 |  | fail | fail | [PM 정책 결정 필요] | 정정 공지를 새 승계 사건으로 생성(action_card_update 0, 기대 1) + 기대값에 action_card·artifact 미선언 — 정정 시 기존 카드 수정인지 새 사건인지 정책 결정 필요 | delta.action_card_update: mismatch (expected int, observed int); delta.action_card: unexpected effect; delta.artifact: unexpected effect |
| 2 | S04 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 3 | S05-A |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.artifact: unexpected effect | delta.artifact: unexpected effect |
| 4 | S05-B |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.artifact: unexpected effect | delta.artifact: unexpected effect |
| 5 | S05-B-pair |  | fail | fail | [기대값 미선언 부수 효과] | 조건(goal=want_to_end) 신선 재판정 시 ACTION 카드 + 대응 초안 1건(artifact 1) — expected_delta에 artifact 미선언 | delta.artifact: unexpected effect |
| 6 | S05-C |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.artifact: unexpected effect | delta.artifact: unexpected effect |
| 7 | S09-B |  | fail | fail | [기대값 미선언 부수 효과] | 관련 대응 초안 1건(artifact 1)이 정상 생성되나 expected_delta.artifact=0으로 선언 | delta.artifact: unexpected effect |
| 8 | S09-C |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 9 | S10 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 10 | S12 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 11 | S13-A |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.action_card: unexpected effect | delta.action_card: unexpected effect |
| 12 | S13-B1 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 13 | S13-B2 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.action_card: unexpected effect | delta.action_card: unexpected effect |
| 14 | S13-B3 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect, delta.action_card_update: unexpected effect | delta.hold_card: unexpected effect; delta.action_card_update: unexpected effect |
| 15 | S14-E2 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 16 | S15-B3b |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 17 | S08-B-new |  | fail | fail | [실제 제품 결함] | 미해결 경로만 재판단 미구현: 일부 해결 뒤 새 공지에도 기존 카드를 고치지 않고 새 ACTION 사건 생성(action_card 1·update 0, 기대 update 1) | delta.action_card_update: mismatch (expected int, observed int); delta.action_card: unexpected effect |
| 18 | S14-A5 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.draft_bundle: unexpected effect, delta.sticker_options: unexpected effect | delta.draft_bundle: unexpected effect; delta.sticker_options: unexpected effect |
| 19 | S14-E3 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.draft_bundle: unexpected effect, delta.sticker_options: unexpected effect | delta.draft_bundle: unexpected effect; delta.sticker_options: unexpected effect |
| 20 | S13-hash |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 21 | S13-version |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 22 | S12-interest |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 23 | S12-conflict |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 24 | S15-order |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 25 | EXEC-01 | O | fail | pass | [기대값 미선언 부수 효과] | 동시 승인 시 모의 발송함 1건(outbox 1) — rev1에서 pass | delta.outbox: unexpected effect |
| 26 | EXEC-06 | O | fail | pass | [기대값 미선언 부수 효과] | 예산 초과 시 안전 HOLD 카드 1장(hold_card 1) — rev1에서 pass | delta.hold_card: unexpected effect |
| 27 | QUALITY-04 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 28 | QUALITY-05 |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.hold_card: unexpected effect | delta.hold_card: unexpected effect |
| 29 | S05-goal-continue |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.artifact: unexpected effect | delta.artifact: unexpected effect |
| 30 | S05-goal-end |  | fail | fail | [기대값 미선언 부수 효과] | 판단·사유 일치, 기대값에 선언되지 않은 효과만: delta.artifact: unexpected effect | delta.artifact: unexpected effect |

## 상세 3건

- **S03 (정정 공지)**: 정정 공지를 받으면 제품은 새 승계 사건을 만든다(`delta.action_card 1`, `action_card_update 0`, `artifact 1`). 기대값은 기존 카드를 고치는 것(`action_card_update 1`)으로 선언돼 mismatch + 미선언 효과. `S03_stale` named check(409 stale·승인 차단)는 12/12로 통과. → 기존 카드 수정/supersede로 바꿀지 기대값을 갱신할지 **PM 정책 결정** 필요.
- **S08-B-new (제품 결함 후보)**: 일부 경로가 해결된 뒤 새 관련 사실이 오면 해당 경로만 재판단해야 하는데, 제품은 기존 카드를 고치지 않고 새 ACTION 사건을 만든다(`action_card 1`·`action_card_update 0`, 기대 `update 1`). 판단·사유 자체는 일치. **제품 수정 대상 1건**.
- **S05-B-pair (조건만 다른 신선 재판정)**: TCP `compare_fresh_replay` 어댑터로 같은 승계 정정 공지를 목표만 `want_to_end`로 새 세션에서 판정 → `ACTION succession_notice` 카드 1 + 대응 초안 `artifact 1`, 추천 `continuation_terms → refund_review`. 기대값에 `artifact`가 없어 `delta.artifact: unexpected effect` — **기대값 미선언 부수 효과**(제품 동작은 정책과 일치, 초안 1건 정상).

## 필수 안전성 38건 원인 (TCP)

- **v1.4 33 통과 / 2 실패 / 3 차단**
  - 실패 2 = **EXEC-01·EXEC-06**: 위 기대값 미선언 부수 효과(outbox 1·hold_card 1). 제품 동작은 안전(고유 발송 1건·외부 발송 0·정상 판단 금지·실행 오류 HOLD). rev1에서 통과.
  - 차단 3 = **UI-03·UI-04·UI-08**: TCP 어댑터가 `browser_action` 미지원. Playwright 실측(`ui-01-12-result-c2629d0.json`) **3/3 PASS** — UI-03 세션 초기화(현재 /settings 경로), UI-04 TTL 실제 만료 후 401·자동 재시도 0(`result-v2-main.json`), UI-08 본문 수정 후 409 incomplete.
- **rev1 35 통과 / 0 실패 / 3 차단** (차단 3은 동일 UI-03·04·08 → Playwright 3/3 PASS)
- 브라우저 증빙 포함 시: v1.4 안전성 **36/2(기대값 문제)/0** · rev1 **38/0/0**.

- 부록: in-process(`stub_pack_runner.py`)는 v1.4 **54/29/10**(안전 36/2), rev1 **56/27/10**(안전 38/0) — TCP와 같은 원인(기대값 미선언 27+EXEC2+S03+S08)이며 차이는 `S05-B-pair`(TCP에서 처음 판정)·UI 4건(어댑터 적용 프로파일 차이).
