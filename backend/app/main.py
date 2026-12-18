import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, cases, notices, session, stream
from app.config import get_settings
from app.graph.classify import make_classifier
from app.graph.drafting import make_writer
from app.graph.evidence import EvidenceFinder
from app.session import SessionCreateLimiter, SessionRegistry

settings = get_settings()
# LangSmith: .env 값은 설정 객체에만 들어온다.
# 추적이 켜져 있으면 LangChain이 읽는 환경 변수로 넘긴다
if settings.langsmith_tracing and settings.langsmith_api_key:
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGSMITH_API_KEY", settings.langsmith_api_key)
    os.environ.setdefault("LANGSMITH_PROJECT", settings.langsmith_project)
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
# 공지 분류기: OPENAI_API_KEY가 있으면 LLM, 없으면 단어 규칙 (app/graph/classify.py)
app.state.classifier = make_classifier(settings.openai_api_key, settings.openai_model)
# 요청서 작성기: 키가 있으면 요청서 작성 AI(#15), 없으면 같은 검사를 거치는 규칙 문장
app.state.writer = make_writer(settings.openai_api_key)
# 근거 조항 검색(#30) + 인용 검증(#29). 처음 쓸 때 색인을 만든다. 승인 직전 확인에도 쓴다
app.state.evidence = EvidenceFinder(settings.rag_sources_dir)
app.state.allow_incomplete = settings.allow_incomplete_approval
for r in (session.router, notices.router, cases.router, approvals.router, stream.router):
    app.include_router(r)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "openai_configured": bool(settings.openai_api_key),
        "langsmith_tracing": settings.langsmith_tracing,
    }
