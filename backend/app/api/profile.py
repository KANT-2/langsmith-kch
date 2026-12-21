"""이름 설정 (기획안 v1.5 O1·O2·P1·P2, 프로필 계약).

- GET  → {display_name 또는 null, profile_version}. 처음이면 null, 0
- PATCH {display_name, expected_version} → 저장. 삭제는 display_name=null. 건너뛰기는 호출 안 함
- 409 stale: 그새 바뀜. 응답에 최신 값을 실어 화면이 비교·복구할 수 있게
- 422 invalid_name: 앞뒤 공백 제거 후 1~20자, 제어문자·욕설 거부
- 이름은 화면 인사에만 쓴다. 요청서·차용 문구·알림·기록에 넣지 않는다
"""

import unicodedata

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from app.approval.store import VersionConflict
from app.personal import service as personal

from .deps import Store

router = APIRouter(prefix="/api", tags=["profile"])

KIND, DOC = "profile", "me"
MAX_LEN = 20
# 최소 목록. 화면에서도 거르고, 서버는 마지막 방어선
PROFANITY = ("시발", "씨발", "씨바", "ㅅㅂ", "병신", "ㅂㅅ", "개새", "좆", "fuck", "shit")


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None
    expected_version: int


def _current(store) -> dict:
    hit = store.get_doc(KIND, DOC)
    if hit is None:
        return {"display_name": None, "profile_version": 0}
    return {"display_name": hit[1].get("display_name"), "profile_version": hit[0]}


def check_name(raw: str) -> str:
    """정리된 이름. 안 되면 ValueError(이유)."""
    name = unicodedata.normalize("NFC", raw).strip()
    if not 1 <= len(name) <= MAX_LEN:
        raise ValueError(f"이름은 1~{MAX_LEN}자로 적어 주세요")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in name):
        raise ValueError("이름에 쓸 수 없는 문자가 있어요")
    folded = name.replace(" ", "").casefold()
    if any(w in folded for w in PROFANITY):
        raise ValueError("이름으로 쓸 수 없는 말이 있어요")
    return name


@router.get("/profile")
def get_profile(store: Store):
    return _current(store)


@router.patch("/profile")
def patch_profile(body: ProfileIn, store: Store):
    name = None
    if body.display_name is not None:
        try:
            name = check_name(body.display_name)
        except ValueError as e:
            return JSONResponse({"error": "invalid_name", "detail": str(e)}, status_code=422)
    try:
        with store.lock:
            current = _current(store)["profile_version"]
            if current != body.expected_version:
                raise VersionConflict(current)
            personal.patch_profile(store, {"display_name": name})
            version = _current(store)["profile_version"]
    except personal.PersonalError as e:
        return JSONResponse({"error": e.code, "detail": e.detail}, status_code=e.status)
    except VersionConflict:
        return JSONResponse(
            {
                "error": "stale",
                "detail": "다른 곳에서 이름이 바뀌었어요",
                "latest": _current(store),
            },
            status_code=409,
        )
    return {"display_name": name, "profile_version": version}
