# 평가 (eval/)

정상 기대 93건과 필수 안전성 38건(93건에 포함)의 기대값은 `docs/pm/expected_cases_v1_4.json`에 있어요.
sha256 `968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5`, 이번 통합에서 바꾸지 않았어요.

## 실행

```sh
cd backend
uv sync
# ① stub/정책 수준: in-process ASGI, 결정적 정책, 키 없음 (실모델·UI·배포 아님)
uv run python ../docs/pm/stub_pack_runner.py --backend . > ../eval/results/stub-pack.json
# ② 엄격한 TCP 수준: 로컬 서버를 띄워 관측한 값만 판정 (관측 못 한 효과는 blocked)
uv run python ../docs/pm/api_acceptance_v14.py --backend . > ../eval/results/native-tcp.json
# PM 단위 시험
uv run python -m pytest ../docs/pm/test_*.py -q
```

미실행·차단은 통과로 세지 않아요. 실행 수 = pass + fail, 통과율 = pass / 93.

## 2026-12-21 결과 (통합 RC `integ/v15-rc`, 키 없음)

| 실행기 | 93건 pass / fail / error / blocked | 안전성 38건 pass / fail / blocked | main 대비 |
|---|---|---|---|
| ① stub 정책 수준 (차용 라우트 연결 후) | 32 / 14 / 0 / 47 | 16 / 0 / 22 | 회귀 0 (main 32 / 13 / 0 / 48, S14-A5만 blocked→fail) |
| ② 엄격한 TCP | 0 / 2 / 0 / 91 | 0 / 0 / 38 | 회귀 0 (main과 같음), 이름 붙은 검사 9개 중 8개 통과 |

결과 원본: `eval/results/2026-12-21/`.

### 실패 14건
- 결정·이유·관찰값은 맞고 manifest에 없는 효과(카드·초안 수)가 나와 실패 9건: S13-A, S13-B1, S13-B2, S13-B3, S13-hash, S13-version, S14-A5, S14-E3, QUALITY-05
- 실제 결정 불일치 1건: S14-E2 (기대 HOLD paid_claim_unverified, 관찰 SILENT duplicate_event). `app/loans/service.py` 기한 점검이 입금 확인 필요 표시를 넘기지 않음. manifest에도 "정책 합의 필요"
- 이전부터 있던 4건(main과 같음): S03, S09-B(PM 최신 정책과 원본 기대 차이), S05-goal-continue, S05-goal-end

### 차단 47건
차용 메시지 접수 라우트 없음(16), 브라우저 조작·UI(여러 건), 기한 tick이 "사건 없음"을 이유 없이 돌려줌(8, 모두 안전성), 상환 금액 불일치를 422로 거절(2), 이자 근거 없는 약속 시작 상태(1) 등. 자세한 이유는 결과 JSON의 `missing`·`reason`.

## 2026-12-21 오후 재실행: 기준 SHA와 실행기를 나눠서

실행기는 #66 `17ad700`의 `docs/pm/stub_pack_runner.py`(sha256 `cabe208f…`)와 `api_acceptance_v14.py`(`f4c58aae…`)를 그대로 썼어요. #66 CI의 평가 작업과 같은 방식(각 SHA의 `backend`에서 같은 실행기 실행)이고 숫자도 CI 로그와 같아요. 원본: `eval/results/2026-12-21/runner-17ad700/`.

| 기준 SHA | 정책 수준 93건 pass / fail / 차단 | 정책 수준 안전성 38건 | 엄격한 TCP 93건 · 38건 |
|---|---|---|---|
| main `d85cb51` | 12 / 13 / 68 | 2 / 2 / 34 | 0 / 2 / 91 · 0 / 0 / 38 |
| #58 `b182626` | 12 / 16 / 65 | 2 / 2 / 34 | 0 / 2 / 91 · 0 / 0 / 38 |
| #66 `17ad700` | 20 / 18 / 55 | 10 / 2 / 26 | 0 / 2 / 91 · 0 / 0 / 38 |

