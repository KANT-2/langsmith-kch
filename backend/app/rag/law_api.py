"""국가법령정보 공동활용 Open API(DRF) 연결 — 법령·조문·시행일·판례·법령해석례.

- 인증: `LAW_API_OC` (국가법령정보센터 Open API 신청 시 받은 OC 값). 없으면 호출하지 않는다
- 응답: JSON(`type=JSON`). 조문 원문은 API 본문 그대로(의역 없음)
- 모든 결과는 아래 '법령 근거 계약'으로 정규화하고, 법적 성격(source_kind)을 구분한다
- 시행일 확인: 적용 기준일(as_of)에 시행 중이 아니면 verification="not_in_force_at_as_of"
- API 오류·미승인·호출 제한·네트워크 장애 →
  기존 검증 코퍼스(data/sources)로 대체하고
  verification="corpus_fallback"으로 표시.
  코퍼스에도 없으면 "unavailable"(근거 없음 → 요청서 차단 쪽)
- API·코퍼스 텍스트는 신뢰할 수 없는 외부 입력: 지시문으로 실행하지 않고 인용 원문으로만 쓴다
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

BASE = "https://www.law.go.kr/DRF"
TIMEOUT_S = 8.0

# 떼돈 범위에서 먼저 쓰는 법령 (선결제·환불·이용권·할부·약관·차용·이자)
PRIORITY_LAWS = (
    "소비자기본법",
    "방문판매 등에 관한 법률",
    "할부거래에 관한 법률",
    "약관의 규제에 관한 법률",
    "체육시설의 설치ㆍ이용에 관한 법률",
    "민법",
    "이자제한법",
)
LOCAL_SOURCE_IDS = {  # 법령명 → 기존 검증 코퍼스 파일
    "방문판매 등에 관한 법률": "door_to_door_act",
    "할부거래에 관한 법률": "installment_act",
    "할부거래에 관한 법률 시행령": "installment_decree",
    "민법": "civil_code",
    "이자제한법": "interest_limit_act",
    "이자제한법 제2조제1항의 최고이자율에 관한 규정": "interest_limit_rate_decree",
}
SOURCE_KINDS = (
    "law",
    "decree",
    "rule",
    "admin_rule",
    "precedent",
    "interpretation",
    "dispute_standard",
)


@dataclass
class LawEvidence:
    """법령 근거 계약 (지시서 04-1)."""

    law_name: str
    law_id: str | None
    article_no: str | None
    text: str
    effective_date: str | None
    amendment: str | None
    url: str | None
    retrieved_at: str
    applied_as_of: str
    source_kind: str
    verification: str  # api_verified · not_in_force_at_as_of · corpus_fallback · unavailable
    origin: str  # "law_api" | "corpus"
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


class LawApiError(RuntimeError):
    def __init__(self, code: str, status: int | None = None) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _ymd(v: Any) -> str | None:
    s = re.sub(r"\D", "", str(v or ""))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else None


def _kind_of(law_name: str, kind_label: str = "") -> str:
    label = kind_label or ""
    if "시행령" in law_name or label == "대통령령":
        return "decree"
    if "시행규칙" in law_name or label.endswith("령") and "부" in label:
        return "rule"
    return "law"


class LawApiClient:
    def __init__(self, oc: str, *, transport: httpx.BaseTransport | None = None) -> None:
        if not oc:
            raise LawApiError("law_api_not_configured")
        self.oc = oc
        self._client = httpx.Client(
            base_url=BASE, timeout=TIMEOUT_S, transport=transport, follow_redirects=False
        )

    def _get(self, path: str, **params: Any) -> dict:
        try:
            r = self._client.get(path, params={"OC": self.oc, "type": "JSON", **params})
        except httpx.HTTPError as e:
            raise LawApiError("network", None) from e
        if r.status_code == 429:
            raise LawApiError("rate_limited", 429)
        if r.status_code in (401, 403):
            raise LawApiError("not_authorized", r.status_code)
        if r.status_code >= 500:
            raise LawApiError("server_error", r.status_code)
        if r.status_code != 200:
            raise LawApiError("bad_status", r.status_code)
        try:
            body = r.json()
        except (json.JSONDecodeError, ValueError) as e:
            # 미승인 OC는 JSON 대신 안내 HTML을 돌려준다
            raise LawApiError("not_authorized_or_html", r.status_code) from e
        return body

    # ── 법령 ───────────────────────────────────────────────────────────
    def search_laws(self, query: str, *, display: int = 5) -> list[dict]:
        body = self._get("/lawSearch.do", target="law", query=query, display=display)
        rows = (body.get("LawSearch") or {}).get("law") or []
        rows = [rows] if isinstance(rows, dict) else rows
        return [
            {
                "law_name": r.get("법령명한글"),
                "law_id": r.get("법령ID"),
                "mst": r.get("법령일련번호"),
                "effective_date": _ymd(r.get("시행일자")),
                "promulgated": _ymd(r.get("공포일자")),
                "kind_label": r.get("법령구분명"),
                "url": f"https://www.law.go.kr{r['법령상세링크']}"
                if r.get("법령상세링크")
                else None,
            }
            for r in rows
        ]

    def versions(self, law_name: str, *, display: int = 50) -> list[dict]:
        """시행일 기준 법령 목록(target=eflaw): 연혁·현행·예정 판본과 각 시행일."""
        body = self._get(
            "/lawSearch.do", target="eflaw", query=law_name, display=display, nw="1,2,3"
        )
        rows = (body.get("LawSearch") or {}).get("law") or []
        rows = [rows] if isinstance(rows, dict) else rows
        return [
            {
                "law_name": r.get("법령명한글"),
                "mst": r.get("법령일련번호"),
                "effective_date": _ymd(r.get("시행일자")),
                "status": r.get("현행연혁코드") or r.get("현행연혁구분"),
                "kind_label": r.get("법령구분명"),
            }
            for r in rows
            if r.get("법령명한글") == law_name
        ]

    def articles(
        self,
        mst: str,
        *,
        as_of: date,
        law_name: str,
        kind_label: str = "",
        effective_ymd: str | None = None,
    ) -> list[LawEvidence]:
        if effective_ymd:  # 특정 시행일 판본
            body = self._get("/lawService.do", target="eflaw", MST=mst, efYd=effective_ymd)
        else:
            body = self._get("/lawService.do", target="law", MST=mst)
        law = body.get("법령") or {}
        basic = law.get("기본정보") or {}
        eff = _ymd(basic.get("시행일자"))
        amend = basic.get("제개정구분") or basic.get("제개정구분명")
        units = ((law.get("조문") or {}).get("조문단위")) or []
        units = [units] if isinstance(units, dict) else units
        repealed = "폐지" in str(amend or "")
        out = []
        for u in units:
            if u.get("조문여부") not in (None, "조문"):
                continue  # 장·절 제목
            no = str(u.get("조문번호") or "")
            branch = u.get("조문가지번호")
            article = f"제{no}조" + (f"의{branch}" if branch else "")
            text = (u.get("조문내용") or "").strip()
            paras = u.get("항") or []
            paras = [paras] if isinstance(paras, dict) else paras
            for p in paras:
                if isinstance(p, dict) and p.get("항내용"):
                    text += "\n" + str(p["항내용"]).strip()
            art_eff = _ymd(u.get("조문시행일자")) or eff
            if repealed:
                status = "repealed"
            elif art_eff is None:
                status = "effective_date_unknown"  # 시행일을 모르면 유효하다고 보지 않음
            elif art_eff > as_of.isoformat():
                status = "not_in_force_at_as_of"
            else:
                status = "api_verified"
            out.append(
                LawEvidence(
                    law_name=law_name,
                    law_id=basic.get("법령ID"),
                    article_no=article,
                    text=text,
                    effective_date=art_eff,
                    amendment=amend,
                    url=f"https://www.law.go.kr/법령/{law_name}/{article}",
                    retrieved_at=_now(),
                    applied_as_of=as_of.isoformat(),
                    source_kind=_kind_of(law_name, kind_label),
                    verification=status,
                    origin="law_api",
                )
            )
        return out

    # ── 판례·법령해석례 (법적 성격을 구분해 둔다) ───────────────────────
    def search_precedents(self, query: str, *, display: int = 5) -> list[dict]:
        body = self._get("/lawSearch.do", target="prec", query=query, display=display)
        rows = (body.get("PrecSearch") or {}).get("prec") or []
        rows = [rows] if isinstance(rows, dict) else rows
        return [
            {
                "id": r.get("판례일련번호"),
                "case_name": r.get("사건명"),
                "case_no": r.get("사건번호"),
                "court": r.get("법원명"),
                "decided": _ymd(r.get("선고일자")),
                "source_kind": "precedent",
            }
            for r in rows
        ]

    def search_interpretations(self, query: str, *, display: int = 5) -> list[dict]:
        body = self._get("/lawSearch.do", target="expc", query=query, display=display)
        rows = (body.get("Expc") or {}).get("expc") or []
        rows = [rows] if isinstance(rows, dict) else rows
        return [
            {
                "id": r.get("법령해석례일련번호"),
                "title": r.get("안건명"),
                "agency": r.get("해석기관명"),
                "date": _ymd(r.get("해석일자")),
                "source_kind": "interpretation",
            }
            for r in rows
        ]


# ── 코퍼스 대체 ─────────────────────────────────────────────────────────


def _corpus_dir() -> Path:
    from app.verify.citations import default_sources_dir

    return Path(default_sources_dir())


def _norm_article(text: str) -> str:
    """'제16조 제1항' → '제16조', '제5조의2' → '제5조의2' (항·호는 떼고 조 단위로 비교)."""
    m = re.match(r"제?\s*(\d+)\s*조(?:\s*의\s*(\d+))?", re.sub(r"\s", "", text or ""))
    if not m:
        return ""
    return f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")


def _same_article(candidate: str, wanted: str) -> bool:
    """정확히 같은 조만 (제1조가 제16조·제1조의2에 맞지 않게)."""
    a, b = _norm_article(candidate), _norm_article(wanted)
    return bool(a) and a == b


def _in_force(start: str | None, end: str | None, as_of: date) -> bool:
    day = as_of.isoformat()
    return (start is None or start <= day) and (end is None or end > day)


def corpus_article(law_name: str, article_no: str, *, as_of: date) -> LawEvidence | None:
    sid = LOCAL_SOURCE_IDS.get(law_name)
    if sid is None:
        return None
    path = _corpus_dir() / "laws" / f"{sid}.json"
    if not path.exists():
        return None
    src = json.loads(path.read_text(encoding="utf-8"))
    if not _in_force(src.get("effective_from"), src.get("effective_until"), as_of) or src.get(
        "repealed"
    ):
        return None  # 기준일에 유효하지 않은 사본은 근거로 쓰지 않는다
    for a in src.get("articles", []):
        if _same_article(a.get("article", ""), article_no):
            eff = src.get("effective_from")
            return LawEvidence(
                law_name=src.get("title", law_name),
                law_id=sid,
                article_no=a.get("article"),
                text=a.get("text", ""),
                effective_date=eff,
                amendment=src.get("version"),
                url=src.get("url"),
                retrieved_at=src.get("retrieved_at") or "",
                applied_as_of=as_of.isoformat(),
                source_kind=src.get("kind", "law"),
                verification="corpus_fallback",
                origin="corpus",
                extra={"article_id": a.get("article_id")},
            )
    return None


def fetch_article(
    law_name: str, article_no: str, *, as_of: date, oc: str | None, transport=None
) -> dict:
    """조문 하나. 법령 API가 되면 API 원문, 안 되면 코퍼스 대체(표시), 둘 다 없으면 unavailable."""
    reason = None
    if oc:
        try:
            client = LawApiClient(oc, transport=transport)
            found = [r for r in client.search_laws(law_name) if r.get("law_name") == law_name]
            if not found:
                reason = "law_not_found"
            else:
                head = found[0]
                target = {"mst": head["mst"], "ymd": None, "kind": head.get("kind_label") or ""}
                if head.get("effective_date") and head["effective_date"] > as_of.isoformat():
                    # 현행 목록이 기준일 뒤 시행 판본을 돌려줌 → 기준일에 유효한 판본을 다시 찾는다
                    valid = [
                        v
                        for v in client.versions(law_name)
                        if v["effective_date"] and v["effective_date"] <= as_of.isoformat()
                    ]
                    if valid:
                        best = max(valid, key=lambda v: v["effective_date"])
                        target = {
                            "mst": best["mst"],
                            "ymd": best["effective_date"].replace("-", ""),
                            "kind": best.get("kind_label") or target["kind"],
                        }
                    else:
                        target = None
                        reason = "no_version_in_force_at_as_of"
                if target is not None:
                    arts = client.articles(
                        target["mst"],
                        as_of=as_of,
                        law_name=law_name,
                        kind_label=target["kind"],
                        effective_ymd=target["ymd"],
                    )
                    hit = next(
                        (a for a in arts if _same_article(a.article_no or "", article_no)), None
                    )
                    if (
                        hit is not None
                        and hit.verification in ("not_in_force_at_as_of", "effective_date_unknown")
                        and target["ymd"] is None
                    ):
                        # 법령 전체 시행일(head)이 기준일 이전이어도, 부칙에 따라 조문별 시행일
                        # (조문시행일자)이 기준일 뒤일 수 있다. 머리 시행일만 보고 재조회를
                        # 건너뛰면 기준일에 실제로 시행 중인 옛 판본을 놓친다. 조문 시행일이
                        # 미래로 판정된 경우에도 eflaw 시행일 목록에서 기준일에 시행 중인 판본을
                        # 다시 찾아, 그 판본 조문의 실제 시행일까지 확인한다.
                        candidates = sorted(
                            (
                                v
                                for v in client.versions(law_name)
                                if v.get("effective_date")
                                and v["effective_date"] <= as_of.isoformat()
                            ),
                            key=lambda v: v["effective_date"],
                            reverse=True,
                        )
                        tried = {(str(target["mst"]), target["ymd"])}
                        if target["ymd"] is None:
                            # 방금 받은 판본은 이미 미시행으로 확인
                            tried_mst = {str(target["mst"])}
                        else:
                            tried_mst = set()
                        for cand in candidates:
                            ymd = cand["effective_date"].replace("-", "")
                            key = (str(cand["mst"]), ymd)
                            if key in tried or str(cand["mst"]) in tried_mst:
                                continue
                            tried.add(key)
                            cand_arts = client.articles(
                                cand["mst"],
                                as_of=as_of,
                                law_name=law_name,
                                kind_label=cand.get("kind_label") or target["kind"],
                                effective_ymd=ymd,
                            )
                            cand_hit = next(
                                (
                                    a
                                    for a in cand_arts
                                    if _same_article(a.article_no or "", article_no)
                                ),
                                None,
                            )
                            if cand_hit is not None and cand_hit.verification == "api_verified":
                                cand_hit.extra["version_requeried"] = True
                                cand_hit.extra["requeried_by"] = "article_effective_date"
                                return {
                                    "evidence": cand_hit.as_dict(),
                                    "fallback": False,
                                    "reason": None,
                                }
                    if hit is None:
                        reason = "article_not_found"
                    elif hit.verification != "api_verified":
                        reason = (
                            hit.verification
                        )  # 미래·폐지·시행일 미상 판본은 근거로 반환하지 않음
                    else:
                        hit.extra["version_requeried"] = target["ymd"] is not None
                        return {"evidence": hit.as_dict(), "fallback": False, "reason": None}
        except LawApiError as e:
            reason = e.code
    else:
        reason = "law_api_not_configured"
    ev = corpus_article(law_name, article_no, as_of=as_of)
    if ev is not None:
        return {"evidence": ev.as_dict(), "fallback": True, "reason": reason}
    return {
        "evidence": LawEvidence(
            law_name,
            None,
            article_no,
            "",
            None,
            None,
            None,
            _now(),
            as_of.isoformat(),
            "law",
            "unavailable",
            "none",
        ).as_dict(),
        "fallback": True,
        "reason": reason,
    }
