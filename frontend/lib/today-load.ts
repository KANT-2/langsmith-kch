// 홈과 대화(/agent)가 같이 쓰는 오늘 자료. 서버 값을 모으기만 하고, 순서와 문구는 lib/today.ts가 정해요.
import { api, getCase, request, v15, wave, type Goal, type LoanView, type RefundCheck, type WeeklyBriefing } from "@/lib/api";
import { activeCasesWithFailures } from "@/lib/inbox";
import type { Priority } from "@/lib/today";
import type { Case, Pass } from "@/lib/types";

export type Today = { active: Case[]; all: Case[]; passes: Pass[]; loans: LoanView[]; refunds: RefundCheck[]; goals: Goal[]; priorities: Priority[];
  name: string | null; today: string; label: string; week: WeeklyBriefing | null; partial: boolean };

// 한 가지 자료를 못 불러와도 홈 전체가 깨지지 않게, 자료마다 따로 받아요.
// 중단(AbortError)만 그대로 올리고, 나머지 오류는 기본값으로 바꾼 뒤 partial 로 알려요.
function part<T>(job: Promise<T>, fallback: T, onFail: (e: unknown) => void): Promise<T> {
  return job.catch(e => {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    onFail(e); return fallback;
  });
}

/** 이용권과 빌려준 돈을 둘 다 못 불러오면 보여 줄 게 없어서 오류로 알려요. */
export async function loadToday(signal: AbortSignal): Promise<Today> {
  const failures: unknown[] = [];
  const fail = (e: unknown) => { failures.push(e); };
  const [active, all, passes, loans, refunds, goals, priorities, profile, week] = await Promise.all([
    part(api.records(signal).then(records => activeCasesWithFailures(records, id => getCase(id, signal), id => api.drafts(id, signal))),
      { cases: [], failed: 0 }, fail),
    part(v15.cases(signal), [] as Case[], fail), part(api.passes(signal), null as Pass[] | null, fail), part(v15.loans(signal), null as LoanView[] | null, fail),
    part(wave.refundChecks(signal).then(r => r.checks), [] as RefundCheck[], fail),
    part(wave.goals(signal), [] as Goal[], fail),
    request<Priority[]>("/api/priorities", { signal }).catch(() => [] as Priority[]),
    v15.profile(signal).catch(() => ({ display_name: null })),
    wave.weekly(signal).catch(() => null),
  ]);
  if (passes === null && loans === null) throw failures[0];
  const now = new Date();
  return { active: active.cases, all, passes: passes ?? [], loans: loans ?? [], refunds, goals, priorities, name: profile.display_name, week,
    partial: failures.length > 0 || active.failed > 0,
    today: now.toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }),
    label: now.toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long" }) };
}
