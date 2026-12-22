"use client";
// 시간·월 고르기. 브라우저마다 다르게 생긴 기본 선택창 대신 공통 드롭다운을 써요. 값 모양은 그대로예요("21:00", "2026-12").
import { Dropdown } from "./interactive";

export function timeLabel(v: string): string {
  const [h, m] = v.split(":").map(Number);
  return `${h < 6 ? "새벽" : h < 12 ? "아침" : h < 18 ? "낮" : "밤"} ${h % 12 || 12}시${m ? ` ${m}분` : ""}`;
}
export function TimeField({ label, value, onChange, disabled }: { label: string; value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const all = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);
  if (value && !all.includes(value)) { all.push(value); all.sort(); } // 예전에 저장한 분 단위 값도 그대로 보여요
  return <div className="sj td-dd"><Dropdown label={label} value={value} disabled={disabled} search={false} onChange={onChange} options={all.map((v) => ({ value: v, label: timeLabel(v) }))} /></div>;
}
export function MonthField({ label, value, onChange, thisMonth, count = 12 }: { label: string; value: string; onChange: (v: string) => void; thisMonth: string; count?: number }) {
  const [y, m] = thisMonth.split("-").map(Number);
  const list = Array.from({ length: count }, (_, i) => { const n = y * 12 + (m - 1) - i; return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, "0")}`; });
  if (value && !list.includes(value)) list.push(value);
  return <div className="sj td-dd"><Dropdown label={label} value={value} search={false} onChange={onChange} options={list.map((v) => ({ value: v, label: `${v.slice(0, 4)}년 ${Number(v.slice(5))}월${v === thisMonth ? " (이번 달)" : ""}` }))} /></div>;
}
