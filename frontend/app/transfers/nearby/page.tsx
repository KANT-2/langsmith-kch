"use client";
// 동네 양도·양수: 가상 양도글을 가까운 순으로 보고, 고른 글의 조건을 /transfers 점검으로 넘겨요.
// 떼돈은 거래를 중개하지 않아요. 연락·결제·예약 버튼은 두지 않아요. 위치는 구·동까지만.
import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ProductShell } from "@/components/product-shell";
import { Dropdown } from "@/components/ui";
import { Chip, Guard } from "@/components/td/ui";
import { State } from "@/components/td/flow";
import { Failed, Loading } from "@/components/td/state";
import { ApiError, errorMessage, v15, type TransferListing, type TransferListings } from "@/lib/api";
import { expiryLabel, listingQuery, priceLine, type NearbyFilters } from "@/lib/transfer-nearby";
import styles from "./nearby.module.css";

type Side = "sell" | "buy";
type Picked = { gu: string; dong: string; category: string; side: Side };

export default function Page() {
  return <Suspense><Nearby /></Suspense>;
}

function Nearby() {
  const passId = useSearchParams().get("pass");
  // 처음에는 서버가 이용권 가게 기준으로 구·동·종목을 골라 줘요. 한 번이라도 바꾸면 내가 고른 값을 써요.
  const [picked, setPicked] = useState<Picked | null>(null);
  const [side, setSide] = useState<Side>("sell");
  const [data, setData] = useState<TransferListings | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const filters: NearbyFilters = picked ? { ...picked, side } : { side, passId };
  const query = listingQuery(filters);

  useEffect(() => {
    const abort = new AbortController();
    v15.transferListings(query, abort.signal)
      .then((r) => { if (!abort.signal.aborted) { setData(r); setError(""); } })
      .catch((e) => { if (!abort.signal.aborted && !(e instanceof ApiError && e.status === 401)) setError(errorMessage(e)); });
    return () => abort.abort();
  }, [query, tick]);

  const shown: Picked = picked ?? { gu: data?.filters.gu ?? "", dong: data?.filters.dong ?? "", category: data?.filters.category ?? "", side };
  const change = (next: Partial<Picked>) => setPicked({ ...shown, ...next });
  const dongs = data?.regions.find((r) => r.gu === shown.gu)?.dongs ?? [];

  return <ProductShell title="동네 양도·양수" current="/passes" back="/transfers">
    <Guard icon="map">{data?.note ?? "가상 양도글이에요. 떼돈은 거래를 중개하지 않고, 조건만 점검해요. 위치는 구·동까지만 써요."}</Guard>

    <div className="field mt-12"><label id="side-q">어떤 글을 볼까요?</label>
      <div className="seg" role="group" aria-labelledby="side-q">
        {([["sell", "넘겨요"], ["buy", "구해요"]] as [Side, string][]).map(([k, l]) =>
          <button key={k} type="button" aria-pressed={side === k} onClick={() => setSide(k)}>{l}</button>)}
      </div>
    </div>

    {data && <>
      <div className="sj td-dd mt-12"><Dropdown label="어느 구예요?" value={shown.gu} onChange={(gu) => change({ gu, dong: "" })}
        options={[{ value: "", label: "전체 지역" }, ...data.regions.map((r) => ({ value: r.gu, label: r.gu }))]} /></div>
      {dongs.length > 0 && <div className="filters wrap" role="group" aria-label="동네 고르기">
        <button type="button" aria-pressed={!shown.dong} onClick={() => change({ dong: "" })}>{shown.gu} 전체</button>
        {dongs.map((d) => <button key={d} type="button" aria-pressed={shown.dong === d} onClick={() => change({ dong: d })}>{d}</button>)}
      </div>}
      <div className="filters wrap" role="group" aria-label="종목 고르기">
        <button type="button" aria-pressed={!shown.category} onClick={() => change({ category: "" })}>전체 종목</button>
        {data.categories.map((c) => <button key={c} type="button" aria-pressed={shown.category === c} onClick={() => change({ category: c })}>{c}</button>)}
      </div>
    </>}

    {error ? <Failed message={error} onRetry={() => setTick((n) => n + 1)} />
      : !data ? <Loading>동네 양도글을 불러오고 있어요.</Loading>
      : <>
        <p className={styles.count} role="status">{side === "sell" ? "넘겨요" : "구해요"} 글 {data.count}개{shown.gu ? " · 가까운 순" : ""}</p>
        {data.items.length
          ? <ul className={styles.list}>{data.items.map((x) => <Row key={x.listing_id} x={x} />)}</ul>
          : <State title="조건에 맞는 글이 없어요">종목이나 동네를 넓혀 보세요.</State>}
      </>}
  </ProductShell>;
}

function Row({ x }: { x: TransferListing }) {
  const shop = `${x.business_name}${x.branch ? " " + x.branch : ""}`;
  return <li className={styles.item}>
    <div className={styles.chips}>
      {x.distance_label && <Chip tone={x.distance_rank === 0 ? "forest" : "line"} sm>{x.distance_label}</Chip>}
      <Chip tone="ink" sm>{x.side_label}</Chip>
      <Chip tone="line" sm>가상</Chip>
    </div>
    <h3>{shop}</h3>
    <p className={styles.where}>{x.gu} {x.dong} · {x.category}</p>
    <p className={styles.facts}>
      <span>{x.remaining_sessions == null ? "횟수 미확인" : `${x.side === "buy" ? "원하는 횟수" : "남은 횟수"} ${x.remaining_sessions}회`}</span>
      {x.side === "sell" && <span>{expiryLabel(x.days_left)}</span>}
    </p>
    <p className={styles.price}>{priceLine(x.asking_price, x.price_per_session, x.side)}
      {x.transfer_fee_known && x.transfer_fee != null ? ` · 수수료 ${x.transfer_fee ? x.transfer_fee.toLocaleString("ko-KR") + "원" : "없음"}` : ""}</p>
    {x.flags.length > 0 && <div className={styles.chips}>{x.flags.map((f) => <Chip key={f.code} tone={f.code === "expired" ? "red" : "amber"} sm>{f.label}</Chip>)}</div>}
    <Link className="btn sec" href={`/transfers?listing=${encodeURIComponent(x.listing_id)}`}>이 조건으로 점검하기</Link>
  </li>;
}
