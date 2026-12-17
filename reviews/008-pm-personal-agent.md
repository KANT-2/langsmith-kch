# 008 PM Personal 판단 에이전트

## 요청 (사용자 대리 요청, 작성자 PM)

PR #20 Draft, head 444f42b. 사용자 전달 Claude 확인: 단독 245 passed, main 병합 324 passed, 계약 스크립트 각 6/6. 이는 작성자 측 보고이며 아래 독립 증거와 구별한다.

## 리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES** — 초안 허용 경계가 알 수 없는 ACTION 사유를 허용한다. 아래 검증은 부분 리뷰이며 나머지 안전성 확인 전 승인하면 안 된다.

🟠 `backend/app/agents/personal_entry.py:allows_draft`, `personal_grounding.py:grounding_required`: 실제 allows_draft 함수를 AST 추출해 내부 import만 제거하고 실제 규칙과 동일하게 closure_with_remaining만 필수인 grounding_required를 주입한 후 `allows_draft({"plan":{"decision":"ACTION","reason":"unknown"},"failure":None})` → True. 이유가 REQUIRED_SUPPORT에 없으면 grounding=None도 통과한다. PersonalResult.plan은 dict라 오타·새 사유를 스키마 수준에서 거르지 않는다. 이 예는 비정상/외부 구성 결과를 게이트에 전달한 반례이며 정상 notice graph가 unknown을 생성한다는 증거는 아니다. 승인된 ACTION 사유별 허용 목록과 근거 필수 여부를 명시하고 미등록 사유는 fail closed 해야 한다. `grounding={"ok":True}`도 독립 검증된 출처가 아니라 호출자가 구성한 값이면 그대로 신뢰하므로 host 경계에서 신뢰 객체의 출처도 보장해야 한다.

검증: [GitHub Actions run 49951367492](https://github.com/KANT-2/langsmith-kch/actions/runs/49951367492) 원본 backend 로그에서 head 444f42b7c26c7d7789f04bb3b970b1f2e23f5348을 main fa4f4ec6693d8895e2ca237ac647dcecfffbeb7a에 합친 가상 병합을 확인, ruff check 및 format 통과, pytest 324 passed / 57 subtests. 별도 WSL 실행은 Wsl/E_ACCESSDENIED로 불가. 단독 head 테스트 및 두 상태의 직접 실행은 못 했다.

미완료: 공용 enum에 없는 전체 reason 목록, 실제 grounding 의미론 반례, official 게이트의 전체 실패 경로, Deep Agents 하위 예산·재위임 런타임, 주입 및 테스트 표본의 독립 검증은 확인 못 했다. 계약 스크립트 직접 실행도 못 했다. 이 기록은 전체 6개 검토 항목을 다 통과했다는 뜻이 아니다. 실제 모델이나 LangSmith는 호출하지 않았다.
