"use client";
import { AppHeader, Button, Callout, Sheet } from "@/components/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { deleteSession, errorMessage } from "@/lib/api";

export function ProductShell({ current, children }: { current: string; children: ReactNode }) {
  const [expired, setExpired] = useState(false);
  const [reset, setReset] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  useEffect(() => {
    const end = () => { setReset(false); setExpired(true); };
    window.addEventListener("session-expired", end);
    return () => window.removeEventListener("session-expired", end);
  }, []);
  async function clear() {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await deleteSession();
      window.location.replace("/");
    } catch (e) {
      setError(errorMessage(e));
      lock.current = false;
      setBusy(false);
    }
  }
  return <div className="sj product-shell">
    <AppHeader userName="게스트" today="데모 · 선결제 이용권" current={current} />
    <main id="main-content" className="product-main">
      {expired ? <section role="alert">
        <h1 className="sj-title">세션이 끝났어요</h1>
        <p>이전 기록을 불러올 수 없어요. 진행 중이던 요청은 자동으로 다시 보내지 않아요.</p>
        <Button onClick={() => window.location.replace("/")}>홈에서 다시 시작하기</Button>
      </section> : <>{children}
        <footer className="product-footer">
          <Callout lead="데모 안내">연습용 자료와 고정 규칙으로 확인해요. 서버가 다시 시작되면 기록이 사라져요. 실제 제출은 직접 해 주세요.</Callout>
          <Button variant="text" onClick={() => { setError(""); setReset(true); }}>내 데이터 초기화</Button>
        </footer>
      </>}
    </main>
    <Sheet open={reset} title="내 데이터를 초기화할까요?" onClose={() => { if (!busy) setReset(false); }}
      footer={<><Button variant="outline" disabled={busy} onClick={() => setReset(false)}>취소</Button>
        <Button disabled={busy} onClick={clear}>{busy ? "지우는 중…" : "데이터 삭제하기"}</Button></>}>
      <p>이번 세션에서 아래 항목을 모두 지워요. 지운 뒤에는 되돌릴 수 없어요.</p>
      <ul className="product-reset">{["약속","받은 소식","요청서·메시지","처리 기록","모의 발송함"].map(item => <li key={item}>{item}</li>)}</ul>
      {error && <p role="alert">{error}</p>}
    </Sheet>
  </div>;
}
