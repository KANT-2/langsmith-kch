"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ProductShell } from "@/components/product-shell";
import { request } from "@/lib/api";
import styles from "./transfer.module.css";

type Review = {
  as_of: string;
  situation: string;
  listing_only: boolean;
  payment_made: boolean|null;
  transferability: { label: string; basis: {text:string}[] };
  remaining: { remaining_sessions: number|null; expires_on: string|null };
  business_status: { label: string; error?:string; demo?: boolean };
  transfer_fee: { amount?: number; percent?: number; note?: string; text?:string };
  refund_note: string;
  warnings: string[];
  drafts: { to:string; text:string }[];
  legal_basis: { title:string; url:string; kind:string; articles:{article:string; article_id:string; text:string}[] }[];
};

const situations = [
  ["normal","거래 전에 확인하고 싶어요"], ["refused","센터가 명의 변경을 거절했어요"],
  ["closed","거래 직후 센터가 문을 닫았어요"], ["refund","양도 후 환불받고 싶어요"],
  ["business_transfer","센터 운영자가 바뀌었어요"],
];
const yesNo = [["yes","네"],["no","아니요"],["unknown","아직 몰라요"]];
const truth = (s:string) => !s || s === "unknown" ? null : s === "yes";

export default function Page() {
  return <Suspense><Conversation /></Suspense>;
}

function Conversation() {
  const pass = useSearchParams().get("pass");
  return <ProductShell title="이용권 양도·양수" current="/passes" back="/passes">
    <Guide key={pass} pass={pass} />
  </ProductShell>;
}

type Step = {id:string; title:string; choices?:string[][]; hint?:string; type?:string};

function Guide({pass}:{pass:string|null}) {
  const [answers,setAnswers] = useState<Record<string,string>>({});
  const [index,setIndex] = useState(0);
  const [result,setResult] = useState<Review>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const buyer = !pass && answers.role === "buyer";
  const succession = answers.situation==="business_transfer";
  useEffect(()=>{ window.scrollTo({ top:0, behavior:"instant" }); },[index,result]);
  const steps: Step[] = [
    ...pass ? [] : [{id:"role",title:"어느 쪽이세요?",choices:[["seller","내 이용권을 넘겨요"],["buyer","다른 사람의 이용권을 넘겨받아요"]]}],
    {id:"situation",title:"지금 어떤 상황인가요?",choices:situations,
      hint:pass ? "내 약속에 등록한 계약서와 사용 기록을 함께 살펴봐요." : undefined},
    ...pass ? [] : [
      {id:"source",title:"어떤 자료가 있나요?",choices:[["contract","원래 계약서가 있어요"],["listing","판매글만 있어요"],["none","아직 자료가 없어요"]]},
      ...answers.source === "none" ? [] : [{id:"text",title:answers.source==="listing"?"판매글에 뭐라고 적혀 있나요?":"계약서에 양도 조건이 어떻게 적혀 있나요?",type:"text",hint:"이름, 연락처, 계좌번호를 빼고 양도 조건과 수수료 문장만 붙여 주세요."}],
      {id:"remaining",title:"몇 회가 남았나요?",type:"number"},
      {id:"expiry",title:"언제까지 쓸 수 있나요?",type:"date"},
      {id:"biz",title:"센터 사업자등록번호를 아시나요?",type:"tel",hint:"사업자 상태를 조회할 때만 써요. 휴대폰 번호 대신 사업자등록번호 10자리를 입력해 주세요."},
    ],
    ...succession ? [] : [
    {id:"payment",title:buyer?"판매자에게 돈을 보냈나요?":"구매자에게 돈을 받았나요?",choices:yesNo},
    {id:"owner",title:buyer?"판매자가 계약서에 적힌 회원 본인인가요?":"계약서에 회원으로 적힌 분이 본인이세요?",choices:yesNo},
    ...answers.situation==="refused" ? [] : [{id:"consent",title:buyer?"센터에서 내 이름으로 바꿔 주기로 했나요?":"센터에서 다른 사람에게 넘겨도 된다고 했나요?",choices:yesNo}],
    ],
    {id:"review", title:"이 내용으로 확인할까요?",hint:"검토 기록을 저장하지 않아요. 송금하거나 명의를 바꾸거나 메시지를 보내지 않아요."},
  ];
  const step = steps[index];
  const value = answers[step.id] ?? "";
  function move(i:number) {
    setIndex(i); setError(""); setResult(undefined);
  }
  function next(answer:string) {
    setAnswers({...answers,[step.id]:answer});
    move(index+1);
  }
  async function review() {
    setBusy(true); setError("");
    try {
      const count = answers.remaining ? Number(answers.remaining) : null;
      const body = {
        role:buyer?"buyer":"seller", situation:answers.situation, save:false,
        seller_is_contract_member:succession?null:truth(answers.owner),
        payment_made:succession?null:truth(answers.payment),
        business_consent_confirmed:succession?null:answers.situation==="refused" ? false : truth(answers.consent),
        listing_only:!pass && answers.source==="listing",
        ...(pass ? {pass_id:pass} : {payload:{
          text:answers.source==="none"?"":answers.text, expires_on:answers.expiry || null,
          remaining_sessions:count,biz_reg_no:answers.biz||null,
        }}),
      };
      setResult(await request<Review>("/api/transfer-reviews",{method:"POST",body:JSON.stringify(body)}));
    } catch {
      setError("검토하지 못했어요. 이용권 정보와 연결 상태를 확인하고 다시 시도해 주세요.");
    } finally { setBusy(false); }
  }
  return <section className={styles.guide}>
    <p className={styles.tag}>{!pass && index===0 ? "거래 전후 확인" : buyer?"넘겨받는 분 · 양수인":"넘기는 분 · 양도인"}</p>
    {result ? <Report data={result} buyer={buyer}/> : <>
      <h2 aria-live="polite">{step.title}</h2>
      {step.hint && <p className="sub">{step.hint}</p>}
      {step.choices?.map(([key,label])=><button className="btn sec" key={step.id+key} onClick={()=>next(key)}>{label}</button>)}
      {step.type && <form key={step.id} onSubmit={e=>{e.preventDefault();next(value.trim());}}>
        {step.type==="text" ? <textarea aria-label={step.title} rows={5} maxLength={4000} value={value}
          onChange={e=>setAnswers({...answers,[step.id]:e.target.value})}/> :
          <input aria-label={step.title} type={step.type} pattern={step.type==="tel"?"[0-9]{10}":undefined} maxLength={step.type==="tel"?10:undefined} min={step.type==="date"?"1900-01-01":0}
            max={step.type==="date"?"2200-12-31":100000} value={value}
            onChange={e=>setAnswers({...answers,[step.id]:e.target.value})}/>}
        <button className="btn pri" disabled={!value.trim()}>다음</button>
        <button className="btn sec" type="button" onClick={()=>next("")}>아직 몰라요</button>
      </form>}
      {step.id==="review" && <>
        {steps.slice(0,index).map((s,i)=><button key={s.id} className={styles.answer} disabled={busy} onClick={()=>move(i)}>
          <small>{s.title} · 수정</small>
          {s.choices?.find(([k])=>k===answers[s.id])?.[1] || answers[s.id] || "미확인"}
        </button>)}
        {error && <p role="alert">{error}</p>}
        <button className="btn pri" onClick={review} disabled={busy}>{busy?"확인하고 있어요":"조건 확인하기"}</button>
      </>}
    </>}
    {(index>0 || result) && <button className="btn sec" disabled={busy} onClick={()=>move(result?index:index-1)}>{result?"답변 수정하기":"이전 질문"}</button>}
    {result && <button className="btn sec" onClick={()=>{setAnswers({});move(0);}}>처음부터 다시 확인하기</button>}
  </section>;
}

