"use client";
// v1.5 앱 틀: 위 앱바(왼쪽 제목 또는 뒤로) + 아래 탭 5개(가운데 캐릭터). 원본: 프로토타입 appbar()·tabbar().
// 세션 만료 안내와 "내 데이터 초기화"는 v1.2 그대로 유지해요.
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Button, Callout, Sheet } from "@/components/ui";
import { TdIcon } from "@/components/td/icon";
import { Face } from "@/components/td/ui";
import { deleteSession, errorMessage, v15 } from "@/lib/api";
import { BRAND, BRAND_TO } from "@/lib/brand";

const TABS = [
  { href: "/", icon: "home", label: "홈" },
  { href: "/passes", icon: "promise", label: "내 약속" },
  { href: "/agent", icon: "", label: BRAND_TO },
  { href: "/notices", icon: "news", label: "받은 소식" },
  { href: "/records", icon: "record", label: "처리 기록" },
] as const;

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
  const [expired, setExpired] = useState(false);
  const [reset, setReset] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [unread, setUnread] = useState(0);
  const lock = useRef(false);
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
    <div className="td-col">
      {back ? <header className="appbar">
        <Link className="ib" href={back} aria-label="뒤로"><TdIcon name="back" /></Link>
        <h1>{title}</h1>
        {action ?? <span style={{ width: 44 }} />}
      </header> : <header className="appbar left">
        {current === "/" && !title ? <span className="wordmark" style={{ display: "flex", alignItems: "center", gap: 6, height: 30, marginLeft: 10, fontSize: 26, fontWeight: 800, color: "var(--forest-700)", letterSpacing: "-0.06em" }}>{BRAND}<i style={{ width: 8, height: 8, borderRadius: 9, background: "var(--coral)" }} /></span> : <h1>{title}</h1>}
        <span style={{ flex: 1 }} />
        {action}
        <Link className="ib" href="/notifications" aria-label={`알림함${unread ? `, 새 알림 ${unread}개` : ""}`}><TdIcon name="bell" />{unread > 0 && <span className="badge" />}</Link>
        <Link className="ib" href="/settings" aria-label="설정"><TdIcon name="gear" /></Link>
      </header>}
      <main id="main-content" className={`body ${tab ? "has-tab" : ""} ${cta ? "has-cta" : ""}`}>
        {expired ? <section role="alert" className="state">
          <Face k="E14" />
          <h2>세션이 끝났어요</h2>
          <p>이전 기록을 불러올 수 없어요. 진행 중이던 요청은 자동으로 다시 보내지 않아요.</p>
          <button type="button" className="btn pri mt-16" onClick={() => window.location.replace("/")}>홈에서 다시 시작하기</button>
        </section> : <>{children}
          {tab && <footer className="td-footer sj">
            <Callout lead="데모 안내">연습용 자료와 고정 규칙으로 확인해요. 서버가 다시 시작되면 기록이 사라져요. 실제 제출은 직접 해 주세요.</Callout>
            <Button variant="text" onClick={() => { setError(""); setReset(true); }}>내 데이터 초기화</Button>
          </footer>}
        </>}
      </main>
      {cta && !expired && <div className={`ctabar ${tab ? "on-tab" : ""}`}>{cta}</div>}
      {tab && <nav className="tabbar" aria-label="주요 메뉴">
        {TABS.map((t) => t.href === "/agent"
          ? <Link key={t.href} className="agent" href={t.href} aria-current={current === t.href ? "page" : undefined}><span className="slot" /><span className="orb"><Face k={current === t.href ? "E04" : "E15"} /></span>{t.label}</Link>
          : <Link key={t.href} href={t.href} aria-current={current === t.href ? "page" : undefined}><TdIcon name={t.icon} />{t.label}</Link>)}
      </nav>}
    </div>
    <div className="sj">
      <Sheet open={reset} title="내 데이터를 초기화할까요?" onClose={() => { if (!busy) setReset(false); }}
        footer={<><Button variant="outline" disabled={busy} onClick={() => setReset(false)}>취소</Button>
          <Button disabled={busy} onClick={clear}>{busy ? "지우는 중…" : "데이터 삭제하기"}</Button></>}>
        <p>이번 세션에서 아래 항목을 모두 지워요. 지운 뒤에는 되돌릴 수 없어요.</p>
        <ul className="product-reset">{["약속", "받은 소식", "요청서·메시지", "처리 기록", "모의 발송함"].map(item => <li key={item}>{item}</li>)}</ul>
        {error && <p role="alert">{error}</p>}
      </Sheet>
    </div>
  </div>;
}
