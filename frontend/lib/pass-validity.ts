// 이용권 사용 기한 · 남은 횟수 페이스. "한 달 남았는데 10회 남았어요 → 주 2.3회꼴" 같은 안내.
// 기한(expires_on)은 문서에 적힌 값이거나 규정으로 계산해 사용자가 확인한 값이에요. 추측해서 채우지 않아요.

export type Pace = { days: number; tone: "forest" | "amber" | "coral" | "line"; title: string; sub: string };

const dayNum = (iso: string) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) / 86400000;

/** today·expires는 YYYY-MM-DD (KST). left는 남은 횟수(모르면 null). */
export function pace(expires: string | null | undefined, left: number | null, today: string): Pace | null {
  if (!expires) return null;
  const days = dayNum(expires) - dayNum(today);
  const d = expires.replaceAll("-", ".");
  if (days < 0) return left && left > 0
    ? { days, tone: "coral", title: `기한(${d})이 지났어요 · ${left}회 남음`, sub: "남은 횟수를 연장·이월할 수 있는지 가게에 물어보세요. 계약 규정을 함께 보세요." }
    : { days, tone: "line", title: `기한(${d})이 지났어요`, sub: "남은 횟수가 없거나 확인되지 않았어요." };
  if (left != null && left <= 0) return { days, tone: "forest", title: "다 썼어요", sub: `기한 ${d}까지 남은 횟수가 없어요.` };
  const when = days === 0 ? "오늘까지" : `${days}일 남음`;
  if (left == null) return { days, tone: days <= 30 ? "amber" : "line", title: `사용 기한 ${d} · ${when}`, sub: "남은 횟수를 적으면 얼마나 자주 가야 하는지 알려 드려요." };
  const perWeek = days === 0 ? left : left / (days / 7);
  const rate = Math.ceil(perWeek * 10) / 10;
  const tone = perWeek > 3 ? "coral" : perWeek > 1.5 ? "amber" : "forest";
  const sub = days === 0 ? `오늘 안에 ${left}회를 다 쓰긴 어려워요. 연장 규정을 확인해 보세요.`
    : tone === "coral" ? `주 ${rate}회꼴로 가야 다 써요. 연장·정지 규정이 있는지 확인해 보세요.`
    : `주 ${rate}회꼴로 가면 기한 안에 다 쓸 수 있어요.`;
  return { days, tone, title: `${when} · 남은 ${left}회`, sub };
}
