"""공개 데이터 연동 서비스 (G02).

- 국세청 사업자등록 상태조회: POST https://api.odcloud.kr/api/nts-businessman/v1/status
  body {"b_no": ["0000000000"]}, query serviceKey·returnType=JSON
- 한국소비자원 소비자 피해구제 정보: 공공데이터포털 odcloud Open API (활용신청 후 받은 URL 전체를
  CONSUMER_AGENCY_API_URL 에 넣는다). GET ...?serviceKey=&page=&perPage=&returnType=JSON
- 카카오 로컬 키워드 장소 검색: GET https://dapi.kakao.com/v2/local/search/keyword.json
  header Authorization: KakaoAK {REST_API_KEY}, query query·size·page·x·y·radius·category_group_code
  카카오 운영정책상 검색 결과는 실시간 호출로만 쓴다. 캐시하거나 이용권에 저장하지 않는다.

키가 없으면 409 connection_pending. 가짜 응답으로 연결 완료를 만들지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

from app.approval.store import new_id
from app.bizstatus.lookup import NTS_URL, normalize, parse_nts

from .cache import CACHE, LIMITER

AUDIT_KIND = "public_data_audit"
MAX_AUDIT = 200
MAX_BODY_BYTES = 512 * 1024
# 카카오 로컬은 실시간 호출만 허용된다 (임시 저장도 금지). 설정으로도 못 켜게 0으로 고정한다.
# https://devtalk.kakao.com/t/api/150800 · https://devtalk.kakao.com/t/api-20/151271
KAKAO_CACHE_TTL_S = 0
SOURCE_IDS = ("nts", "consumer_agency", "kakao_local")

SOURCE_META: dict[str, dict[str, Any]] = {
    "nts": {
        "source_name": "국세청 사업자등록 상태조회",
        "provider": "공공데이터포털(odcloud) · 국세청",
        "docs_url": "https://www.data.go.kr/data/15081808/openapi.do",
        "attribution": "국세청 사업자등록 상태조회 (공공데이터포털)",
        "license": "공공데이터포털 이용허락범위",
        "required_env": ["NTS_SERVICE_KEY"],
    },
    "consumer_agency": {
        "source_name": "한국소비자원 소비자 피해구제 정보",
        "provider": "공공데이터포털(odcloud) · 한국소비자원",
        "docs_url": "https://www.data.go.kr/data/3040720/fileData.do",
        "attribution": "한국소비자원 소비자 피해구제 정보 (공공데이터포털)",
        "license": "이용허락범위 제한 없음 (공공데이터포털)",
        "required_env": ["CONSUMER_AGENCY_API_URL", "CONSUMER_AGENCY_KEY(또는 NTS_SERVICE_KEY)"],
    },
    "kakao_local": {
        "source_name": "카카오 로컬 키워드 장소 검색",
        "provider": "Kakao Developers · Kakao Local API",
        "docs_url": "https://developers.kakao.com/docs/ko/local/dev-guide",
        "attribution": "카카오맵 장소 검색 결과",
        "license": "Kakao Developers API 이용약관",
        "required_env": ["KAKAO_REST_API_KEY"],
    },
}


class PublicDataError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """공개 API 호출 시 리디렉트를 따라가지 않는다 (키가 다른 호스트로 넘어가지 않게)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _default_open(req: urllib.request.Request, timeout: float):
    return _OPENER.open(req, timeout=timeout)


