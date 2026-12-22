// 승인한 글을 사용자가 직접 낼 때 필요한 안내. 확인되지 않은 연락처·주소는 지어내지 않아요.
import type { Route } from "./types.ts";

const CHANNEL: Record<Route, string[]> = {
  business: ["센터가 공지를 보낸 문자·메신저나 이메일에 붙여 넣어 보내요.", "연락이 닿지 않으면 우체국 내용증명도 쓸 수 있어요."],
  card_company: ["결제한 카드사의 고객센터나 앱에서 할부 항변권 접수 방법을 물어보고 내요.", "전화번호는 카드 뒷면에 있어요."],
  consumer_agency: ["1372 소비자상담센터에 전화하거나 온라인 상담에 붙여 넣어요."],
  successor: ["새로 맡은 업체의 문자·이메일로 보내요."],
  guarantor: ["보증서에 적힌 보증기관 연락처로 접수 방법을 물어보고 내요."],
};
export const submitSteps = (route: Route): string[] => [...(CHANNEL[route] ?? []), "보낸 날짜가 보이게 화면을 남겨 두세요."];

/** 복사가 막힌 브라우저에서는 false를 돌려줘요. 성공한 척하지 않아요. */
export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { return false; }
}

/** 붙여 넣은 답장을 구분하는 번호. 같은 글을 두 번 넣어도 한 번만 세게 같은 번호가 나와요. */
export function replyId(text: string): string {
  let h = 2166136261;
  for (const c of text.trim().replace(/\s+/g, " ")) h = Math.imul(h ^ c.codePointAt(0)!, 16777619) >>> 0;
  return `pasted-${h.toString(36)}`;
}
