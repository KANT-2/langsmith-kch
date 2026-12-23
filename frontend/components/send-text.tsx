"use client";
// 떼돈이 쓴 글을 사용자의 문자·카톡으로 넘겨요. 앱에 따라 상대를 고르자마자 보내질 수 있어서,
// 넘기기 전에 넘어갈 글을 그대로 보여 주고 고칠 수 있게 해요. 받는 사람을 고르고 보내는 것은 사용자가 해요.
import { useCallback, useState, useSyncExternalStore } from "react";
import { Button, Sheet, TextArea } from "@/components/ui";
import { copyText, sendText } from "@/lib/submit";

const never = () => () => {};
/** 이 기기에 공유창(문자·카톡 고르기)이 있는지. 서버에서 그릴 때는 없다고 봐요. */
const useShare = () => useSyncExternalStore(never, () => typeof navigator !== "undefined" && typeof navigator.share === "function", () => false);

/** to: "센터에", "판매자에게"처럼 조사까지 붙인 받는 쪽. */
export function SendText({ text, to, primary }: { text: string; to: string; primary?: boolean }) {
  const share = useShare();
  const [body, setBody] = useState(text);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [msg, setMsg] = useState("");
  const [shown, setShown] = useState(false);
  const pick = useCallback((el: HTMLTextAreaElement | null) => { el?.focus(); el?.select(); }, []);
  const edited = body.trim() !== text.trim();
  function done(result: Awaited<ReturnType<typeof sendText>>) {
    if (result === "closed") return; // 앱을 고르지 않고 닫았어요. 확인창은 그대로 둬요.
    setOpen(false); setEditing(false); setShown(result === "blocked");
    setMsg(result === "shared" ? "고른 앱으로 글을 넘겼어요. 보냈는지는 그 앱에서 확인해 주세요."
      : result === "copied" ? "글을 복사했어요. 대화창에 붙여 넣으면 돼요. 아직 보내지 않았어요."
      : "이 브라우저가 복사를 막았어요. 아래 글을 골라 뒀으니 바로 복사할 수 있어요.");
  }
  const copy = async () => done((await copyText(body.trim())) ? "copied" : "blocked");
  return <>
    <button type="button" className={`btn ${primary ? "pri" : "sec"} mt-12`} aria-label={share ? `${to} 보낼 글 확인하기` : `${to} 보낼 글 복사하기`}
      onClick={() => { setMsg(""); setShown(false); if (share) setOpen(true); else copy(); }}>{share ? "보낼 글 확인하기" : "보낼 글 복사하기"}</button>
    {msg && <p className="cap mt-8" role="status">{msg}</p>}
    {shown && <textarea ref={pick} aria-label="보낼 글" readOnly rows={4} value={body.trim()} />}
    <Sheet open={open} onClose={() => { setOpen(false); setEditing(false); }} title={`${to} 이 글을 보낼까요?`}
      footer={<><Button variant="outline" disabled={!body.trim()} onClick={copy}>복사만 하기</Button>
        <Button disabled={!body.trim()} onClick={async () => done(await sendText(body.trim()))}>보낼 앱 고르기</Button></>}>
      {editing ? <TextArea label="보낼 글" rows={7} maxLength={1000} value={body} onChange={(e) => setBody(e.target.value)} />
        : <div style={{ whiteSpace: "pre-wrap", padding: 16, borderRadius: 16, background: "#f4f6f4", lineHeight: 1.6 }}>{body}</div>}
      <div style={{ display: "flex", gap: 8, margin: "12px 0" }}>
        {!editing && <Button variant="outline" size="sm" onClick={() => setEditing(true)}>글 고치기</Button>}
        {edited && <Button variant="outline" size="sm" onClick={() => setBody(text)}>처음 글로 되돌리기</Button>}
      </div>
      <p>아직 보내지 않았어요. 앱에 따라 상대를 고르면 바로 보내질 수 있으니, 글과 받는 사람을 꼭 확인해 주세요.</p>
    </Sheet>
  </>;
}
