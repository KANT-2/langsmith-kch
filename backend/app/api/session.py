"""게스트 세션 시작 · 끝내기. 화면은 처음 열 때 POST /api/session을 한 번 부른다."""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.config import get_settings
from app.session import COOKIE, CapacityFull

router = APIRouter(prefix="/api", tags=["session"])

TOO_MANY = "잠시 뒤 다시 시도해 주세요 (새 세션을 너무 자주 만들었어요)"
FULL = "지금 사용자가 많아요. 잠시 뒤 다시 시도해 주세요"


class SessionOut(BaseModel):
    created: bool  # True = 새 세션(예제 데이터로 시작), False = 기존 세션 계속
    expires_in_s: int  # 마지막 사용 후 이 시간이 지나면 서버에서 만료


def client_key(request: Request) -> str:
    """생성 제한에 쓸 클라이언트 IP.

    프록시가 N개면 X-Forwarded-For의 오른쪽에서 N번째 값(가장 바깥 믿는 프록시가 덧붙인 값).
    그보다 왼쪽은 클라이언트가 마음대로 넣을 수 있어 쓰지 않는다 (리뷰 006 라운드 2).
    """
    peer = request.client.host if request.client else "unknown"
    hops = get_settings().trusted_proxy_hops
    if hops == 0:
        return peer
    chain = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    return chain[-hops] if len(chain) >= hops else peer


@router.post(
    "/session",
    response_model=SessionOut,
    responses={201: {"description": "새 세션"}, 429: {}, 503: {}},
)
def start(request: Request, response: Response) -> SessionOut:
    """쿠키가 살아 있으면 그대로 이어 쓰고(200), 없거나 만료면 새로 만든다(201).

    쿠키에는 Max-Age를 두지 않는다(브라우저를 닫을 때까지). 수명은 서버가 마지막 사용 기준으로
    정하고, 만료되면 401 → 화면이 이 API를 다시 부른다 (리뷰 006: 쿠키·서버 수명 불일치 제거).
    """
    reg, s = request.app.state.sessions, get_settings()
    if reg.get(request.cookies.get(COOKIE)) is not None:
        return SessionOut(created=False, expires_in_s=int(reg.ttl_s))
    if not request.app.state.session_limiter.allow(client_key(request)):
        raise HTTPException(429, TOO_MANY, headers={"Retry-After": "60"})
    try:
        session_id, _ = reg.create()
    except CapacityFull:
        raise HTTPException(503, FULL, headers={"Retry-After": "60"}) from None
    response.status_code = 201
    response.set_cookie(
        COOKIE,
        session_id,
        httponly=True,
        samesite=s.session_cookie_samesite,
        secure=s.session_cookie_secure,
        path="/",
    )
    return SessionOut(created=True, expires_in_s=int(reg.ttl_s))


@router.delete("/session", status_code=204)
def end(request: Request, response: Response) -> Response:
    """세션 데이터를 지우고 쿠키를 없앤다 (내 데이터 삭제). 진행 중인 처리도 멈춘다."""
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
