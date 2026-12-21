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

## LIVE (실모델 + LangSmith)
아직 실행하지 않았어요. 실행 명령과 필요한 환경변수는 `docs/submission/LIVE_RUNBOOK.md`. 실제로 실행한 Run ID만 `docs/traces/`에 기록해요.
