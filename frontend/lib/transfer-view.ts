// 양도·양수 결과 화면의 순수 도우미 (서버 호출 없음). 판단은 서버가 하고, 여기서는 보여 줄 순서와 강조만 정해요.

export type Part = { text: string; on: boolean };
/** 글에서 꼭 볼 부분만 나눠요. 글자는 하나도 바꾸지 않아서 이어 붙이면 원문 그대로예요. */
export function markParts(text: string, pattern: RegExp): Part[] {
  const out: Part[] = [];
  let at = 0;
  for (const m of text.matchAll(new RegExp(pattern.source, "g"))) {
    if (!m[0]) continue;
    if (m.index > at) out.push({ text: text.slice(at, m.index), on: false });
    out.push({ text: m[0], on: true });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), on: false });
  return out;
}

/** 물어볼 글에서 상대가 꼭 답해야 할 것 */
export const ASK = /남은 (?:횟수|기간)와? ?만료일|명의 변경 절차와 수수료|부담할 사람|원계약서|센터 동의 기록|함께 작성한 양도계약서|대금 반환 방법|환불[^.]{0,8}기준/;
/** 약관·계약 문구에서 양도와 바로 이어지는 부분 */
export const CLAUSE = /폐업 예정일 14일 전까지 그 사실을 회원에게 통지|사업자의 동의를 받아|함께 양도계약서를 체결|(?:양도|명의 ?변경)[^.,\n]{0,12}(?:불가|금지|할 수 없)[^.,\n]{0,6}|센터 동의|수수료(?:는)? ?[\d,.]+ ?(?:만 ?원|천 ?원|원|%)/;
/** 주의 문구에서 먼저 눈에 들어와야 할 말 */
export const WARN = /원계약서|문을 닫는다고 공지했어요|구매자에게 이 사실을 알려 주세요|명의 변경이 되는지|수수료를 누가 내는지|어떻게 돌려받을지|보내지 마세요|거래를 멈추고|이미 지났어요|오늘이 만료일|만료가 \d+일|남은 횟수가 없어요|거절됐어요|계약 명의자와 달라요|양도 제한|이체 내역|보관해 주세요/;

/** 폐업 요청서에서 꼭 볼 말: 금액과 요청하는 일. */
export const DRAFT = /\d[\d,]*(?:만 ?)?원|지급(?:을)? ?거절|계약(?:의)? 해지|환급|\d+월 \d+일/;

export type ViewInput = {
  role?: string; situation: string; payment_stage: string | null; registered: boolean | null; next_step: string; warnings: string[];
  transferability: { label: string; status?: string; requires_business_consent?: boolean };
};
const buyerBeforePaying = (d: ViewInput) => d.role === "buyer" && d.situation === "normal" && d.payment_stage === "none" && d.registered !== true;

/** 맨 위 결론. 아직 안 보낸 양수인에게만 '보내지 마세요'를 앞에 두고, 서버의 판단 문장은 늘 함께 보여요. */
export function headline(d: ViewInput): { title: string; notes: string[] } {
  const label = d.transferability.label;
  if (buyerBeforePaying(d) && d.transferability.status !== "allowed_with_consent") return { title: "아직 돈을 보내지 마세요.", notes: [label, d.next_step] };
  return { title: label, notes: [d.next_step] };
}

/** 꼭 확인할 것: 서버의 주의 문구를 하나도 빼지 않고, 일반 거래에만 물어볼 일을 더해요. */
export function checks(d: ViewInput): string[] {
  const out = [...d.warnings];
  if (d.situation === "normal" && d.transferability.requires_business_consent) out.push("센터에 명의 변경이 되는지, 수수료를 누가 내는지 물어보세요.");
  if (buyerBeforePaying(d)) out.push("명의 변경이 안 되면 돈을 어떻게 돌려받을지 판매자와 정하세요.");
  return [...new Set(out)];
}

/** 판매글 금액과 수수료의 합. 수수료 금액을 모르면 더하지 않아요. */
export function payTotal(asking: number | null | undefined, fee: number | null | undefined): { total: number; withFee: boolean } | null {
  if (asking == null) return null;
  return fee == null ? { total: asking, withFee: false } : { total: asking + fee, withFee: true };
}
/** "2027-03-31" → "2027년 3월 31일". 모르는 모양이면 그대로 둬요. */
export function dayLabel(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  return m ? `${m[1]}년 ${Number(m[2])}월 ${Number(m[3])}일` : iso;
}
