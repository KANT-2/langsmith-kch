// 잠금화면에 금액·이름을 보일지 (기기마다). 서비스 워커(public/sw.js)가 같은 캐시를 읽어요. 기본은 숨김.
const CACHE = "ttedon-prefs", KEY = "/__push-detail";

export async function pushDetailShown(): Promise<boolean> {
  if (typeof caches === "undefined") return false;
  const hit = await (await caches.open(CACHE)).match(KEY);
  return hit ? (await hit.text()) === "show" : false;
}

export async function setPushDetail(show: boolean): Promise<void> {
  await (await caches.open(CACHE)).put(KEY, new Response(show ? "show" : "hide"));
}
