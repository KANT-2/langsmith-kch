"""Google Workspace 연동 (Wave 4 / 08).

읽기 전용 스코프 3개만 요청한다:
  gmail.readonly · calendar.readonly · drive.readonly

- ``GoogleWorkspaceProvider``: 실제 Google OAuth 2.0 + Gmail/Calendar/Drive REST (표준 라이브러리만)
- ``StubWorkspaceProvider``: 키가 없거나 로컬·테스트용. 네트워크 없이 같은 모양의 자료를 돌려준다
- ``make_workspace_provider(settings)``: GOOGLE_OAUTH_CLIENT_ID/SECRET이 있으면 Google, 아니면 stub.
  ``AUTH_PROVIDER=stub``이면 키가 있어도 stub.
"""

from __future__ import annotations

import base64
import email.utils
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from app.connectors.tokens import TokenBundle

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR_API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
DRIVE_API = "https://www.googleapis.com/drive/v3/files"

# 기능별로 따로 동의받는다 (incremental authorization). 쓰기 범위는 요청하지 않는다
CAPABILITY_SCOPES = {
    "gmail": "https://www.googleapis.com/auth/gmail.readonly",
    "calendar": "https://www.googleapis.com/auth/calendar.readonly",
    "drive": "https://www.googleapis.com/auth/drive.readonly",
}
WORKSPACE_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
)
CAPABILITIES = ["gmail.sync", "calendar.events", "drive.import"]


class WorkspaceError(Exception):
    """연결 provider 오류 (토큰 교환 실패, 파일 없음 등)."""

    def __init__(self, message: str, status: int = 502, code: str = "workspace_error") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def validate_redirect_uri(uri: str, *, production: bool = False, app_base_url: str = "") -> str:
    """OAuth redirect_uri 검증. 운영에서는 APP_BASE_URL과 같은 https origin의 콜백 경로만 허용한다.

    요청 Host 헤더나 쿼리로 넘어온 주소를 쓰지 않는다. userinfo·쿼리·프래그먼트·경로 우회를 막는다.
    """
    parts = urllib.parse.urlsplit(uri or "")
    if (
        not parts.scheme
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
    ):
        raise WorkspaceError("OAuth callback 주소가 올바르지 않아요", 503, "invalid_redirect_uri")
    if production and app_base_url:
        if parts.scheme != "https":
            raise WorkspaceError(
                "운영 OAuth callback은 https여야 해요", 503, "invalid_redirect_uri"
            )
        base = urllib.parse.urlsplit(app_base_url or "")
        if (
            base.scheme != "https"
            or not base.hostname
            or base.hostname.lower() != parts.hostname.lower()
            or (base.port or 443) != (parts.port or 443)
        ):
            raise WorkspaceError(
                "OAuth callback 주소가 APP_BASE_URL과 달라요", 503, "invalid_redirect_uri"
            )
    elif parts.scheme not in ("http", "https"):
        raise WorkspaceError("OAuth callback 주소가 올바르지 않아요", 503, "invalid_redirect_uri")
    return uri


