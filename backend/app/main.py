from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import get_settings
from app.graph.sample import build_graph
from app.refund.api import router as refund_router

settings = get_settings()
app = FastAPI(title="langsmith-kch")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(refund_router)
sample_graph = build_graph()


class SampleEvent(BaseModel):
    user_id: str = "guest"
    event_id: str
    version: int = 1
    content: str = ""
    already_done: bool = False


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "openai_configured": bool(settings.openai_api_key),
        "langsmith_tracing": settings.langsmith_tracing,
    }


@app.post("/api/sample/events")
def run_sample(event: SampleEvent) -> dict:
    # thread_id를 사용자+사건 단위로 두면 같은 사건의 재전송을 체크포인트로 감지할 수 있다
    config = {"configurable": {"thread_id": f"{event.user_id}:{event.event_id}"}}
    result = sample_graph.invoke(event.model_dump(), config)
    return {"decision": result["decision"], "reason": result["reason"]}
