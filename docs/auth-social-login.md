# 카카오 · Google 로그인 연결 안내

화면은 `frontend/app/login/page.tsx`(주소 `/login`), 버튼은 `frontend/components/td/social-login.tsx`에 있어요.
어떤 버튼을 실제로 켤지는 화면이 `GET /api/auth/providers`(`{"google": bool, "kakao": bool, "stub": bool}`, 키 값은 안 나옴)로 서버에 물어요.
꺼져 있는 버튼은 "준비 중" 시트를 띄우고, "데모로 둘러보기"를 누르면 게스트로 홈에 들어가요.

| 버튼 | 꺼져 있을 때 | 켜지는 조건 |
|---|---|---|
| Google | 준비 중 시트 | `GOOGLE_OAUTH_CLIENT_ID`·`SECRET`이 있으면 `/api/auth/google/login` |
| 카카오 | 준비 중 시트 | `KAKAO_LOGIN_ENABLED=true` + `KAKAO_REST_API_KEY`가 있으면 `/api/auth/kakao/login` |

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

## 2. 카카오 (서버 코드 있음, 콘솔 설정 + 키만 넣으면 됨)

카카오 로컬(장소 검색)과 카카오 로그인은 **카카오 앱 하나, REST API 키 하나**를 같이 써요.
그래서 로컬용 키만 넣어 둔 상태에서 로그인 버튼이 잘못 켜지지 않도록 `KAKAO_LOGIN_ENABLED`를 따로 둬요.

카카오 디벨로퍼스(developers.kakao.com) → 내 애플리케이션 → (로컬에 쓰는 그 앱)
1. [앱] > [플랫폼 키] > **REST API 키** → `KAKAO_REST_API_KEY` (로컬과 같은 값)
2. 카카오 로그인 → 활성화 설정 **ON**
3. [앱] > [플랫폼 키] > [REST API 키] 안의 **리다이렉트 URI**에 `{APP_BASE_URL}/api/auth/kakao/callback` 등록
   (로컬 시험이면 `http://localhost:8000/api/auth/kakao/callback`도 함께)
4. 플랫폼 Web 사이트 도메인에 프런트 주소 등록
5. 동의 항목: **닉네임**(필수 또는 선택), 프로필 사진(선택). 카카오계정(이메일)은 비즈 앱이 아니면 필수로 못 받아요.
   이메일이 없어도 카카오 회원번호(`id`)로 계정을 만들어요.
6. [앱] > [플랫폼 키] > [REST API 키] 안의 **클라이언트 시크릿** 생성·활성화 → `KAKAO_CLIENT_SECRET`
7. 서버 환경 변수: `KAKAO_REST_API_KEY`, `KAKAO_CLIENT_SECRET`, `KAKAO_LOGIN_ENABLED=true`
   (`APP_BASE_URL`, `AUTH_SUCCESS_REDIRECT`는 Google과 같이 씀)

키는 채팅·슬랙·GitHub에 붙이지 말고 배포 서비스(Render)의 환경 변수 화면에만 넣어요.

서버 동작 (`backend/app/auth/provider.py` `KakaoOAuthProvider`, `backend/app/api/auth.py`)
- 동의 화면 `https://kauth.kakao.com/oauth/authorize` (state + PKCE S256)
- 토큰 `POST https://kauth.kakao.com/oauth/token` → 사용자 정보 `GET https://kapi.kakao.com/v2/user/me`
- 계정은 (provider=`kakao`, 카카오 회원번호)로만 이어요. 이메일로 Google 계정과 합치지 않아요.
- 이메일은 카카오가 유효·인증됐다고 한 값만 써요. 카카오 토큰은 저장하지 않아요.
- 시험: `backend/tests/test_auth_kakao.py` (네트워크 없이 가짜 카카오 응답)

## 버튼 규칙 (바꾸지 말 것)

- 카카오 ([디자인 가이드](https://developers.kakao.com/docs/latest/ko/kakaologin/design-guide)): 바탕 `#FEE500`, 말풍선 심볼 `#000000`, 글자 `#000000` 85%, 모서리 12px, 문구 "카카오 로그인". 심볼 생략·변형 금지.
- Google ([브랜딩 가이드](https://developers.google.com/identity/branding-guidelines)): 밝은 테마 바탕 `#FFFFFF`, 안쪽 테두리 `#747775` 1px, 글자 `#1F1F1F`, 네 가지 색 G 로고 원형 그대로. 다른 로그인 버튼보다 작거나 흐리게 두지 않기.
- 출시 전에는 두 회사가 내려받기로 주는 공식 심볼 파일로 바꿔 끼우기를 권해요 (지금은 같은 모양의 SVG).
- Google 가이드 글꼴은 Google Sans인데 앱에 없어서 Roboto → Pretendard 순으로 대신 써요.
