"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { ExampleNotice } from "@/lib/types";

/** 서버가 가진 가상 공지를 같은 처리 경로로 재생해요. 본문과 출처는 화면에서 바꿀 수 없어요. */
export function ExampleReplay({ passId, disabled }: { passId: string; disabled?: boolean }) {
  const router = useRouter();
  const [items, setItems] = useState<ExampleNotice[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  // 사건 화면에서 돌아오면 이전 상태가 그대로 살아 있어요. 떠날 때 버튼을 풀어 둬요.
  useEffect(() => () => setBusy(""), []);
  useEffect(() => { const abort = new AbortController();
    api.exampleNotices(abort.signal).then(setItems).catch(() => { /* 예제가 없어도 직접 넣기는 돼요 */ });
    return () => abort.abort();
  }, [passId]);
  const mine = items.filter((e) => e.pass_id === passId);
  if (!mine.length) return null;
  async function play(id: string) {
    if (busy) return;
    setBusy(id); setError("");
    try { const r = await api.replayExample(id); router.push(`/cases/${encodeURIComponent(r.case_id)}`); }
    catch (e) { setError(errorMessage(e)); setBusy(""); }
  }
  return <section className="mt-16" aria-labelledby="example-title">
    <h2 id="example-title" className="lbl-s">예제로 바로 해 보기</h2>
    <p className="help">가상 공지를 실제와 같은 방법으로 처리해요. 실제로 보내지는 건 없어요.</p>
    <div className="opts mt-8" style={{ gridTemplateColumns: "1fr 1fr" }} role="group" aria-labelledby="example-title">
      {mine.map((e) => <Button key={e.example_id} variant="outline" size="sm" disabled={disabled || !!busy || !e.ready} onClick={() => play(e.example_id)}>{busy === e.example_id ? "넣고 있어요…" : e.title}</Button>)}
    </div>
    {mine.some((e) => !e.ready) && <p className="help mt-8">같은 공지와 정정 공지는 폐업 공지를 먼저 받아 본 뒤에 눌러 주세요.</p>}
    {error && <p className="td-err mt-8" role="alert">{error}</p>}
  </section>;
}
