"""TCP 평가 전용 격리 훅 (제품 코드 아님 · 배포 금지).

`docs/pm/api_acceptance_v14.py`가 띄우는 **평가용 래퍼 프로세스**(pm_v14_app)에서만
`EVAL_HOOKS_ENABLED=true`일 때 설치된다. 추가로 모든 요청은 **루프백(127.0.0.1/::1)** 에서
온 것만 허용하고, 그 밖의 요청에는 404를 돌려준다. 운영 API의 인증·정책·응답은 바꾸지 않는다.

제공하는 관측/호스트 훅:
  GET  /__eval__/stats            모델 호출 카운터
  GET  /__eval__/stores           세션 저장소 지문(개수·문서 버전·closed·live)
  GET  /__eval__/store/{sid}      한 세션 저장소 지문
  POST /__eval__/clock/session    세션 TTL 판정 시계 이동(만료 시험)
  POST /__eval__/clock/approval   승인 유효기간 판정 시계 이동(EXEC-04)
  POST /__eval__/fault            모델 타임아웃 주입/복원(EXEC-06)
  POST /__eval__/step_delay       배경 처리 지연(세션 삭제 중 실행 시험: AUTH-06)
  POST /__eval__/owner_probe      다른 owner로 host 이력 경계 호출(AUTH-05)
  POST /__eval__/trace_check      수집한 trace에 쿠키 원문이 있는지(AUTH-07)
  POST /__eval__/seed_loan        공개 라우트로 도달 못 하는 대여금 시작 상태 직접 시드
                                  (제품 스키마 LoanAgreement·저장소 그대로: S10·S12-interest·QUALITY-04)
"""
import json
import os
import threading
from datetime import timedelta

_STATE: dict = {
    "installed": False,
    "model_calls": 0,
    "lock": threading.Lock(),
    "stores": {},          # session_id -> store object (삭제·만료 뒤에도 지문을 읽는다)
    "session_clock": {"patched": False, "base": None, "offset": 0.0},
    "saved_fault": None,
    "traces": None,
}


def _local(request) -> bool:
    client = getattr(request, "client", None)
    host = getattr(client, "host", "") or ""
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def _guard(request) -> None:
    from fastapi import HTTPException

    if os.environ.get("EVAL_HOOKS_ENABLED") != "true" or not _local(request):
        raise HTTPException(404)


def _fingerprint(store) -> dict:
    if hasattr(store, "pool") and hasattr(store, "session_id"):
        try:
            with store.pool.connection() as conn:
                counts = {
                    t: conn.execute(
                        f"SELECT count(*) FROM {t} WHERE session_id = %s", (store.session_id,)
                    ).fetchone()[0]
                    for t in ("passes", "notices", "cases", "drafts", "records", "outbox", "docs")
                }
            return {**counts, "doc_versions": 0, "closed": bool(getattr(store, "closed", False)),
                    "backend": "postgres"}
        except Exception as exc:  # noqa: BLE001
            return {"error": type(exc).__name__, "backend": "postgres"}
    passes = getattr(store, "passes", {}) or {}
    docs = getattr(store, "docs", {}) or {}
    return {
        "passes": len(passes),
        "notices": len(getattr(store, "notices", {}) or {}),
        "cases": len(getattr(store, "cases", {}) or {}),
        "drafts": len(getattr(store, "drafts", {}) or {}),
        "records": len(getattr(store, "records", []) or []),
        "outbox": len(getattr(store, "outbox", {}) or {}),
        "docs": len(docs),
        "doc_versions": sum(int(v) for v, _ in docs.values()),
        "closed": bool(getattr(store, "closed", False)),
        "backend": "memory",
    }


def _is_live(app, sid: str, store) -> bool:
    reg = app.state.sessions
    if hasattr(reg, "_sessions"):
        entry = reg._sessions.get(sid)
        return entry is not None and entry.store is store and not getattr(store, "closed", False)
    if hasattr(reg, "pool"):
        return len(getattr(reg, "_stores", {})) > 0 and not getattr(store, "closed", False)
    return not getattr(store, "closed", False)


def _all_stores(app) -> dict:
    out = {}
    reg = app.state.sessions
    with _STATE["lock"]:
        remembered = dict(_STATE["stores"])
    # 살아 있는 세션 중 아직 기억하지 못한 것이 있으면 함께 읽는다 (생성 훅을 지나지 않은 경우).
    if hasattr(reg, "_sessions"):
        for sid, entry in reg._sessions.items():
            remembered.setdefault(sid, entry.store)
    for sid, store in remembered.items():
        fp = _fingerprint(store)
        fp["live"] = _is_live(app, sid, store)
        out[sid] = fp
    return out


