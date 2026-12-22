"""오픈소스 로컬 음성 실측 (사용자 PC). 모델 다운로드·첫 로딩·생성 지연·메모리·결과 음성 저장.

    cd backend
    uv pip install -r requirements-voice-local.txt
    uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local
    (Windows PowerShell: --out ..\\docs\\pm\\runs\\voice_local)

- 생성한 wav는 --out 폴더에만 저장(제출용 샘플). 서비스 실행 중에는 원본 음성을 남기지 않음
- 숫자·날짜 읽기, 이름 읽기 대본을 포함. STT는 방금 만든 TTS 음성을 다시 인식해 왕복 정확도를 봄
- 패키지가 없으면 무엇이 없는지 출력하고 종료 코드 2 (가짜 측정값을 만들지 않음)
- 자동 지표: 한국어 CER(글자 오류율), 금액·날짜·이름 정확 일치(app.voice.metrics), 지연, 최대 메모리
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.voice.metrics import (  # noqa: E402
    cer,  # noqa: F401  (tests/test_voice_local_metrics.py 가 v.cer 로 직접 확인한다)
    entity_report,
    evaluate_transcript,
    key_numbers_match,
)
from app.voice.quality import summarize_latencies  # noqa: E402

SCRIPTS = {
    "greeting": "안녕하세요 민지님, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요.",
    "money_date": "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요.",
    "caution": "운영 종료 소식이 있어요. 요청서를 보내기 전에 꼭 확인해 주세요.",
}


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
        metrics = evaluate_transcript(text, heard, names=["민지"])
        stt_ms = round((time.monotonic() - t1) * 1000)
        rows.append(
            {
                "script": name,
                "text": text,
                "tts_ms": tts_ms,
                # 로컬 TTS는 문장 하나를 wav 파일 하나로 만든다 → 첫 소리 준비까지 = tts_ms
                "first_response_ms": tts_ms,
                "stt_ms": stt_ms,
                "round_trip_ms": tts_ms + stt_ms,
                "round_trip_text": heard,
                "cer": metrics["cer"],
                "money": metrics["money"],
                "dates": metrics["dates"],
                "names": metrics["names"],
                "entity_exact": metrics["entity_exact"],
                "key_numbers": key_numbers_match(text, heard),
                "entity_report": entity_report(text, heard, names=["민지"]),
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
        "entity_exact_all": all(r["entity_exact"] for r in rows),
        "latency_ms": {
            "first_response": summarize_latencies(r["first_response_ms"] for r in rows),
            "stt": summarize_latencies(r["stt_ms"] for r in rows),
            "tts": summarize_latencies(r["tts_ms"] for r in rows),
            "round_trip": summarize_latencies(r["round_trip_ms"] for r in rows),
        },
        "measured_on": {"platform": sys.platform, "device": p.device, "model": args.stt_model},
    }
    (args.out / "voice_local_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
