"""음성 품질·지연 측정 하네스 (F06). 실제로 돌아가는 서버에 붙어 실측만 기록한다.

    # 서버 실행 중일 때 (다른 창: uv run uvicorn app.main:app --port 8000)
    cd backend
    uv run python scripts/voice_quality_check.py --out ../docs/pm/runs/voice_quality.json
    uv run python scripts/voice_quality_check.py \\
        --audio-wav ../docs/pm/runs/voice_local/money_date.wav \\
        --reference "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요." \\
        --names 민지

기록하는 값
- 스트림 첫 텍스트/첫 오디오 청크까지 걸린 시간(ms), 전체 완료 시간, 문장·오디오 청크 수
- STT 처리 시간(ms)과 한국어 CER·금액·날짜·이름 정확 일치(app.voice.metrics)
- provider 이름 그대로. stub이거나 audio 이벤트가 없으면 real_audio=false 로 적고 종료 코드 3
  (가짜 음성·mock 결과를 실측으로 표시하지 않는다)
- 서버에 닿지 못하면 ran=false·종료 코드 2
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.voice.metrics import evaluate_transcript  # noqa: E402
from app.voice.quality import (  # noqa: E402
    QualitySummary,
    TurnMetrics,
    extract_sse_event_times,
)

DEFAULT_CASES = (
    "내 이용권 남은 횟수 알려줘",
    "오늘 브리핑해 줘",
    "맡긴 일 어디까지 했어",
)


def build_opener() -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def start_session(opener: Any, base_url: str, timeout: float = 15.0) -> str:
    """POST /api/session → 쿠키 문자열. 실패하면 예외."""
    req = urllib.request.Request(
        f"{base_url}/api/session",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(req, timeout=timeout) as resp:  # noqa: S310
        cookie = resp.headers.get("Set-Cookie") if hasattr(resp, "headers") else None
        if not cookie:
            raise RuntimeError("no session cookie")
        return cookie.split(";", 1)[0]


def probe_stream(
    opener: Any,
    base_url: str,
    cookie: str | None,
    message: str,
    *,
    timeout: float = 60.0,
    clock: Any = time.monotonic,
) -> dict[str, Any]:
    """POST /api/agent/chat/stream을 실시간으로 읽어 첫 텍스트·첫 오디오 시각을 잰다."""
    body = json.dumps({"message": message, "channel": "voice"}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(
        f"{base_url}/api/agent/chat/stream", data=body, headers=headers, method="POST"
    )
    started = clock()
    received: list[tuple[float, dict[str, Any]]] = []
    try:
        resp = opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "http_status": e.code, "detail": detail}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": type(e).__name__, "detail": str(e)[:200]}
    try:
        with resp:
            while True:
                raw = resp.readline()
                if not raw:
                    break
                line = (
                    raw.decode("utf-8", "replace").strip()
                    if isinstance(raw, bytes)
                    else str(raw).strip()
                )
                if not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except ValueError:
                    continue
                received.append((clock(), ev))
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error": type(e).__name__,
            "detail": str(e)[:200],
            **extract_sse_event_times(received, started),
        }
    info = extract_sse_event_times(received, started)
    done = next((ev for _, ev in reversed(received) if ev.get("event") == "done"), None)
    info.update(
        {
            "ok": bool(info["done"]) and info["error"] is None,
            "reply": (done or {}).get("reply"),
            "chat_provider": (done or {}).get("provider"),
        }
    )
    return info


def probe_transcribe(
    opener: Any,
    base_url: str,
    cookie: str | None,
    wav_path: pathlib.Path,
    *,
    filename: str | None = None,
    timeout: float = 120.0,
    clock: Any = time.monotonic,
) -> dict[str, Any]:
    """POST /api/voice/transcribe에 wav를 올려 STT 처리 시간(ms)과 결과를 잰다."""
    data = pathlib.Path(wav_path).read_bytes()
    name = filename or pathlib.Path(wav_path).name
    boundary = "----teddon-quality-boundary"
    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(
        f"{base_url}/api/voice/transcribe", data=body, headers=headers, method="POST"
    )
    t0 = clock()
    try:
        with opener.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        return {"ok": False, "http_status": e.code, "detail": detail}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": type(e).__name__, "detail": str(e)[:200]}
    return {
        "ok": True,
        "stt_ms": round((clock() - t0) * 1000.0, 2),
        "transcript": payload.get("transcript"),
        "provider": payload.get("provider"),
        "duration_s": payload.get("duration_s"),
    }


def _failure_note(info: dict[str, Any]) -> str:
    reason = info.get("error") or info.get("code") or info.get("http_status") or "failed"
    return str(reason)[:120]


def run_checks(
    opener: Any,
    base_url: str,
    cookie: str | None,
    cases: tuple[str, ...],
    *,
    wav: pathlib.Path | None = None,
    reference: str | None = None,
    names: list[str] | None = None,
) -> dict[str, Any]:
    summary = QualitySummary()
    for i, message in enumerate(cases):
        info = probe_stream(opener, base_url, cookie, message)
        tts_real = bool(info.get("tts_available")) and int(info.get("audio_chunks") or 0) > 0
        summary.turns.append(
            TurnMetrics(
                case=f"turn-{i + 1}: {message[:40]}",
                ok=bool(info.get("ok")),
                first_text_ms=info.get("first_text_ms"),
                first_audio_ms=info.get("first_audio_ms"),
                total_ms=info.get("total_ms"),
                chunks=int(info.get("chunks") or 0),
                audio_chunks=int(info.get("audio_chunks") or 0),
                provider=info.get("chat_provider") or info.get("provider"),
                tts_available=tts_real,
                errors=0 if info.get("ok") else 1,
                recovered=0,
                note="" if info.get("ok") else _failure_note(info),
            )
        )
    out: dict[str, Any] = {
        "ran": True,
        "base_url": base_url,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summary": summary.report(),
    }
    if wav is not None:
        tr = probe_transcribe(opener, base_url, cookie, wav)
        if tr.get("ok") and reference is not None:
            tr["metrics"] = evaluate_transcript(
                reference, str(tr.get("transcript") or ""), names=names
            )
        out["stt"] = tr
        if tr.get("ok") and "stt_ms" in tr:
            # 첫 턴의 STT 시간으로 함께 요약 (실측값만)
            v = tr["stt_ms"]
            out["summary"]["stt_ms"] = {
                "count": 1,
                "p50": v,
                "p90": v,
                "p95": v,
                "p99": v,
                "mean": v,
                "min": v,
                "max": v,
            }
    out["real_audio_measured"] = out["summary"]["real_audio_turns"] > 0
    if not out["real_audio_measured"]:
        out["audio_note"] = (
            "이 실행에서는 실제 음성 오디오 청크가 0개였다(provider stub 또는 TTS 실패). "
            "브라우저 음성만 쓰는 환경에서는 오디오 지연이 측정되지 않는다."
        )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="음성 품질·지연 실측 하네스")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--session-cookie", default=None, help="이미 만든 세션 쿠키 (없으면 새로 만듦)")
    ap.add_argument("--cases", default=None, help="쉼표로 구분한 질의 (기본 3개)")
    ap.add_argument("--audio-wav", type=pathlib.Path, default=None)
    ap.add_argument("--reference", default=None)
    ap.add_argument("--names", default="")
    ap.add_argument("--out", type=pathlib.Path, default=None)
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args(argv)

    opener = build_opener()
    base = args.base_url.rstrip("/")
    cookie = args.session_cookie
    try:
        if not cookie:
            cookie = start_session(opener, base)
    except Exception as e:  # noqa: BLE001
        out = {"ran": False, "reason": f"server_unreachable: {type(e).__name__}", "base_url": base}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 2
    raw_cases = args.cases or ",".join(DEFAULT_CASES)
    cases = tuple(c.strip() for c in raw_cases.split(",") if c.strip())
    names = [n.strip() for n in (args.names or "").split(",") if n.strip()] or None
    out = run_checks(
        opener,
        base,
        cookie,
        cases,
        wav=args.audio_wav,
        reference=args.reference,
        names=names,
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        out["saved"] = str(args.out)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["real_audio_measured"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
