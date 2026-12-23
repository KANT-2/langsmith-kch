// 답 다음에 권할 일 (순수 함수). 이미 저장된 약속·요청서·기한(lib/today.ts)에서만 골라요.
// 새 할 일이나 금액을 지어내지 않고, 대신 실행하지도 않아요. 누르면 직접 확인하는 화면으로 가요.
import type { TodayItem } from "./today.ts";

type Reply = { intent: string; blocked?: unknown; pending_confirmation?: unknown };
export const MAX_STEPS = 2;

const topicOf = (x: TodayItem) => x.href.startsWith("/loans/") ? "loans" : "cases";
/** 지금 이야기와 맞닿은 일을 먼저, 나머지는 급한 순서(todayItems) 그대로. 막힌 요청이나 확인 카드가 있으면 그 이야기부터 끝내요. */
export function nextSteps(reply: Reply | undefined, items: TodayItem[]): TodayItem[] {
  if (!reply || reply.blocked || reply.pending_confirmation) return [];
  const about = reply.intent === "loans" ? "loans" : reply.intent === "money" || reply.intent === "cases" ? "cases" : "";
  // 요청서를 물으면 그 사건 카드에 같은 단추가 이미 있어서 되풀이하지 않아요.
  const left = reply.intent === "cases" ? items.filter((x) => !x.key.startsWith("case-")) : items;
  return [...left.filter((x) => topicOf(x) === about), ...left.filter((x) => topicOf(x) !== about)].slice(0, MAX_STEPS);
}
