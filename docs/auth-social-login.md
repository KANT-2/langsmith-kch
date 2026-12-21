# 카카오 · Google 로그인 연결 안내

화면은 `frontend/app/login/page.tsx`(주소 `/login`), 버튼은 `frontend/components/td/social-login.tsx`에 있어요.
지금은 **키가 없는 데모 모드**라서 두 버튼 모두 "준비 중" 시트를 띄우고, "데모로 둘러보기"를 누르면 게스트로 홈에 들어가요.

| 버튼 | 지금 동작 | 실제 로그인이 켜지는 조건 |
|---|---|---|
| Google | 서버 `oauth_mode`가 `stub`이면 준비 중 시트 | 서버에 Google 키를 넣으면(`oauth_mode` = `google`) 바로 `/api/auth/google/login`으로 이동. 서버 코드는 이미 있음 |
| 카카오 | 항상 준비 중 시트 | 서버에 카카오 경로를 새로 만들어야 함 (아래 2번) |

## 1. Google (서버 코드 있음, 키만 넣으면 됨)

1. Google Cloud 콘솔 → API 및 서비스 → OAuth 동의 화면 만들기 (범위: `openid`, `email`, `profile`).
2. 사용자 인증 정보 → OAuth 클라이언트 ID → 유형 "웹 애플리케이션".
   - 승인된 리디렉션 URI: `{APP_BASE_URL}/api/auth/google/callback`
3. 백엔드 환경 변수
   - `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (둘 다 있어야 켜짐)
   - `APP_BASE_URL` = 백엔드 주소 (예: `https://api.example.com`)
   - `AUTH_SUCCESS_REDIRECT` = 로그인 뒤 돌아갈 화면 (예: 프런트 주소 `https://app.example.com/`). 비우면 `/api/me` JSON이 보여요.
   - 배포에서 프런트·백 주소가 다르면 쿠키 설정(`SESSION_COOKIE_SAMESITE=none`, `SESSION_COOKIE_SECURE=true`)도 확인.
4. 동의 화면이 "테스트" 상태면 등록한 테스트 사용자만 로그인돼요.

## 2. 카카오 (서버 코드 새로 필요)

필요한 키 (카카오 디벨로퍼스 → 내 애플리케이션)
- **REST API 키** → `KAKAO_REST_API_KEY` (client_id 자리)
- **Client Secret** (보안 메뉴에서 켜기 권장) → `KAKAO_CLIENT_SECRET`
- 카카오 로그인 활성화 ON, Redirect URI 등록: `{APP_BASE_URL}/api/auth/kakao/callback`
- 동의 항목: 닉네임(`profile_nickname`). 이메일(`account_email`)을 필수로 받으려면 비즈 앱 전환이 필요해요. 이메일 없이도 `id`로 계정을 만들 수 있게 해 두는 걸 권해요.

서버에 할 일 (영우님 몫 예상, 약 반나절)
1. `backend/app/auth/provider.py`에 `KakaoOAuthProvider` 추가
   - 동의 화면: `https://kauth.kakao.com/oauth/authorize?client_id=…&redirect_uri=…&response_type=code&state=…`
   - 토큰 교환: `POST https://kauth.kakao.com/oauth/token` (`grant_type=authorization_code`, `client_id`, `client_secret`, `redirect_uri`, `code`)
   - 사용자 정보: `GET https://kapi.kakao.com/v2/user/me` (헤더 `Authorization: Bearer {access_token}`) → `id`, `kakao_account.profile.nickname`, `kakao_account.email`
   - `OAuthIdentity(provider="kakao", subject=str(id), …)`로 돌려주기. 토큰은 저장하지 않기 (Google과 같은 원칙).
2. `backend/app/api/auth.py`의 `/auth/google/login`·`/callback`을 `/auth/{provider}/login`·`/callback`으로 넓히거나 카카오 경로를 따로 추가. state 쿠키 확인은 그대로.
3. 서버가 어떤 로그인이 켜져 있는지 알려 주는 값 추가 (예: `GET /api/auth/providers` → `{"google": true, "kakao": false}`).
   지금 화면은 `/api/connectors/status`의 `oauth_mode`로만 Google을 판단해요. 이 값이 생기면 `app/login/page.tsx`의 `start()`에서 카카오도 `${API_BASE}/api/auth/kakao/login`으로 보내면 돼요.

## 버튼 규칙 (바꾸지 말 것)

- 카카오 ([디자인 가이드](https://developers.kakao.com/docs/latest/ko/kakaologin/design-guide)): 바탕 `#FEE500`, 말풍선 심볼 `#000000`, 글자 `#000000` 85%, 모서리 12px, 문구 "카카오 로그인". 심볼 생략·변형 금지.
- Google ([브랜딩 가이드](https://developers.google.com/identity/branding-guidelines)): 밝은 테마 바탕 `#FFFFFF`, 안쪽 테두리 `#747775` 1px, 글자 `#1F1F1F`, 네 가지 색 G 로고 원형 그대로. 다른 로그인 버튼보다 작거나 흐리게 두지 않기.
- 출시 전에는 두 회사가 내려받기로 주는 공식 심볼 파일로 바꿔 끼우기를 권해요 (지금은 같은 모양의 SVG).
- Google 가이드 글꼴은 Google Sans인데 앱에 없어서 Roboto → Pretendard 순으로 대신 써요.
