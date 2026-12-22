"""음성 품질·지연 측정 도구 (F06 · V5-07·V5-08·V5-15).

측정하는 것
- 한국어 CER과 금액·날짜·이름 정확 일치: ``metrics.evaluate_transcript`` (이미 있음)
- 첫 응답 지연(first response): 요청 시작 → 첫 텍스트/첫 오디오 청크가 온 시각
- 처리 시간: STT·에이전트·TTS·스트림 전체 시간
- 연속 대화 성공률·중단 반응시간·오류 복구 횟수

모든 숫자는 호출자가 실측한 밀리초(ms)만 받는다. 이 모듈은 계산만 하며 측정값을 지어내지 않는다.
측정 하네스는 ``scripts/voice_quality_check.py`` (실서버 없으면 ran=false·종료 코드 2).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any


def percentile(values: Iterable[float], p: float) -> float | None:
    """선형 보간 백분위수. 값이 없으면 None. p는 0~100."""
    xs = sorted(float(v) for v in values)
    if not xs:
        return None
    if len(xs) == 1:
        return round(xs[0], 2)
    p = max(0.0, min(100.0, float(p)))
    pos = (len(xs) - 1) * p / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    frac = pos - lo
    return round(xs[lo] + (xs[hi] - xs[lo]) * frac, 2)


def summarize_latencies(values: Iterable[float]) -> dict[str, Any]:
    xs = [float(v) for v in values if v is not None]
    if not xs:
        return {
            "count": 0,
            "p50": None,
            "p90": None,
            "p95": None,
            "p99": None,
            "mean": None,
            "min": None,
            "max": None,
        }
    return {
        "count": len(xs),
        "p50": percentile(xs, 50),
        "p90": percentile(xs, 90),
        "p95": percentile(xs, 95),
        "p99": percentile(xs, 99),
        "mean": round(sum(xs) / len(xs), 2),
        "min": round(min(xs), 2),
        "max": round(max(xs), 2),
    }


def ms_between(start: float, end: float) -> float:
    """단조 시계(monotonic) 두 값 사이의 밀리초. 음수는 0으로."""
    return round(max(0.0, (float(end) - float(start)) * 1000.0), 2)


@dataclass
class TurnMetrics:
    """한 턴(질문→첫 응답→완료)의 실측값. 측정하지 못한 값은 None."""

    case: str
    ok: bool
    first_text_ms: float | None = None
    first_audio_ms: float | None = None
    total_ms: float | None = None
    stt_ms: float | None = None
    tts_ms: float | None = None
    chunks: int = 0
    audio_chunks: int = 0
    provider: str | None = None
    tts_available: bool = False
    interrupt_ms: float | None = None
    errors: int = 0
    recovered: int = 0
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QualitySummary:
    turns: list[TurnMetrics] = field(default_factory=list)

    def report(self) -> dict[str, Any]:
        rows = self.turns
        ok = [r for r in rows if r.ok]
        return {
            "turns": len(rows),
            "conversation_success_rate": round(len(ok) / len(rows), 4) if rows else None,
            "first_response_ms": summarize_latencies(
                r.first_text_ms for r in ok if r.first_text_ms is not None
            ),
            "first_audio_ms": summarize_latencies(
                r.first_audio_ms for r in ok if r.first_audio_ms is not None
            ),
            "stt_ms": summarize_latencies(r.stt_ms for r in ok if r.stt_ms is not None),
            "tts_ms": summarize_latencies(r.tts_ms for r in ok if r.tts_ms is not None),
            "total_ms": summarize_latencies(r.total_ms for r in ok if r.total_ms is not None),
            "interrupt_ms": summarize_latencies(
                r.interrupt_ms for r in ok if r.interrupt_ms is not None
            ),
            "error_recovery": {
                "errors": sum(r.errors for r in rows),
                "recovered": sum(r.recovered for r in rows),
            },
            "real_audio_turns": sum(1 for r in rows if r.tts_available),
            "details": [r.as_dict() for r in rows],
        }


def extract_sse_event_times(
    received: list[tuple[float, dict[str, Any]]], started_at: float
) -> dict[str, Any]:
    """(수신 시각, 파싱한 이벤트) 목록에서 첫 텍스트·첫 오디오·완료 시각을 계산한다.

    ``received``의 시각은 ``time.monotonic()`` 기준이어야 한다(``started_at``과 같은 시계).
    """
    first_text = first_audio = None
    chunks = audio_chunks = 0
    provider = None
    tts_available = False
    done_at = None
    error: dict[str, Any] | None = None
    for at, ev in received:
        kind = ev.get("event")
        if kind == "start":
            provider = ev.get("provider")
            tts_available = bool(ev.get("tts"))
        elif kind == "text":
            chunks += 1
            if first_text is None:
                first_text = at
        elif kind == "audio":
            audio_chunks += 1
            if first_audio is None:
                first_audio = at
        elif kind == "error":
            error = ev
        elif kind == "done":
            done_at = at
            tts_available = bool(ev.get("tts"))
    return {
        "first_text_ms": ms_between(started_at, first_text) if first_text is not None else None,
        "first_audio_ms": ms_between(started_at, first_audio) if first_audio is not None else None,
        "total_ms": ms_between(started_at, done_at) if done_at is not None else None,
        "chunks": chunks,
        "audio_chunks": audio_chunks,
        "provider": provider,
        "tts_available": tts_available,
        "error": error,
        "done": done_at is not None,
    }
