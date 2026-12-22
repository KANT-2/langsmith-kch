"use client";
// 맡긴 일 상세 (후속 고도화 04·05). 모든 진행 상태는 GET /api/goals/{id}의 서버 단계 상태 그대로예요(화면이 꾸미지 않음).
// 승인은 여기서 하지 않고 사건의 요청서 검토 화면으로 보내요. 다시 확인·멈춤·재개·취소만 이 화면에서 해요.
import { GoalControls } from "./goal-controls";
import { GoalTools } from "./goal-tools";
import { ReplyFollowups } from "./reply-followups";
import Link from "next/link";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { Failed, Loading, useServer } from "@/components/td/state";
import { Chip, Face, Guard } from "@/components/td/ui";
import { errorMessage, wave, type Goal } from "@/lib/api";
import { STEP_MARK, TOOL_LABEL, goalStatus, stepSummary } from "@/lib/goal";

const when = (iso: string) => new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

export function GoalScreen({ id }: { id: string }) {
  const { data, setData, error, reload } = useServer<Goal>((signal) => wave.goal(id, signal));
  const [busy, setBusy] = useState<string | null>(null);
  const [fail, setFail] = useState("");
  async function act(action: "advance" | "pause" | "resume" | "cancel") {
    if (action === "cancel" && !window.confirm("맡긴 일을 취소할까요? 취소하면 다시 확인하거나 요청서를 준비하지 않아요.")) return;
    setBusy(action); setFail("");
    try { setData(await wave.goalAction(id, action)); } catch (e) { setFail(errorMessage(e)); } finally { setBusy(null); }
  }
  if (error) return <ProductShell current="/" back="/" title="맡긴 일"><Failed message={error} onRetry={reload} /></ProductShell>;
  if (!data) return <ProductShell current="/" back="/" title="맡긴 일"><Loading>맡긴 일을 불러오고 있어요.</Loading></ProductShell>;
  const g = data, st = goalStatus(g.status);
  const caseId = g.case_ids[g.case_ids.length - 1];
  const final = g.status === "completed" || g.status === "cancelled";
  const waiting = g.steps.filter((s) => ["waiting_approval", "waiting_external", "blocked", "failed"].includes(s.status));
  return <ProductShell current="/" back="/" title="맡긴 일">
    <div className="row" style={{ gap: 12, alignItems: "center", padding: "4px 2px 0" }}>
      <span style={{ width: 64, height: 64, flex: "none" }}><Face k={st.face} /></span>
      <div style={{ minWidth: 0 }}><Chip tone={st.tone}>{st.label}</Chip>
        <h2 className="h-md" style={{ marginTop: 6 }}>{g.title}</h2>
        <p className="sub">{st.line}</p></div>
    </div>

    <div className="card tight mt-16" aria-label="진행 정도">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
        <b>생략 포함 {g.progress.done}/{g.progress.total}</b><span className="cap">계획 {g.plan_version}판 · {when(g.updated_at)} 확인</span></div>
      <div role="progressbar" aria-valuemin={0} aria-valuemax={g.progress.total} aria-valuenow={g.progress.done}
        style={{ height: 6, background: "var(--line, #e3e6e1)", borderRadius: 3, marginTop: 8, overflow: "hidden" }}>
        <div style={{ width: `${g.progress.total ? (g.progress.done / g.progress.total) * 100 : 0}%`, height: "100%", background: "var(--forest-500, #2f6b4f)" }} /></div>
      {g.next_check_on && !final && <p className="cap mt-8">다음 확인 · {g.next_check_on.replaceAll("-", ".")}</p>}
    </div>

    <GoalControls g={g} update={setData}/>
    <GoalTools goalId={g.goal_id} version={g.version} status={g.status} onChanged={reload}/>
    <ReplyFollowups goalId={g.goal_id} caseId={caseId} />
    {g.needs_approval && <Guard tone="amber" icon="lock">승인이 필요해요. <Link href={`/cases/${encodeURIComponent(caseId)}`}>요청서 검토하러 가기</Link></Guard>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}

    <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>떼돈이 한 일과 남은 일</p>
    <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 0 }}>
      {g.steps.map((s, i) => {
        const m = STEP_MARK[s.status] ?? STEP_MARK.pending, sum = stepSummary(s.kind, s.result);
        const active = ["waiting_approval", "waiting_external", "blocked", "failed"].includes(s.status);
        return <li key={s.step_id} style={{ display: "grid", gridTemplateColumns: "28px 1fr", gap: 10, padding: "12px 2px", borderTop: i ? "1px solid var(--line, #e3e6e1)" : undefined }}>
          <span aria-hidden="true" style={{ width: 24, height: 24, borderRadius: 12, display: "grid", placeItems: "center", fontSize: 13, fontWeight: 800,
            background: s.status === "done" ? "var(--forest-500, #2f6b4f)" : active ? "var(--amber-100, #fdf0d5)" : "transparent",
            color: s.status === "done" ? "#fff" : "inherit", border: s.status === "done" ? 0 : "1.5px solid var(--line-strong, #c9cfc7)" }}>{m.mark}</span>
          <div style={{ minWidth: 0 }}>
            <div className="row" style={{ gap: 6, alignItems: "center", flexWrap: "wrap" }}><b style={{ fontSize: 15 }}>{s.title}</b><span className="cap">{m.label}</span></div>
            {sum && <p className="sub" style={{ marginTop: 2 }}>{sum}</p>}
            {s.error && <p className="cap" style={{ marginTop: 2, color: s.status === "blocked" ? "var(--red)" : undefined }}>{s.error}</p>}
            {s.evidence.length > 0 && <p className="cap" style={{ marginTop: 2 }}>실행한 도구 · {s.evidence.map((e) => `${TOOL_LABEL[e.tool] ?? e.tool}${e.ok ? "" : "(실패)"}`).join(", ")}</p>}
          </div>
        </li>;
      })}
    </ol>

    {g.replan_reasons.length > 0 && <>
      <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>계획이 바뀐 이유</p>
      <div className="stack" style={{ gap: 6 }}>{g.replan_reasons.slice().reverse().map((r) => <p key={r.version} className="sub"><b>{r.version}판</b> · {r.reason} <span className="cap">({when(r.at)})</span></p>)}</div>
    </>}

    <p className="cap" style={{ fontWeight: 700, margin: "24px 4px 8px" }}>처리 기록</p>
    <div className="stack" style={{ gap: 4 }}>{g.history.slice().reverse().slice(0, 12).map((h, i) => <p key={i} className="cap"><b>{when(h.at)}</b> · {h.message}</p>)}</div>
    <p className="cap mt-8">{g.planner.kind === "deep_agents" ? `하위 에이전트 검토에 AI를 ${g.planner.model_calls}번 썼어요.` : "규칙과 확인 도구로 진행했어요. AI 호출은 쓰지 않았어요."} <Link href={`/cases/${encodeURIComponent(caseId)}`}>사건 보기</Link></p>

    {!final && <div className="btn-row mt-20">
      <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => act("cancel")}>{busy === "cancel" ? "취소 중…" : "맡긴 일 취소"}</button>
      {g.status === "paused" || g.status === "on_hold"
        ? <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => act("resume")}>{busy === "resume" ? "이어 가는 중…" : "다시 이어 가기"}</button>
        : <button type="button" className="btn sec sm" disabled={!!busy} onClick={() => act("pause")}>{busy === "pause" ? "멈추는 중…" : "잠시 멈추기"}</button>}
      <button type="button" className="btn pri sm" disabled={!!busy || g.status === "paused"} onClick={() => act("advance")}>{busy === "advance" ? "확인 중…" : "지금 다시 확인"}</button>
    </div>}
    {waiting.length > 0 && !final && <p className="cap mt-8" role="status">기다리는 일 {waiting.length}개 · 새 소식이 오면 하루 한 번 알아서 다시 확인해요.</p>}
  </ProductShell>;
}