# 테스트에서 바꿔 끼운다 (네트워크 없음)
_open = _default_open


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _key_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _audit(
    store,
    source: str,
    action: str,
    *,
    ok: bool,
    code: str | None = None,
    cached: bool = False,
    query: str = "",
    elapsed_ms: int = 0,
) -> None:
    if store is None:
        return
    audit_id = new_id("pda")
    body = {
        "audit_id": audit_id,
        "source": source,
        "action": action,
        "ok": bool(ok),
        "code": code,
        "cached": bool(cached),
        "query_sha256": _key_hash(query)[:16] if query else None,
        "elapsed_ms": int(elapsed_ms),
        "at": _now_iso(),
    }
    with store.lock:
        store.put_doc(AUDIT_KIND, audit_id, body)
        rows = store.list_docs(AUDIT_KIND)
        if len(rows) > MAX_AUDIT:
            ordered = sorted(rows, key=lambda r: str(r[2].get("at", "")))
            for doc_id, _v, _b in ordered[: len(rows) - MAX_AUDIT]:
                store.delete_doc(AUDIT_KIND, doc_id)


def list_audit(store, limit: int = 50) -> list[dict[str, Any]]:
    with store.lock:
        rows = store.list_docs(AUDIT_KIND)
    items = [dict(body) for _d, _v, body in rows]
    return sorted(items, key=lambda b: str(b.get("at", "")), reverse=True)[:limit]


def _consumer_key(settings: Any) -> str:
    return (
        str(getattr(settings, "consumer_agency_key", "") or "").strip()
        or str(getattr(settings, "nts_service_key", "") or "").strip()
    )


def _source_entry(
    source: str,
    *,
    configured: bool,
    missing: list[str],
    ttl_s: int,
    limit: int,
    note: str,
    settings: Any,
) -> dict[str, Any]:
    meta = SOURCE_META[source]
    return {
        "source": source,
        **{k: meta[k] for k in ("source_name", "provider", "docs_url", "attribution", "license")},
        "configured": configured,
        "status": "connected" if configured else "connection_pending",
        "mode": "live" if configured else "connection_pending",
        "required_env": list(meta["required_env"]),
        "missing_env": missing,
        "cache_ttl_s": ttl_s,
        "rate_limit_per_min": limit,
        "timeout_s": float(getattr(settings, "public_data_timeout_s", 8.0)),
        "note": note,
    }


def get_status(settings: Any) -> dict[str, Any]:
    """소스별 연결 상태. 키가 없는 소스는 connection_pending (가짜 완료 금지)."""
    nts_key = str(getattr(settings, "nts_service_key", "") or "").strip()
    ca_url = str(getattr(settings, "consumer_agency_api_url", "") or "").strip()
    ca_key = _consumer_key(settings)
    kakao_key = str(getattr(settings, "kakao_rest_api_key", "") or "").strip()
    limit = int(getattr(settings, "public_data_rate_limit_per_min", 30))
    ttl = int(getattr(settings, "public_data_cache_ttl_s", 300))
    ca_ttl = int(getattr(settings, "public_data_consumer_cache_ttl_s", 21600))

    ca_missing = []
    if not ca_url:
        ca_missing.append("CONSUMER_AGENCY_API_URL")
    if not ca_key:
        ca_missing.append("CONSUMER_AGENCY_KEY(또는 NTS_SERVICE_KEY)")

    sources = [
        _source_entry(
            "nts",
            configured=bool(nts_key),
            missing=[] if nts_key else ["NTS_SERVICE_KEY"],
            ttl_s=ttl,
            limit=limit,
            settings=settings,
            note=(
                "국세청 실제 조회"
                if nts_key
                else "연결 대기: NTS_SERVICE_KEY 없음 (로컬 데모 가짜 명부는 실제 조회가 아님)"
            ),
        ),
        _source_entry(
            "consumer_agency",
            configured=bool(ca_url and ca_key),
            missing=ca_missing,
            ttl_s=ca_ttl,
            limit=limit,
            settings=settings,
            note=(
                "공공데이터포털 활용신청 후 받은 odcloud URL로 조회"
                if ca_url and ca_key
                else "연결 대기: 활용신청 후 CONSUMER_AGENCY_API_URL과 포털 키를 넣어 주세요"
            ),
        ),
        _source_entry(
            "kakao_local",
            configured=bool(kakao_key),
            missing=[] if kakao_key else ["KAKAO_REST_API_KEY"],
            ttl_s=KAKAO_CACHE_TTL_S,
            limit=limit,
            settings=settings,
            note=(
                "카카오 로컬 키워드 검색"
                if kakao_key
                else "연결 대기: KAKAO_REST_API_KEY(카카오 REST API 키)가 없어요"
            ),
        ),
    ]
    return {
        "sources": sources,
        "connected": [s["source"] for s in sources if s["configured"]],
        "connection_pending": [s["source"] for s in sources if not s["configured"]],
        # 권한 확보 전까지 실제 연동을 하지 않는 외부 서비스 (가짜 응답도 만들지 않는다)
        "external_pending": [
            {"name": name, "status": "external_pending", "reason": "권한 확보 전 외부 대기"}
            for name in ("바디코디", "스튜디오메이트", "네이버 예약", "오픈뱅킹", "마이데이터")
        ],
        "cache": CACHE.stats(),
        "checked_at": _now_iso(),
        "policy": "키가 없는 소스는 가짜 응답으로 완료 처리하지 않습니다",
    }


