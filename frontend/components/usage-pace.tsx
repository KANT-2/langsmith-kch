"use client";
// 02-02 이용 속도 예측 — 실측 기록이 부족하면 숫자를 만들지 않는다. GET /api/passes/{id}/usage-pace.
import { useEffect, useState } from "react";
import { p0b } from "@/lib/api";

type Pace = { pass_id: string; status: string; message: string; reason?: string; basis?: string };

export function UsagePace({ passId }: { passId: string }) {
  const [p, setP] = useState<Pace | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    p0b.usagePace(passId, ac.signal).then(setP).catch(() => setP(null));
    return () => ac.abort();
  }, [passId]);
  if (!p) return null;
  const ok = p.status === "likely_exhaust" || p.status === "likely_unused";
  return <section className="card tight mt-12" aria-label="이용 속도 예측">
    <h3 style={{ fontSize: 15 }}>이 속도면 만료 전에 다 쓸 수 있을까요?</h3>
    <p className="sub mt-8">{ok ? p.message : p.message}</p>
    {p.basis && <p className="cap mt-4">{p.basis}</p>}
    {!ok && <p className="cap mt-4">이용 기록이 쌓이면 계산해서 알려 드려요. 기록이 부족할 때는 예측하지 않아요.</p>}
  </section>;
}
