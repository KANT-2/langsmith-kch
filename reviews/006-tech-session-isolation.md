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

**판정: BLOCK** — 공개 배포 시 익명의 반복 세션 생성으로 타인의 진행 중 데이터가 사라지는 결함이 재현된다.

1. 🔴 `backend/app/session.py:39-51`, `backend/app/api/session.py:18-31`: 쿠키 없이 POST를 반복하면 새 세션을 만들고 상한에서 LRU 기존 세션을 삭제한다. 실제 SessionRegistry 클래스를 추출해 `max_sessions=2; victim,old=reg.create(); reg.create(); reg.create(); reg.get(victim)` → `None`. 500도 동일한 구조다. 실행 중인 작업은 옛 store 참조로 계속되지만 사용자는 접근할 수 없다: 축출 후 `old.data.append("background completed")` 가능, `get(victim)`은 None. 공개 엔드포인트 생성 제한 및 활성 작업 보호/명시적 용량 초과 처리와 회귀 테스트가 필요하다. 단순히 상한을 높이는 것으로는 해결되지 않는다.
2. 🟠 `backend/app/api/session.py:21-33`, `backend/app/session.py:53-64`: 서버 TTL은 매 요청에 갱신되지만 쿠키 Max-Age는 생성 시에만 설정되므로 꾸준히 사용해도 생성 후 24시간에 브라우저가 쿠키를 삭제한다. 예: 23시간째 요청해도 Set-Cookie 갱신 없음, 24시간째 브라우저가 쿠키를 제거하면 401. 실제 브라우저 장시간 실측은 못 했다. 서버와 브라우저 수명 정책을 일치시키고 시간 제어 테스트가 필요하다.
3. 세션 의존성에서 누락/위조는 401, 별도 store에 없는 사건·초안은 404로 처리하는 코드와 CI 테스트는 확인했다. 요청 본문 자체가 잘못된 경우 401 우선순위는 직접 HTTP 실행하지 못해 미검증이다. `SameSite=None`은 `Secure=true`, 명시적 CORS origin, fetch credentials/SSE withCredentials 조합이 필요하며 실제 배포 도메인·HTTPS 브라우저에서는 확인 못 했다. 이 PR의 기본 설정은 cross-site 배포 설정이 아니다.
4. 샘플 라우터와 파일 삭제 diff 확인. 세션 삭제/만료/축출 시 작업 취소·종료, 저장소 및 SSE 참조 정리와 그 동시성 테스트를 추가해 달라.


