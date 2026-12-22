"use client";
// N1 받은 소식 (v1.5). 전달한 공지와 판단 결과는 /api/cases. 정정·재전달도 같은 목록에서 구분해요.
// 소식 넣기는 /notices/new 한 곳에서만 해요. 메뉴에서는 '기록' 안에 있어요.
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ProductShell } from "@/components/product-shell";
import { State } from "@/components/td/flow";
import { NoticeList } from "@/components/td/notice-list";
import { Failed, Loading, useServer } from "@/components/td/state";
import { v15 } from "@/lib/api";
import type { Case } from "@/lib/types";

type F = "all" | "need" | "fix" | "quiet";
const kind = (c: Case): F => c.supersedes_case_id ? "fix" : c.decision === "SILENT" ? "quiet" : "need";

export default function Page() { return <Suspense><Notices /></Suspense>; }

function Notices() {
  const q = useSearchParams().get("f");
  const f: F = q === "need" || q === "fix" || q === "quiet" ? q : "all";
  const { data, error, reload } = useServer((signal) => v15.cases(signal));
  const shell = (b: React.ReactNode) => <ProductShell current="/notices" back="/records" title="받은 소식" cta={<Link className="btn pri" href="/notices/new">받은 소식 넣기</Link>}>{b}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>소식을 불러오고 있어요.</Loading>);
  const rows = data.filter((c) => f === "all" || kind(c) === f), count = (k: F) => data.filter((c) => kind(c) === k).length;
  return shell(<>
    <div className="filters" role="group" aria-label="소식 거르기">
      {([["all", `전체 ${data.length}`], ["need", `확인할 것 ${count("need")}`], ["fix", `정정됨 ${count("fix")}`], ["quiet", `새 내용 없음 ${count("quiet")}`]] as [F, string][])
        .map(([v, l]) => <button key={v} type="button" aria-pressed={f === v} onClick={() => window.history.replaceState(null, "", v === "all" ? "/notices" : `/notices?f=${v}`)}>{l}</button>)}
    </div>
    {rows.length || !data.length ? <NoticeList cases={rows} /> : <State title="여기에 맞는 소식이 없어요">다른 종류를 골라 보세요.</State>}
  </>);
}
