"use client";
// 뒤로 가기. 앱 안에서 넘어왔으면 브라우저 기록으로 돌아가 거르기·스크롤이 그대로 남고,
// 알림·링크로 바로 들어왔으면 정해 둔 상위 화면으로 가요.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { TdIcon } from "./icon";

const KEY = "td.nav.trail";
const read = (): string[] => { try { return JSON.parse(window.sessionStorage.getItem(KEY) ?? "[]"); } catch { return []; } };
const write = (v: string[]) => { try { window.sessionStorage.setItem(KEY, JSON.stringify(v.slice(-30))); } catch { /* 저장소가 막히면 상위 화면으로만 가요 */ } };

const Y = "td.nav.y:";
/** 지나온 화면과 보던 높이를 이 탭에만 적어 둬요 (주소·높이만, 내용은 안 적어요). 뒤로 오면 보던 자리로 돌아가요. */
export function useTrail() {
  const path = usePathname();
  useEffect(() => {
    const t = read(), back = t.at(-2) === path;
    if (t.at(-1) !== path) write(back ? t.slice(0, -1) : [...t, path]);
    let y = 0;
    try { y = back ? Number(window.sessionStorage.getItem(Y + path)) || 0 : 0; } catch { /* 없으면 맨 위 */ }
    // 자료가 뒤늦게 와서 화면이 길어지는 동안만 자리를 맞춰요. 사용자가 먼저 움직이면 멈춰요.
    const fit = new ResizeObserver(() => { if (y && document.documentElement.scrollHeight >= y + window.innerHeight) { window.scrollTo(0, y); stop(); } });
    const stop = () => { y = 0; fit.disconnect(); };
    if (y) { fit.observe(document.body); window.setTimeout(stop, 2500); window.addEventListener("wheel", stop, { once: true, passive: true }); window.addEventListener("touchstart", stop, { once: true, passive: true }); }
    const save = () => { if (y) return; try { window.sessionStorage.setItem(Y + path, String(Math.round(window.scrollY))); } catch { /* 저장 못 해도 화면은 그대로 */ } };
    window.addEventListener("scroll", save, { passive: true });
    return () => { fit.disconnect(); window.removeEventListener("scroll", save); window.removeEventListener("wheel", stop); window.removeEventListener("touchstart", stop); };
  }, [path]);
}

const FORM = /\/(edit|new|register|login)(\/|$)/;
export function BackLink({ href }: { href: string }) {
  const router = useRouter();
  return <Link className="ib" href={href} aria-label="뒤로" onClick={(e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
    // 앱 안에서 넘어왔을 때만 기록으로 돌아가요. 방금 저장한 입력 화면으로는 돌아가지 않아요.
    const prev = read().at(-2);
    if (prev && !FORM.test(prev)) { e.preventDefault(); router.back(); }
  }}><TdIcon name="back" /></Link>;
}
