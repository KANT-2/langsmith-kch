"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ProductShell } from "@/components/product-shell";
import { Fold, RowLink } from "@/components/td/flow";
import { Chip, Kv } from "@/components/td/ui";
import { ApiError, request, v15 } from "@/lib/api";
import { prefillAnswers } from "@/lib/transfer-nearby";
import { ASK, checks, CLAUSE, dayLabel, headline, markParts, payTotal, WARN } from "@/lib/transfer-view";
import styles from "./transfer.module.css";

type Review = {
  as_of: string; role?: string;
  situation: string;
  listing_only: boolean;
  next_step: string; payment_stage:string; registered:boolean|null;
  transferability: { label: string; status?: string; permission?: boolean|null; requires_business_consent?: boolean; basis: {text:string}[] };
  remaining: { duration_only:boolean; remaining_sessions: number|null; expires_on: string|null; days_left?: number|null };
  business_status: { label: string; error?:string; demo?: boolean };
  transfer_fee: { amount?: number; percent?: number; note?: string; text?:string };
  refund_note: string;
  warnings: string[];
  drafts: { to:string; text:string }[];
  legal_basis: { title:string; url:string; kind:string; articles:{article:string; article_id:string; text:string}[] }[];
};

const situations = [
  ["normal","거래 조건이나 진행 상황을 확인할래요"], ["refused","센터가 명의 변경을 거절했어요"],
  ["closed","센터에서 폐업을 공지했어요"], ["interrupted","센터가 닫혀 있는데 이유를 몰라요"], ["unreachable","상대방과 연락이 끊겼어요"], ["refund","양도 후 환불받고 싶어요"],
  ["business_transfer","센터 운영자가 바뀌었어요"],
];
const situationGroups = [["거래하는 중",["normal"]],["센터에 문제가 생겼을 때",["refused","closed","interrupted","business_transfer"]],["거래에 문제가 생겼을 때",["unreachable","refund"]]] as [string,string[]][];
// 답변 확인 목록에서 질문 대신 쓰는 짧은 이름
const SHORT:Record<string,string> = {role:"내 역할",situation:"상황",payment:"주고받은 돈",registered:"명의 변경",owner:"계약자 본인",consent:"센터 동의",source:"자료",text:"양도 조건",remaining:"남은 횟수",expiry:"만료일",biz:"사업자번호"};
const yesNo = [["yes","네"],["no","아니요"],["unknown","아직 몰라요"]];
const truth = (s:string) => !s || s === "unknown" ? null : s === "yes";

export default function Page() {
  return <Suspense><Conversation /></Suspense>;
}

function Conversation() {
  const params = useSearchParams();
  const pass = params.get("pass");
  // 동네 양도글에서 왔으면 그 글의 조건(횟수·만료일·양도 조건 문장)을 미리 채워요. 등록 이용권이 우선이에요.
  const listing = pass ? null : params.get("listing");
  return <ProductShell title="이용권 양도·양수" current="/passes" back={listing ? "/transfers/nearby" : "/passes"}>
    {!listing && <RowLink href={pass ? `/transfers/nearby?pass=${encodeURIComponent(pass)}` : "/transfers/nearby"} title="우리 동네 양도글 보기" sub="가까운 가상 양도글의 조건을 바로 점검해 봐요" />}
    <Guide key={`${pass}|${listing}`} pass={pass} listing={listing} />
  </ProductShell>;
}

type Step = {id:string; title:string; choices?:string[][]; hint?:string; type?:string};