class WorkspaceProvider(ABC):
    name = "workspace"
    mode = "stub"
    configured = True  # 실제 Google은 client id·secret이 있을 때만 True

    @abstractmethod
    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
        scopes: tuple[str, ...] | None = None,
    ) -> str: ...

    @abstractmethod
    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> TokenBundle: ...

    def refresh(self, refresh_token: str) -> TokenBundle:
        raise NotImplementedError

    def revoke(self, token: str) -> bool:
        """연결 해제 시 provider 쪽 권한을 철회한다. 기본은 아무것도 하지 않는다(로컬 대역)."""
        return False

    @abstractmethod
    def list_gmail_messages(
        self, access_token: str, *, query: str | None = None, max_results: int = 20
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_calendar_events(
        self, access_token: str, *, time_min: str, time_max: str, max_results: int = 50
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_drive_files(
        self, access_token: str, *, max_results: int = 20
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def download_drive_file(
        self, access_token: str, file_id: str, *, max_bytes: int
    ) -> tuple[str, str, bytes]: ...


# ---------------- 실제 Google ----------------


class GoogleWorkspaceProvider(WorkspaceProvider):
    name = "google"
    mode = "google"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        scopes: tuple[str, ...] = WORKSPACE_SCOPES,
        timeout_s: float = 15.0,
        opener: Any = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.scopes = scopes
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen

    @property
    def configured(self) -> bool:  # type: ignore[override]
        return bool(self.client_id.strip() and self.client_secret.strip())

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
        scopes: tuple[str, ...] | None = None,
    ) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes or self.scopes),
            "state": state,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
        }
        if code_challenge:
            params |= {"code_challenge": code_challenge, "code_challenge_method": "S256"}
        return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"

    def _json(self, req: urllib.request.Request) -> dict[str, Any]:
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise WorkspaceError(f"Google API 오류 ({e.code})", 502, "google_api_error") from e
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as e:
            raise WorkspaceError(
                "Google 서버에 연결하지 못했어요", 502, "google_unreachable"
            ) from e

    def _token_request(self, form: dict[str, str]) -> TokenBundle:
        req = urllib.request.Request(
            GOOGLE_TOKEN_URL,
            data=urllib.parse.urlencode(form).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        token = self._json(req)
        access = token.get("access_token")
        if not access:
            raise WorkspaceError("Google 액세스 토큰을 받지 못했어요", 502, "oauth_failed")
        from datetime import UTC, datetime, timedelta

        expires_in = token.get("expires_in")
        expires_at = (
            datetime.now(UTC) + timedelta(seconds=int(expires_in))
            if expires_in is not None
            else None
        )
        scope = token.get("scope") or " ".join(self.scopes)
        return TokenBundle(
            access_token=str(access),
            refresh_token=token.get("refresh_token"),
            token_type=str(token.get("token_type") or "Bearer"),
            scopes=[s for s in str(scope).split() if s],
            expires_at=expires_at,
            connected_at=datetime.now(UTC),
        )

    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> TokenBundle:
        if not code:
            raise WorkspaceError("인가 코드가 없어요", 400, "missing_code")
        if not self.configured:
            raise WorkspaceError("Google 연결 설정이 없어요", 503, "oauth_not_configured")
        form = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            form["code_verifier"] = code_verifier
        return self._token_request(form)

    def refresh(self, refresh_token: str) -> TokenBundle:
        bundle = self._token_request(
            {
                "refresh_token": refresh_token,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "refresh_token",
            }
        )
        bundle.refresh_token = bundle.refresh_token or refresh_token
        return bundle

    def revoke(self, token: str) -> bool:
        """Google token revoke endpoint. 성공(200)만 True, 오류는 False (로컬 키는 따로 지운다)."""
        if not token:
            return False
        req = urllib.request.Request(
            GOOGLE_REVOKE_URL,
            data=urllib.parse.urlencode({"token": token}).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                return getattr(resp, "status", 200) == 200
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError):
            return False

    def _get_json(self, url: str, access_token: str) -> dict[str, Any]:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
        return self._json(req)

    def list_gmail_messages(
        self, access_token: str, *, query: str | None = None, max_results: int = 20
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"maxResults": min(max(max_results, 1), 50)}
        if query:
            params["q"] = query
        listing = self._get_json(
            f"{GMAIL_API}/messages?{urllib.parse.urlencode(params)}", access_token
        )
        out: list[dict[str, Any]] = []
        for ref in listing.get("messages", [])[:max_results]:
            msg = self._get_json(f"{GMAIL_API}/messages/{ref['id']}?format=full", access_token)
            out.append(_parse_gmail_message(msg))
        return out

    def list_calendar_events(
        self, access_token: str, *, time_min: str, time_max: str, max_results: int = 50
    ) -> list[dict[str, Any]]:
        params = urllib.parse.urlencode(
            {
                "timeMin": time_min,
                "timeMax": time_max,
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": min(max(max_results, 1), 100),
            }
        )
        data = self._get_json(f"{CALENDAR_API}?{params}", access_token)
        out: list[dict[str, Any]] = []
        for item in data.get("items", []):
            start = item.get("start") or {}
            end = item.get("end") or {}
            all_day = "date" in start and "dateTime" not in start
            out.append(
                {
                    "event_id": str(item.get("id") or ""),
                    "title": str(item.get("summary") or "(제목 없음)"),
                    "start": str(start.get("dateTime") or start.get("date") or ""),
                    "end": str(end.get("dateTime") or end.get("date") or "") or None,
                    "all_day": all_day,
                    "description": item.get("description"),
                    "location": item.get("location"),
                }
            )
        return out

    def list_drive_files(self, access_token: str, *, max_results: int = 20) -> list[dict[str, Any]]:
        params = urllib.parse.urlencode(
            {
                "q": "trashed = false",
                "fields": "files(id,name,mimeType,modifiedTime,size)",
                "pageSize": min(max(max_results, 1), 100),
                "orderBy": "modifiedTime desc",
            }
        )
        data = self._get_json(f"{DRIVE_API}?{params}", access_token)
        out: list[dict[str, Any]] = []
        for f in data.get("files", []):
            size = f.get("size")
            out.append(
                {
                    "file_id": str(f.get("id") or ""),
                    "name": str(f.get("name") or ""),
                    "mime_type": str(f.get("mimeType") or "application/octet-stream"),
                    "modified_at": f.get("modifiedTime"),
                    "size_bytes": int(size) if size is not None else None,
                }
            )
        return out

    def download_drive_file(
        self, access_token: str, file_id: str, *, max_bytes: int
    ) -> tuple[str, str, bytes]:
        meta = self._get_json(
            f"{DRIVE_API}/{urllib.parse.quote(file_id)}?fields=name,mimeType,size", access_token
        )
        size = meta.get("size")
        if size is not None and int(size) > max_bytes:
            raise WorkspaceError("파일이 너무 커요", 413, "file_too_large")
        url = f"{DRIVE_API}/{urllib.parse.quote(file_id)}?alt=media"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
        try:
            with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
                data = resp.read(max_bytes + 1)
        except urllib.error.HTTPError as e:
            status = 404 if e.code == 404 else 502
            code = "file_not_found" if e.code == 404 else "google_api_error"
            raise WorkspaceError(f"Drive 파일을 받지 못했어요 ({e.code})", status, code) from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise WorkspaceError(
                "Google 서버에 연결하지 못했어요", 502, "google_unreachable"
            ) from e
        if len(data) > max_bytes:
            raise WorkspaceError("파일이 너무 커요", 413, "file_too_large")
        return (
            str(meta.get("name") or f"{file_id}.bin"),
            str(meta.get("mimeType") or "application/octet-stream"),
            data,
        )


def _b64url(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _parse_gmail_message(msg: dict[str, Any]) -> dict[str, Any]:
    payload = msg.get("payload") or {}
    headers = {
        str(h.get("name") or "").lower(): str(h.get("value") or "")
        for h in payload.get("headers") or []
    }
    body = _gmail_body(payload)
    received = None
    if headers.get("date"):
        try:
            parsed = email.utils.parsedate_to_datetime(headers["date"])
            received = parsed.isoformat() if parsed else None
        except (TypeError, ValueError):
            received = None
    return {
        "message_id": str(msg.get("id") or ""),
        "subject": headers.get("subject") or "(제목 없음)",
        "sender": headers.get("from") or "",
        "received_at": received,
        "body": body.strip(),
        # Google 수신 서버가 붙인 인증 결과. From 머리글은 누구나 쓸 수 있으므로
        # 공식 여부는 이 값(DKIM 정렬)으로만 판단한다
        "authentication_results": headers.get("authentication-results") or "",
    }


def _gmail_body(payload: dict[str, Any]) -> str:
    def walk(part: dict[str, Any]) -> list[tuple[str, str]]:
        mime = str(part.get("mimeType") or "")
        found: list[tuple[str, str]] = []
        data = (part.get("body") or {}).get("data")
        if data and mime in ("text/plain", "text/html", ""):
            try:
                found.append((mime or "text/plain", _b64url(data).decode("utf-8", errors="ignore")))
            except ValueError:
                pass
        for child in part.get("parts") or []:
            found.extend(walk(child))
        return found

    texts = walk(payload)
    plain = [t for mime, t in texts if mime == "text/plain"]
    if plain:
        return "\n".join(plain)
    html = [t for mime, t in texts if mime == "text/html"]
    if html:
        return re.sub(r"<[^>]+>", " ", "\n".join(html))
    return ""


# ---------------- stub (로컬·테스트) ----------------


def _stub_drive_documents() -> dict[str, dict[str, Any]]:
    contract = (
        b"%PDF-1.4\n"
        + (
            "업체명: A필라테스 연남점\n"
            "사업자등록번호: 123-45-67890\n"
            "상품명: 40회 이용권\n"
            "총 횟수: 40회\n"
            "총 결제 금액: 2,400,000원\n"
            "계약일: 2026-09-20\n"
            "결제 방식: 카드 할부\n"
            "결제 금액: 2,400,000원\n"
            "결제일: 2026-09-20\n"
            "할부 개월: 6개월\n"
            "납부 횟수: 2\n"
            "사용 횟수: 8\n"
        ).encode()
    )
    receipt = (
        b"\x89PNG\r\n\x1a\n"
        + (
            "업체명: C요가\n"
            "상품명: 10회 수강권\n"
            "총 횟수: 10회\n"
            "총 결제 금액: 500,000원\n"
            "계약일: 2026-12-01\n"
            "결제 방식: 계좌 이체\n"
            "결제 금액: 500,000원\n"
            "결제일: 2026-12-01\n"
            "사용 횟수: 1\n"
        ).encode()
    )
    return {
        "drv-contract-a": {
            "name": "A필라테스_회원권_계약서.pdf",
            "mime_type": "application/pdf",
            "data": contract,
        },
        "drv-receipt-c": {
            "name": "C요가_결제영수증.png",
            "mime_type": "image/png",
            "data": receipt,
        },
    }


class StubWorkspaceProvider(WorkspaceProvider):
    """로컬·테스트용 Google Workspace 대역. 로그인 리다이렉트·자료 모양이 실제와 같다."""

    name = "stub"
    mode = "stub"

    def __init__(self, *, subject: str = "stub-google") -> None:
        self.subject = subject

    def authorization_url(
        self,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
        scopes: tuple[str, ...] | None = None,
    ) -> str:
        query = urllib.parse.urlencode({"code": f"stub:{self.subject}", "state": state})
        sep = "&" if "?" in redirect_uri else "?"
        return f"{redirect_uri}{sep}{query}"

    def exchange_code(
        self, code: str, redirect_uri: str, code_verifier: str | None = None
    ) -> TokenBundle:
        if not code:
            raise WorkspaceError("인가 코드가 없어요", 400, "invalid_code")
        if "invalid" in code.lower():
            raise WorkspaceError("연결이 취소됐거나 거부됐어요", 400, "oauth_denied")
        if not code.startswith("stub"):
            raise WorkspaceError("인가 코드가 올바르지 않아요", 400, "invalid_code")
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        return TokenBundle(
            access_token="stub-google-access-token-0001",
            refresh_token="stub-google-refresh-token-0001",
            token_type="Bearer",
            scopes=list(WORKSPACE_SCOPES),
            expires_at=now + timedelta(hours=1),
            connected_at=now,
        )

    def revoke(self, token: str) -> bool:
        return bool(token)

    def refresh(self, refresh_token: str) -> TokenBundle:
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        return TokenBundle(
            access_token="stub-google-access-token-0002",
            refresh_token=refresh_token,
            token_type="Bearer",
            scopes=list(WORKSPACE_SCOPES),
            expires_at=now + timedelta(hours=1),
            connected_at=now,
        )

    def list_gmail_messages(
        self, access_token: str, *, query: str | None = None, max_results: int = 20
    ) -> list[dict[str, Any]]:
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        messages = [
            {
                "message_id": "gmail-stub-001",
                "subject": "[A필라테스 연남점] 운영 종료 안내",
                "sender": "A필라테스 연남점 <notice@a-pilates.example>",
                "authentication_results": (
                    "mx.google.com; dkim=pass header.i=@a-pilates.example; spf=pass"
                ),
                "received_at": (now - timedelta(days=1)).isoformat(),
                "body": (
                    "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
                ),
            },
            {
                "message_id": "gmail-stub-002",
                "subject": "[A필라테스] 12월 신규 회원 이벤트",
                "sender": "A필라테스 연남점 <notice@a-pilates.example>",
                "received_at": (now - timedelta(days=2)).isoformat(),
                "body": "연말 맞이 신규 회원 30% 할인 이벤트입니다. 쿠폰을 확인해 보세요.",
            },
            {
                "message_id": "gmail-stub-003",
                "subject": "[SMS] C요가 휴업 안내",
                "sender": "SMS전달 <sms-forwarder@example.local>",
                "received_at": (now - timedelta(hours=3)).isoformat(),
                "body": "[SMS] 안녕하세요 C요가입니다. 12월 20일부터 12월 27일까지 휴업합니다.",
            },
        ]
        if query:
            q = query.lower()
            messages = [
                m
                for m in messages
                if q in m["subject"].lower() or q in m["body"].lower() or q in m["sender"].lower()
            ]
        return messages[:max_results]

    def list_calendar_events(
        self, access_token: str, *, time_min: str, time_max: str, max_results: int = 50
    ) -> list[dict[str, Any]]:
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        start = datetime.fromisoformat(time_min)
        end = datetime.fromisoformat(time_max)
        candidates = [
            {
                "event_id": "cal-stub-001",
                "title": "[A필라테스 연남점] 운영 종료 안내 확인",
                "start": (now + timedelta(days=1)).replace(microsecond=0).isoformat(),
                "end": (now + timedelta(days=1, hours=1)).replace(microsecond=0).isoformat(),
                "all_day": False,
                "description": "운영 종료 공지 확인 후 남은 횟수·결제 내역 챙기기",
                "location": "A필라테스 연남점",
            },
            {
                "event_id": "cal-stub-002",
                "title": "카드 할부 3회차 결제 예정",
                "start": (now + timedelta(days=4)).replace(microsecond=0).isoformat(),
                "end": (now + timedelta(days=4, hours=1)).replace(microsecond=0).isoformat(),
                "all_day": False,
                "description": "가상카드 할부 6개월 중 3회차",
                "location": None,
            },
        ]
        out = []
        for item in candidates:
            moment = datetime.fromisoformat(item["start"])
            if start <= moment <= end:
                out.append(item)
        return out[:max_results]

    def list_drive_files(self, access_token: str, *, max_results: int = 20) -> list[dict[str, Any]]:
        docs = _stub_drive_documents()
        out = [
            {
                "file_id": fid,
                "name": doc["name"],
                "mime_type": doc["mime_type"],
                "modified_at": "2026-12-15T09:00:00+00:00",
                "size_bytes": len(doc["data"]),
            }
            for fid, doc in docs.items()
        ]
        return out[:max_results]

    def download_drive_file(
        self, access_token: str, file_id: str, *, max_bytes: int
    ) -> tuple[str, str, bytes]:
        doc = _stub_drive_documents().get(file_id)
        if doc is None:
            raise WorkspaceError("Drive 파일을 찾지 못했어요", 404, "file_not_found")
        if len(doc["data"]) > max_bytes:
            raise WorkspaceError("파일이 너무 커요", 413, "file_too_large")
        return doc["name"], doc["mime_type"], doc["data"]


def make_workspace_provider(settings: Any) -> WorkspaceProvider:
    mode = str(getattr(settings, "auth_provider", "auto") or "auto").lower()
    cid = getattr(settings, "google_oauth_client_id", "") or ""
    secret = getattr(settings, "google_oauth_client_secret", "") or ""
    if mode == "stub":
        return StubWorkspaceProvider()
    if mode == "google" or (mode == "auto" and cid and secret):
        return GoogleWorkspaceProvider(cid, secret)
    return StubWorkspaceProvider()
