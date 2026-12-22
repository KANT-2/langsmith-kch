// 승인 유효기간(24시간)과 다시 확인한 뒤 달라진 점. 최종 판정은 항상 서버예요.
// 여기서 계산한 시각은 안내와 버튼 순서에만 쓰고, 서버가 '아직 기간 안'이라고 답하면 그 말을 따라요 (#106 계약).
import type { Draft } from "./types.ts";

/** #106에서 추가된 값. 없거나 null이면 서버와 같이 created_at을 써요. 본문만 고치면 verified_at은 그대로예요. */
type Verified = Pick<Draft, "created_at"> & { verified_at?: string | null };
export const APPROVAL_TTL_MS = 24 * 3600 * 1000;
export const nowMs = () => Date.now();

export function expiresAt(d: Verified): number | null {
  const t = Date.parse(d.verified_at ?? d.created_at);
  return Number.isNaN(t) ? null : t + APPROVAL_TTL_MS;
}
export const looksExpired = (d: Verified, now = Date.now()) => { const t = expiresAt(d); return t != null && now >= t; };

/** 12월 23일 오전 11:26 (서울 시각) */
export function deadlineText(d: Verified): string {
  const t = expiresAt(d);
  return t == null ? "" : new Date(t).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "numeric", minute: "2-digit" });
}

const money = (s: string) => [...new Set(s.match(/\d[\d,]*(?:\.\d+)?\s*만?\s*원/g)?.map((x) => x.replace(/\s/g, "")) ?? [])];
const cites = (d: Draft) => (d.citations ?? []).map((c) => `${c.source_id}|${c.article}|${c.quote}|${c.source_version ?? ""}`).sort().join("\n");

export type DraftCheck = { money: { was: string[]; now: string[]; same: boolean }; evidence: { was: number; now: number; same: boolean }; body: { same: boolean }; same: boolean };
/** 다시 확인하기 전과 후를 금액·근거·글로 나눠 비교해요. 같으면 같다고 말해요. */
export function compareDrafts(was: Draft, now: Draft): DraftCheck {
  const a = money(was.body), b = money(now.body);
  const m = { was: a, now: b, same: a.join() === b.join() };
  const evidence = { was: was.citations?.length ?? 0, now: now.citations?.length ?? 0, same: cites(was) === cites(now) };
  const body = { same: was.body.trim() === now.body.trim() && was.title === now.title };
  return { money: m, evidence, body, same: m.same && evidence.same && body.same };
}
