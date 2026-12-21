# 통합 인계 2 (2026-12-21 23시대) — #85 위 Draft #86·#87

#85 `91b76a2`는 그대로 보존(수정·강제 푸시 없음). 새 작업은 #85를 base로 하는 Draft PR 두 개예요.

| PR | 브랜치·SHA | 내용 | CI |
|---|---|---|---|
| #86 | `claude/v15-post85-hardening` `43c63a5` | 상용 차단 3건(푸시 SSRF·서비스 비용 한도·프록시 경고), 누락 산출물 복구(#21·27·44·55·80), 평가기 `--production-approval` | backend·frontend·validate 통과 |
| #87 | `claude/v15-voice-stages` `3fe503a` (#86 위) | 음성 3·4·5단계 | 통과 |

## 검증 (키 없음)
- 백엔드 Postgres 포함: #86 2,300+ 통과 / #87 2,314 통과 · PM 101 · 프런트 58 · ruff·eslint·tsc·build
- 평가(#86, `eval/results/2026-12-21/claude-rc86/`): 기본 stub 25/21/47·안전성 14/1/23 → 운영 승인 설정 27/23/43·안전성 16/2/20, TCP 0/1/92
- 미검증 안전성 23건: 통과 2(AUTH-08·EXEC-03), 실패 1(EXEC-01 미선언 outbox), 차단 20(평가기 조작 13·계약상 stub 불가 4·관측 부족 2… 표 참고)
- 브라우저: 음성 흐름(`docs/pm/qa/browser-voice-claude/`), 5개 폭 80회 가로 넘침 0
- LIVE·LangSmith Run 0건 · Docker 빌드 미검증(데몬 없음) · Render 미접속

## PM 결정·작업
1. 계약 제안 P-1~3 + EXEC-01 outbox 선언 여부, S03 관측 창
2. 서비스 하루 한도 값(기본 LLM 2,000회·200만 토큰·음성 500회) 승인
3. Render: 로그의 프록시 대역으로 `TRUSTED_PROXY_HOPS`·`TRUSTED_PROXY_CIDRS`
4. 키 입력(OpenAI·LangSmith) → LIVE 5건·목소리 4종 청취 비교·Run ID 기록
5. 제출 후보 선택: #85 그대로 / #86(보안·비용 보완) / #87(음성 포함, 실제 음성 미검증)
6. 듀엣 QA 보고서(01_QA_REPORT 등)는 저장소에 없어 받지 못했어요

## 정리 후보 PR (종료하지 않음, 근거만)
#81·#82는 #83 → #85에 그대로 포함(ancestry 확인). #31·#35 데이터는 #85에 포함. #21·27·44·55·80의 빠진 파일은 #86에 복구했으니 PM 확인 후 종료 가능.