function Guide({pass,listing}:{pass:string|null; listing:string|null}) {
  const [answers,setAnswers] = useState<Record<string,string>>({});
  const original=useRef<Record<string,string>>({});
  const [editing,setEditing]=useState(false);
  const [index,setIndex] = useState(0);
  const [result,setResult] = useState<Review>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const heading = useRef<HTMLElement>(null);
  const [from,setFrom]=useState("");
  const [asking,setAsking]=useState<number|null>(null);
  useEffect(()=>{
    if(!listing) return;
    const abort=new AbortController();
    v15.transferListing(listing,abort.signal).then(l=>{
      if(abort.signal.aborted) return;
      setAnswers(prefillAnswers(l.review_prefill)); setIndex(1);
      if(l.side==="sell") setAsking(l.asking_price);
      setFrom(`${l.business_name}${l.branch?" "+l.branch:""} · ${l.side_label} 글의 조건을 채워 뒀어요. 답을 고르면서 고칠 수 있어요.`);
    }).catch(()=>{ if(!abort.signal.aborted) setFrom("양도글을 불러오지 못했어요. 직접 입력해서 확인해 주세요."); });
    return ()=>abort.abort();
  },[listing]);
  useEffect(()=>{
    function expire(){
      pending.current?.abort();
      pending.current=null;
      original.current={}; setBusy(false); setResult(undefined); setEditing(false); setIndex(0); setAnswers({}); setAsking(null);
      setError("연결이 만료돼 입력 내용을 지웠어요. 처음부터 다시 확인해 주세요.");
    }
    window.addEventListener("session-expired",expire);
    return ()=>{ window.removeEventListener("session-expired",expire); pending.current?.abort(); };
  },[]);
  const buyer = !pass && answers.role === "buyer";
  const succession = answers.situation==="business_transfer";
  useEffect(()=>{ heading.current?.querySelector("h2")?.focus({preventScroll:true}); window.scrollTo({ top:0, behavior:"instant" }); },[index,result]);
  const steps: Step[] = [
    ...pass ? [] : [{id:"role",title:"어느 쪽이세요?",choices:[["seller","내 이용권을 넘겨요"],["buyer","다른 사람의 이용권을 넘겨받아요"]]}],
    {id:"situation",title:"지금 어떤 상황인가요?",choices:situations,
      hint:pass ? "내 약속에 등록한 계약서와 사용 기록을 함께 살펴봐요." : undefined},
    ...succession ? [] : [
      {id:"payment",title:buyer?"판매자에게 얼마를 보냈나요?":"구매자에게 얼마를 받았나요?",
        choices:[["none",buyer?"아직 안 보냈어요":"아직 못 받았어요"],["partial",buyer?"일부만 보냈어요":"일부만 받았어요"],
          ["full",buyer?"전부 보냈어요":"전부 받았어요"],["unknown","아직 몰라요"]]},
      {id:"registered",title:buyer?"센터에 내 이름으로 등록됐나요?":"센터에서 구매자 이름으로 바꿨나요?",
        hint:"바꿔 주겠다는 약속과 실제 변경은 달라요. 센터의 등록 내역을 기준으로 답해 주세요.",choices:yesNo},
      {id:"owner",title:buyer?"판매자가 원래 계약한 회원 본인인가요?":"원래 계약한 회원이 본인이세요?",choices:yesNo},
      ...answers.situation==="refused" || answers.registered==="yes" ? [] : [{id:"consent",title:buyer?"센터에서 내 이름으로 바꿔 주기로 했나요?":"센터에서 다른 사람에게 넘겨도 된다고 했나요?",choices:yesNo}],
    ],
    ...pass ? [] : [
      ...succession ? [] : [
      {id:"source",title:"어떤 자료가 있나요?",choices:[["contract","원래 계약서가 있어요"],["listing","판매글만 있어요"],["none","아직 자료가 없어요"]]},
      ...answers.source === "none" ? [] : [{id:"text",title:answers.source==="listing"?"판매글에 뭐라고 적혀 있나요?":"계약서에 양도 조건이 어떻게 적혀 있나요?",type:"text",hint:"이름, 연락처, 계좌번호를 빼고 양도 조건과 수수료 문장만 붙여 주세요."}],
      ],
      {id:"remaining",title:"몇 회가 남았나요?",type:"number",hint:"횟수 제한이 없다면 기간권을 선택해 주세요."},
      {id:"expiry",title:"언제까지 쓸 수 있나요?",type:"date"},
      {id:"biz",title:"센터 사업자등록번호를 아시나요?",type:"tel",hint:"사업자 상태를 조회할 때만 써요. 휴대폰 번호 대신 사업자등록번호 10자리를 입력해 주세요."},
    ],
    {id:"review", title:"이 내용으로 확인할까요?",hint:"검토 기록을 저장하지 않아요. 송금하거나 명의를 바꾸거나 메시지를 보내지 않아요."},
  ];
  const step = steps[index];
  const value = step.id==="remaining" && answers.remaining==="duration"?"":answers[step.id] ?? "";
  function move(i:number) {
    setIndex(i); setError(""); setResult(undefined);
  }
  function next(answer:string) {
    const nextAnswers = {...answers,[step.id]:answer};
    if (["role","situation","source"].includes(step.id) && answers[step.id]!==undefined && answers[step.id]!==answer) {
      for (const s of steps.slice(index+1)) delete nextAnswers[s.id];
      if(step.id==="source") delete nextAnswers.text;
    }
    if(step.id==="registered") delete nextAnswers.consent;
    setAnswers(nextAnswers);
    const canReturn = editing && !["role","situation","source","registered"].includes(step.id);
    original.current={}; setEditing(false);
    move(canReturn ? steps.length-1 : index+1);
  }
  async function review() {
    if(pending.current) return;
    const controller = new AbortController();
    pending.current=controller;
    setBusy(true); setError("");
    try {
      const count = answers.remaining && answers.remaining!=="duration" ? Number(answers.remaining) : null;
      const body = {
        role:buyer?"buyer":"seller", situation:answers.situation, save:false,
        seller_is_contract_member:succession?null:truth(answers.owner),
        payment_stage:succession?null:answers.payment,
        registered:succession?null:truth(answers.registered),
        business_consent_confirmed:succession?null:answers.situation==="refused" ? false : answers.registered==="yes"?null:truth(answers.consent),
        listing_only:!pass && !succession && answers.source==="listing",
        ...(pass ? {pass_id:pass} : {payload:{
          text:succession || answers.source==="none"?"":answers.text, expires_on:answers.expiry || null,
          duration_only:answers.remaining==="duration", remaining_sessions:count,biz_reg_no:answers.biz||null,
        }}),
      };
      const response=await request<Review>("/api/transfer-reviews",{method:"POST",body:JSON.stringify(body),signal:controller.signal});
      if(!controller.signal.aborted) setResult(response);
    } catch(e) {
      if(controller.signal.aborted) return;
      if (e instanceof ApiError && e.status===401) {
        window.dispatchEvent(new Event("session-expired"));
        return;
      }
      setError(e instanceof ApiError && e.status===404 ? "이용권을 찾을 수 없어요. 내 약속에서 다시 선택해 주세요." :
        e instanceof ApiError && e.status===422 ? "입력한 횟수와 만료일을 확인해 주세요." :
        "답변은 그대로 있어요. 연결을 확인하고 아래에서 다시 시도해 주세요.");
    } finally {
      if(pending.current===controller){ pending.current=null; setBusy(false); }
    }
  }
  const invalid = step.type==="text" && /(?:01[016789][ -]?\d{3,4}[ -]?\d{4}|\d{6}-?\d{7}|[\w.+-]+@[\w.-]+\.\w+)/.test(value)
    ? "연락처나 개인 식별 번호로 보이는 부분을 지워 주세요." :
    step.type==="tel" && value && !/^\d{10}$/.test(value) ? "사업자등록번호는 숫자 10자리예요." : "";
  const shown = (st:Step) => st.choices?.find(([k])=>k===answers[st.id])?.[1]
    || (answers[st.id] ? st.id==="remaining" ? answers.remaining==="duration"?"기간권":answers.remaining+"회" : st.id==="expiry" ? dayLabel(answers.expiry) : answers[st.id] : "") || "미확인";
  const reviewRow = (st:Step) => <button type="button" key={st.id} className={styles.answer} disabled={busy} aria-label={`${st.title} ${shown(st)} 고치기`}
    onClick={()=>{original.current=answers;setEditing(true);move(steps.indexOf(st));}}><span>{SHORT[st.id]}</span><b className={shown(st)==="미확인"||answers[st.id]==="unknown"?styles.unsure:undefined}>{shown(st)}</b></button>;
  const PASS_STEPS=["source","text","remaining","expiry","biz"];
  const asked=steps.slice(0,-1), deal=asked.filter(x=>!PASS_STEPS.includes(x.id)), goods=asked.filter(x=>PASS_STEPS.includes(x.id));
  return <section ref={heading} className={styles.guide}>
    <p className={styles.tag}>{!pass && index===0 ? "거래 전후 확인" : succession && index>0 ? "센터 운영자 변경" : buyer?"넘겨받는 분 · 양수인":"넘기는 분 · 양도인"}{!result && step.id!=="review" && ` · ${index+1}번째 질문`}</p>
    {from && !result && step.id!=="review" && <p className="sub" role="status">{from}</p>}
    {result ? <Report data={result} asking={buyer && !succession && answers.source==="listing" ? asking : null}/> : <>
      <h2 tabIndex={-1} aria-live="polite">{step.title}</h2>
      {error && step.id!=="review" && <p role="alert">{error}</p>}
      {step.hint && <p className="sub">{step.hint}</p>}
      {step.id==="situation" ? situationGroups.map(([name,keys])=><div key={name}><h3 className="lbl-s">{name}</h3>
        {keys.map(k=><RowLink key={k} title={situations.find(x=>x[0]===k)![1]} onClick={()=>next(k)}/>)}</div>)
        : step.choices?.map(([key,label])=><button className="btn sec" key={step.id+key} onClick={()=>next(key)}>{label}</button>)}
      {step.type && <form key={step.id} onSubmit={e=>{e.preventDefault();if(!invalid && value.trim())next(value.trim());}}>
        {step.type==="text" ? <textarea aria-label={step.title} rows={5} maxLength={4000} value={value}
          onChange={e=>setAnswers({...answers,[step.id]:e.target.value})}/> :
          <input aria-label={step.title} type={step.type} pattern={step.type==="tel"?"[0-9]{10}":undefined} autoComplete="off" min={step.type==="date"?"1900-01-01":0}
            max={step.type==="date"?"2200-12-31":100000} value={value}
            onChange={e=>setAnswers({...answers,[step.id]:step.type==="tel"?e.target.value.replace(/[\s-]/g,""):e.target.value})}/>}
        {invalid && <p role="alert">{invalid}</p>}
        <button className="btn pri" disabled={!value.trim() || !!invalid}>다음</button>
        {step.id==="remaining" && <button className="btn sec" type="button" onClick={()=>next("duration")}>횟수 제한 없는 기간권이에요</button>}
        <button className="btn sec" type="button" onClick={()=>next("")}>아직 몰라요</button>
      </form>}
      {step.id==="review" && <>
        <p className="sub">고칠 것이 있으면 그 줄을 눌러 주세요.</p>
        <div><h3 className="lbl-s">거래 상황</h3>{deal.map(reviewRow)}</div>
        {goods.length>0 && <div><h3 className="lbl-s">이용권 내용</h3>{goods.map(reviewRow)}</div>}
        {error && <p role="alert">{error}</p>}
        <button className="btn pri" onClick={review} disabled={busy}>{busy?"확인하고 있어요":"조건 확인하기"}</button>
      </>}
    </>}
    <div className={styles.links}>
      {(index>0 || result) && <button type="button" className="link" disabled={busy} onClick={()=>{if(editing)setAnswers(original.current);setEditing(false);move(editing?steps.length-1:result?index:index-1);}}>{editing?"수정 취소":result?"답변 수정하기":"이전 질문"}</button>}
      {result && <button type="button" className="link" onClick={()=>{setAnswers({});setAsking(null);setFrom("");move(0);}}>처음부터 다시 확인하기</button>}
    </div>
  </section>;
}