- main에서 통과하던 사례가 떨어진 것은 두 후보 모두 0건이에요.
- 위의 32 / 14 / 47은 #58 시점 실행기(`2489c840…`) 결과예요. 실행기가 달라서 이 표와 섞어 비교하지 않아요.

### #66 차단 55건 사유 (정책 수준 실행기, 첫 번째 누락 기능 기준)
| 사유 | 건수 |
|---|---|
| 실행기가 카드·효과 수를 관측하지 못함 (`delta.action_card` 등) | 18 |
| 차용 메시지 접수(`submit_loan_message`)를 실행기가 재현 못 함 | 12 |
| 브라우저 조작이 필요한 화면 사례(`browser_action`) | 12 |
| 경로 해결 기록 3, 재실행 비교 2, 약정 추가·상태 시드·소유자 호출·세션 삭제·추적 점검·서버 재시작·승인 시계·목표 변경 각 1 | 13 |

main·#58에는 기한 점검이 결정·이유를 남기지 않아 관측 못 한 10건이 더 있어요(#66에서 풀림). 엄격한 TCP의 차단 91건은 실행 가능한 검사가 없는 사례 84건과 효과 미관측 7건이에요. 모델 키가 없어서 차단된 사례는 없어요.

## LIVE (실모델 + LangSmith)
아직 실행하지 않았어요. 실행 명령과 필요한 환경변수는 `docs/submission/LIVE_RUNBOOK.md`. 실제로 실행한 Run ID만 `docs/traces/`에 기록해요.

---

## 검색 평가 (#35 여름, 통합 브랜치에서 병합)


### 검색 비교 실험 (Advanced RAG: BM25 vs Dense vs Hybrid)

```bash
# 저장소 루트에서. 검색기(app.rag)와 코퍼스(data/sources)가 있는 상태에서
uv run --project backend python eval/experiments/hit_at_3.py --tag <꼬리표>
uv run --project backend python eval/experiments/hit_at_3.py --split dev --modes bm25,hybrid
```

- 같은 corpus · 같은 질문 · k=3 · 같은 필터(`applies_to` · `as_of`)로 세 방식을 돌린다
- 결과: `eval/results/hit_at_3_<split>_<꼬리표>.json`(문항별 반환·순위·실패 사례)과 `.md`(표)
- Dense를 못 쓰면(임베딩 키 없음) `미측정`과 사유를 적는다. hybrid가 bm25로 내려가 실행되면
  hybrid 수치로 쓰지 않고 `미측정`으로 적는다
- `LANGSMITH_API_KEY`가 있으면 데이터셋(`yaksokssi-retrieval-v1`)과 mode별 실험을 올린다

### 지표

| 지표 | 정의 |
|---|---|
| Hit@3 | 정답 조항이 코퍼스에 있는 문항 중, 상위 3개 안에 정답 조항(또는 그 항·호 청크)이 있는 비율 |
| MRR@3 | 첫 정답 순위의 역수 평균 (3위 밖이면 0) |
| 근거 없는 질문 오반환율 | `answerable=false` 문항에서 1건 이상 돌려준 비율 |
| 시행일 위반 행 | `as_of`에 효력이 없는 판본을 돌려준 행 수 |
| 정답 조항 코퍼스에 없음 | 정답 ID가 코퍼스에 하나도 없어 Hit 분모에서 뺀 문항 (코퍼스 보강 목록) |

### 문항 (`datasets/retrieval_questions.json`)

- 40문항: 선결제 18 · 차용 16 · 근거 없음 6. dev 27 / holdout 13 (family 단위 분리)
- 정답 ID는 코퍼스 계약 `<source_id>:art<조>[-p<항>][-i<호>]`. 조 단위 정답은 그 조의 항·호도 정답
- `<source_id>:`로 끝나는 정답은 조항 ID가 아직 없어 문서 단위로 맞춘다 (표준약관·분쟁해결기준·안내)
- 문항의 가정 source_id가 코퍼스와 다르면 `datasets/source_id_aliases.json`에 적는다
- holdout은 파라미터·임계값 조정에 쓰지 않는다
