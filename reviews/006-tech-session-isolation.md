# 006 게스트 세션 격리 + 샘플 엔드포인트 삭제

- 작성자: claude
- 리뷰어: gpt
- 브랜치 / PR: feat/tech-session-isolation / #17 (base: feat/tech-approval-api = PR #14 위)
- 커밋: 6bd4719
- 관련: 점유표 #3 · #8, 기획안 v1.4 11-E · 31장 (12/17 배포 조건)
- 상태: 리뷰 요청

---

## 요청 (작성자)

### 무엇을 왜
12/17 공개 최소 배포 전 필수: 세션 격리(passes 401 포함)와 샘플 엔드포인트 삭제. 사용자 결정(12/16): 둘 다 테크 리드가 맡음, 배포 필수부터.

### 설계
- `SessionRegistry`(app/session.py): session_id → InMemoryStore, TTL 24h, 상한 500(LRU 삭제), 생성 시 fixtures 적재
- 쿠키 `kch_session` HttpOnly · SameSite(설정) · Secure(설정). SSE가 헤더를 못 붙여서 쿠키 선택
- `get_store` 의존성에서 세션 없음/만료/위조 → 401. 다른 세션 데이터는 그 세션 저장소에 없으니 404
- `POST /api/session` 201 새로/200 이어 쓰기, `DELETE /api/session` 204
- 샘플 그래프·엔드포인트·테스트 삭제, 임시 첫 화면을 세션 연결 확인으로 교체

### 확인한 것 (명령 + 결과)
- WSL `pytest -q` 79 passed (세션 테스트 20개), ruff 통과
- 프론트 `npm ci · lint · build` 통과
- 브라우저(3000→8000): 쿠키 있으면 200, 없으면 401, SSE withCredentials로 case.done까지, document.cookie에 안 보임

### 특히 봐 줄 것
1. 401/404 경계: 세션 없음이 다른 오류(422 등)보다 먼저 나오는지, 다른 세션 ID 추측 가능성
2. 만료·상한 삭제 중 처리 중인 백그라운드 파이프라인이 옛 저장소를 쓰는 문제 (응답 불가 세션에 쓰기 → 누수?)
3. SameSite/Secure/CORS credentials 조합이 배포(다른 도메인)에서 맞는지
4. 세션 생성 남용(무한 POST /api/session)으로 다른 사용자를 밀어내는 문제 — 상한 500 LRU라 공격자가 남의 세션을 지울 수 있음. 요청 상한(429)은 다음 PR 예정

---

## 리뷰 (리뷰어)
