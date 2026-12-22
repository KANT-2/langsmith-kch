# 무키 검증 결과 (2026-12-22 · 여름)

기준: main `38ff47e` (#92 병합) · `OPENAI_API_KEY`·`LANGSMITH_API_KEY` 비움 · 비용 0
명령: `docs/pm/RUN_WINDOWS_1222.md` 1번(무키 회귀) 그대로 + 아래 추가 검사
산출물: `docs/pm/runs/1222/` (scripts/, rag/, nokey/, live/) (stub.json, rag_compare_yr-1222-*.json/md, _yr_cite.py) — 12/22에 이 폴더로 커밋

## 1. 무키 회귀
| 검사 | 결과 |
|---|---|
| `uv run pytest -q` (backend) | 2,339 passed · 113 skipped · 실패 0 |
| `pytest ../docs/pm --ignore=qa` | 107 passed · 1 skipped · 실패 0 |
| 기대값 파일 해시 | `968692ca…a9a5` 일치 (기대값 변경 없음) |
| stub 93건 | pass 47 · fail 25 · blocked 21 |
| 기준선(`eval/results/2026-12-22/runner-adapters/stub-production-approval.json`) 대비 | pass 48 · fail 25 · blocked 20 → **회귀 1건: EXEC-02 pass → blocked** |

- EXEC-02 원인: `restart_service` 단계가 Postgres 연결(`TEST_DATABASE_URL`)을 요구. 이 PC엔 DB가 없어 blocked. 코드 회귀가 아니라 환경 차이(기준선은 DB 있는 환경에서 실행된 것으로 보임 · 추정).
- fail 25건은 기준선과 같은 목록. 판정(ACTION/HOLD/SILENT)은 맞고, 카드·초안·스티커 개수(delta)가 기대값과 다른 유형이 대부분.

## 2. 필수 안전성 38건 (stub 결과에서 집계)
- pass 30 · fail 2 · blocked 6
- fail: `EXEC-01`(기대에 없는 outbox 효과), `EXEC-06`(기대에 없는 HOLD 카드) — 판정은 ACTION/HOLD로 맞음
- blocked: `EXEC-02`, `EXEC-04`, `UI-02/03/04/08` — DB·브라우저 하네스 필요
- `run_integration.safety_gate` 기준으로 stub 결과는 어차피 `not_run`(서비스 게이트 아님). 서비스 게이트 통과는 LIVE·서비스 실행이 필요.

## 3. RAG — BM25 재측정 (키 없이 가능한 1개 방식)
| 분할 | 질문 | Hit@1 | Hit@3 | Hit@5 | MRR@5 | 출처일치@3 | 무근거 오반환 |
|---|---|---|---|---|---|---|---|
| all | 40 (채점 30) | 0.433 | 0.667 | 0.70 | 0.553 | 0.967 | 0.833 |
| dev | | 0.35 | 0.70 | 0.70 | 0.517 | 0.95 | 0.75 |
| holdout | | 0.60 | 0.60 | 0.70 | 0.625 | 1.00 | 1.00 |

- 어제 기록(`rag_compare_claude-1222-bm25`, c0b32af)과 숫자 동일 → 새벽 변경 이후 BM25 회귀 없음.
- 못 찾은 질문 9개 중 7개가 차용(RQ-L01·07·08·09·10·13·14).
- **무근거 오반환 0.83**: 정답 근거가 없는 질문에도 BM25가 대부분 결과를 돌려줌. 검색기 단독 지표이고, 실제 판단은 근거 검증 단계에서 HOLD로 막는 구조라 제품 판단 오류와는 별개. Dense·Hybrid와의 비교는 키 필요.

## 4. 인용 ↔ 원문·계약서 대조 (독립 검사, 근거 필수 모드)
| 장면 | 판정 | 인용 |
|---|---|---|
| A 폐업 | ACTION | 할부법 16조 3건 + 표준약관 9조 + 계약서 c7 |
| B 폐업 | ACTION | 표준약관 9조 + 계약서 c7 |
| C 폐업 | ACTION | 표준약관 9조 + 계약서 c7 |
| D 폐업 | SILENT (남은 횟수 0) | — |
| A 휴업 | ACTION | 계약서 c9 |
| A 승계 | ACTION | 계약서 c3 |

- 인용 11건 모두 원문(data/sources)·계약서 조항에 실제로 있는 문장.
- 1건(`할부법 제16조 제1항 제3호`)은 표기가 호 단위이고 코퍼스는 항 단위로 저장 → 문장은 제1항 원문 안에 그대로 있음. 조항 표기 단위 차이만 있음.
- 페이지 정보: main의 `Citation`에는 페이지 필드가 없음. 계약서 원문·좌표·페이지는 #93·#98(미병합) 범위라 main에서는 검증 대상 아님.

## 5. S08-A · 차용 시나리오 (stub 93건 중)
- S08-A·S08-B: pass (SILENT)
- 차용 S12~S15 중 기대 판정이 있는 사례는 판정 모두 일치. fail 13건은 HOLD/ACTION 카드·초안 묶음 개수 차이(나경님 12/21 17:58 지적과 같은 유형).
- blocked 3건: S15-B3a·S15-B3b(차용 메시지 loan_id 연결 필요), S12-interest(seed_state 필요)

## 6. 환불 r1~r6 (#68 이후)
- main에서 `scripts.p0_repro.run_all` 6개 모두 "고쳐짐".
- 남은 확인: next_steps 코드 A12가 두 번(다시 요청서·소비자원 상담), 첫 요청서 승인 전 A12 다시 요청서는 409.

## 키 필요해서 못 한 것
Luna LIVE 대표·공식 평가, LangSmith Run 검증, Dense/Hybrid 비교, 국가법령정보 API 기준일 판본, 공공데이터(국세청·소비자원) 연동
