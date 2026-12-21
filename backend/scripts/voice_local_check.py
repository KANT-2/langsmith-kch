"""오픈소스 로컬 음성 실측 (사용자 PC). 모델 다운로드·첫 로딩·생성 지연·메모리·결과 음성 저장.

    cd backend
    uv pip install -r requirements-voice-local.txt
    uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local   # 폴더: JSON + 샘플 wav
    (Windows PowerShell: --out ..\\docs\\pm\\runs\\voice_local)

- 생성한 wav는 --out 폴더에만 저장(제출용 샘플). 서비스 실행 중에는 원본 음성을 남기지 않음
- 숫자·날짜 읽기, 이름 읽기 대본을 포함. STT는 방금 만든 TTS 음성을 다시 인식해 왕복 정확도를 봄
- 패키지가 없으면 무엇이 없는지 출력하고 종료 코드 2 (가짜 측정값을 만들지 않음)
- 자동 지표: 한국어 CER(글자 오류율), 숫자·날짜 정확 일치, 지연, 최대 메모리(Windows·Linux 모두)
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SCRIPTS = {
    "greeting": "안녕하세요 민지님, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요.",
    "money_date": "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요.",
    "caution": "운영 종료 소식이 있어요. 요청서를 보내기 전에 꼭 확인해 주세요.",
}


def _norm(text: str) -> str:
    return re.sub(r"[\s.,!?·~\-\"'“”‘’]", "", text or "")


def cer(reference: str, hypothesis: str) -> float:
    """글자 오류율 = 편집 거리 / 기준 글자 수 (공백·문장부호 제외)."""
    r, h = _norm(reference), _norm(hypothesis)
    if not r:
        return 0.0 if not h else 1.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hc in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc))
        prev = cur
    return round(prev[-1] / len(r), 4)


def key_numbers_match(reference: str, hypothesis: str) -> dict:
    """기준 문장의 숫자(금액·날짜)가 인식 결과에 모두 그대로 있는지."""
    want = re.findall(r"\d+", reference or "")
    got = re.findall(r"\d+", hypothesis or "")
    missing = [w for w in want if w not in got]
    return {"expected": want, "missing": missing, "exact": not missing}


def peak_memory_mb() -> float | None:
    """최대 메모리(MB). Linux·macOS는 resource, Windows는 psutil(있으면), 없으면 None."""
    try:
        import resource  # Unix 전용

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(rss / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except ImportError:
        pass
    try:
        import psutil

        info = psutil.Process().memory_info()
        return round(getattr(info, "peak_wset", info.rss) / (1024 * 1024), 1)
    except ImportError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stt-model", default="small")
    args = ap.parse_args()
    from app.voice.local_provider import LocalVoiceProvider

    ready = LocalVoiceProvider.available()
    if not all(ready.values()):
        print(json.dumps({"ran": False, "missing": [k for k, v in ready.items() if not v]}))
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    p = LocalVoiceProvider(stt_model=args.stt_model)
    rows = []
    for name, text in SCRIPTS.items():
        t0 = time.monotonic()
        speech = p.synthesize(text, voice="calm")
        tts_ms = round((time.monotonic() - t0) * 1000)
        (args.out / f"{name}.wav").write_bytes(speech.audio)
        t1 = time.monotonic()
        heard = p.transcribe(speech.audio, "audio/wav", f"{name}.wav").transcript
        rows.append(
            {
                "script": name,
                "text": text,
                "tts_ms": tts_ms,
                "stt_ms": round((time.monotonic() - t1) * 1000),
                "round_trip_text": heard,
                "cer": cer(text, heard),
                "key_numbers": key_numbers_match(text, heard),
                "bytes": len(speech.audio),
            }
        )
    out = {
        "ran": True,
        "stt_model": args.stt_model,
        "device": p.device,
        "rows": rows,
        "peak_memory_mb": peak_memory_mb(),
        "mean_cer": round(sum(r["cer"] for r in rows) / len(rows), 4),
        "numbers_exact_all": all(r["key_numbers"]["exact"] for r in rows),
    }
    (args.out / "voice_local_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
