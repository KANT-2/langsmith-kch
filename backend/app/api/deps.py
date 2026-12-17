from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.approval.store import InMemoryStore
from app.session import COOKIE

NO_SESSION = "세션이 없거나 만료됐어요. POST /api/session으로 다시 시작해 주세요"


def get_store(request: Request) -> InMemoryStore:
    """쿠키의 세션 저장소. 없거나 만료면 401. 다른 세션의 사건·요청서는 404로만 보인다."""
    store = request.app.state.sessions.get(request.cookies.get(COOKIE))
    if store is None:
        raise HTTPException(401, NO_SESSION)
    return store


Store = Annotated[InMemoryStore, Depends(get_store)]
