"use client";
// 공통 부품 1: MoneyProgress(환불·상환·완료) · UsageProgress(이용 횟수). 수치는 서버 값 그대로, 색 말고 글로도 읽혀요.
import type { ReactNode } from "react";
import { PROGRESS_LABEL, progressText, ratioOf, type MoneyProgress as Money } from "@/lib/money-progress";

const won = (n: number) => n.toLocaleString("ko-KR");
export function Amount({ value, unit = "원" }: { value: number | null | undefined; unit?: string }) {
  return value == null ? <span className="amt" style={{ fontSize: 26 }}>확인 필요</span> : <span className="amt">{won(value)}<small>{unit}</small></span>;
}

/** show: 가장 크게 보일 금액. 진행 중엔 남은 돈, 끝났으면 받은 돈. */
export function MoneyProgress({ p, label, got = "받음", base = "예정", show = "remaining", compact }: {
  p: Money; label: ReactNode; got?: string; base?: string; show?: "remaining" | "received"; compact?: boolean }) {
  const r = ratioOf(p);
  return <div className="mp" data-state={p.state}>
    {!compact && <><span className="l">{label}</span><Amount value={show === "received" ? p.confirmed_received : p.remaining} /></>}
    <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={r == null ? undefined : Math.floor(r * 100)} aria-valuetext={progressText(p)}
      aria-label={typeof label === "string" ? label : "받은 금액"}>{r != null && <i style={{ width: `${r * 100}%` }} />}</div>
    {p.state === "waiting" && p.total ? <div className="ends"><span>{got === "갚음" ? "갚은" : "받은"} 기록이 아직 없어요</span><span>{base} <b>{won(p.total)}원</b></span></div>
      : r == null ? <div className="ends"><span>{PROGRESS_LABEL[p.state === "error" ? "error" : "unknown"]}</span><span>기준 금액을 알면 진행률을 보여 드려요</span></div>
      : <div className="ends"><span>{got} <b>{won(p.confirmed_received!)}원</b></span><span>{base} <b>{won(p.total!)}원</b></span></div>}
  </div>;
}

/** 이용 횟수. guess는 '예측'이라 빗금으로만 그리고 실제 기록과 섞지 않아요. */
export function UsageProgress({ used, total, guess = 0, left, right }: { used: number | null; total: number | null; guess?: number; left?: ReactNode; right?: ReactNode }) {
  const ok = used != null && !!total && used <= total;
  return <div className="mp">
    <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={total ?? undefined} aria-valuenow={ok ? used! : undefined}
      aria-label="이용 횟수" aria-valuetext={ok ? `${total}회 중 ${used}회 사용${guess ? `, 예측 ${guess}회` : ""}` : "횟수 확인 필요"}>
      {ok && <><i style={{ width: `${(used! / total!) * 100}%` }} />{guess > 0 && <span className="guess" style={{ width: `${(guess / total!) * 100}%` }} />}</>}</div>
    <div className="ends"><span>{left ?? (ok ? <><b>{used}회</b> 사용</> : "사용 횟수 확인 필요")}</span><span>{right}</span></div>
  </div>;
}