def _http_error(e: urllib.error.HTTPError) -> PublicDataError:
    status = int(e.code)
    if status in (401, 403):
        return PublicDataError(
            502,
            "upstream_auth_failed",
            "공공 API 키 승인·권한을 확인해 주세요 (키 값은 기록하지 않아요)",
            upstream_status=status,
        )
    if status == 429:
        retry = None
        try:
            retry = e.headers.get("Retry-After") if e.headers else None
        except Exception:  # noqa: BLE001
            retry = None
        return PublicDataError(
            429,
            "upstream_rate_limited",
            "공개 API 호출 한도에 걸렸어요. 잠시 뒤 다시 시도해 주세요",
            upstream_status=status,
            retry_after_s=retry,
        )
    if status == 400:
        return PublicDataError(
            422, "upstream_rejected", "공개 API가 요청을 거절했어요", upstream_status=status
        )
    if status == 404:
        return PublicDataError(
            502, "upstream_not_found", "공개 API 주소를 찾지 못했어요", upstream_status=status
        )
    return PublicDataError(
        502, "upstream_error", f"공개 API 오류 ({status})", upstream_status=status
    )


def _kakao_http_error(e: urllib.error.HTTPError) -> PublicDataError:
    """카카오는 무료 사용량을 다 쓰면 429가 아니라 400 + code -10을 준다."""
    status = int(e.code)
    if status == 400:
        try:
            body = json.loads(e.read(MAX_BODY_BYTES).decode("utf-8"))
        except Exception:  # noqa: BLE001 — 오류 본문은 참고용이라 못 읽어도 원래 오류로 처리한다
            body = None
        if isinstance(body, dict) and body.get("code") == -10:
            return PublicDataError(
                429,
                "upstream_rate_limited",
                "카카오 로컬 사용량을 다 썼어요. 앱 관리 페이지의 쿼터를 확인해 주세요",
                upstream_status=status,
            )
    if status == 403:
        return PublicDataError(
            502,
            "upstream_auth_failed",
            "카카오 앱의 [카카오맵] > [사용 설정]이 켜져 있는지 확인해 주세요",
            upstream_status=status,
        )
    return _http_error(e)


def _read_json(resp: Any) -> Any:
    with resp:
        raw = resp.read(MAX_BODY_BYTES + 1)
    if len(raw) > MAX_BODY_BYTES:
        raise PublicDataError(502, "response_too_large", "공개 API 응답이 너무 커요")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PublicDataError(502, "bad_response", "공개 API 응답을 읽지 못했어요") from e


def _open_json(
    req: urllib.request.Request, *, timeout_s: float, opener: Any, http_error: Any = _http_error
) -> Any:
    try:
        resp = (opener or _open)(req, timeout_s)
    except urllib.error.HTTPError as e:
        raise http_error(e) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise PublicDataError(502, "upstream_unreachable", "공개 API에 연결하지 못했어요") from e
    return _read_json(resp)


