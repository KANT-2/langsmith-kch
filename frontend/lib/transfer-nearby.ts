// 동네 양도·양수 화면의 순수 도우미 (서버 호출 없음). 테스트: transfer-nearby.test.ts
import type { TransferPrefill } from "./api";

export type NearbyFilters = { gu?: string; dong?: string; category?: string; side?: "sell" | "buy" | ""; passId?: string | null };

/** 목록 조회 주소 뒤에 붙일 물음표 줄. 빈 값은 빼요. */
export function listingQuery(f: NearbyFilters): string {
  const q = new URLSearchParams();
  if (f.gu) q.set("gu", f.gu);
  if (f.dong) q.set("dong", f.dong);
  if (f.category) q.set("category", f.category);
  if (f.side) q.set("side", f.side);
  if (f.passId) q.set("pass_id", f.passId);
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** 만료까지 남은 날 → 화면 글자. */
export function expiryLabel(days: number | null | undefined): string {
  if (days == null) return "기한 미확인";
  if (days < 0) return "기한 지남";
  if (days === 0) return "오늘 만료";
  return `D-${days}`;
}

const won = (n: number) => `${n.toLocaleString("ko-KR")}원`;

/** "90만 원 · 1회 5만 원" 처럼 가격과 1회당 가격을 한 줄로. */
export function priceLine(asking: number | null | undefined, perSession: number | null | undefined, side: "sell" | "buy"): string {
  if (asking == null) return side === "buy" ? "예산 미정" : "가격 미정";
  const head = side === "buy" ? `예산 ${won(asking)}` : won(asking);
  return perSession == null ? head : `${head} · 1회 ${won(perSession)}`;
}

/** 양도글 값을 /transfers 질문 답으로 바꿔요. 이름·연락처는 원래 없어요. */
export function prefillAnswers(p: TransferPrefill): Record<string, string> {
  const out: Record<string, string> = { role: p.role, source: "listing" };
  if (p.text) out.text = p.text;
  if (p.remaining_sessions != null) out.remaining = String(p.remaining_sessions);
  if (p.expires_on) out.expiry = p.expires_on;
  const biz = (p.biz_reg_no ?? "").replace(/\D/g, "");
  if (biz.length === 10) out.biz = biz;
  return out;
}
