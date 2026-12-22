"use client";

import { useState } from "react";
import { request, type Goal } from "@/lib/api";

const labels = {read:"계약·기억 조회",search:"근거 검색",prepare:"요청서 준비",track:"지속 추적",notify:"목표 알림",retry:"실패 시 한 번 재시도"};
type Scope = Record<keyof typeof labels, boolean> & {until:string|null};
type Extended = Goal & {limits?:Scope;report?:Record<"completed"|"skipped"|"calls"|"success"|"failures"|"replans",number>};

export function GoalControls({g, update}: {g:Extended; update:(next:Goal)=>void}) {
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  const r=g.report;
  if (!r) return null;
  const final=["completed","cancelled"].includes(g.status);
  return <section className="card tight mt-16">
    <h3 style={{fontSize:16}}>현재 계획의 실행 기록</h3>
    <p className="sub mt-8">완료 {r.completed} · 생략 {r.skipped} · 실패 상태 {r.failures}</p>
    <p className="sub">기록된 도구 호출 {r.calls}회 중 성공 {r.success}회 · 누적 재계획 {r.replans}회</p>
    {!final && <details className="mt-16">
      <summary style={{cursor:"pointer"}}>위임 범위와 종료일</summary>
      <form key={g.version} onSubmit={async e=>{
        e.preventDefault();
        const form=new FormData(e.currentTarget);
        if (!window.confirm("이 범위로 앞으로의 목표 실행을 제한할까요? 기존 요청서는 별도로 거절할 수 있어요.")) return;
        setBusy(true);
        try {
          const next=await request<Goal>("/api/goals/"+encodeURIComponent(g.goal_id)+"/limits",{
            method:"PUT",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({...Object.fromEntries(Object.keys(labels).map(k=>[k,form.has(k)])),
              version:g.version,confirmed:true,until:form.get("until")||null})
          });
          update(next); setMessage(next.status==="paused"?"저장했어요. 지금은 멈춰 있어요.":"저장했어요.");
        } catch { setMessage("저장하지 못했어요. 새로고침 후 다시 시도해 주세요."); }
        finally { setBusy(false); }
      }}>
        <p className="cap mt-8">끈 항목이 필요한 단계에서만 멈추고, 나머지 일은 계속해요. 다시 켜면 멈춘 단계부터 이어 가요. 종료일이 지나면 전체를 멈춰요. 이미 한 승인에는 적용되지 않아요.</p>
        {(Object.keys(labels) as (keyof typeof labels)[]).map(k=>
          <label key={k} style={{display:"flex",gap:8,minHeight:44,alignItems:"center"}}>
            <input type="checkbox" name={k} defaultChecked={g.limits?.[k]??true}/>{labels[k]}
          </label>)}
        <label>마지막 실행일 (한국 시간, 선택)
          <input style={{display:"block",width:"100%",padding:8}} type="date" name="until" defaultValue={g.limits?.until??""}/>
        </label>
        <button className="btn sec mt-8" disabled={busy}>{busy?"저장 중…":"위임 범위 저장"}</button>
        <p role="status">{message}</p>
      </form>
    </details>}
    <button type="button" className="btn sec sm mt-16" onClick={()=>window.print()}>현재 화면 인쇄 · PDF 저장</button>
  </section>;
}
