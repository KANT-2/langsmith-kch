"use client";
// 이용권 정보 고치기. GET /api/passes/{id} → PATCH (expected_version = contract.version).
// 그새 다른 곳에서 바뀌면 409 stale — 덮어쓰지 않고 최신 내용을 다시 불러오라고 안내해요.
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassFields } from "@/components/td/pass-form";
import { Failed, Loading, useServer } from "@/components/td/state";
import { Guard, Hdr } from "@/components/td/ui";
import { ApiError, errorMessage, wave } from "@/lib/api";
import { formErrors, fromPass, toPayload, type PassForm } from "@/lib/pass-form";

export function EditPass({ id }: { id: string }) {
  const router = useRouter();
  const { data, error, reload } = useServer((signal) => wave.pass(id, signal));
  const [f, setF] = useState<PassForm | null>(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fail, setFail] = useState("");
  const [stale, setStale] = useState(false);
  const lock = useRef(false);
  const back = `/passes/${encodeURIComponent(id)}`;
  const shell = (body: React.ReactNode, cta?: React.ReactNode) => <ProductShell current="/passes" back={back} title="이용권 정보 고치기" cta={cta}>{body}</ProductShell>;
  if (error) return shell(<Failed message={error} onRetry={reload} />);
  if (!data) return shell(<Loading>이용권을 불러오고 있어요.</Loading>);
  const form = f ?? fromPass(data);
  const errors = formErrors(form);
  async function save() {
    setShow(true);
    if (!data || lock.current || stale || Object.keys(errors).length) return;
    lock.current = true; setBusy(true); setFail("");
    try {
      await wave.patchPass(id, toPayload(form), data.contract.version ?? 1);
      router.push(back);
    } catch (e) {
      if (e instanceof ApiError && e.data.error === "stale") setStale(true);
      else setFail(e instanceof ApiError && e.status === 422 && typeof e.data.detail === "string" ? e.data.detail : errorMessage(e));
      lock.current = false; setBusy(false);
    }
  }
  function refresh() { setStale(false); setF(null); setShow(false); reload(); }
  return shell(<>
    <Hdr face="E14" eyebrow={`${data.business.name} · 계약 버전 ${data.contract.version ?? 1}`} title="바뀐 칸만 고쳐 주세요" sub="저장하면 계약 버전이 하나 올라가고, 이후 판단은 새 값으로 해요." sm />
    {stale && <div className="td-err mt-12" role="alert">그새 다른 곳에서 이 이용권이 바뀌었어요. 덮어쓰지 않았어요. 최신 내용을 불러온 뒤 다시 고쳐 주세요.
      <button type="button" className="btn ghost sm mt-12" onClick={refresh}>최신 내용 불러오기</button></div>}
    {fail && <div className="td-err mt-12" role="alert">{fail}</div>}
    <PassFields f={form} set={setF} errors={errors} show={show} disabled={busy || stale} />
    <Guard icon="edit">계약서 조항과 처리 기록은 그대로 남아요. 이미 만든 요청서는 새 값으로 다시 확인해야 할 수 있어요.</Guard>
  </>, <button type="button" className="btn pri" disabled={busy || stale || f == null} onClick={save}>{busy ? "저장하고 있어요…" : "고친 내용 저장"}</button>);
}
