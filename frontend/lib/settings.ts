// G1 설정 화면 도우미 (조용한 시간 · 하루 알림 수 · 기본 말투). 서버 모양: GET /api/personal/profile.
import type { PersonalProfile, QuietHours, Tone } from "./api.ts";

export const TONES: { value: Tone; label: string }[] = [
  { value: "plain", label: "담백하게" }, { value: "warm", label: "다정하게" }, { value: "coordinating", label: "조율하듯" },
];

/** 서버는 "21:00:00"으로 돌려줘요. 시간 입력칸은 "21:00"을 써요. */
export function hhmm(t: string | null | undefined): string {
  const m = /^(\d{1,2}):(\d{2})/.exec(t ?? "");
  return m ? `${m[1].padStart(2, "0")}:${m[2]}` : "";
}

/** "21:00" → "밤 9시", "08:30" → "아침 8시 30분" */
export function clockLabel(t: string): string {
  const v = hhmm(t);
  if (!v) return "미정";
  const [h, m] = v.split(":").map(Number);
  const part = h < 5 ? "새벽" : h < 12 ? "아침" : h < 18 ? "낮" : "밤";
  const h12 = h === 0 ? 12 : h > 12 ? h - 12 : h;
  return `${part} ${h12}시${m ? ` ${m}분` : ""}`;
}

export function quietLabel(q: QuietHours): string {
  return q.enabled ? `${clockLabel(q.start)} ~ ${clockLabel(q.end)}` : "꺼 둠";
}

export function limitLabel(n: number): string {
  return n === 0 ? "위험 알림만" : `하루 ${n}번까지`;
}

export type NotifyForm = { tone: Tone | null; quiet: QuietHours; limit: number };

export function toForm(p: PersonalProfile): NotifyForm {
  return { tone: p.default_tone ?? null, quiet: { enabled: p.quiet_hours.enabled, start: hhmm(p.quiet_hours.start), end: hhmm(p.quiet_hours.end) }, limit: p.daily_notification_limit };
}

/** 저장할 수 없는 이유. 없으면 null. */
export function formProblem(f: NotifyForm): string | null {
  if (f.quiet.enabled && (!hhmm(f.quiet.start) || !hhmm(f.quiet.end))) return "조용한 시간의 시작과 끝을 골라 주세요.";
  if (f.quiet.enabled && hhmm(f.quiet.start) === hhmm(f.quiet.end)) return "조용한 시간의 시작과 끝이 같을 수 없어요.";
  if (!Number.isInteger(f.limit) || f.limit < 0 || f.limit > 10) return "하루 알림 수는 0~10 사이로 골라 주세요.";
  return null;
}

export function sameForm(a: NotifyForm, b: NotifyForm): boolean {
  return a.tone === b.tone && a.limit === b.limit && a.quiet.enabled === b.quiet.enabled && hhmm(a.quiet.start) === hhmm(b.quiet.start) && hhmm(a.quiet.end) === hhmm(b.quiet.end);
}
