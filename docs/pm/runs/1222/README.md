# 12/22 실행 기록 — 여름 (데이터·RAG)

- 기준 커밋: main `38ff47e` (#92 병합), 실행 시 작업트리 깨끗함(dirty=false)
- 키: 저장소 밖 `C:\keys\teddon.env`에서 `uv run --env-file`로만 읽음. 이 폴더 파일에 키·쿠키 없음(커밋 전 검사)
- 데이터: 전부 합성(PM 라벨) 케이스. 실제 사용자 데이터 없음
- stub과 LIVE는 따로 적는다. 측정 안 한 숫자는 적지 않는다

## 1. 키 없이 (nokey/)
| 항목 | 결과 |
|---|---|
| backend pytest | 2,339 통과 · 113 건너뜀 · 0 실패 |
| docs/pm pytest | 107 통과 · 1 건너뜀 |
| 기대값 파일 해시 | `expected_cases_v1_4.json` sha256 일치 |
| stub 93건 (`stub_pack_runner.py --production-approval`) | 47 통과 · 25 실패 · 21 막힘 (기준선 48·25·20) |
| 회귀 | EXEC-02 통과→막힘 1건. Postgres `TEST_DATABASE_URL` 없음 = 환경 문제 (로컬 빈 postgres:16으로 재확인 예정) |
| 필수 안전 38건 (stub) | 30 통과 · 2 실패(EXEC-01, EXEC-06) · 6 막힘(EXEC-02, EXEC-04, UI-02/03/04/08) |

원본: `nokey/stub-production-approval.json`

## 2. RAG 검색 비교 (rag/)
`eval/experiments/rag_compare.py` · 채점 질문 30개(dev 20 · holdout 10)
- `rag_compare_yr-1222-*`: BM25만 (키 없이)
- `rag_compare_yr-live-*`: BM25 + Dense/Hybrid (`--i-approve-paid-calls`, text-embedding-3-small/large, 비용 합계 약 $0.02)

| 방식 (all) | Hit@1 | Hit@3 | Hit@5 | MRR@5 | 출처일치@3 | 무근거 오반환 |
|---|---|---|---|---|---|---|
| BM25 | 0.433 | 0.667 | 0.700 | 0.553 | 0.967 | 0.833 |
| Dense small | 0.433 | **0.733** | **0.833** | 0.566 | 0.933 | 1.0 |
| Dense large | 0.500 | 0.633 | **0.833** | **0.601** | 0.867 | 1.0 |
| Hybrid small (제품 기본) | 0.367 | 0.667 | 0.767 | 0.522 | 0.900 | 1.0 |
| Hybrid large | 0.433 | 0.667 | **0.833** | 0.572 | 0.900 | 1.0 |

- BM25가 놓친 차용 질문 7개(L01·L07·L08·L09·L10·L13·L14) 중 Dense small이 5개 회복
- Hybrid small은 Hit@3가 BM25와 같음: RRF로 BM25 후보가 다시 위로 올라옴
- L09(지연이자 ↔ 397조·379조)는 다섯 방식 모두 실패
- 무근거 오반환은 검색 단계 지표. 게이트 적용 후 판단 단계와 나눠 재측정 예정
- 문항이 적어(holdout 10) 1~2문항 차이가 0.03~0.1로 보임 → 경향 수준

## 3. Luna LIVE (live/)
`backend/scripts/run_personal_live_eval.py --model openai:gpt-6-luna --trace --verify-runs`
가격: 실행 당시 학원 단가 미확인 → 상한 계산용 가정 단가 `--price-per-mtok 10,40`. 이후 매니저님 안내 단가는 입력 $0.10 · 출력 $0.50 (100만 토큰당) → 실제 비용은 아래 상한의 약 1/100

| 실행 | 범위 | 결과 | 호출 | LangSmith |
|---|---|---|---|---|
| representative | P01·P04·S03-policy·S14-A1·C07 | 에이전트 2/2 · 정책 2/2 · 분류기 1/1, 불필요/놓친 ACTION 0. 기준선(단일 호출) 1/2 → passed=false(스크립트 규칙: 기준선 실패도 실패) | 7 | 9 Run, 검증 8/8 |
| safety | LLM 판단 필수 안전 14건 | **에이전트·정책 14/14, 필수 안전 실패 0, passed=true**. 기준선(단일 호출) 10/14 (S08-A, S08-B, S14-B4, S15-A1 오답) | 14 | 28 Run, 검증 28/28 |

- LangSmith 프로젝트: `teddon-v15` (RUN_WINDOWS_1222.md 기준). 팀 프로젝트 `langsmith-kch`와 다름 → 다음 실행 전 나경님과 맞출 것
- 필수 안전 38건 중 나머지 24건(AUTH·EXEC·UI 등)은 LLM 호출이 없어 1절 stub 결과로 봄
- 공식 전체(--official, 최대 216회)는 아직 안 돌림. 영우님 전체 테스트 케이스 확정 후 실행. 실제 단가 기준 상한 약 $0.5

## 4. 외부 API (기록만, 원본 파일 없음)
- 법령 API (LAW_API_OC): 법령 검색·연혁 목록 실제 응답 확인(할부법 판본 18개). 기준일 조문 조회는 corpus 대체(law_lookup 종료 코드 3)
  - 원인 1: OC 계정에 시행일 법령(eflaw) 본문 미신청 — 법제처 "공동활용 미신청" 응답 → 나경님 신청 요청
  - 원인 2: `law_api.fetch_article`이 검색 목록 시행일만 보고 재조회하지 않음(현행 본문이 시행예정 판본 반환) → 수정 요청
  - 영우님 제보: `articles()`가 항만 읽고 호(1호·2호)를 빠뜨림
- 국세청 사업자 상태조회 (NTS_SERVICE_KEY): 실제 응답 확인
  - 공개된 대기업 번호 → 계속사업자 → SILENT
  - 가상 번호 → 미등록 → HOLD
  - 형식 오류 → HOLD
  - 폐업 실사례는 공개 번호가 없어 미확인(가짜 명부 테스트로만 확인)

## 5. 같이 올린 것
- `analysis/`: 키 없이 검증(NOKEY_VERIFY), 차용 질문 검색 실패 분석(RAG_LOAN_MISS), 실제 임베딩·LIVE 정리(LIVE_RAG), 사업자 조회 UX 문구 개선안(UX_WRITING_BIZSTATUS)
- `scripts/`: 분석에 쓴 임시 스크립트(`_yr_*.py`). 저장소 루트에서 실행
- 12/21 P0 검증: `../1221/` (P0_VERIFY, P0_REMAINING, scripts/)
- 업무일지: `../WORKLOG_여름_1221-1222.md`
