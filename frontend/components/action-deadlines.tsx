"use client";
// P0-03 실행 가능한 마지막 날짜 — GET /api/award/passes/{id}/deadlines · deadline-impact.
import { useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, errorMessage, type DeadlineImpact, type Deadlines } from "@/lib/api";
import { dDayLabel, deadlineStatusLabel, deadlineStatusTone } from "@/lib/award";

export function ActionDeadlines({ passId, expiresOn }: { passId: string; expiresOn: string | null }) {
  const [d, setD] = useState<Deadlines | null>(null);
  const [newDate, setNewDate] = useState(expiresOn ?? "");
  const [impact, setImpact] = useState<DeadlineImpact | null>(null);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState("");
  useEffect(() => {
    const ac = new AbortController();
    award.deadlines(passId, undefined, ac.signal).then(setD).catch(() => {});
    return () => ac.abort();
  }, [passId]);
  if (!d) return null;

  async function preview() {
    if (!newDate) return;
    setBusy(true); setFail("");
    try { setImpact(await award.deadlineImpact(passId, newDate)); }
    catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(false); }
  }

  return (
    <section className="card tight mt-16" aria-label="실행 가능한 마지막 날짜">
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <h3 style={{ fontSize: 15 }}>실행 가능한 마지막 날짜</h3>
        <Chip tone="line" sm>확정 {d.confirmed_count} · 미확인 {d.unconfirmed_count}</Chip>
      </div>
      <p className="cap mt-4">{d.note}</p>
      <ul className="stack mt-8" style={{ listStyle: "none", padding: 0, gap: 8 }}>
        {d.deadlines.map((x) => (
          <li key={x.kind} className="card tight" style={{ margin: 0 }}>
            <div className="row between" style={{ gap: 8, alignItems: "baseline" }}>
              <b style={{ fontSize: 14 }}>{x.label}</b>
              <span className="row" style={{ gap: 6 }}>
                <Chip tone={deadlineStatusTone(x.status)} sm>{deadlineStatusLabel(x.status)}</Chip>
                <span className="cap num">{x.date ? `${x.date} · ${dDayLabel(x.days_left)}` : "미확인"}</span>
              </span>
            </div>
            {x.date ? (
              <p className="cap mt-4">
                근거 · {x.basis.derivation ?? x.basis.quote ?? "저장된 기록"}
                {x.basis.clause_id ? ` (조항 ${x.basis.clause_id})` : ""}
              </p>
            ) : (
              <p className="cap mt-4">{x.reason ?? "계약서에 명시되지 않아 미확인으로 둬요"}</p>
            )}
            <p className="cap mt-4">{x.action}</p>
          </li>
        ))}
      </ul>

      <details className="mt-12">
        <summary className="cap" style={{ cursor: "pointer", fontWeight: 700 }}>만료일을 바꾸면 달라지는 것 (미리보기)</summary>
        <div className="row mt-8" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input type="date" className="inp" value={newDate} onChange={(e) => setNewDate(e.target.value)} aria-label="새 만료일" />
          <button type="button" className="btn sec sm" disabled={busy || !newDate} onClick={preview}>
            {busy ? "계산 중…" : "영향 보기"}
          </button>
        </div>
        {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
        {impact && (
          <div className="stack mt-8" style={{ gap: 6 }}>
            <p className="cap">미리보기일 뿐 저장하지 않아요 · {impact.change.before ?? "미확인"} → {impact.change.after ?? "미확인"}</p>
            <ul className="cap" style={{ paddingLeft: 18 }}>
              {impact.deadlines.filter((x) => x.changed).map((x) => (
                <li key={x.kind}>{x.label}: {x.before_date ?? "미확인"} → {x.after_date ?? "미확인"}</li>
              ))}
            </ul>
            {impact.goals.map((g) => <p key={g.goal_id} className="cap">맡긴 일 {g.goal_id} · {g.note}</p>)}
            {impact.drafts.map((x) => <p key={x.draft_id} className="cap">대기 요청서 {x.draft_id}({x.route}) · {x.note}</p>)}
            <p className="cap">
              만료 알림 일정 · {impact.notifications.payment_reminder_schedule_before.map((s) => s.on).join(", ") || "없음"}
              {" → "}
              {impact.notifications.payment_reminder_schedule_after.map((s) => s.on).join(", ") || "없음"}
            </p>
            <p className="cap">{impact.note}</p>
          </div>
        )}
      </details>
    </section>
  );
}
