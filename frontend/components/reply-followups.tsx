"use client";
// P0-05 실제 답변 기반 후속 관리 — /api/award/gmail/links · replies · prepare-request.
// 답변은 규칙으로 분석·비교만 하고, 환불 확인 응답이나 발송을 자동으로 바꾸지 않는다.
import { useCallback, useEffect, useState } from "react";
import { Chip } from "@/components/td/ui";
import { award, errorMessage, type GmailLink, type GmailReply } from "@/lib/api";
import { replyStatusLabel, replyStatusTone, wonKrw } from "@/lib/award";

export function ReplyFollowups({ goalId, caseId }: { goalId: string; caseId: string }) {
  const [links, setLinks] = useState<GmailLink[]>([]);
  const [threadId, setThreadId] = useState("");
  const [messageId, setMessageId] = useState("");
  const [body, setBody] = useState("");
  const [reply, setReply] = useState<GmailReply | null>(null);
  const [prepared, setPrepared] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);
  const [fail, setFail] = useState("");

  const reload = useCallback(async () => {
    try {
      const out = await award.gmailLinks();
      setLinks(out.links.filter((l) => l.goal_id === goalId || l.case_id === caseId));
    } catch { /* 목록이 없어도 화면은 유지 */ }
  }, [goalId, caseId]);
  useEffect(() => {
    const ac = new AbortController();
    award.gmailLinks(ac.signal)
      .then((out) => { if (!ac.signal.aborted) setLinks(out.links.filter((l) => l.goal_id === goalId || l.case_id === caseId)); })
      .catch(() => { /* 목록이 없어도 화면은 유지 */ });
    return () => ac.abort();
  }, [goalId, caseId]);

  async function link() {
    if (!threadId.trim()) return;
    setBusy("link"); setFail("");
    try {
      await award.linkGmail({ thread_id: threadId.trim(), goal_id: goalId, case_id: caseId });
      setThreadId(""); await reload();
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(null); }
  }

  async function submitReply() {
    const t = (links[0]?.thread_id ?? threadId).trim();
    if (!t || !messageId.trim() || !body.trim()) return;
    setBusy("reply"); setFail(""); setPrepared("");
    try {
      const out = await award.recordReply({ message_id: messageId.trim(), thread_id: t, body: body.trim() });
      setReply(out); setMessageId(""); setBody(""); await reload();
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(null); }
  }

  async function prepare() {
    if (!reply) return;
    setBusy("prep"); setFail("");
    try {
      const out = await award.prepareReplyRequest(reply.reply_id);
      setPrepared(out.draft_id);
      await reload();
    } catch (e) { setFail(errorMessage(e)); }
    finally { setBusy(null); }
  }

  return (
    <section className="card tight mt-16" aria-label="실제 답변 기반 후속 관리">
      <h3 style={{ fontSize: 15 }}>상대 답변 확인 · 후속 요청</h3>
      <p className="cap mt-4">답변을 붙여 넣으면 금액·기한·조건을 읽어 기존 요청과 비교해요. 자동으로 발송하거나 환불 응답을 바꾸지 않아요.</p>

      {links.length > 0 ? (
        <ul className="mt-8" style={{ paddingLeft: 18 }}>
          {links.map((l) => (
            <li key={l.link_id} className="cap">
              <b>{l.thread_id}</b> · <Chip tone={replyStatusTone(l.reply_status ?? l.last_status)} sm>{replyStatusLabel(l.reply_status ?? l.last_status)}</Chip>
              {l.last_reply ? ` · ${l.last_reply.summary}` : " · 아직 받은 답변이 없어요"}
            </li>
          ))}
        </ul>
      ) : (
        <p className="cap mt-8">연결된 Gmail 스레드가 없어요. 스레드 ID를 연결해 주세요.</p>
      )}

      <div className="row mt-8" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="inp" placeholder="Gmail thread ID" aria-label="Gmail 스레드 ID" value={threadId} onChange={(e) => setThreadId(e.target.value)} />
        <button type="button" className="btn sec sm" disabled={busy === "link" || !threadId.trim()} onClick={link}>
          {busy === "link" ? "연결 중…" : "이 맡긴 일에 스레드 연결"}
        </button>
      </div>

      {links.length > 0 && (
        <details className="mt-8">
          <summary className="cap" style={{ cursor: "pointer", fontWeight: 700 }}>받은 답변 기록하기</summary>
          <div className="stack mt-8" style={{ gap: 8 }}>
            <input className="inp" placeholder="message ID (같으면 다시 분석하지 않아요)" aria-label="메시지 ID" value={messageId} onChange={(e) => setMessageId(e.target.value)} />
            <textarea className="inp" rows={3} placeholder="답변 내용을 붙여 넣어 주세요. 예: 30만 원만 입금해 드리겠습니다." aria-label="답변 본문" value={body} onChange={(e) => setBody(e.target.value)} />
            <button type="button" className="btn pri sm" disabled={busy === "reply" || !messageId.trim() || !body.trim()} onClick={submitReply}>
              {busy === "reply" ? "분석 중…" : "답변 분석하기"}
            </button>
          </div>
        </details>
      )}

      {fail && <div className="td-err mt-8" role="alert">{fail}</div>}

      {reply && (
        <div className="card tight mt-8" style={{ margin: 0 }}>
          <Chip tone={replyStatusTone(reply.classification)} sm>{replyStatusLabel(reply.classification)}</Chip>
          <p className="cap mt-4">
            읽은 금액 · {reply.extracted.amounts.length ? reply.extracted.amounts.map((a) => wonKrw(a.value)).join(", ") : "없음"}
            {reply.extracted.dates.length ? ` · 날짜 ${reply.extracted.dates.map((x) => x.date).join(", ")}` : ""}
            {reply.extracted.conditions.length ? ` · 조건 ${reply.extracted.conditions.map((c) => c.text).join(", ")}` : ""}
          </p>
          <p className="cap mt-4">
            기준 금액 {wonKrw(reply.comparison.baseline_amount)} · 차이 {reply.comparison.amount_difference == null ? "—" : wonKrw(reply.comparison.amount_difference)}
          </p>
          <p className="sub mt-4">{reply.suggested_action}</p>
          {reply.suggested_h9_response && (
            <p className="cap mt-4">환불 확인 응답 제안 · {replyStatusLabel(reply.suggested_h9_response === "received" ? "accepted" : "partial_accept")} (자동 기록 안 함)</p>
          )}
          <button type="button" className="btn sec sm mt-8" disabled={busy === "prep"} onClick={prepare}>
            {busy === "prep" ? "준비 중…" : "추가 요청서 초안 준비 (승인 전 발송 안 함)"}
          </button>
          {prepared && <p className="cap mt-4">초안 {prepared} 준비됨 · 승인 대기 상태이며 보내려면 요청서를 확인하고 직접 승인해야 해요.</p>}
        </div>
      )}
    </section>
  );
}
