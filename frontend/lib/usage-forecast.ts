// 소진 예측 (추가 기획 11). 주당 횟수는 사용자가 움직이는 '가정'이고 어디에도 저장하지 않아요.
// 예약 데이터가 연결돼 있지 않아서 실제로 예약할 수 있는 횟수는 말하지 않아요.
export type Forecast = { weeks: number; expected: number; left: number; enough: boolean };

export function weeksLeft(expiresOn: string | null | undefined, today: string): number | null {
  if (!expiresOn) return null;
  const d = (Date.parse(expiresOn.slice(0, 10)) - Date.parse(today)) / 86400000;
  return Number.isFinite(d) ? Math.max(0, d / 7) : null;
}

/** 예상 사용 = min(남은 횟수, 기간 안 예상 이용). bookable을 알 때만 함께 봐요. */
export function forecast(remaining: number, weeks: number, perWeek: number, bookable?: number | null): Forecast {
  const plan = Math.floor(weeks * perWeek);
  const expected = Math.max(0, Math.min(remaining, plan, bookable ?? Infinity));
  return { weeks, expected, left: remaining - expected, enough: expected >= remaining };
}

/** 만료 전에 다 쓰려면 일주일에 몇 번인지 (올림). 7번으로도 모자라면 null. */
export function neededPerWeek(remaining: number, weeks: number): number | null {
  if (remaining <= 0) return 0;
  for (let n = 1; n <= 7; n++) if (forecast(remaining, weeks, n).enough) return n;
  return null;
}
