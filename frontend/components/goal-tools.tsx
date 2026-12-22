"use client";
// 04-12 캘린더 초안(ICS) · 05-08 포기 기준 · 05-10 목표 기록 내보내기. 서버 데이터만 표시하고 자동 발송·자동 종료는 없다.
import { useCallback, useEffect, useState } from "react";
import { ApiError, downloadFromApi, errorMessage, p0b, type GiveUpCriteria } from "@/lib/api";

export function GoalTools({ goalId, version, status, onChanged }: { goalId: string; version?: number; status: string; onChanged: () => void }) {
  const [criteria, setCriteria] = useState<GiveUpCriteria | null>(null);
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState("");
  const [accepted, setAccepted] = useState<boolean | null>(null);
  const load = useCallback((signal?: AbortSignal) => {
    p0b.giveUpCriteria(goalId, signal).then(setCriteria).catch(() => setCriteria(null));
  }, [goalId]);
  useEffect(() => { const ac = new AbortController(); load(ac.signal); return () => ac.abort(); }, [load]);
  const final = status === "completed" || status === "cancelled";
  const c = criteria?.criteria;
  const g = criteria?.give_up;
  async function job(key: string, work: () => Promise<string>) {
    setBusy(key); setMsg(""); setFail("");
    try { setMsg(await work()); load(); onChanged(); }
    catch (e) {
      const detail = e instanceof ApiError && typeof e.data.detail === "string" ? e.data.detail : "";
      setFail(detail || errorMessage(e));
    } finally { setBusy(""); }
  }
  return <section className="card tight mt-16" aria-label="목표 내보내기와 포기 기준">
    <h3 style={{ fontSize: 16 }}>목표 기록과 종료 기준</h3>
    {msg && <p className="cap mt-8" role="status">{msg}</p>}
    {fail && <div className="td-err mt-8" role="alert">{fail}</div>}
    <div className="btn-row mt-12">
      <button type="button" className="btn pri sm" disabled={!!busy} onClick={() => job("pdf", async () => {
        await downloadFromApi(`/api/goals/${encodeURIComponent(goalId)}/export?format=pdf`, `떼돈-수행기록-${goalId}.pdf`);
        return "수행 기록을 PDF 파일로 내려받았어요 (한글 폰트 포함 · 개인정보 가림).";
      })}>{busy === "pdf" ? "만드는 중…" : "수행 기록 PDF 내려받기"}</button>
      <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => job("md", async () => {
        await downloadFromApi(`/api/goals/${encodeURIComponent(goalId)}/export?format=markdown`, `${goalId}-report.md`);
        return "목표 기록을 마크다운 파일로 내려받았어요 (개인정보 가림).";
      })}>{busy === "md" ? "준비 중…" : "마크다운으로 내려받기"}</button>
      <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => job("ics", async () => {
        try {
          const d = await p0b.calendarDraft(goalId);
          await downloadFromApi(`/api/goals/${encodeURIComponent(goalId)}/calendar-draft?format=ics`, `ttedon-${goalId}.ics`);
          return `${d.date} 다음 확인일을 캘린더 파일(.ics)로 내려받았어요. 캘린더에 자동으로 넣지는 않았어요.`;
        } catch (e) {
          if (e instanceof ApiError && e.data.error === "no_next_check_date") return "다음 확인일이 정해지면 캘린더 초안을 만들 수 있어요.";
          throw e;
        }
      })}>{busy === "ics" ? "준비 중…" : "다음 확인일 캘린더 초안"}</button>
    </div>

    {!final && criteria && <>
      <details className="mt-16">
        <summary style={{ cursor: "pointer" }}>포기 기준 {c ? "· 저장됨" : "· 아직 없음"}</summary>
        {c && <p className="cap mt-8">{[
          c.deadline ? `마감 ${c.deadline}` : "", c.max_follow_ups != null ? `후속 최대 ${c.max_follow_ups}회` : "",
          c.stop_below_amount != null ? `남은 금액 ${c.stop_below_amount.toLocaleString("ko-KR")}원 이하` : "",
          c.no_response_days != null ? `무응답 ${c.no_response_days}일` : "",
        ].filter(Boolean).join(" · ")}</p>}
        <form key={criteria.version} className="mt-8" onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const num = (k: string) => { const v = String(f.get(k) ?? "").trim(); return v ? Number(v) : null; };
          const deadline = String(f.get("deadline") ?? "").trim() || null;
          const max_follow_ups = num("max_follow_ups"), stop_below_amount = num("stop_below_amount"), no_response_days = num("no_response_days");
          if (!f.has("confirmed")) { setFail("기준을 확인했다는 칸을 먼저 체크해 주세요."); return; }
          if (deadline === null && max_follow_ups === null && stop_below_amount === null && no_response_days === null) {
            setFail("포기 기준을 하나 이상 적어 주세요."); return;
          }
          await job("criteria", async () => {
            await p0b.setGiveUpCriteria(goalId, { version: criteria.version, confirmed: true, deadline, max_follow_ups, stop_below_amount, no_response_days });
            return "포기 기준을 저장했어요. 기준을 넘으면 먼저 제안하고, 종료는 확인을 받은 뒤에만 해요.";
          });
        }}>
          <p className="cap">기준을 넘으면 목표를 멈추고 포기를 제안해요. 수락하기 전에는 취소되지 않아요.</p>
          <div className="field mt-8"><label htmlFor="gu-deadline">마감일 (선택)</label><input id="gu-deadline" className="inp" type="date" name="deadline" defaultValue={c?.deadline ?? ""}/></div>
          <div className="field mt-8"><label htmlFor="gu-follow">후속 요청 최대 횟수 (선택)</label><input id="gu-follow" className="inp num" type="number" min={0} max={10} name="max_follow_ups" defaultValue={c?.max_follow_ups ?? ""}/></div>
          <div className="field mt-8"><label htmlFor="gu-amount">남은 금액이 이 금액 이하면 포기 제안 (원, 선택)</label><input id="gu-amount" className="inp num" type="number" min={0} name="stop_below_amount" defaultValue={c?.stop_below_amount ?? ""}/></div>
          <div className="field mt-8"><label htmlFor="gu-days">무응답 일수 (선택)</label><input id="gu-days" className="inp num" type="number" min={1} max={120} name="no_response_days" defaultValue={c?.no_response_days ?? ""}/></div>
          <label style={{ display: "flex", gap: 8, minHeight: 44, alignItems: "center" }}>
            <input type="checkbox" name="confirmed"/> 이 기준을 확인했어요
          </label>
          <div className="btn-row mt-8">
            <button type="submit" className="btn sec sm" disabled={!!busy}>{busy === "criteria" ? "저장 중…" : "포기 기준 저장"}</button>
            <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => job("eval", async () => {
              const r = await p0b.evaluateGiveUp(goalId);
              if (!r.triggered) return "아직 포기 기준을 넘지 않았어요.";
              setAccepted(null);
              return `포기 제안이 생겼어요: ${r.reasons.map((x) => x.message ?? x.code).join(" / ")}`;
            })}>{busy === "eval" ? "확인 중…" : "지금 기준과 비교"}</button>
          </div>
        </form>
      </details>
      {g?.triggered && <div className="mt-12">
        <p className="sub" style={{ fontWeight: 700 }}>포기할까요? 수락하면 목표를 종료하고, 거절하면 이어서 챙겨요.</p>
        <div className="btn-row mt-8">
          <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => job("decline", async () => {
            await p0b.confirmGiveUp(goalId, false, version);
            return "포기를 거절했어요. 목표를 계속 챙겨요.";
          })}>계속 챙기기</button>
          <button type="button" className="btn pri sm" disabled={!!busy} onClick={() => {
            if (!window.confirm("이 맡긴 일을 종료(취소)할까요? 포기 기준을 수락하면 다시 확인하지 않아요.")) return;
            void job("accept", async () => {
              await p0b.confirmGiveUp(goalId, true, version);
              return "포기 기준을 수락해 맡긴 일을 종료했어요.";
            });
          }}>{busy === "accept" ? "종료 중…" : "포기하고 종료"}</button>
        </div>
        {accepted === null && <span className="cap" />}
      </div>}
    </>}
  </section>;
}
