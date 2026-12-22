/**
 * 화면과 API를 같은 주소에서 부르게 해요 (배포용).
 * 주소가 서로 다르면 SameSite=Lax 세션 쿠키가 실리지 않아 로그인과 세션이 끊겨요.
 * BACKEND_ORIGIN이 비면(로컬) 아무것도 바꾸지 않아요.
 */
export function apiRewrites(origin: string | undefined) {
  const value = origin?.trim();
  if (!value) return [];
  const url = new URL(value);
  const local = ["localhost", "127.0.0.1"].includes(url.hostname);
  if ((url.protocol !== "https:" && !local) || url.pathname !== "/" || url.search || url.hash || url.username) {
    throw new Error("BACKEND_ORIGIN은 https 주소만 넣어 주세요. 예: https://api.example.com");
  }
  return [{ source: "/api/:path*", destination: `${url.origin}/api/:path*` }];
}
