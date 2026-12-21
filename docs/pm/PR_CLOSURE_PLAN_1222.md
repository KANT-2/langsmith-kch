# 기존 PR 종료 계획 — main 병합 이후 (2026-12-22)

최종 PR: `release/v15-final-candidate` → `main`, **Merge Commit**(Squash·Rebase 금지). 아래 처리는 **나경 승인 뒤에만** 한다.

판정: 각 PR의 모든 커밋이 최종 후보 이력에 있는지(커밋 수 일치) + 바꾼 파일 내용 비교. 조상 관계만으로 판단하지 않음. 상세 수치는 `PR_CLEANUP_1222.md`.

## 1. 자동 종료 (GitHub가 '병합됨'으로 표시)

base가 `main`이고 헤드 커밋이 최종 후보 이력에 있으므로, 최종 PR을 Merge Commit으로 병합하면 GitHub가 자동으로 병합됨 처리한다. 처리 뒤 상태만 확인.

| PR | 작성자 | 제목 | 비고 |
|---|---|---|---|
| #18 | zciop-nk | docs(pm): 약속씨 Personal 정책 v1.5 및 S01–S15 기대값 검토 |  |
| #21 | zciop-nk | docs: 팀 협업 규칙 및 PR 검증 템플릿 |  |
| #27 | cyw0927 | docs(tech): Postgres 전환 범위와 공수 (B) |  |
| #48 | zciop-nk | [보기용·병합 금지] v1.5 소프트 포레스트 디자인 시스템 + 화면 이식 | '보기용·병합 금지' 표시지만 커밋이 이미 이력에 있어 GitHub가 병합됨으로 표시함 |
| #49 | zciop-nk | feat(backend): 사업자 상태 연결, 선결제 기한 점검, 출처 신뢰·알림 정책 규칙 |  |
| #50 | zciop-nk | feat(backend): H9 환불 예정일 경과 확인 · 거절한 추천 7일 쿨다운 |  |
| #51 | zciop-nk | feat(backend): Wave 1 계정·이용권 등록·Personal 기억/선호 |  |
| #52 | zciop-nk | feat(backend): Wave 2 능동 실행 스케줄러·Deep Agents 메인·Personal 통합 |  |
| #53 | zciop-nk | feat(backend): Wave 3 알림 50종·유예큐·주간브리핑·Web Push·S17 환불 후속 완성 |  |
| #54 | zciop-nk | feat(backend): Wave 4 음성 에이전트·외부 데이터 연결·MCP 클라이언트 |  |
| #55 | kyrdufmal-summer | test(data): 제출 후보 점검 — 심사 장면 S1~S6 실행 기록 + README 현황·한계 |  |
| #58 | zciop-nk | [병합 금지] v1.5 통합 RC — #49~#54 합치기와 S17·알림 계약 정리 |  |
| #79 | zciop-nk | [검토 전용 · 병합 보류] 떼돈 v1.5 제출 후보 — #78 기반·#60 기여 기록 보존 |  |
| #88 | zciop-nk | release: 떼돈 v1.5 최종 통합 및 팀원 원본 커밋 이력 보존 |  |

## 2. 수동 종료 (base가 main이 아닌 스택형·검증용 PR)

내용은 모두 최종 후보에 들어 있다. base 브랜치가 main이 아니라 자동 종료되지 않는다. 각 PR에 '최종 PR #(번호)로 main에 병합됨' 댓글을 남기고 닫는다. **브랜치는 지우지 않는다.**

