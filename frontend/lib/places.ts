// 카카오 로컬 장소 검색 도우미. 응답 모양은 backend/app/publicdata/service.py kakao_local_search 그대로예요.
// 카카오 운영정책: 검색 결과는 화면에 잠깐 보여 주기만 하고, 이용권·기억·브라우저 저장소에 남기지 않아요.

export type Place = { place_id: string; name: string; category: string; phone: string; address: string; road_address: string; place_url: string };
export type PlaceSearch = { query: string; items: Place[]; total_count: number | null };

/** 이용권에 사용자가 적은 이름·지점으로만 검색어를 만들어요 (서버 한도 50자). */
export const placeQuery = (name: string, branch?: string | null) =>
  [name, branch].map((s) => s?.trim()).filter(Boolean).join(" ").slice(0, 50).trim();

/** 키가 없어도 열리는 카카오맵 검색 화면 */
export const kakaoMapSearch = (query: string) => `https://map.kakao.com/link/search/${encodeURIComponent(query)}`;

/** 카카오맵 장소 주소만 링크로 쓰고, 다른 주소면 링크를 만들지 않아요. */
export function placeLink(url: string): string | null {
  try {
    const u = new URL(url);
    return u.hostname === "place.map.kakao.com" && /^https?:$/.test(u.protocol) ? `https://${u.hostname}${u.pathname}` : null;
  } catch { return null; }
}

export function telLink(phone: string): string | null {
  const digits = phone.replace(/\D/g, "");
  return digits.length >= 7 ? `tel:${digits}` : null;
}

/** 서버 오류 코드 → 화면 문구. 어느 경우든 카카오맵에서 직접 찾는 버튼은 남아 있어요. */
export function placeErrorText(code?: string): string {
  if (code === "connection_pending" || code === "upstream_auth_failed") return "장소 검색이 아직 연결되지 않았어요. 아래 버튼으로 카카오맵에서 직접 찾아 주세요.";
  if (code === "rate_limited" || code === "upstream_rate_limited") return "지금은 검색이 많아요. 잠시 후 다시 하거나 카카오맵에서 직접 찾아 주세요.";
  return "장소를 찾지 못했어요. 다시 시도하거나 카카오맵에서 직접 찾아 주세요.";
}