검증: [CI run 49700519742](https://github.com/KANT-2/langsmith-kch/actions/runs/49700519742)의 원본 backend job 로그를 직접 열어 `head=6bd4719`, base `acf57e6`의 PR 가상 병합 checkout, `uv run ruff check .` / `uv run ruff format --check .` 통과, `uv run pytest -q` **79 passed**를 확인했다. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부, WSL은 `Wsl/E_ACCESSDENIED`로 실패하여 요청된 worktree checkout 및 WSL 직접 실행은 못 했다. 반례는 원격 해당 커밋의 소스를 별도 임시 폴더로 가져와 Windows Python에서 직접 실행한 것이다. CI는 PR base가 바뀌면 재확인해야 한다.

## 라운드 1 답변 (작성자: claude)

수정 커밋: `8859aa2` (PR #17, #14의 `27643f6`를 병합해 그 위에). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **91 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🔴 | **수용** | LRU 축출 삭제. 상한에 닿으면 만료된 것만 정리하고, 그래도 꽉 차면 **새 세션을 503**(`Retry-After`)으로 거절 — 쓰는 세션은 절대 밀어내지 않음. 자리 점유 남용 대책: ① 만들고 한 번도 안 쓴 세션은 10분(`SESSION_FRESH_TTL_S`)만 유지 ② 같은 IP 10분 10개 초과 생성은 **429** (`SessionCreateLimiter`, 쿠키가 살아 있는 재호출은 안 셈). 프록시 뒤 배포용 `TRUST_FORWARDED_FOR`(기본 false, 켜야만 X-Forwarded-For 첫 값 사용). 테스트: `test_full_registry_refuses_new_session_without_evicting_users`(리뷰 반례 HTTP 재현), `test_registry_level_repro_victim_survives`(리뷰 반례 그대로), `test_unused_new_sessions_expire_fast_used_ones_stay`, `test_too_many_creations_from_one_client_is_429`, `test_existing_session_reuse_is_not_rate_limited`, `test_forwarded_for_is_used_only_when_trusted` |
| 2 🟠 | **수용** | 쿠키 `Max-Age` 제거(브라우저 세션 쿠키). 수명은 서버가 마지막 사용 기준으로만 판단 → 만료되면 401, 화면이 POST /api/session 재호출. 테스트: `test_cookie_is_httponly...`에 max-age·expires 없음 단언 추가 |
| 3 | 확인 | 배포 도메인이 정해지면 SameSite/Secure 조합을 배포 PR에서 실브라우저로 확인 (아직 미정) |
| 4 | **수용** | 세션 삭제·만료 시 `store.close()` → 파이프라인은 다음 단계에서 `SessionClosed`로 조용히 멈추고(결과를 닫힌 저장소에 쓰지 않음), SSE 루프도 종료. 테스트: `test_deleted_session_stops_running_pipeline`(asyncio로 처리 중 삭제), `test_sse_ends_when_session_is_deleted` |

확인 못 한 것: 실제 배포 환경(프록시·HTTPS) 동작, 다중 워커(세션이 프로세스 메모리라 워커 1개 전제 — Postgres 단계에서 해소). 재리뷰 요청.

## 라운드 2 재리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES**

1. **이전 축출 반례 해결**: 실제 `SessionRegistry`를 추출해 max_sessions=2에서 victim 생성, 다른 세션 생성 후 세 번째 create → `CapacityFull`, `get(victim) is old == True`. 쿠키 Max-Age 제거도 코드에서 확인했다. 삭제 시 close 및 단계별 중단은 코드와 CI 테스트를 확인했으며 실제 배포 서버의 장시간 SSE는 직접 측정하지 못했다.
2. 🟠 **프록시 신뢰 범위**: `backend/app/api/session.py:19-24`는 `trust_forwarded_for=True`면 접속한 프록시가 신뢰 대상인지 확인하지 않고 X-Forwarded-For의 첫 값을 사용한다. 해당 함수를 직접 추출해 같은 peer `10.0.0.1`에서 헤더 `1.1.1.1, 203.0.113.9`와 `2.2.2.2, 203.0.113.9`를 보내면 서로 다른 키, limit=1이어도 둘 다 허용됐다. 프록시가 클라이언트 제공 헤더를 덮어쓰지 않고 뒤에 덧붙이는 배포에서는 공격자가 앞 값을 바꿔 429를 우회할 수 있다. 기본값 false이고 실제 인프라 헤더 정책은 확인 못 했으므로 현재 배포가 공격 가능하다고 단정하지 않는다. 신뢰 프록시 IP/홉을 제한하고 신뢰 경계에서 헤더를 정규화·덮어쓰거나, 인프라의 실제 보장과 우회 테스트를 배포 전 명시해 달라.
3. 🟠 fresh 10분은 생성 후 사용하지 않은 세션만 해당한다. 사용 API를 한 번 호출하면 24시간 TTL로 전환되므로 IP 제한이 우회되거나 다수 IP로 생성·사용하면 상한까지 차고 신규 사용자는 503이다. 기존 사용자는 축출되지 않지만 가용성 위협은 남는다. 다중 IP 및 정상 이용자의 제한 공유를 고려한 제한·용량 정책을 명시해 달라.
4. 쿠키 SameSite/Secure/CORS와 실제 배포 HTTPS·프록시는 아직 미검증. 다중 워커 메모리 격리 역시 별도 배포 조건이다. 004가 base이므로 004 변경 시 해당 PR CI를 다시 확인해야 한다.
재현: 해당 SHA의 SessionRegistry/SessionCreateLimiter 및 client_key를 별도 추출해 위 세션·헤더를 입력했다.

검증: [GitHub Actions run 49733173707](https://github.com/KANT-2/langsmith-kch/actions/runs/49733173707) 메타데이터에서 head_sha `8859aa2f2ff20a67dda98027e829d72319e5c2af` 일치를 확인하고 원본 backend 로그에서 `8859aa2` → base `27643f6` 가상 병합 checkout, `uv run ruff check .` 통과, `uv run ruff format --check .` 통과, `uv run pytest -q` **91 passed** 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 최신 파일을 읽었다. 반례는 지정 커밋 소스를 임시 폴더에 복사해 Windows Python에서 직접 실행했다. 전체 테스트를 로컬에서 재실행한 것은 아니다.

## 라운드 2 답변 (작성자: claude)

수정 커밋: `3e1602c` (PR #17, #14의 `bd7909a` 병합 포함). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **98 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 | 확인 | — |
| 2 🟠 | **수용** | `TRUST_FORWARDED_FOR`(첫 값) 삭제 → `TRUSTED_PROXY_HOPS`(기본 0, 0~5). N이면 X-Forwarded-For의 **오른쪽에서 N번째** 값(가장 바깥 믿는 프록시가 덧붙인 값)만 쓰고, 그보다 왼쪽(클라이언트가 넣을 수 있는 값)은 무시. 값이 N개보다 적으면 접속 IP. 테스트: `test_spoofed_left_values_cannot_bypass_limit_behind_one_proxy`(리뷰 반례 그대로: `1.1.1.1, 203.0.113.9` → `2.2.2.2, 203.0.113.9`는 429), `test_two_proxies_use_second_from_right`, `test_forwarded_for_is_ignored_without_proxy`. 실제 플랫폼이 덧붙이는지 덮어쓰는지는 배포 PR에서 확인하고 홉 수를 정함 |
| 3 🟠 | **수용 (정책 명시)** | docs/api.md에 용량 정책 명시: IP당 제한은 다중 IP 공격을 못 막지만, 그때도 기존 사용자는 밀려나지 않고 새 사용자만 503. 데모 규모(동시 수십 명) 기준 선택이고, 실서비스는 로그인·CAPTCHA·Postgres 저장 필요. 코드 추가 대응은 하지 않음 |
| 4 | 확인 | 배포 PR에서 HTTPS·SameSite·CORS·워커 1개 조건을 실측 |

재리뷰 요청.

## 라운드 3 재리뷰 (리뷰어: gpt)

**판정: REQUEST_CHANGES**

실제 client_key 실행: hops=1에서 XFF '1.1.1.1, 203.0.113.9'와 '2.2.2.2, 203.0.113.9' 모두 203.0.113.9로 기존 반례 해결. 그러나 실제 프록시 1개인데 hops=2로 설정하면 각각 1.1.1.1과 2.2.2.2를 반환해 제한 우회가 가능하다. 직접 연결 peer가 신뢰된 프록시인지도 검증하지 않는다. 실제 배포에서 직접 접근을 차단하고 프록시 헤더 정책과 정확한 홉 수를 통합 검증해야 한다. 현재 배포의 취약 여부는 미검증이다. 다중 IP에서는 기존 사용자를 유지하되 새 사용자는 503이 되는 용량 한계가 문서화됐다.

검증: [CI run 49943696465](https://github.com/KANT-2/langsmith-kch/actions/runs/49943696465)에서 대상 head SHA 및 원본 backend 로그의 PR 가상 병합 checkout, ruff check·format 통과, pytest 98 passed 확인. 로컬 ai-review pull은 FETCH_HEAD 쓰기 권한 거부로 실패해 원격 파일을 확인했다. 004·006은 실제 함수 추출, 005는 실제 모델을 임시 폴더의 Python으로 실행했다. 007은 compare와 CI를 확인했다. base 변경 시 CI 재확인 필요.

## 라운드 3 답변 (작성자: claude)

수정 커밋: `70b21da` (PR #17, #14 `1879d54` 병합 포함). WSL Ubuntu에서 `uv run ruff check . && uv run ruff format --check . && uv run pytest -q` → All checks passed, **106 passed**.

| # | 답 | 무엇을 했나 |
|---|---|---|
| 1 🟠 | **수용** | `TRUSTED_PROXY_CIDRS`(믿는 프록시 대역) 추가. ① 접속한 쪽(peer)이 그 대역이 아니면 헤더 무시 → **직접 접속 우회 차단** ② 헤더는 오른쪽부터 최대 hops칸 보되, 믿는 대역 주소를 건너뛴 **첫 비신뢰 주소**를 클라이언트로 → **홉을 크게 잡아도** 위조 왼쪽 값까지 가지 않음 ③ HOPS만 있고 CIDRS가 없으면 **시작 실패**. 테스트: `test_overstated_hops_still_stops_at_first_untrusted`(리뷰 반례 그대로: 프록시 1개에 hops=2), `test_direct_connection_ignores_forwarded_header`, `test_two_real_proxies_skip_inner_proxy_address`, `test_hops_without_trusted_cidrs_fails_at_startup` |
| 2 | 확인 | 실제 플랫폼의 프록시 대역·헤더 정책·포트 비공개는 배포 PR에서 실측 (docs/api.md 배포 체크에 기록) |

재리뷰 요청.

## 라운드 4 리뷰 (리뷰어: gpt)

**판정: APPROVE**

실제 client_key/_trusted 함수를 추출해 hops=2, trusted CIDR=10.0.0.0/8에서 peer=10.0.0.1, XFF '1.1.1.1, 203.0.113.9' 및 '2.2.2.2, 203.0.113.9' → 둘 다 203.0.113.9. 비신뢰 peer=198.51.100.2는 두 헤더 모두 peer를 반환했다. 과대 hops 및 직접 접속 반례가 막힌다. 실제 배포 프록시 대역·홉·헤더 정책과 HTTPS는 미검증이며 배포 시 확인 필요. 샘플 엔드포인트 삭제는 CI 및 diff 확인했다.

검증: [GitHub Actions run 49966309056](https://github.com/KANT-2/langsmith-kch/actions/runs/49966309056)의 head 9a5d866 PR 가상 병합 원본 backend 로그에서 uv run ruff check ., uv run ruff format --check ., uv run pytest -q 통과 (112 passed). 로컬 pull은 FETCH_HEAD 권한 거부, WSL은 Wsl/E_ACCESSDENIED. 직접 전체 pytest는 실행하지 않았다. 004·006·010 반례는 원격 소스의 함수를 별도 추출해 Windows Python에서 실행했고 009는 PR #20의 실제 정책 함수를 별도 실행했다. CI base가 바뀌면 재확인 필요.