/** 꼭 볼 말만 형광펜으로. 원문은 그대로예요. */
function Marked({text,on}:{text:string; on:RegExp}) {
  return <>{markParts(text,on).map((p,i)=>p.on?<mark key={i}>{p.text}</mark>:p.text)}</>;
}
const wonText = (n:number) => n.toLocaleString("ko-KR")+"원";

function Report({data,asking}:{data:Review; asking:number|null}) {
  const [notice,setNotice] = useState("");
  const [to,setTo] = useState(data.drafts[0]?.to);
  const fee = data.transfer_fee, left = data.remaining.remaining_sessions, days = data.remaining.days_left;
  const moved = data.situation==="business_transfer";
  const head = headline(data), list = checks(data), total = payTotal(asking,fee.amount), draft = data.drafts.find(d=>d.to===to);
  const ok = data.transferability.status==="allowed_with_consent" && data.situation==="normal";
  const denied = data.transferability.permission===false;
  const soon = days!=null && days<=30;
  const biz = data.business_status;
  // 폐업·휴업이면 양도 조항보다 폐업 통지 조항을 먼저 보여요
  const closing = data.situation==="closed" || data.situation==="interrupted";
  const articles = data.legal_basis.flatMap(ref=>ref.articles.map(a=>({ref,a,key:markParts(a.text,CLAUSE).some(p=>p.on)}))).sort((x,y)=>Number(y.key)-Number(x.key) || Number(closing && y.a.article_id.includes(":art12-"))-Number(closing && x.a.article_id.includes(":art12-")));
  return <>
    <div className={styles.head}><Chip tone={ok?"forest":denied?"red":"amber"}>{ok?"조건 확인됨":denied?"양도 제한 있음":"확인 필요"}</Chip>
      <h2 tabIndex={-1}>{head.title}</h2>
      {head.notes.map(x=><p key={x}>{x}</p>)}</div>
    {total && <div className={styles.total}><p>{total.withFee?"판매글 금액에 수수료를 더하면":"판매글 금액"}</p><strong>{wonText(total.total)}</strong>
      <p>{total.withFee?`판매글 ${wonText(asking!)} + 양도 수수료 ${wonText(fee.amount!)}`:"양도 수수료는 아직 몰라요. 센터에 확인해 주세요."}</p></div>}
    <div>
      <Kv k={data.remaining.duration_only?"이용 방식":"남은 횟수"} v={data.remaining.duration_only?"기간권":left==null?<em>미확인</em>:left===0?<em>0회</em>:left+"회"}/>
      <Kv k="만료일" v={data.remaining.expires_on?dayLabel(data.remaining.expires_on):<em>미확인</em>} small={days==null?undefined:soon?<em>{days<0?"이미 지났어요":days===0?"오늘까지예요":`${days}일 남았어요`}</em>:`${days}일 남았어요`}/>
      {!moved && <>
        <Kv k="양도 수수료" v={fee.amount!=null?wonText(fee.amount):fee.percent!=null?fee.percent+"%":<em>확인 필요</em>} small={fee.amount==null&&fee.percent==null?fee.note:data.listing_only?"판매글에 적힌 내용":undefined}/>
        <Kv k="입금" v={({none:"입금 전",partial:"일부 입금",full:"전액 입금"} as Record<string,string>)[data.payment_stage]??<em>미확인</em>} small="내 답변"/>
        <Kv k="명의 변경" v={data.registered===true?"변경됨":data.registered===false?<em>변경 전</em>:<em>미확인</em>} small="내 답변"/>
      </>}
      {biz.error!=="missing_biz_reg_no" && <Kv k="센터 영업 상태" v={biz.demo?<em>확인 필요</em>:biz.label} small={biz.demo?"연습용 조회예요. 실제 영업 여부를 확인해 주세요.":undefined}/>}
    </div>
    {list.length>0 && <section className={styles.must} aria-label="꼭 확인할 것"><h3>꼭 확인할 것</h3><ol>{list.map(w=><li key={w}><span><Marked text={w} on={WARN}/></span></li>)}</ol></section>}
    {draft && <section className={styles.ask} aria-label="물어볼 말"><h3>이렇게 물어보세요</h3>
      {data.drafts.length>1 && <div className="seg" role="group" aria-label="누구에게 물어볼까요?">{data.drafts.map(d=><button type="button" key={d.to} aria-pressed={d.to===to} onClick={()=>{setTo(d.to);setNotice("");}}>{d.to}{d.to==="센터"?"에":"에게"}</button>)}</div>}
      <p className={styles.letter}><Marked text={draft.text} on={ASK}/></p>
      <button type="button" aria-label={draft.to+" 글 복사하기"} className="btn pri" onClick={async()=>{
        try { await navigator.clipboard.writeText(draft.text); setNotice(draft.to+" 글을 복사했어요. 아직 보내지 않았어요."); }
        catch { setNotice(draft.to+" 글을 직접 선택해 복사해 주세요."); }
      }}>글 복사하기</button>
      {notice && <p role="status">{notice}</p>}
    </section>}
    <div className="folds">
      <Fold title="환불은 누구에게 물어보나요?" open={data.situation!=="normal" || data.payment_stage==="full" || data.payment_stage==="partial"}><p>{data.refund_note}</p></Fold>
      {!moved && data.transferability.basis.length>0 && <Fold title={data.listing_only?"판매글에 적힌 양도 조건":"계약서에 적힌 양도 조건"} open={denied}>{data.transferability.basis.map((b,i)=><blockquote key={i}><Marked text={b.text} on={CLAUSE}/></blockquote>)}</Fold>}
      <Fold title="참고한 근거" sub={articles.length?`${dayLabel(data.as_of)} 기준`:"이 날짜에 맞는 근거를 찾지 못했어요."} open={articles.length>0}>
        {data.legal_basis.some(x=>x.articles.some(a=>a.article_id.startsWith("yoga_pilates_terms:"))) && <p className="sub">요가·필라테스 표준약관은 비교용이에요. 업종과 실제 계약에 따라 적용 여부가 달라요.</p>}
        {!articles.length && <p>법령과 약관을 확인하지 못했으니 센터 답을 서면으로 받아 두세요.</p>}
        {articles.map(({ref,a,key},i)=><details key={a.article_id} open={key || i===0}>
          <summary>{ref.title} {a.article}{ref.kind==="summary"?" (요약)":""}</summary>
          <p><Marked text={a.text} on={CLAUSE}/></p><a href={ref.url} target="_blank" rel="noreferrer">공식 자료 보기 ↗</a>
        </details>)}
      </Fold>
    </div>
  </>;
}
