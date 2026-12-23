"use client";
// 승인한 글을 복사해서 직접 내는 단계. 떼돈은 실제로 보내지 않으므로, 승인 뒤에 여기서 끊기지 않게 이어 줘요.
import { useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { copyText, submitSteps } from "@/lib/submit";
import { letterText, providedInfo } from "@/lib/draft-info";
import type { Draft, Route } from "@/lib/types";

export function CopyButton({ text, label = "글 복사하기", primary }: { text: string; label?: string; primary?: boolean }) {
  const [msg, setMsg] = useState("");
  return <>
    <button type="button" className={`btn ${primary ? "pri" : "sec"} mt-12`} onClick={async () => setMsg(await copyText(text)
      ? "복사했어요. 보낼 곳에 붙여 넣어 주세요." : "이 브라우저에서는 복사하지 못했어요. 글을 길게 눌러 복사해 주세요.")}>{label}</button>
    <p className="cap mt-8" role="status">{msg}</p></>;
}

export function SubmitGuide({ text, route, primary }: { text: string; route: Route; primary?: boolean }) {
  return <section aria-label="직접 내는 방법">
    <CopyButton text={text} primary={primary} />
    <h3 className="lbl-s" style={{ marginTop: 16 }}>이렇게 직접 내요</h3>
    <ol className="steps-n">{submitSteps(route).map((s) => <li key={s}>{s}</li>)}</ol>
  </section>;
}

/** 모의 보낸 편지함: 목록에는 글이 없어서, 누를 때 그 요청서를 읽어 와요. */
export function OutboxCopy({ draftId }: { draftId: string }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState("");
  if (draft) return <><div className="paper product-draft-body mt-12">{draft.body}</div>{providedInfo(draft).length > 0 && <p className="cap mt-8">적어 둔 정보 · {providedInfo(draft).map((x) => `${x.label} ${x.value}`).join(", ")}</p>}<SubmitGuide text={letterText(draft)} route={draft.route} /></>;
  return <><button type="button" className="btn sec sm mt-12" disabled={busy} onClick={async () => {
    setBusy(true); setFail("");
    try { setDraft(await api.draft(draftId)); } catch (e) { setFail(errorMessage(e)); } finally { setBusy(false); }
  }}>{busy ? "불러오고 있어요…" : "글 보고 직접 내기"}</button>{fail && <div className="td-err mt-8" role="alert">{fail}</div>}</>;
}
