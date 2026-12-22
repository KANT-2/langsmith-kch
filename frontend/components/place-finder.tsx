"use client";
// 업체 위치·전화 찾기 — 카카오 로컬 장소 검색(GET /api/public-data/local/search).
// 누를 때만 실시간으로 찾고, 결과는 이 화면에만 보여 줘요. 이용권·기억·판단 근거에 저장하지 않아요(카카오 운영정책).
import { useEffect, useRef, useState } from "react";
import { Guard } from "@/components/td/ui";
import { ApiError, wave } from "@/lib/api";
import { kakaoMapSearch, placeErrorText, placeLink, placeQuery, telLink, type Place } from "@/lib/places";

export function PlaceFinder({ name, branch }: { name: string; branch?: string | null }) {
  const query = placeQuery(name, branch);
  const [places, setPlaces] = useState<Place[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);

  async function search() {
    abort.current?.abort();
    const ac = abort.current = new AbortController();
    setBusy(true); setError(""); setPlaces(null);
    try {
      const r = await wave.places(query, ac.signal);
      if (!ac.signal.aborted) setPlaces(r.items);
    } catch (e) {
      if (!ac.signal.aborted) setError(placeErrorText(e instanceof ApiError ? e.data.error : undefined));
    } finally { if (!ac.signal.aborted) setBusy(false); }
  }

  return <section className="card mt-16" aria-label="업체 위치·전화 찾기">
    <b style={{ fontSize: 15 }}>업체 위치·전화 찾기</b>
    <p className="cap mt-8">‘{query}’로 카카오맵에서 찾아요. 찾은 내용은 저장하지 않아요.</p>
    <div aria-live="polite">
      {error && <p className="cap mt-12" role="alert">{error}</p>}
      {places?.length === 0 && <p className="cap mt-12">검색된 곳이 없어요. 이용권에 적은 업체 이름과 지점을 확인해 주세요.</p>}
      {places && places.length > 0 && <>
        <ul style={{ listStyle: "none", margin: "4px 0 0", padding: 0 }}>{places.map((p) => {
          const tel = telLink(p.phone), link = placeLink(p.place_url);
          return <li key={p.place_id} style={{ padding: "12px 0", borderBottom: "1px solid var(--line)", overflowWrap: "anywhere" }}>
            <b style={{ fontSize: 15 }}>{p.name}</b>
            <p className="cap" style={{ marginTop: 2 }}>{p.road_address || p.address || "주소 정보 없음"}{p.phone ? ` · ${p.phone}` : ""}</p>
            <div className="btn-row mt-8">
              {tel && <a className="btn ghost sm" href={tel} aria-label={`${p.name} 전화하기`}>전화하기</a>}
              {link && <a className="btn ghost sm" href={link} target="_blank" rel="noopener noreferrer" aria-label={`${p.name} 카카오맵에서 보기`}>지도 보기</a>}
            </div>
          </li>;
        })}</ul>
        <Guard tone="amber" icon="alert">이름이 비슷한 다른 곳일 수 있어요. 연락하기 전에 계약서의 주소·전화번호와 맞는지 확인해 주세요.</Guard>
      </>}
    </div>
    <div className="btn-row mt-12">
      <button type="button" className="btn sec sm" disabled={busy} onClick={search}>{busy ? "찾고 있어요…" : places || error ? "다시 찾기" : "업체 찾기"}</button>
      {(error || places) && <a className="btn ghost sm" href={kakaoMapSearch(query)} target="_blank" rel="noopener noreferrer">카카오맵 열기</a>}
    </div>
  </section>;
}
