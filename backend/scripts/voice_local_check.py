"""오픈소스 로컬 음성 실측 (사용자 PC). 모델 다운로드·첫 로딩·생성 지연·메모리·결과 음성 저장.

    cd backend
    uv pip install -r requirements-voice-local.txt
    uv run python scripts/voice_local_check.py --out /tmp/voice_local   # 결과 JSON + 샘플 wav

- 생성한 wav는 --out 폴더에만 저장(제출용 샘플). 서비스 실행 중에는 원본 음성을 남기지 않음
- 숫자·날짜 읽기, 이름 읽기 대본을 포함. STT는 방금 만든 TTS 음성을 다시 인식해 왕복 정확도를 봄
- 패키지가 없으면 무엇이 없는지 출력하고 종료 코드 2 (가짜 측정값을 만들지 않음)
"""

import argparse
import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SCRIPTS = {
    "greeting": "안녕하세요 민지님, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요.",
    "money_date": "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요.",
    "caution": "운영 종료 소식이 있어요. 요청서를 보내기 전에 꼭 확인해 주세요.",
}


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
                "bytes": len(speech.audio),
            }
        )
    out = {
        "ran": True,
        "stt_model": args.stt_model,
        "device": p.device,
        "rows": rows,
        "max_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
    }
    (args.out / "voice_local_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
