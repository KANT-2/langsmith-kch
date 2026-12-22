"""UI 평가 브라우저 하네스용 로컬 실행기 (제품 코드가 아니라 평가용 래퍼).

브라우저(실제 크롬)로 UI-02·03·04·08을 누르면서, 화면에서 읽을 수 없는 서버 내부 값
(세션 저장소의 outbox·처리 기록 개수, 삭제 뒤 저장소 closed 여부, 모델 호출 횟수)을
읽기 전용 진단 경로로 노출한다. 제품 라우트·정책·응답은 바꾸지 않는다.

- app.main:app 을 그대로 띄운다 (uvicorn ui_eval_launcher:app)
- 추가 경로 (하네스 전용, 배포 금지):
    GET /__eval__/stats                     → 모델 호출 카운터
    GET /__eval__/store/{session_id}        → 그 세션 저장소의 개수 지문 (삭제·만료 뒤에도 보관)
"""

from __future__ import annotations

import threading

from app.main import app  # noqa: F401  (앱과 라우트·상태를 그대로 만든다)

_MODEL_CALLS = {"calls": 0}
_LOCK = threading.Lock()
_SEEN_STORES: dict[str, object] = {}

# 모든 execute(생성/스트림)가 거치는 BaseChatModel.generate 계열을 센다.
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402

_ORIG_GENERATE = BaseChatModel.generate
_ORIG_AGENERATE = BaseChatModel.agenerate


def _counted_generate(self, *args, **kwargs):
    with _LOCK:
        _MODEL_CALLS["calls"] += 1
    return _ORIG_GENERATE(self, *args, **kwargs)


async def _counted_agenerate(self, *args, **kwargs):
    with _LOCK:
        _MODEL_CALLS["calls"] += 1
    return await _ORIG_AGENERATE(self, *args, **kwargs)


BaseChatModel.generate = _counted_generate
BaseChatModel.agenerate = _counted_agenerate

# 세션 저장소를 만들 때마다 그 객체를 따로 참조해 둔다. 세션을 지우거나 만료해도
# 객체는 남아 있으므로 "삭제 뒤에도 쓰였는가/기록이 늘었는가"를 읽을 수 있다.
_REGISTRY = app.state.sessions
_ORIG_CREATE = _REGISTRY.create


def _create_and_remember():
    session_id, store = _ORIG_CREATE()
    _SEEN_STORES[session_id] = store
    return session_id, store


_REGISTRY.create = _create_and_remember


def _fingerprint(store) -> dict:
    if hasattr(store, "pool") and hasattr(store, "session_id"):
        # PgStore: 이 세션의 행 수를 그대로 읽는다 (세션 삭제 뒤에는 CASCADE로 0)
        try:
            with store.pool.connection() as conn:
                counts = {t: conn.execute(
                    f"SELECT count(*) FROM {t} WHERE session_id = %s", (store.session_id,)
                ).fetchone()[0]
                    for t in ("passes", "notices", "cases", "drafts", "records", "outbox", "docs")}
            return {**counts, "closed": bool(getattr(store, "closed", False)),
                    "backend": "postgres"}
        except Exception as exc:  # noqa: BLE001
            return {"error": type(exc).__name__,
                    "closed": bool(getattr(store, "closed", False)), "backend": "postgres"}
    return {
        "passes": len(getattr(store, "passes", {}) or {}),
        "notices": len(getattr(store, "notices", {}) or {}),
        "cases": len(getattr(store, "cases", {}) or {}),
        "drafts": len(getattr(store, "drafts", {}) or {}),
        "records": len(getattr(store, "records", []) or []),
        "outbox": len(getattr(store, "outbox", {}) or {}),
        "docs": len(getattr(store, "docs", {}) or {}),
        "closed": bool(getattr(store, "closed", False)),
        "backend": "memory",
    }


@app.get("/__eval__/stats")
def eval_stats():
    with _LOCK:
        calls = _MODEL_CALLS["calls"]
    return {"model_calls": calls, "sessions_remembered": len(_SEEN_STORES)}


@app.get("/__eval__/store/{session_id}")
def eval_store(session_id: str):
    store = _SEEN_STORES.get(session_id)
    if store is None:
        return {"found": False, "session_id": session_id}
    with _LOCK:
        calls = _MODEL_CALLS["calls"]
    return {"found": True, "session_id": session_id, "fingerprint": _fingerprint(store),
            "model_calls": calls}


@app.post("/__eval__/session_ttl")
def eval_session_ttl(body: dict):
    """UI-04용: 이 평가용 서버의 세션 TTL만 바꾼다 (SESSION_TTL_S 환경변수와 같은 값).

    세션을 지우는 것이 아니라 '마지막 사용 뒤 이 초가 지나면 만료' 조건을 현실 시간으로
    만들기 위한 것이므로, 하네스는 TTL을 줄인 뒤 실제로 기다린다.
    """
    ttl = float(body.get("ttl_s", 3))
    registry = app.state.sessions
    registry.ttl_s = ttl
    if hasattr(registry, "fresh_ttl_s"):
        registry.fresh_ttl_s = ttl
    return {"ttl_s": ttl, "fresh_ttl_s": getattr(registry, "fresh_ttl_s", None)}
