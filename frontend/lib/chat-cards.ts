// 대화 답변에 붙는 카드 고르기 (순수 함수). 서버 응답의 data·tool_calls만 읽고, 없는 값은 만들지 않아요.
export type AmountRow = { pass_id: string; label: string; settled: boolean; unused_value: number | null; remaining_installment_principal: number | null; next_billing_on: string | null;
  refund_received?: number | null; refund_remaining?: number | null };
export type PassRow = { pass_id: string; business_name: string; branch: string | null; product_name: string; total_sessions: number | null; remaining_sessions: number | null; expires_on: string | null };
export type CaseRow = { case_id: string; pass_id: string; decision: "ACTION" | "HOLD" | "SILENT"; summary: string };
export type LoanRow = { loan_id: string; role: string; counterparty_ref: string; due_on: string | null; balance: number | null; status: string };
export type GoalRow = { goal_id: string; source: string; title: string; status: string; progress_done: number; progress_total: number; needs_approval: boolean };
export type NoteRow = { notification_id: string; title: string; body: string };
type ToolCall = { tool: string; ok: boolean; count?: number | null };
type Reply = { intent: string; reply?: string; data?: Record<string, unknown>; tool_calls?: ToolCall[]; blocked?: unknown; pending_confirmation?: unknown };
export const MAX_CARDS = 3;

const rows = <T,>(r: Reply, key: string): T[] => (Array.isArray(r.data?.[key]) ? r.data![key] as T[] : []);
/** 답이 특정 상대를 말하면 그 사람 것만, 아니면 끝나지 않은 약속 전부. */
function loansFor(r: Reply): LoanRow[] {
  const all = rows<LoanRow>(r, "loans"), named = all.filter((l) => l.counterparty_ref && r.reply?.includes(l.counterparty_ref));
  return (named.length ? named : all).filter((l) => l.status !== "completed" && l.status !== "cancelled");
}
/** 할부만 물었는지. 그때는 이용권마다 남은 할부 한 줄씩만 보여 줘요. */
export const asksInstallment = (r: Reply) => r.data?.amounts_about === "installment";
/** 묻는 말에 맞는 카드만. 브리핑처럼 여러 자료가 함께 와도 글로 충분하면 카드를 늘어놓지 않아요. */
export function cardsOf(r: Reply) {
  const on = (i: string) => r.intent === i;
  const cases = on("cases") ? rows<CaseRow>(r, "cases").filter((c) => c.decision !== "SILENT").slice(0, 2) : [];
  return { amounts: on("money") ? rows<AmountRow>(r, "amounts").filter((a) => !a.settled).slice(0, asksInstallment(r) ? MAX_CARDS : 2) : [], cases,
    passes: on("passes") ? rows<PassRow>(r, "passes") : [], loans: on("loans") ? loansFor(r) : [],
    goals: on("goals") ? rows<GoalRow>(r, "goals") : [], notifications: on("notifications") ? rows<NoteRow>(r, "notifications") : [] };
}
const TOOL: Record<string, string> = { passes: "이용권", cases: "사건", loans: "차용 약속", goals: "맡긴 일", notifications: "알림" };
/** 폐업 소식을 말로만 전했을 때 이어 줄 '소식 넣기' 주소. 서버가 권한 때만 있어요. */
export function noticeHref(r: Reply): string | null {
  const step = r.data?.next_step as { kind?: string; pass_id?: string | null } | undefined;
  return step?.kind !== "add_notice" ? null : step.pass_id ? `/notices/new?pass=${encodeURIComponent(step.pass_id)}` : "/notices/new";
}
/** 실제로 부른 도구만 말해요. 실패한 도구는 읽었다고 하지 않아요. */
export function readTrail(r: Reply): string {
  const read = (r.tool_calls ?? []).filter((t) => t.ok && TOOL[t.tool] && t.count).map((t) => `${TOOL[t.tool]} ${t.count}개`);
  return read.length ? `${read.join(", ")}를 살펴봤어요` : "";
}
/** 이어서 물을 만한 말. 서버가 답할 수 있는 질문만. */
export function nextAsks(intent: string | undefined): string[] {
  return ({ money: ["요청서 준비됐어?", "맡긴 일 있어?"], cases: ["얼마 돌려받아?", "맡긴 일 있어?"], passes: ["얼마 돌려받아?", "빌려준 돈은?"], loans: ["이용권 알려 줘", "새 알림 있어?"],
    notifications: ["요청서 준비됐어?", "이용권 알려 줘"], goals: ["새 알림 있어?", "빌려준 돈은?"] } as Record<string, string[]>)[intent ?? ""] ?? ["새 알림 있어?", "빌려준 돈은?"];
}
export type AgentMood = "wait" | "listen" | "think" | "speak" | "check" | "hold" | "result" | "done" | "empty" | "error";
/** 답 하나에 어울리는 떼돈의 상태. 실제 응답에서만 정해요. */
export function moodOf(r: Reply | undefined, error?: string): AgentMood {
  if (error) return "error";
  if (!r) return "think";
  if (r.blocked) return "hold";
  if (r.pending_confirmation || r.intent === "unknown") return "check";
  const c = cardsOf(r);
  if (c.cases.some((x) => x.decision === "HOLD") && !c.cases.some((x) => x.decision === "ACTION")) return "hold";
  if (c.amounts.length || c.cases.length) return "result";
  if ((r.tool_calls ?? []).length && (r.tool_calls ?? []).every((t) => !t.count)) return "empty";
  return "speak";
}
