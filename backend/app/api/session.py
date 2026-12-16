"""게스트 세션 시작 · 끝내기. 화면은 처음 열 때 POST /api/session을 한 번 부른다."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.config import get_settings
from app.session import COOKIE

router = APIRouter(prefix="/api", tags=["session"])


class SessionOut(BaseModel):
    created: bool  # True = 새 세션(예제 데이터로 시작), False = 기존 세션 계속
    expires_in_s: int  # 마지막 사용 후 이 시간이 지나면 만료


@router.post("/session", response_model=SessionOut)
def start(request: Request, response: Response) -> SessionOut:
    """쿠키가 살아 있으면 그대로 이어 쓰고(200), 없거나 만료면 새로 만든다(201)."""
    reg, s = request.app.state.sessions, get_settings()
    if reg.get(request.cookies.get(COOKIE)) is not None:
        return SessionOut(created=False, expires_in_s=int(reg.ttl_s))
    session_id, _ = reg.create()
    response.status_code = 201
    response.set_cookie(
        COOKIE,
        session_id,
        max_age=int(reg.ttl_s),
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
        path="/",
    )
    return SessionOut(created=True, expires_in_s=int(reg.ttl_s))


@router.delete("/session", status_code=204)
def end(request: Request, response: Response) -> Response:
    """세션 데이터를 지우고 쿠키를 없앤다 (내 데이터 삭제). 없는 세션이어도 204."""
    s = get_settings()
    request.app.state.sessions.drop(request.cookies.get(COOKIE))
    response.status_code = 204
    response.delete_cookie(
        COOKIE,
        path="/",
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
    )
    return response