function Report({data,buyer}:{data:Review;buyer:boolean}) {
  const [notice,setNotice] = useState("");
  const fee = data.transfer_fee;
  const left = data.remaining.remaining_sessions;
  return <>
    <h2>{data.transferability.label}</h2>
    {data.situation==="normal" && !data.payment_made && <p className="sub">{buyer?"송금 전에 내 이름으로 이용할 수 있는지 확인해 주세요.":"거래 대금을 받기 전에 센터와 변경일을 정해 주세요."}</p>}
    {data.warnings.length>0 && <ul>{data.warnings.map(w=><li key={w}>{w}</li>)}</ul>}
    <article>
      <h3>{data.situation==="business_transfer"?"기존 이용권":"남은 횟수와 비용"}</h3>
      <p>{left==null?"횟수 미확인":left+"회 남음"} · {data.remaining.expires_on ? data.remaining.expires_on+"까지":"만료일 미확인"}</p>
      {data.situation!=="business_transfer" && <p>{data.listing_only?"판매글에 적힌 ":""}{fee.amount!=null || fee.percent!=null ? "양도 수수료 · " : ""} {fee.amount!=null ? fee.amount.toLocaleString("ko-KR")+"원" : fee.percent!=null ? fee.percent+"%" : fee.note}</p>}
      {data.business_status.error !== "missing_biz_reg_no" && <p className="sub">{data.business_status.demo?"연습용 조회 · 실제 영업 여부는 확인해 주세요.":data.business_status.label}</p>}
      {data.situation!=="business_transfer" && data.transferability.basis.map((b,i)=><blockquote key={i}>{b.text}</blockquote>)}
    </article>
    <h3>환불은 누구에게 물어보나요?</h3><p>{data.refund_note}</p>
    {data.drafts.map(d=><article key={d.to}>
      <h3>{d.to}{d.to==="센터"?"에":"에게"} 물어볼 말</h3><p>{d.text}</p>
      <button className="btn sec" onClick={async()=>{
        try { await navigator.clipboard.writeText(d.text); setNotice(d.to+"에게 보낼 문장을 복사했어요."); }
        catch { setNotice("문장을 길게 눌러 직접 복사해 주세요."); }
      }}>초안 복사하기</button>
    </article>)}
    <p role="status">{notice}</p>
    <h3>참고한 근거 · {data.as_of}</h3>
    {data.legal_basis.some(x=>x.articles.some(a=>a.article_id.startsWith("yoga_pilates_terms:"))) && <p className="sub">요가·필라테스 표준약관은 비교용이에요. 업종과 실제 계약에 따라 적용 여부가 달라요.</p>}
    {!data.legal_basis.length && <p>이 날짜에 맞는 근거를 찾지 못했어요.</p>}
    {data.legal_basis.flatMap(ref=>ref.articles.map(a=><details key={a.article_id}>
      <summary>{ref.title} {a.article}{ref.kind==="summary"?" (요약)":""}</summary>
      <p>{a.text}</p><a href={ref.url} target="_blank" rel="noreferrer">공식 자료 보기 ↗</a>
    </details>))}
  </>;
}
