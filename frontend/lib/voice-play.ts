// 말하기 한 곳: 서버 TTS가 실제 소리를 주면 그걸, 아니면(키 없음·음성 모델 404·502·503) 브라우저 한국어 목소리로.
// 둘 다 안 되면 글로만 보여 주고 '소리 없음'을 알려요. 소리는 한 번에 하나만.
import { ApiError, wave } from "./api";
import { audioSrc } from "./agent";
import { savedBrowserVoice, speakBrowser, stopBrowserSpeech } from "./browser-voice";
import { speechOutcome } from "./voice";
import { playClip, setDeviceTalking, unlockAudio } from "./voice-output";
import type { PlaybackHandle } from "./voice-stream";

export type PlayResult = { engine: "server" | "browser" | "none"; note?: string };
let current: PlaybackHandle | null = null;
let seq = 0; // 연타·다른 재생이 끼어들 때 이전 요청이 뒤늦게 소리를 내지 않게 하는 세대 번호
function halt() { current?.stop(); current = null; setDeviceTalking(false); stopBrowserSpeech(); }

export function stopSpeech() { seq += 1; halt(); }

export async function playSpeech(script: string, style?: string, onStart?: (engine: "server" | "browser") => void): Promise<PlayResult> {
  const my = ++seq; halt(); unlockAudio(); // 버튼에서 바로 불렸다면 여기서 iOS 소리가 열린다
  const stale = () => my !== seq;
  const pref = savedBrowserVoice();
  if (pref.pref !== "browser") {
    try {
      const b = await wave.speakAs(script, style);
      if (stale()) return { engine: "none" };
      const src = speechOutcome(b).kind === "real" ? audioSrc(b.audio_content_type, b.audio_base64) : null;
      if (src) {
        const a = playClip(src); current = a;
        void a.started.then(() => { if (!stale()) onStart?.("server"); }, () => {});
        await a.promise;
        if (current === a) current = null;
        if (stale()) return { engine: "none" };
        return { engine: "server" };
      }
    } catch (e) {
      if (stale()) return { engine: "none" };
      if (e instanceof ApiError && e.status === 429) return { engine: "none", note: "오늘 음성 사용 한도에 도달했어요. 글로 읽어 주세요." };
      if (e instanceof DOMException) return { engine: "none", note: "브라우저가 재생을 막았어요. 다시 눌러 주세요." };
      // 그 밖의 서버 음성 실패(503 키 없음·502 모델 없음)는 브라우저로 넘어가요
    }
  }
  if (stale()) return { engine: "none" };
  try {
    onStart?.("browser"); setDeviceTalking(true);
    await speakBrowser(script, { voiceName: pref.name, style }).finally(() => { if (!stale()) setDeviceTalking(false); });
    return stale() ? { engine: "none" } : { engine: "browser" };
  } catch {
    return { engine: "none", note: "이 기기에서 소리를 낼 수 없어요. 글로 읽어 주세요." };
  }
}