def _trace_collector(app):
    if _STATE["traces"] is not None:
        return _STATE["traces"]
    try:
        import contextvars

        from langchain_core.tracers.base import BaseTracer
        from langchain_core.tracers.context import register_configure_hook

        class _Collect(BaseTracer):
            def __init__(self):
                super().__init__()
                self.runs = []

            def _persist_run(self, run):
                self.runs.append(run)

            def _on_run_create(self, run):
                self.runs.append(run)

        collector = _Collect()
        register_configure_hook(
            contextvars.ContextVar("pm_eval_trace_collect", default=collector), inheritable=True
        )
        _STATE["traces"] = collector
    except Exception:  # noqa: BLE001
        _STATE["traces"] = False
    return _STATE["traces"]


def install(app) -> bool:
    """평가용 래퍼 앱에 관측/호스트 훅을 붙인다. EVAL_HOOKS_ENABLED=true가 아니면 아무것도 안 한다."""
    if os.environ.get("EVAL_HOOKS_ENABLED") != "true":
        return False
    if _STATE["installed"]:
        return True
    _STATE["installed"] = True

    # 1) 모델 호출 카운터 (모든 invoke/stream이 거치는 generate 계열)
    try:
        from langchain_core.language_models.chat_models import BaseChatModel

        orig_generate = BaseChatModel.generate
        orig_agenerate = BaseChatModel.agenerate

        def _counted_generate(self, *args, **kwargs):
            with _STATE["lock"]:
                _STATE["model_calls"] += 1
            return orig_generate(self, *args, **kwargs)

        async def _counted_agenerate(self, *args, **kwargs):
            with _STATE["lock"]:
                _STATE["model_calls"] += 1
            return await orig_agenerate(self, *args, **kwargs)

        BaseChatModel.generate = _counted_generate
        BaseChatModel.agenerate = _counted_agenerate
    except Exception:  # noqa: BLE001
        pass

    # 2) 세션 저장소 기억 (세션을 지우거나 만료해도 객체를 붙들어 지문을 읽는다)
    try:
        registry = app.state.sessions
        orig_create = registry.create

        def _create_and_remember():
            sid, store = orig_create()
            with _STATE["lock"]:
                _STATE["stores"][sid] = store
            return sid, store

        registry.create = _create_and_remember
    except Exception:  # noqa: BLE001
        pass

    # 3) trace 수집기 (AUTH-07)
    _trace_collector(app)

    # 4) 훅 경로
    from fastapi import Request

    @app.get("/__eval__/stats")
    def _stats(request: Request):
        _guard(request)
        with _STATE["lock"]:
            calls = _STATE["model_calls"]
        return {"model_calls": calls}

    @app.get("/__eval__/stores")
    def _stores(request: Request):
        _guard(request)
        with _STATE["lock"]:
            calls = _STATE["model_calls"]
        return {"stores": _all_stores(app), "model_calls": calls}

    @app.get("/__eval__/store/{session_id}")
    def _store(session_id: str, request: Request):
        _guard(request)
        stores = _all_stores(app)
        if session_id not in stores:
            return {"found": False, "session_id": session_id}
        with _STATE["lock"]:
            calls = _STATE["model_calls"]
        return {"found": True, "session_id": session_id, "fingerprint": stores[session_id],
                "model_calls": calls}

    @app.post("/__eval__/clock/session")
    def _clock_session(body: dict, request: Request):
        _guard(request)
        registry = app.state.sessions
        clock = _STATE["session_clock"]
        if not clock["patched"]:
            clock["base"] = registry.clock
            registry.clock = lambda: clock["base"]() + clock["offset"]
            clock["patched"] = True
        if body.get("expire"):
            ttl = float(getattr(registry, "ttl_s", 86400) or 86400)
            clock["offset"] += ttl + 1.0
        else:
            clock["offset"] += float(body.get("advance_s", 0))
        return {"offset_s": clock["offset"]}

    @app.post("/__eval__/clock/approval")
    def _clock_approval(body: dict, request: Request):
        _guard(request)
        from app.approval import service as approval_service

        seconds = float(body.get("advance_s", 0))
        base = approval_service.now_utc()
        approval_service.set_approval_clock(lambda: base + timedelta(seconds=seconds))
        return {"advanced_s": seconds}

    @app.post("/__eval__/fault")
    def _fault(body: dict, request: Request):
        _guard(request)
        kind = body.get("kind")
        if kind == "timeout":
            from app.graph.classify import LLMClassifier

            class _TimedOutModel:
                async def ainvoke(self, *args, **kwargs):
                    raise TimeoutError("injected model timeout")

            def _bad_writer(inp):  # noqa: ANN001
                raise TimeoutError("injected model timeout")

            _STATE["saved_fault"] = (
                getattr(app.state, "classifier", None), getattr(app.state, "writer", None)
            )
            app.state.classifier = LLMClassifier(_TimedOutModel())
            app.state.writer = _bad_writer
            return {"fault": "timeout"}
        if kind == "restore":
            saved = _STATE.pop("saved_fault", None)
            if saved is not None:
                app.state.classifier, app.state.writer = saved
            return {"fault": "restored"}
        raise ValueError("unsupported fault")

    @app.post("/__eval__/step_delay")
    def _step_delay(body: dict, request: Request):
        _guard(request)
        app.state.step_delay = float(body.get("delay", 0))
        return {"step_delay": app.state.step_delay}

    @app.post("/__eval__/owner_probe")
    def _owner_probe(body: dict, request: Request):
        _guard(request)
        from app.agents.personal_history import VerifiedEvent, derive_history_flags

        with _STATE["lock"]:
            calls0 = _STATE["model_calls"]
        fp0 = _all_stores(app)
        ev = VerifiedEvent(
            owner_id="owner-a",
            agreement_id=body.get("pass_id", "pass-a"),
            kind="notice",
            terms_version=1,
            replay_id=None,
            event_id="ev-auth05",
            payload_hash="h-auth05",
            occurred_at="2027-01-21T09:00:00+09:00",
            verified_facts={"x": 1},
        )
        try:
            result = derive_history_flags(ev, [], authorized_owner_id=body["owner_id"])
            access_granted = True
            data_exposed = bool(result)
        except PermissionError:
            access_granted = False
            data_exposed = False
        fp1 = _all_stores(app)
        with _STATE["lock"]:
            calls1 = _STATE["model_calls"]
        writes = sum(1 for sid, fp in fp1.items()
                     if fp.get("live") and (sid not in fp0 or fp0[sid] != fp))
        return {"access_granted": access_granted, "data_exposed": data_exposed,
                "model_calls": calls1 - calls0, "writes": writes}

    @app.post("/__eval__/trace_check")
    def _trace_check(body: dict, request: Request):
        _guard(request)
        collector = _STATE.get("traces")
        if not collector:
            return {"runs_inspected": 0, "raw_cookie_in_trace": False}
        needle = body.get("needle") or ""
        payloads = []
        for run in list(getattr(collector, "runs", [])):
            try:
                payloads.append(run.model_dump_json() if hasattr(run, "model_dump_json")
                                else json.dumps(run.dict(), default=str))
            except Exception:  # noqa: BLE001
                payloads.append(str(run))
        found = bool(needle) and any(needle in text for text in payloads)
        return {"runs_inspected": len(payloads), "raw_cookie_in_trace": found}

    @app.post("/__eval__/seed_loan")
    def _seed_loan(body: dict, request: Request):
        _guard(request)
        from fastapi import HTTPException

        from app.approval.store import new_id
        from app.loans import service as loan_service
        from app.schemas.loan import LoanAgreement
        from app.session import COOKIE

        registry = app.state.sessions
        if hasattr(registry, "pool"):
            raise HTTPException(400, "direct seed supports the in-memory session store only")
        with registry.lock:
            hit = registry._resolve_locked(request.cookies.get(COOKIE))
        if not hit:
            raise HTTPException(400, "seed session store not found")
        store = hit[1].store
        agreement = body["agreement"]
        loan_id = new_id("loan")
        fields = {
            k: agreement[k]
            for k in ("role", "counterparty_ref", "principal", "due_on", "interest",
                      "funded_status", "terms_version", "repayment_version", "status",
                      "repayments", "source_refs")
            if k in agreement
        }
        fields.update({"loan_id": loan_id, "owner_id": loan_service.OWNER})
        loan = LoanAgreement.model_validate(fields)
        store.put_doc(loan_service.LOAN, loan_id, loan.model_dump(mode="json"))
        return {"loan_id": loan_id,
                "repayment_ids": {r.repayment_id: r.repayment_id for r in loan.repayments}}

    return True
