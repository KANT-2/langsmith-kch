# 배포 (12/17 공개 최소 배포)

| 무엇 | 어디 | 상태 |
|---|---|---|
| 백엔드 API | Render 웹 서비스 `1c-2g` (1 CPU · 2GB, 월 $25, Docker, 싱가포르) · `render.yaml` | 이 문서 |
| 프론트 | Vercel (`frontend/`) | #22 머지 후 |
| DB | 없음 (메모리). Postgres는 12/18 게이트 범위 | — |

## 백엔드 올리기 (처음 한 번, 테크 리드)

1. render.com 가입 → GitHub 연동 (KANT-2/langsmith-kch 읽기 권한)
2. **New → Blueprint** → 이 레포 선택 → `render.yaml`을 읽어 `yaksokssi-api`를 만든다
3. 키 입력 화면이 나오면 **비워 둔다** (키 없이 규칙 분류로 S01 전체가 돈다). 키는 나중에 Environment 탭에서
4. 배포가 끝나면 주소(`https://yaksokssi-api-xxxx.onrender.com`)를 확인하고 점검 스크립트를 돌린다

```bash
cd backend && uv run python scripts/smoke.py https://<배포 주소>
```

`모두 통과`가 나오면 공유. main에 머지될 때마다 자동 재배포 (`autoDeploy`).

## 무엇이 되고 무엇이 안 되나

| 동작 | 지금 | 비고 |
|---|---|---|
| 게스트 세션 격리 (쿠키, 401) | ✅ | 세션마다 따로, 다른 세션의 사건·발송함 안 보임 |
| S01 폐업 공지 → ACTION · 요청서 | ✅ 규칙 | 실제 AI 분류는 #25 머지 + OPENAI_API_KEY 후 |
| 요청서 수정·거절 | ✅ | 수정은 새 버전, 옛 버전 승인 차단 |
| 승인 → 모의 발송함 | ✅ 근거가 원문 대조를 통과한 요청서만 | 근거 없는 경로(예: 보증기관)의 요청서는 409 incomplete. `ALLOW_INCOMPLETE_APPROVAL`은 배포 금지. 이미지 빌드 컨텍스트는 레포 루트(`data/sources` 포함) |
| 실행 방식 표시 | `/health`의 `openai_configured` | false = 규칙 실행. 사건 처리 기록에 "규칙 (AI 키 없음)"은 #25 머지 후 |
| LangSmith Run ID | ❌ | 키 넣고 `LANGSMITH_TRACING=true` |

## 알아 둘 것

- **플랜은 `1c-2g`(2GB).** 무료·`starter`는 512MB라 첫 공지 때 근거 검색 색인(Kiwi 형태소 분석기 포함, 약 620MiB)을 만들다 메모리 부족으로 재시작된다. 유료 플랜은 잠들지 않지만, 저장소가 메모리면 재배포·재시작 때 세션·사건이 사라진다. 첫 공지는 색인을 만드느라 몇 초 더 걸리니 데모 전에 한 번 돌려 둔다
- 플랜 변경은 Render 대시보드에 결제 수단이 있어야 적용된다. Blueprint 동기화(머지 후) 때 `plan` 값이 반영된다
- 예제 이용권은 `backend/tests/fixtures`(가상 사용자 A, A필라테스 연남점) — `data/fixtures`가 채워지면 `FIXTURES_DIR`을 바꾼다
- **IP 제한 임시값**: Render 앞단 프록시 IP를 모두 공유해 보이므로 `SESSION_CREATE_LIMIT=60`. 로그에서 프록시 주소 대역을 확인하면 `TRUSTED_PROXY_HOPS`·`TRUSTED_PROXY_CIDRS`를 넣고 10으로 되돌린다
- 프론트(Vercel)는 `/api`를 Render로 **rewrites**해서 같은 사이트로 부르는 쪽이 쿠키에 안전 (`SESSION_COOKIE_SAMESITE=lax` 유지). 이때 Vercel이 프록시 한 칸 더 → IP 설정 다시 확인
- 키는 Render 대시보드에만. 레포·PR·Slack에 쓰지 않는다
