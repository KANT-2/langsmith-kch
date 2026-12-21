"use client";
// V3 에이전트 대화 (v1.5 미리보기). 자유 대화 API가 아직 없어 정해진 질문만 예시 답을 보여 줘요.
// 답 카드의 버튼은 이미 연결된 화면(공지 전달, 빌려준 돈 등록, 내 약속, 처리 기록)으로 보내요.
import Link from "next/link";
import { useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Face, Preview } from "@/components/td/ui";
import { BRAND_TO } from "@/lib/brand";

const INTENTS = [
  { q: "센터에서 공지가 왔어", a: "공지 원문을 붙여 주시면 계약서·결제 방식과 대조해 볼게요. 보내는 건 항상 직접 정하세요.", go: "/notices/new", cta: "공지 붙여 넣기" },
  { q: "친구한테 돈 빌려줬어", a: "누구에게, 얼마를, 언제까지 갚기로 했는지 적어 주시면 상환일을 챙길게요.", go: "/loans/new", cta: "빌려준 돈 적기" },
  { q: "내 약속 보여 줘", a: "이용권과 빌려준 돈을 한곳에 모아 뒀어요.", go: "/passes", cta: "내 약속 보기" },
  { q: "왜 알려 줬어?", a: "판단마다 이유를 처리 기록에 남겨 둬요. 조용히 지나간 일도 같이 볼 수 있어요.", go: "/records", cta: "처리 기록 보기" },
];

export default function Agent() {
  const [chat, setChat] = useState<typeof INTENTS>([]);
  return <ProductShell current="/agent" title={BRAND_TO}>
    <Preview what="자유롭게 묻고 답하는 대화 API가 아직 없어요. 아래 질문을 누르면 예시 답과 연결된 화면으로 가는 버튼을 보여 드려요." />
    <div className="chat" style={{ paddingBottom: 150 }}>
      <span className="day">오늘</span>
      <div className="botrow"><span className="av"><Face k="E04" /></span><div className="msg bot">무엇을 맡길까요?<br />약속을 읽고, 확인하고, 준비까지 해 둘게요. 보내는 건 항상 직접 정하세요.</div></div>
      {chat.map((it, i) => <div key={i} style={{ display: "contents" }}>
        <div className="msg me">{it.q}</div>
        <div className="botrow"><span className="av"><Face k="E07" /></span><div className="msg bot">{it.a}
          <div className="rcard mt-12"><div className="ra"><Link className="btn sm pri" href={it.go}>{it.cta}</Link></div></div></div></div>
      </div>)}
    </div>
    <div className="composer">
      <div className="sugg">{INTENTS.map((it) => <button key={it.q} type="button" onClick={() => setChat((c) => [...c, it])}>{it.q}</button>)}</div>
      <div className="box"><input placeholder="자유 입력은 준비 중이에요" disabled aria-label="메시지 (준비 중)" /><button type="button" className="send" aria-label="보내기 (준비 중)" disabled><TdIcon name="send" /></button></div>
    </div>
  </ProductShell>;
}
