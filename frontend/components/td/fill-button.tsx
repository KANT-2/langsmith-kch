"use client";
import { useRef } from "react";

/** 빈 입력칸의 흐린 예시를 그대로 옮겨 적어요. 보내지는 않아요. 두 번 눌러 바로 보내지는 일이 없게 잠깐은 보내기를 막아요. */
export function useFill(set: (text: string) => void, focus: () => void) {
  const at = useRef(0);
  return {
    fill: (text: string) => { at.current = Date.now(); set(text); focus(); },
    justFilled: () => Date.now() - at.current < 500,
  };
}
export function FillButton({ text, disabled, onFill }: { text: string; disabled?: boolean; onFill: (text: string) => void }) {
  return <button type="button" className="fill" aria-label={`예시 말 채우기: ${text}`} disabled={disabled} onClick={() => onFill(text)}>채우기</button>;
}
