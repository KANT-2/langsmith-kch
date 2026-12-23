"use client";
// 떼돈이 쓴 글을 사용자의 문자·카톡으로 바로 넘겨요. 받는 사람을 고르고 보내는 것은 사용자가 해요.
import { useCallback, useState, useSyncExternalStore } from "react";
import { copyText, sendText } from "@/lib/submit";

const never = () => () => {};
/** 이 기기에 공유창(문자·카톡 고르기)이 있는지. 서버에서 그릴 때는 없다고 봐요. */
const useShare = () => useSyncExternalStore(never, () => typeof navigator !== "undefined" && typeof navigator.share === "function", () => false);

/** to: "센터에", "판매자에게"처럼 조사까지 붙인 받는 쪽. */
export function SendText({ text, to, primary }: { text: string; to: string; primary?: boolean }) {
  const share = useShare();
  const [msg, setMsg] = useState("");
  const [shown, setShown] = useState(false);
  const pick = useCallback((el: HTMLTextAreaElement | null) => { el?.focus(); el?.select(); }, []);
  async function press() {
    setMsg(""); setShown(false);
    const result = share ? await sendText(text) : (await copyText(text)) ? "copied" : "blocked";
    if (result === "shared") setMsg("고른 앱으로 글을 넘겼어요. 보냈는지는 그 앱에서 확인해 주세요.");
    if (result === "copied") setMsg("글을 복사했어요. 대화창에 붙여 넣으면 돼요. 아직 보내지 않았어요.");
    if (result === "blocked") { setMsg("이 브라우저가 복사를 막았어요. 아래 글을 골라 뒀으니 바로 복사할 수 있어요."); setShown(true); }
  }
  return <>
    <button type="button" className={`btn ${primary ? "pri" : "sec"} mt-12`} aria-label={share ? `${to} 보내기` : `${to} 보낼 글 복사하기`} onClick={press}>{share ? `${to} 보내기` : "보낼 글 복사하기"}</button>
    {msg && <p className="cap mt-8" role="status">{msg}</p>}
    {shown && <textarea ref={pick} aria-label="보낼 글" readOnly rows={4} value={text} />}
  </>;
}
