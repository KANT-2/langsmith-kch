from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, cases, notices, session, stream
from app.config import get_settings
from app.refund.api import router as refund_router
from app.refund.store import InMemoryRefundRepository
from app.session import SessionCreateLimiter, SessionRegistry

settings = get_settings()
app = FastAPI(title="langsmith-kch")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,  # 세션 쿠키. 화면 fetch는 credentials: "include"
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.sessions = SessionRegistry(
    settings.fixtures_dir,
    settings.session_ttl_s,
    settings.max_sessions,
    fresh_ttl_s=settings.session_fresh_ttl_s,
)
app.state.session_limiter = SessionCreateLimiter(
    settings.session_create_limit, settings.session_create_window_s
)
app.state.step_delay = settings.stub_step_delay_s
app.state.allow_incomplete = settings.allow_incomplete_approval
app.state.refund_repo = InMemoryRefundRepository()
# 세션을 지우거나 만료되면 그 사용자의 환불 원장도 지운다 (내 데이터 삭제)
app.state.sessions.add_drop_listener(lambda owner: app.state.refund_repo.drop(owner))
for r in (session.router, notices.router, cases.router, approvals.router, stream.router):
    app.include_router(r)
app.include_router(refund_router)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "openai_configured": bool(settings.openai_api_key),
        "langsmith_tracing": settings.langsmith_tracing,
    }
