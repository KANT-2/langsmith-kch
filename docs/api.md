# 백엔드 API (화면 연결용)

담당: 테크 리드. 데이터 모양은 [`docs/schemas/`](schemas/) (필드 snake_case, 돈은 원, 날짜 `YYYY-MM-DD`).
지금 판단은 **가짜 파이프라인**(AI 없이 고정 규칙)이고, 저장은 **메모리**라 서버를 다시 켜면 사라집니다. 주소와 응답 모양은 진짜 그래프·DB로 바꿔도 그대로입니다.

## 로컬 실행

```bash
cd backend
FIXTURES_DIR=$PWD/tests/fixtures uv run uvicorn app.main:app --reload   # 사용자 A 예제로 시작
```

`FIXTURES_DIR`을 안 주면 `data/fixtures/`의 이용권을 읽습니다. API 문서: http://localhost:8000/docs

## 흐름

```
POST /api/notices            → 202 { notice_id, case_id, case_url, stream_url }
GET  /api/cases/{id}/stream  → SSE 진행 단계 … case.done
GET  /api/cases/{id}         → 200 Case   (처리 중이면 202 {"status":"running"})
GET  /api/cases/{id}/drafts  → Draft[]
POST /api/drafts/{id}/approve | reject     PUT /api/drafts/{id} {"body"}
GET  /api/outbox · /api/records?case_id= · /api/passes
```

## 공지 보내기

`POST /api/notices`

```json
{ "pass_id": "pass-a", "body": "12월 15일부로 운영을 종료합니다.", "channel": "group_chat" }
```

정정 공지는 `"corrects_notice_id": "<원래 notice_id>"`를 붙입니다. 새 공지가 오면 그 이용권의 **대기 중 요청서는 모두 무효**(`invalidated`)가 되고, 새 사건의 `supersedes_case_id`에 옛 사건이 들어갑니다 (S03).

## 진행 단계 (SSE)

`GET /api/cases/{case_id}/stream` — `event:` 이름과 `data:` [`ProgressEvent`](schemas/ProgressEvent.schema.json)

`event.received → precheck.done → contract.read → rules.search → verify.done → draft.ready → case.done`

- 사전 확인에서 멈추면 `precheck.done` 다음 바로 `case.done`, 분류에서 멈추면 중간 단계가 빠집니다
- `case.done`의 `detail` = 판정(`ACTION`/`SILENT`/`HOLD`). 받으면 `GET /api/cases/{id}`로 사건을 불러옵니다
- `case.error`: 실패. `detail`에 안내 문구. 다시 시도 버튼
- 늦게 연결해도 지나간 단계부터 다시 보냅니다. **끊기면** `GET /api/cases/{id}`를 2초마다 → 200이면 멈춤 (202 처리 중, 500 실패)

## 승인 · 거절 · 본문 수정

| 요청 | 성공 | 실패 |
|---|---|---|
| `POST /api/drafts/{id}/approve` (보내는 값 없음) | 200 Draft `status: "mock_sent"`. 다시 눌러도 200 같은 결과, 모의 발송함 1건 | 409 `stale`, 409 `rejected` |
| `POST /api/drafts/{id}/reject` | 200 Draft `status: "rejected"` | 409 `already_sent`, 409 `stale` |
| `PUT /api/drafts/{id}` `{"body": "…"}` | 201 **새** Draft (`origin: "user_edit"`, `supersedes_draft_id`). 옛 것은 `superseded` | 422 `banned_words`(`words`), 422 `invalid_body`, 409 `not_editable`, 409 `stale` |

실패 본문: `{ "error": "<코드>", "draft": {…지금 상태}, "new_case_id": …, "new_draft_id": … }`

- **`stale`**: 승인 직전에 다시 확인해 보니 공지·계약·결제·이용 기록이 바뀌어 무효. `new_case_id`(정정 사건)나 `new_draft_id`(고친 요청서)를 다시 불러옵니다
- 버튼은 누른 직후 비활성화해 주세요 (서버도 중복을 막지만 화면이 깔끔해집니다)
- 본문 검사는 `backend/app/verify/wording.py` (= `frontend/lib/copy.ts`의 금지어). 인용·증빙은 고칠 수 없고 그대로 옮겨집니다

## 경로 규칙 (가짜 파이프라인에도 적용)

- 카드사: 카드 할부이고 남은 할부가 있을 때만. 아니면 `excluded_routes`에 이유
- 센터: 항상
- 보증기관: `prepayment_guarantee`가 `verified`/`stated`면 포함, `not_stated`면 제외 + `checklist`에 "센터에 가입 여부 묻기", `unknown`이면 `checklist`에 "계약서에서 확인"
- 승계 공지면 승계 업체 경로 추가. 이미 해결·신청한 경로는 제외