def _provenance(
    source: str, *, endpoint: str, cached: bool, retrieved_at: str | None = None
) -> dict[str, Any]:
    meta = SOURCE_META[source]
    return {
        "source": source,
        "source_name": meta["source_name"],
        "provider": meta["provider"],
        "endpoint": endpoint,  # 키가 붙지 않은 주소
        "retrieved_at": retrieved_at or _now_iso(),
        "cached": bool(cached),
        "attribution": meta["attribution"],
        "license": meta["license"],
        "docs_url": meta["docs_url"],
    }


def _strip_query(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _rate_limit(source: str, settings: Any) -> None:
    limit = int(getattr(settings, "public_data_rate_limit_per_min", 30))
    allowed, retry_after = LIMITER.allow(source, limit)
    if not allowed:
        raise PublicDataError(
            429,
            "rate_limited",
            "공개 데이터 호출 한도를 넘었어요. 잠시 뒤 다시 시도해 주세요",
            retry_after_s=retry_after,
        )


def _cached(
    store,
    settings: Any,
    source: str,
    action: str,
    cache_key: str,
    ttl_s: int,
    query: str,
    fetch,
) -> dict[str, Any]:
    hit = CACHE.get(cache_key)
    if isinstance(hit, dict):
        value = json.loads(json.dumps(hit, ensure_ascii=False))
        value["provenance"] = {**value["provenance"], "cached": True}
        _audit(store, source, action, ok=True, cached=True, query=query)
        return value
    started = time.monotonic()
    try:
        _rate_limit(source, settings)
        value = fetch()
    except PublicDataError as e:
        _audit(
            store,
            source,
            action,
            ok=False,
            code=e.code,
            query=query,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )
        raise
    CACHE.set(cache_key, value, ttl_s)
    _audit(
        store,
        source,
        action,
        ok=True,
        query=query,
        elapsed_ms=int((time.monotonic() - started) * 1000),
    )
    return value


# ── 한국소비자원 소비자 피해구제 정보 ────────────────────────────────────


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        val = row.get(key)
        if val not in (None, ""):
            return str(val)
    return None


def _normalize_consumer_row(row: dict[str, Any]) -> dict[str, Any]:
    """odcloud 행 → 화면·요약에 쓰는 정규화 항목. 원문 키 일부는 raw에 남긴다 (출처 보존)."""
    return {
        "receipt_date": _pick(row, ("접수일", "접수일자", "조정신청일")),
        "region": _pick(row, ("지역",)),
        "item": _pick(row, ("물품소분류", "물품명", "중분류품목", "소분류품목")),
        "claim_reason": _pick(row, ("청구이유", "신청이유")),
        "result": _pick(row, ("처리결과", "조정결과", "처리구분")),
        "sales_type": _pick(row, ("판매유형", "판매방법")),
        "raw": {str(k): str(v)[:200] for k, v in list(row.items())[:20]},
    }


def consumer_disputes(
    store,
    settings: Any,
    *,
    query: str = "",
    page: int = 1,
    per_page: int = 10,
    opener: Any = None,
) -> dict[str, Any]:
    api_url = str(getattr(settings, "consumer_agency_api_url", "") or "").strip()
    key = _consumer_key(settings)
    missing = []
    if not api_url:
        missing.append("CONSUMER_AGENCY_API_URL")
    if not key:
        missing.append("CONSUMER_AGENCY_KEY(또는 NTS_SERVICE_KEY)")
    if missing:
        raise PublicDataError(
            409,
            "connection_pending",
            "한국소비자원 데이터가 연결 대기 중이에요. 활용신청 후 URL·키를 넣어 주세요",
            source="consumer_agency",
            missing_env=missing,
        )
    q = (query or "").strip()
    if len(q) > 80:
        raise PublicDataError(422, "invalid_query", "검색어는 80자까지예요")
    page = max(1, min(int(page), 100))
    per_page = max(1, min(int(per_page), 50))
    timeout_s = float(getattr(settings, "public_data_timeout_s", 8.0))
    ttl_s = int(getattr(settings, "public_data_consumer_cache_ttl_s", 21600))
    cache_key = f"ca|{_key_hash(api_url)}|{page}|{per_page}|{q.lower()}"

    def fetch() -> dict[str, Any]:
        params = {
            "serviceKey": key,
            "page": str(page),
            "perPage": str(per_page),
            "returnType": "JSON",
        }
        url = f"{api_url}{'&' if '?' in api_url else '?'}{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        body = _open_json(req, timeout_s=timeout_s, opener=opener)
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise PublicDataError(
                502, "bad_response", "한국소비자원 API 응답 모양이 올바르지 않아요"
            )
        rows = [_normalize_consumer_row(r) for r in body["data"] if isinstance(r, dict)]
        if q:
            needle = q.lower()
            rows = [r for r in rows if any(needle in str(v).lower() for v in r["raw"].values())]
        try:
            total = int(body.get("totalCount"))
        except (TypeError, ValueError):
            total = None
        return {
            "source": "consumer_agency",
            "query": q,
            "items": rows[:per_page],
            "returned": len(rows[:per_page]),
            "total_count": total,
            "page": page,
            "per_page": per_page,
            "query_filtered_client_side": bool(q),
            "provenance": _provenance(
                "consumer_agency", endpoint=_strip_query(api_url), cached=False
            ),
        }

    return _cached(store, settings, "consumer_agency", "disputes", cache_key, ttl_s, q, fetch)


# ── 카카오 로컬 키워드 장소 검색 ────────────────────────────────────────


def _normalize_kakao_doc(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "place_id": str(doc.get("id") or ""),
        "name": str(doc.get("place_name") or ""),
        "category": str(doc.get("category_name") or ""),
        "category_group_code": str(doc.get("category_group_code") or ""),
        "phone": str(doc.get("phone") or ""),
        "address": str(doc.get("address_name") or ""),
        "road_address": str(doc.get("road_address_name") or ""),
        "place_url": str(doc.get("place_url") or ""),
        "x": str(doc.get("x") or ""),
        "y": str(doc.get("y") or ""),
        "distance": str(doc.get("distance")) if doc.get("distance") not in (None, "") else None,
    }


def kakao_local_search(
    store,
    settings: Any,
    *,
    query: str,
    size: int = 5,
    page: int = 1,
    x: str | None = None,
    y: str | None = None,
    radius: int | None = None,
    category_group_code: str | None = None,
    opener: Any = None,
) -> dict[str, Any]:
    key = str(getattr(settings, "kakao_rest_api_key", "") or "").strip()
    if not key:
        raise PublicDataError(
            409,
            "connection_pending",
            "카카오 로컬 API가 연결 대기 중이에요. KAKAO_REST_API_KEY를 넣어 주세요",
            source="kakao_local",
            missing_env=["KAKAO_REST_API_KEY"],
        )
    q = (query or "").strip()
    if not q or len(q) > 50:
        raise PublicDataError(422, "invalid_query", "검색어는 1~50자여야 해요")
    size = max(1, min(int(size), 15))
    page = max(1, min(int(page), 45))
    base_url = str(
        getattr(settings, "kakao_local_search_url", "")
        or "https://dapi.kakao.com/v2/local/search/keyword.json"
    ).strip()
    params: dict[str, str] = {"query": q, "size": str(size), "page": str(page)}
    if category_group_code:
        if not (2 <= len(category_group_code) <= 4 and category_group_code.isalnum()):
            raise PublicDataError(422, "invalid_query", "category_group_code가 올바르지 않아요")
        params["category_group_code"] = category_group_code
    if x is not None or y is not None:
        if not x or not y:
            raise PublicDataError(422, "invalid_query", "x·y 좌표는 함께 줘야 해요")
        try:
            float(x), float(y)
        except ValueError as e:
            raise PublicDataError(422, "invalid_query", "좌표가 숫자가 아니에요") from e
        params["x"], params["y"] = str(x), str(y)
        if radius is not None:
            radius = int(radius)
            if not (0 <= radius <= 20000):
                raise PublicDataError(422, "invalid_query", "반경은 0~20000m여야 해요")
            params["radius"] = str(radius)
    timeout_s = float(getattr(settings, "public_data_timeout_s", 8.0))
    cache_key = "kakao|" + _key_hash(json.dumps(params, ensure_ascii=False, sort_keys=True))

    def fetch() -> dict[str, Any]:
        url = f"{base_url}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"KakaoAK {key}", "Accept": "application/json"},
            method="GET",
        )
        body = _open_json(req, timeout_s=timeout_s, opener=opener, http_error=_kakao_http_error)
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("documents"), list)
            or not isinstance(body.get("meta"), dict)
        ):
            raise PublicDataError(502, "bad_response", "카카오 로컬 응답 모양이 올바르지 않아요")
        meta = body["meta"]
        docs = [d for d in body["documents"] if isinstance(d, dict)]
        return {
            "source": "kakao_local",
            "query": q,
            "items": [_normalize_kakao_doc(d) for d in docs],
            "total_count": meta.get("total_count"),
            "pageable_count": meta.get("pageable_count"),
            "is_end": meta.get("is_end"),
            "page": page,
            "size": size,
            "provenance": _provenance("kakao_local", endpoint=base_url, cached=False),
        }

    return _cached(store, settings, "kakao_local", "search", cache_key, KAKAO_CACHE_TTL_S, q, fetch)


