// 입력칸에 흐리게 보여 주는 '다음에 할 법한 말' (순수 함수). AI를 새로 부르지 않고, 지금까지의 대화와 등록된 약속만 보고 골라요.
// 서버가 실제로 답하는 질문만 두고, 자료가 없어 빈 답이 나올 말과 이미 물어본 말은 권하지 않아요.
import type { LoanView } from "./api.ts";
import type { Case, Pass } from "./types.ts";

export type NextFacts = {
  /** 준비된 요청서가 있는 사건이 있나요 */ action: boolean;
  /** 할부를 물으면 남은 할부가 첫 답으로 나오나요 */ installment: boolean;
  /** 이용권이 하나라도 있나요 */ pass: boolean;
  /** 아직 받을 돈이 있는 상대의 별칭 */ borrower: string | null;
};
type Topic = "cases" | "money" | "loans" | "passes" | "notifications";
type PassLike = Pick<Pass, "pass_id" | "payment">;
type CaseLike = Pick<Case, "case_id" | "pass_id" | "decision" | "supersedes_case_id">;
type LoanLike = { loan: Pick<LoanView["loan"], "role" | "status" | "counterparty_ref"> };

const owes = (p?: PassLike) => {
  const i = p?.payment.method === "card_installment" ? p.payment.installment : null;
  return !!i && i.months > (i.paid_count ?? 0);
};
/** 등록된 약속에서 권할 수 있는 말을 추려요.
 * 서버는 돈을 물으면 요청서가 있는 이용권을, 없으면 등록 순서대로 답해요. 그 이용권에 남은 할부가 없으면 할부를 권하지 않아요. */
export function factsFrom(passes: PassLike[], cases: CaseLike[], loans: LoanLike[], passId?: string): NextFacts {
  const mine = passId ? passes.filter((p) => p.pass_id === passId) : passes;
  const acts = cases.filter((c) => c.decision === "ACTION" && (!passId || c.pass_id === passId));
  const told = !passId && acts.length ? acts.map((c) => passes.find((p) => p.pass_id === c.pass_id)) : mine.slice(0, 1);
  return { pass: mine.length > 0, installment: told.length > 0 && told.every(owes),
    action: acts.some((c) => !cases.some((o) => o.supersedes_case_id === c.case_id)),
    borrower: loans.find((l) => l.loan.role === "lender" && l.loan.status !== "completed" && l.loan.status !== "cancelled")?.loan.counterparty_ref ?? null };
}
type Said = { reply?: { intent: string } };

const FOLLOW: Record<string, Topic[]> = {
  start: ["cases", "loans", "money", "passes"],
  money: ["cases", "loans", "passes", "notifications"],
  cases: ["money", "loans", "notifications", "passes"],
  loans: ["cases", "money", "passes", "notifications"],
  passes: ["money", "cases", "loans", "notifications"],
  notifications: ["cases", "money", "loans", "passes"],
  goals: ["cases", "money", "loans", "notifications"],
};

function line(topic: Topic, f: NextFacts, first: boolean): string | null {
  switch (topic) {
    case "cases": return f.action ? (first ? "요청서 준비됐어?" : "그럼 요청서는 준비됐어?") : null;
    case "money": return f.installment ? (first ? "남은 할부 얼마야?" : "그럼 남은 할부는 얼마야?")
      : f.pass ? (first ? "안 쓴 수업은 얼마어치야?" : "그럼 안 쓴 수업은 얼마어치야?") : null;
    case "loans": return f.borrower ? (f.borrower.length <= 6 ? `${f.borrower} 언제 갚기로 했지?` : "빌려준 돈은 언제 받아?") : null;
    case "passes": return f.pass ? "이용권 몇 번 남았어?" : null;
    case "notifications": return first ? null : "그럼 새 알림은 있어?";
  }
}

/** 다음에 할 법한 말 하나. 권할 말이 없으면 null(입력칸은 기본 안내를 보여 줘요). */
export function nextLine(turns: readonly Said[], facts: NextFacts | null): string | null {
  if (!facts) return null;
  const asked = new Set(turns.map((t) => t.reply?.intent));
  const last = turns.at(-1)?.reply?.intent;
  for (const topic of FOLLOW[last ?? "start"] ?? FOLLOW.start) {
    const text = asked.has(topic) ? null : line(topic, facts, turns.length === 0);
    if (text) return text;
  }
  return null;
}

/** 바로 위 버튼과 입력칸이 같은 것을 두 번 권하지 않게 해요. */
export function sameTopic(a: string, b: string | null): boolean {
  const word = (s: string) => /할부|돌려받|안 쓴/.test(s) ? "돈" : /요청서|빌려준|이용권|알림/.exec(s)?.[0];
  return b != null && (a === b || (word(a) != null && word(a) === word(b)));
}
