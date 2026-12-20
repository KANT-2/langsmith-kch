import type { Case, Draft, Record as Log } from "./types.ts";
import { isPending } from "./presentation.ts";

export function recentIds(records: Log[], decidedOnly = false) {
  return Array.from(new Set(records.slice().reverse()
    .filter(r => !decidedOnly || r.kind === "decided")
    .map(r => r.case_id).filter((id): id is string => !!id)));
}

export async function activeCases(records: Log[], read: (id: string) => Promise<Case | null>,
  drafts: (id: string) => Promise<Draft[]>) {
  const cases = await Promise.all(recentIds(records, true).map(read));
  const replaced = new Set(cases.map(c => c?.supersedes_case_id));
  const active = await Promise.all(cases.map(async c => {
    if (!c || replaced.has(c.case_id) || c.decision === "SILENT") return null;
    if (c.decision === "HOLD") return c;
    const list = await drafts(c.case_id);
    return list.some(isPending) ? c : null;
  }));
  return active.filter((c): c is Case => !!c);
}

const labels: Record<Log["kind"], string> = {
  notice_received: "소식을 받았어요", approved: "요청서를 승인했어요", rejected: "요청서를 거절했어요",
  edited: "새 버전으로 저장했어요", invalidated: "이전 요청서는 더 이상 사용할 수 없어요",
  draft_ready: "요청서를 준비했어요", mock_sent: "모의 발송함에 저장했어요", decided: "확인을 마쳤어요",
};
export function recordLabel(r: Log) {
  if (r.kind !== "decided") return labels[r.kind] || "처리 기록";
  return r.message.replace(/^(ACTION|HOLD|SILENT):\s*/, "") || labels.decided;
}
