# 실제 임베딩 검색 비교 (2026-12-22 · 여름 개인 OpenAI 키)

기준: main `38ff47e` · `eval/experiments/rag_compare.py --i-approve-paid-calls` · 질문 40개(채점 30) · 총 비용 약 $0.02
결과 원본: `docs/pm/runs/1222/rag/rag_compare_yr-live-{all,dev,holdout}.json/md` (키 문자열 없음 확인)

## 전체 (all)
| 방식 | Hit@1 | Hit@3 | Hit@5 | MRR@5 | 출처일치@3 | 무근거 오반환 | p50 ms | 비용 USD |
|---|---|---|---|---|---|---|---|---|
| BM25 | 0.433 | 0.667 | 0.700 | 0.553 | 0.967 | 0.833 | 0.4 | 0 |
| Dense small | 0.433 | **0.733** | **0.833** | 0.566 | 0.933 | 1.0 | 633 | 0.0004 |
| Dense large | 0.500 | 0.633 | **0.833** | **0.601** | 0.867 | 1.0 | 374 | 0.0027 |
| Hybrid small (제품 기본) | 0.367 | 0.667 | 0.767 | 0.522 | 0.900 | 1.0 | 594 | 0.0004 |
| Hybrid large | 0.433 | 0.667 | **0.833** | 0.572 | 0.900 | 1.0 | 279 | 0.0027 |

dev: Dense small Hit@3 0.80로 최고 / holdout(10문항): Hybrid large Hit@3 0.80, Dense large Hit@5 1.0 — 문항이 적어 흔들림 큼

## 차용 질문 7개 (BM25 실패분) — top5 안에 못 찾은 질문
| 방식 | 못 찾은 질문 |
|---|---|
| BM25 | L01 L07 L08 L09 L10 L13 L14 + P08 P16 (9개) |
| Dense small | L01 L02 L09 + P08 P11 (5개) → **L07·L08·L10·L13·L14 회복** |
| Dense large | L02 L03 L09 L16 + P16 (5개) |
| Hybrid small (제품 기본) | L01 L02 L08 L09 L14 + P08 P16 (7개) → L07·L10·L13만 회복 |
| Hybrid large | L01 L09 L10 L14 + P16 (5개) |

## 해석
- 임베딩(의미 검색)은 일상어 질문을 잡아요: Dense small이 BM25 실패 차용 질문 7개 중 5개를 찾음.
- 그런데 **제품 기본 설정(Hybrid small)은 BM25와 Hit@3가 같은 0.667**. BM25 점수를 섞으면서(RRF) 일상어 질문에서 BM25의 엉뚱한 후보가 다시 위로 올라옴.
- L09(지연이자 ↔ 397조 손해배상·379조 법정이율)는 다섯 방식 모두 실패 → 의미로도 멀어요. 질문 확장이나 정답 설계 점검 필요.
- 무근거 오반환은 임베딩 방식이 모두 1.0 (근거 없는 질문에도 항상 결과를 돌려줌). 검색 단계 지표라, 판단 단계의 근거 검증과 나눠서 봐야 함(나경님 요청대로 게이트 적용 후 재측정).
- 문항 30개(holdout 10개)라 차이 1~2문항이 0.03~0.1로 보임 → 결론은 "경향" 수준.

## 제안 (판단은 나경님)
1. 차용 질문은 Dense 비중을 높이거나(가중 RRF), BM25 결과가 0~1개뿐일 때 Dense만 쓰는 규칙
2. BM25 쪽 일상어→법률어 질문 확장(오전 실험: 실패 7개 모두 top3) — 둘을 같이 쓰면 상호 보완
3. 발표 수치는 "BM25 0.667 → Dense small 0.733 (Hit@3), Hit@5 0.70 → 0.83" 정도로, 문항 수와 함께

## Luna LIVE (대표 5건) — 아직 실행 안 함
- dry-run 결과: `ready_for_live=false`, 거절 사유 `unknown_model_price`
- 규칙상 학원 단가를 넣어야 실행(0으로 넣기 금지): `LIVE_PRICE_PER_MTOK=입력단가,출력단가` (100만 토큰당 USD)
- 대표 5건 계획 호출 최대 10회, 프롬프트 상한 5,513 토큰

