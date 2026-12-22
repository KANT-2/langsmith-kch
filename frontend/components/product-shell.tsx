"use client";
// v1.5 앱 틀: 위 앱바(왼쪽 제목 또는 뒤로) + 메뉴 4개(휴대폰은 아래, 넓은 화면은 왼쪽). UX 개편 12/22.
// 세션 만료 안내와 "내 데이터 초기화"는 v1.2 그대로 유지해요.
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode, useSyncExternalStore } from "react";
import { Button, Callout, Sheet } from "@/components/ui";
import { BackLink, useTrail } from "@/components/td/back-link";
import { TdIcon } from "@/components/td/icon";
import { Face } from "@/components/td/ui";
import { deleteSession, errorMessage, v15 } from "@/lib/api";
import { BRAND, BRAND_TO } from "@/lib/brand";

// 메뉴는 4개. '받은 소식'은 기록 탭과 약속 상세에서 들어가요. 예전 주소는 그대로 열려요.
const TABS = [
  { href: "/", icon: "home", label: "홈" },
  { href: "/passes", icon: "promise", label: "내 약속" },
  { href: "/agent", icon: "msg", label: BRAND_TO },
  { href: "/records", icon: "record", label: "기록" },
] as const;
/** 메뉴에 없는 화면도 어느 메뉴에 속하는지 표시해요. */
const tabOf = (p: string) => /^\/(passes|loans|register|refunds)/.test(p) ? "/passes" : /^\/(agent|goals)/.test(p) ? "/agent" : /^\/(records|notices)/.test(p) ? "/records" : p === "/" ? "/" : "";

/** 인터넷이 끊기면 바로 알려요. 적던 내용은 화면에 그대로 있어요. */
const watchNet = (f: () => void) => { window.addEventListener("online", f); window.addEventListener("offline", f); return () => { window.removeEventListener("online", f); window.removeEventListener("offline", f); }; };

type Props = {
  current: string;
  children: ReactNode;
  /** 앱바 제목. 홈은 비우면 워드마크가 나와요. */
  title?: string;
  /** 있으면 뒤로 가기 앱바(하위 화면)가 되고 탭바는 숨겨요. */
  back?: string;
  /** 아래 고정 버튼 영역 */
  cta?: ReactNode;
  /** 앱바 오른쪽 추가 버튼 */
  action?: ReactNode;
};

export function ProductShell({ current, children, title, back, cta, action }: Props) {
  useTrail();
  const [expired, setExpired] = useState(false);
  const [reset, setReset] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [unread, setUnread] = useState(0);
  const lock = useRef(false);
  const online = useSyncExternalStore(watchNet, () => navigator.onLine, () => true);
  useEffect(() => {
    const end = () => { setReset(false); setExpired(true); };
    window.addEventListener("session-expired", end);
    const abort = new AbortController();
    v15.notifications(abort.signal).then((r) => { if (!abort.signal.aborted) setUnread(r.unread); }).catch(() => {});
    return () => { window.removeEventListener("session-expired", end); abort.abort(); };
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
  const tab = !back;
  return <div className="td td-app">
    <a className="td-skip" href="#main-content">본문으로 건너뛰기</a>
    <div className="td-col">
      {back ? <header className="appbar">
        <BackLink href={back} />
        <h1>{title}</h1>
        {action ?? <span style={{ width: 44 }} />}
      </header> : <header className="appbar left">
        {current === "/" && !title ? <h1 className="wordmark" style={{ display: "flex", alignItems: "center", gap: 6, height: 30, marginLeft: 10, fontSize: 26, fontWeight: 800, color: "var(--forest-700)", letterSpacing: "-0.06em" }}>{BRAND}<i style={{ width: 8, height: 8, borderRadius: 9, background: "var(--coral)" }} /></h1> : <h1>{title}</h1>}
        <span style={{ flex: 1 }} />
        {action}
        <Link className="ib" href="/notifications" aria-label={`알림함${unread ? `, 새 알림 ${unread}개` : ""}`}><TdIcon name="bell" />{unread > 0 && <span className="badge" />}</Link>
        <Link className="ib" href="/settings" aria-label="설정"><TdIcon name="gear" /></Link>
      </header>}
      {!online && <p className="offline" role="status">인터넷 연결이 끊겼어요. 적은 내용은 그대로 있어요.</p>}
      <main id="main-content" tabIndex={-1} className={`body ${tab ? "has-tab" : ""} ${cta ? "has-cta" : ""}`}>
        {expired ? <section role="alert" className="state">
          <Face k="E14" />
          <h2>세션이 끝났어요</h2>
          <p>이전 기록을 불러올 수 없어요. 진행 중이던 요청은 자동으로 다시 보내지 않아요.</p>
          <button type="button" className="btn pri mt-16" onClick={() => window.location.replace("/")}>홈에서 다시 시작하기</button>
        </section> : <>{children}
          {tab && <footer className="td-footer sj">
            <details className="demo-tools"><summary>데모 안내 · 데이터 관리</summary>
            <Callout lead="데모 안내">연습용 자료와 고정 규칙으로 확인해요. 서버가 다시 시작되면 기록이 사라져요. 실제 제출은 직접 해 주세요.</Callout>
            <Button variant="text" onClick={() => { setError(""); setReset(true); }}>내 데이터 초기화</Button>
            </details>
          </footer>}
        </>}
      </main>
      {cta && !expired && <div className={`ctabar ${tab ? "on-tab" : ""}`}>{cta}</div>}
      {tab && <nav className="tabbar" aria-label="주요 메뉴">
        {TABS.map((t) => <Link key={t.href} href={t.href} aria-current={tabOf(current) === t.href ? "page" : undefined}><TdIcon name={t.icon} />{t.label}</Link>)}
      </nav>}
    </div>
    <div className="sj">
      <Sheet open={reset} title="내 데이터를 초기화할까요?" onClose={() => { if (!busy) setReset(false); }}
        footer={<><Button variant="outline" disabled={busy} onClick={() => setReset(false)}>취소</Button>
          <Button disabled={busy} onClick={clear}>{busy ? "지우는 중…" : "데이터 삭제하기"}</Button></>}>
        <p>이번 세션에서 아래 항목을 모두 지워요. 지운 뒤에는 되돌릴 수 없어요.</p>
        <ul className="product-reset">{["약속", "받은 소식", "요청서·메시지", "처리 기록", "모의 보낸 편지함"].map(item => <li key={item}>{item}</li>)}</ul>
        {error && <p role="alert">{error}</p>}
      </Sheet>
    </div>
  </div>;
}