# ── 국세청 사업자등록 상태조회 ──────────────────────────────────────────


def lookup_nts_status(
    store, settings: Any, biz_reg_no: str, *, opener: Any = None
) -> dict[str, Any]:
    key = str(getattr(settings, "nts_service_key", "") or "").strip()
    if not key:
        raise PublicDataError(
            409,
            "connection_pending",
            "국세청 사업자등록 상태조회 API가 연결 대기 중이에요. NTS_SERVICE_KEY를 넣어 주세요",
            source="nts",
            missing_env=["NTS_SERVICE_KEY"],
        )
    try:
        no = normalize(biz_reg_no)
    except ValueError as e:
        raise PublicDataError(422, "invalid_biz_reg_no", "사업자번호는 숫자 10자리예요") from e
    timeout_s = float(getattr(settings, "public_data_timeout_s", 8.0))
    ttl_s = int(getattr(settings, "public_data_cache_ttl_s", 300))
    cache_key = f"nts|{no}"

    def fetch() -> dict[str, Any]:
        query = urllib.parse.urlencode({"serviceKey": key, "returnType": "JSON"})
        req = urllib.request.Request(
            f"{NTS_URL}?{query}",
            data=json.dumps({"b_no": [no]}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        body = _open_json(req, timeout_s=timeout_s, opener=opener)
        if not isinstance(body, dict):
            raise PublicDataError(502, "bad_response", "국세청 API 응답 모양이 올바르지 않아요")
        try:
            lookup = parse_nts(no, body)
        except (ValueError, TypeError) as e:
            raise PublicDataError(502, "bad_response", "국세청 API 응답을 해석하지 못했어요") from e
        return {
            "source": "nts",
            "biz_reg_no": no,
            "lookup": lookup.model_dump(mode="json"),
            "provenance": _provenance("nts", endpoint=NTS_URL, cached=False),
        }

    return _cached(store, settings, "nts", "lookup", cache_key, ttl_s, no, fetch)


def reset_runtime_state() -> None:
    """테스트용: 공용 캐시·호출 제한 초기화."""
    CACHE.clear()
    LIMITER.clear()