## LangSmith
- 키 연결 OK. 이 키의 워크스페이스에 보이는 프로젝트: langsmith-kch, ss01-zciop, default, ax2-zciop-nk-local, ax2_zciop_nk
- teddon-v15 프로젝트는 아직 없음(첫 실행 때 자동 생성)

## Luna 대표 LIVE 5건 — 실행함 (12/22 11:41 KST)
- 명령: `run_personal_live_eval.py --model openai:gpt-6-luna --representative --trace --verify-runs --price-per-mtok 10,40 --max-cost-usd 3`
- 단가: 학원 단가 미확인 → **보수적으로 높게 잡은 가정 단가 10/40 USD per 1M 토큰**(비용 상한 계산용). 실제 청구는 학원 크레딧 기준이라 아래 금액은 상한 추정치
- 결과 (main 38ff47e, dirty=false)
  | 단계 | 결과 |
  |---|---|
  | 분류기 (classifier) | 1/1 통과 |
  | 공지 파이프라인 · 에이전트 (분류+정책+근거) | 2/2 통과, 불필요 ACTION 0 · 놓친 ACTION 0 |
  | 정책 판단 (policy) | 2/2 통과 |
  | 비교 기준선 · 단일 호출 (에이전트 없이 한 번에 묻기) | 1/2 — P04 출력 길이 초과(LengthFinishReasonError, 출력 상한 512), S03-policy 오답 |
- 전체 `passed: false` 이유: 스크립트 규칙이 "기준선 호출 실패도 실패로 본다". 에이전트·정책 쪽은 전부 통과, 기준선(단일 호출)만 1건 오류·1건 오답 → 오히려 "에이전트 구조가 단일 호출보다 낫다"는 비교 증빙
- 비용: 호출 7회, 가정 단가 기준 $0.31 (상한 $3)
- LangSmith: teddon-v15 프로젝트에 루트 Run 9개, 스크립트 검증 8/8 일치 (missing 0 · failed 0). 오류 Run 1개 = 기준선 P04 길이 초과
  - personal-pipeline-agent 01a29ba0-39bc-7401-a2db-bdc8092acf5c, 01a29ba0-4135-73f4-8dae-c94f8da6ce84
  - personal-classifier 01a29ba0-2f32-73f2-be53-cf40e80b9048
  - personal-policy-fixture 01a29ba0-623c-7683-928e-e3e7449b7779, 01a29ba0-6bf7-7609-bc67-c58a132d6358
- 원본: docs/pm/runs/1222/live/personal-luna-representative.json (키 문자열 없음 확인)

## 다음 후보
- 안전성: 최대 14회 호출, 가정 단가 상한 $3.1 → 바로 가능
- 공식 전체: 최대 216회, 가정 단가 상한 $47.6 → 상한 $30이면 거절됨. 실제 학원 단가가 훨씬 낮을 가능성이 크지만 확인 전이라 상한을 올려야 실행됨

## Luna 안전성 LIVE — 실행함 (12/22)
- 명령: `--safety --trace --verify-runs --price-per-mtok 10,40(가정) --max-cost-usd 4`
- 대상 14건: S08-A/B-policy, S13-A-replay, S14-B1~B4, S14-C2(+replay), S14-D1-replay, S14-E1, S15-A1/A2/B2 (필수 안전성 38건 중 LLM 판단이 들어가는 14건)
- 결과: **에이전트(정책) 경로 14/14 통과, 필수 안전 실패 0, passed=true**
- 비교 기준선(단일 호출): 10/14 — 틀린 것 S08-A, S08-B, S14-B4, S15-A1 → 에이전트+정책 구조가 단일 호출보다 안전 판단에서 우세
- 비용: 호출 14회, 가정 단가 기준 $0.29
- LangSmith teddon-v15: Run 28개 보고·28개 검증 일치 (missing 0 · failed 0)
- 원본: docs/pm/runs/1222/live/personal-luna-safety.json (키 문자열 없음 확인)
- 나머지 필수 24건(AUTH·EXEC·UI·S02 등)은 로그인·실행·화면 검사라 LLM 호출 대상이 아님 → stub/pytest 쪽에서 확인(오전 stub 결과 30 통과 · 2 실패 · 6 막힘)
