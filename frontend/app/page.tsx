"use client";

import { useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Result = { decision: "ACTION" | "SILENT" | "HOLD"; reason: string };

const badge: Record<Result["decision"], string> = {
  ACTION: "bg-blue-100 text-blue-800",
  SILENT: "bg-zinc-100 text-zinc-700",
  HOLD: "bg-amber-100 text-amber-800",
};

export default function Home() {
  const [eventId, setEventId] = useState("notice-001");
  const [version, setVersion] = useState(1);
  const [content, setContent] = useState("신청 마감일이 12월 18일로 변경되었습니다.");
  const [alreadyDone, setAlreadyDone] = useState(false);
  const [results, setResults] = useState<(Result & { label: string })[]>([]);
  const [error, setError] = useState("");

  async function send() {
    setError("");
    try {
      const res = await fetch(`${API_URL}/api/sample/events`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          event_id: eventId,
          version,
          content,
          already_done: alreadyDone,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: Result = await res.json();
      setResults((r) => [{ ...data, label: `${eventId} v${version}` }, ...r]);
    } catch (e) {
      setError(`백엔드에 연결할 수 없습니다 (${API_URL}): ${(e as Error).message}`);
    }
  }

  return (
    <main className="mx-auto w-full max-w-2xl p-8 space-y-6">
      <header>
        <h1 className="text-2xl font-bold">langsmith-kch</h1>
        <p className="text-sm text-zinc-500">
          세팅 확인용 샘플 화면입니다. 주제가 정해지면 교체합니다.{" "}
          <span className="rounded bg-zinc-100 px-1">예제 재생</span>
        </p>
      </header>

      <section className="space-y-3 rounded-lg border p-4">
        <div className="flex gap-3">
          <label className="flex-1 text-sm">
            사건 ID
            <input
              className="mt-1 w-full rounded border px-2 py-1"
              value={eventId}
              onChange={(e) => setEventId(e.target.value)}
            />
          </label>
          <label className="w-24 text-sm">
            버전
            <input
              type="number"
              min={1}
              className="mt-1 w-full rounded border px-2 py-1"
              value={version}
              onChange={(e) => setVersion(Number(e.target.value))}
            />
          </label>
        </div>
        <label className="block text-sm">
          원문 (비우면 근거 부족)
          <textarea
            className="mt-1 w-full rounded border px-2 py-1"
            rows={3}
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={alreadyDone}
            onChange={(e) => setAlreadyDone(e.target.checked)}
          />
          이미 신청 완료한 사용자
        </label>
        <button
          onClick={send}
          className="rounded bg-black px-4 py-2 text-sm text-white hover:bg-zinc-800"
        >
          사건 보내기
        </button>
        {error && <p className="text-sm text-red-600">{error}</p>}
      </section>

      <ul className="space-y-2">
        {results.map((r, i) => (
          <li key={i} className="flex items-center gap-3 rounded border p-3 text-sm">
            <span className={`rounded px-2 py-0.5 font-mono text-xs ${badge[r.decision]}`}>
              {r.decision}
            </span>
            <span className="text-zinc-500">{r.label}</span>
            <span>{r.reason}</span>
          </li>
        ))}
      </ul>
    </main>
  );
}
