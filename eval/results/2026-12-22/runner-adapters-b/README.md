# 2026-12-22 평가 어댑터 보완 결과 (feat/v15-eval-adapters, base #93 c0101c6)

키 없음 · 규칙 stub · 외부 발송 0 · 로컬 PostgreSQL 16.2 포함.

| 파일 | 실행 | 결과 |
|---|---|---|
| `stub-production-approval.json` | stub_pack_runner --production-approval, v1.4(동결) | 53 / 25 / 15 (오류 0), 필수 안전성 36 / 2 / 0 |
| `stub-production-approval-rev1.json` | stub_pack_runner --production-approval --manifest expected_cases_v1_5_rev1.json | 55 / 23 / 15, 필수 안전성 38 / 0 / 0 |
| `gate-v14.json` | regression_gate.py (기준선 runner-adapters/stub-production-approval.json) | 회귀 0, 신규 통과 EXEC-04·UI-02·UI-03·UI-04·UI-08 |
| `tcp.json` | api_acceptance_v14.py (실제 로컬 TCP) | 6 / 3 / 84, 필수 안전성 5 / 0 / 33, named 10/11 |
