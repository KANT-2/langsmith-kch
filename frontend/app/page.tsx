"use client";

import { useEffect, useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Status = { session: "new" | "continued"; passes: number } | { error: string } | null;

// 임시 연결 확인 화면. 실제 홈(H1)이 생기면 교체한다.
// 모든 /api 요청은 세션 쿠키가 필요하다: 처음에 POST /api/session, fetch는 credentials: "include".
export default function Home() {
  const [status, setStatus] = useState<Status>(null);

  useEffect(() => {
    (async () => {
      try {
        const s = await fetch(`${API_URL}/api/session`, {
          method: "POST",
          credentials: "include",
        });
        if (!s.ok) throw new Error(`HTTP ${s.status}`);
        const { created } = await s.json();
        const p = await fetch(`${API_URL}/api/passes`, { credentials: "include" });
        if (!p.ok) throw new Error(`HTTP ${p.status}`);
        const passes: unknown[] = await p.json();
        setStatus({ session: created ? "new" : "continued", passes: passes.length });
      } catch (e) {
        setStatus({ error: `백엔드에 연결할 수 없습니다 (${API_URL}): ${(e as Error).message}` });
      }
    })();
  }, []);

  return (
    <main className="mx-auto w-full max-w-2xl p-8 space-y-6">
      <header>
        <h1 className="text-2xl font-bold">약속씨</h1>
        <p className="text-sm text-zinc-500">연결 확인용 임시 화면입니다. 홈 화면이 생기면 교체합니다.</p>
      </header>
      <section className="rounded-lg border p-4 text-sm">
        {status === null && <p>연결 확인 중…</p>}
        {status && "error" in status && <p className="text-red-600">{status.error}</p>}
        {status && "passes" in status && (
          <p>
            세션 {status.session === "new" ? "새로 시작" : "이어서 사용"} · 예제 이용권{" "}
            {status.passes}개
          </p>
        )}
      </section>
      <a className="text-sm underline" href="/design">
        디자인 시스템 보기
      </a>
    </main>
  );
}
