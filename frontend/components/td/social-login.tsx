// 카카오·구글 간편 로그인 버튼. 색·로고·문구는 각 회사 공식 가이드를 따라요. 떼돈 색으로 바꾸지 않아요.
// - 카카오: developers.kakao.com/docs/latest/ko/kakaologin/design-guide
//   바탕 #FEE500 · 말풍선 심볼 #000000 · 글자 #000000 85% · 모서리 12px · 문구 "카카오 로그인"
// - Google: developers.google.com/identity/branding-guidelines (밝은 테마)
//   바탕 #FFFFFF · 테두리 #747775 1px · 글자 #1F1F1F · 네 가지 색 G 로고 그대로 · 문구 "Google 계정으로 로그인"
// 두 버튼은 같은 크기·같은 무게로 둬요(Google 가이드: 다른 로그인보다 덜 눈에 띄게 두지 않기).
// 실제 출시 전에는 각 회사가 내려받기로 주는 공식 심볼 파일로 바꿔 끼우면 돼요.

type Props = { onClick: () => void; busy?: boolean; disabled?: boolean };

function KakaoSymbol() {
  return <svg className="sl-logo" viewBox="0 0 18 18" aria-hidden="true">
    <path fill="#000" d="M9 1.5C4.58 1.5 1 4.32 1 7.8c0 2.24 1.49 4.21 3.73 5.32l-.95 3.47c-.08.3.26.55.53.37l4.14-2.74c.18.01.36.02.55.02 4.42 0 8-2.82 8-6.3S13.42 1.5 9 1.5Z" />
  </svg>;
}

function GoogleG() {
  return <svg className="sl-logo" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
    <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
    <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
    <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
  </svg>;
}

export function KakaoLoginButton({ onClick, busy, disabled }: Props) {
  return <button type="button" className="sl-btn kakao" onClick={onClick} disabled={disabled} aria-busy={busy || undefined}>
    <KakaoSymbol /><span className="sl-label">{busy ? "카카오로 이동 중…" : "카카오 로그인"}</span>
  </button>;
}

export function GoogleLoginButton({ onClick, busy, disabled }: Props) {
  return <button type="button" className="sl-btn google" onClick={onClick} disabled={disabled} aria-busy={busy || undefined}>
    <GoogleG /><span className="sl-label">{busy ? "Google로 이동 중…" : "Google 계정으로 로그인"}</span>
  </button>;
}