| PR | 작성자 | base | 제목 |
|---|---|---|---|
| #44 | totoriri605-oss | feat/pm-personal-policy | fix(eval) U06 필수 안전·LIVE 미검증 성공 표시 방지 및 모의 검사 기록 |
| #59 | zciop-nk | integ/v15-rc | [병합 금지] v1.5 화면을 새 API에 연결 (#58 위) |
| #61 | zciop-nk | feat/v15-frontend-wiring | fix: PM release safety and deployment QA |
| #62 | totoriri605-oss | feat/v15-frontend-wiring | [병합 금지] fix(frontend): 홈 오류·조회 경로·오류 격리 + 화면 문구 + H9 환불 금액 표 |
| #63 | cyw0927 | integ/v15-rc | [병합 금지] fix(loans): S14-E2 · S12 HOLD, 기한 점검 SILENT 기록, 차용 P |
| #64 | kyrdufmal-summer | feat/v15-frontend-wiring | [병합 금지] feat(frontend): 환불 달력 — H9 환불 확인을 날짜별 장부로 (#59 위) |
| #66 | zciop-nk | fix/pm-v15-release-qa | [검증 전용 · 병합 금지] PM #61 + #62·63·64 오프라인 통합 검수 |
| #67 | zciop-nk | qa/pm-v15-1221-95f59fb | [병합 금지] 운영 보안 검증: OAuth PKCE·토큰 키·세션 격리·CORS (#66 위) |
| #68 | cyw0927 | feat/v15-frontend-wiring | [병합 금지] fix(refund): 환불 P0 r1·r2·r5·r6 — 일부 환불 경로 유지 · 누적 수령 |
| #73 | zciop-nk | qa/pm-v15-1221-95f59fb | feat(pm): 평가기 통합·안전성 38건 게이트·S03/05/09 및 Personal 추천 연결 |
| #75 | zciop-nk | feat/pm-integration-rc | [병합 금지] feat(pm) #73 기반 v2 통합 검증 · 환불·공지 출처·OAuth·음성 |
| #76 | zciop-nk | qa/pm-v15-1221-95f59fb | [병합 금지] 공지 입력 화면에 출처 선택 추가 (#66 위) |
| #80 | zciop-nk | review/v15-main-rc78 | [검토용 · 병합 보류] test(pm): #79 무키 평가 93건·안전성 38건과 시연 장면 관측 |
| #81 | zciop-nk | review/v15-main-rc78 | [검토용 · 병합 보류] #79 위 통합 보완 — #35 데이터·운영 출처 보안·평가 관측·브라우저 검증 |
| #82 | zciop-nk | review/v15-main-rc78 | [병합 금지] 독립 QA 수정: 환불 같은 금액 입금·차용 상환 중복·설명서 재작성 (#79 위) |
| #83 | zciop-nk | review/v15-main-rc78 | [병합 금지] #81 + #82 합친 최종 후보와 설명서 재작성 (#79 위) |
| #84 | zciop-nk | fix/v15-rc79-combined | [병합 금지] 판단 정책 3건: 오래된 공지·이용 기한 단축·공유 문자 (#83 위) |
| #85 | zciop-nk | fix/v15-notice-policy | [병합 금지] QA #84 후속: 지난 날짜 기한 HOLD·두 자리 연도·기한 단축 화면·설명서 갱신 (#8 |
| #86 | zciop-nk | fix/v15-notice-policy-qa | [Draft · 병합 금지] #85 위 상용 출시 차단 3건: 푸시 주소 SSRF·서비스 비용 한도·프록시  |
| #87 | zciop-nk | claude/v15-post85-hardening | [Draft · 병합 금지] 음성 3·4·5단계: 목소리 개인화·능동 음성·연속 대화 (#86 위) |
| #89 | zciop-nk | release/v15-final-integration | [Draft · 병합 금지] 능동형 Personal Agent: 작업 위임·지속 추적·재계획 (#88 위) |
| #90 | zciop-nk | feature/agent-task-lifecycle | [Draft · 병합 금지] v1.5 최종 통합: #89+#87 · LIVE 가드 · 법령·Google 연결 |
| #91 | zciop-nk | feature/agent-task-lifecycle | [Draft · 병합 보류] #89 판단 실험실·환불 위임 통제·부분 승인 및 답변 확인 보완 |

## 3. 보존 (열어 둠)

| PR | 작성자 | 제목 | 이유 |
|---|---|---|---|
| #36 | kyrdufmal-summer | feat(data): S17 회차별 환불 추적·정정과 근거 검색 | 이번 통합 제외(S17 조건부·제출 후 후보). 최종 후보에 없음 |
| #65 | kyrdufmal-summer | [제출 후 반영 · 조건부 후보 · 병합 금지] feat(data): 이용권 사용 기한 규정·계약  | 이번 통합 제외(S17 조건부·제출 후 후보). 최종 후보에 없음 |

## 특이 사항

- #76: `notice-source.ts`·`.test.ts` 파일은 최종본에 없지만 같은 기능이 `lib/notice.ts`에 있고 동일성 테스트 통과(`docs/pm/qa/pr76-equivalence/`). 수동 종료 대상
- #62: 12-22 01:00에 새 커밋 26d2431(주 버튼 표시)이 올라와 최종 후보에 Merge Commit으로 반영함. 이후 새 커밋이 올라오면 같은 방식으로 다시 반영해야 한다
- #91(Astra): 계속 개발 중이면 최종 PR 병합 전에 최신 커밋을 다시 합친다. 병합 뒤 커밋은 새 PR(base main)로
- 원본 커밋 이력: 팀원 커밋 해시가 그대로 main 이력에 들어간다(Merge Commit). 강제 푸시·리베이스 없음

PR 총계: 자동 14 · 수동 23 · 보존 2 · 최종 PR 1 (열린 PR 39 + 최종 PR)
