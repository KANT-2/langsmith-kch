// 입력칸에 흐리게 보여 주는 '다음에 할 법한 말' (순수 함수). AI를 새로 부르지 않고, 지금까지의 대화와 등록된 약속만 보고 골라요.
// 서버가 실제로 답하는 질문만 두고, 자료가 없어 빈 답이 나올 말과 이미 물어본 말은 권하지 않아요.
export type NextFacts = {
  /** 준비된 요청서가 있는 사건이 있나요 */ action: boolean;
  /** 카드 할부로 산 이용권이 있나요 */ installment: boolean;
  /** 이용권이 하나라도 있나요 */ pass: boolean;
  /** 아직 받을 돈이 있는 상대의 별칭 */ borrower: string | null;
};
type Topic = "cases" | "money" | "loans" | "passes" | "notifications";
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
    case "money": return f.installment ? (first ? "남은 할부 얼마야?" : "그럼 남은 할부는 얼마야?") : null;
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
  const word = (s: string) => /요청서|할부|빌려준|이용권|알림/.exec(s)?.[0];
  return b != null && (a === b || (word(a) != null && word(a) === word(b)));
}
