"use client";
// 기능별 연결 상태 — 메일·캘린더·드라이브를 따로 동의받고, 각 기능이 하지 않는 일을 함께 보여 준다.
import { useEffect, useState } from "react";
import { API_BASE, wave, type ConnectorStatus } from "@/lib/api";
import { capabilityRows, connectHref, lawLine, type LawStatus } from "@/lib/connections";

export function ConnectionStatus({ conn, stub }: { conn: ConnectorStatus | null; stub: boolean }) {
  const [law, setLaw] = useState<LawStatus | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    wave.lawStatus(ac.signal).then(setLaw).catch(() => setLaw(null));
    return () => ac.abort();
  }, []);
  const google = conn?.connectors.find((c) => c.provider === "google");
  const rows = capabilityRows(google?.scopes, !!google?.connected);
  return (
    <>
      {rows.map((r) => (
        <div className="sr2" key={r.capability}>
          <span className="tx"><b>{r.label} · 읽기 전용</b><span>{r.granted ? `${r.use} · ${r.never}` : r.never}</span></span>
          {r.granted ? <span className="cap">연결됨</span>
            : stub ? <span className="cap">키 없음</span>
            : <a className="btn xs sec" href={connectHref(API_BASE, r.capability)}>{r.label} 연결</a>}
        </div>
      ))}
      <div className="sr2"><span className="tx"><b>법령 근거</b><span>{lawLine(law)}</span></span></div>
    </>
  );
}
