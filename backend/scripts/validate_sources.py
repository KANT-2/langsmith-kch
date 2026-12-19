"""data/sources 코퍼스가 공용 형식 계약을 지키는지 검사한다.

계약(data/README.md "코퍼스 형식"과 같음):
    data/sources/<laws|standard_terms|dispute_criteria|guides>/<source_id>.json
    {"source_id", "title", "kind", "issuer", "url", "version", "effective_from",
     "effective_until", "repealed", "retrieved_at", "license", "articles": [...]}

사용 (backend 폴더에서):
    uv run python scripts/validate_sources.py          # 문제가 있으면 목록을 찍고 1로 끝남
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

SOURCES_DIR = Path(__file__).resolve().parents[2] / "data" / "sources"

FOLDERS = {"laws", "standard_terms", "dispute_criteria", "guides"}
KINDS = {"law", "decree", "standard_terms", "dispute_criteria", "guide"}
# 폴더마다 들어갈 수 있는 kind
FOLDER_KINDS = {
    "laws": {"law", "decree"},
    "standard_terms": {"standard_terms"},
    "dispute_criteria": {"dispute_criteria"},
    "guides": {"guide"},
}
APPLIES_TO = {"pass", "loan"}
# PR #20 personal_grounding.REQUIRED_SUPPORT 의 법령 쪽 태그 + 차용(loan_*) 태그.
# closure_fact·suspension_fact 는 공지에서 나오는 사실이라 코퍼스에는 붙이지 않는다.
CLAIMS = {
    "refund_basis",
    "remedy_basis",
    "succession_terms",
    "installment_defense",
    "loan_repayment",
    "loan_interest",
    "loan_interest_cap",
    "loan_late_damages",
    "loan_limitation",
    "loan_payment_allocation",
}
FACT_CLAIMS = {"closure_fact", "suspension_fact"}

DOC_KEYS = {
    "source_id",
    "title",
    "kind",
    "issuer",
    "url",
    "version",
    "effective_from",
    "effective_until",
    "repealed",
    "retrieved_at",
    "license",
    "articles",
}
ARTICLE_KEYS = {"article_id", "article", "heading", "text", "applies_to", "claims"}
SOURCE_ID = re.compile(r"^[a-z][a-z0-9_]*$")
# <source_id>:art<조>[-p<항>][-i<호>]  (조의N·호의N은 밑줄: art5_2, -i5_2 / 조문 없는 본문은 art0)
# 표준약관·분쟁해결기준·안내 자료는 같은 규칙에 조 대신 절 번호를 쓴다 (data/README.md 참고)
ARTICLE_ID = re.compile(r"^(?P<sid>[a-z][a-z0-9_]*):art\d+(_\d+)?(-p\d+)?(-i\d+(_\d+)?)?$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_date(value) -> bool:
    if not isinstance(value, str) or not DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def check_document(path: Path, doc) -> list[str]:
    """한 파일의 문제 목록 (비어 있으면 통과)."""
    where = f"{path.parent.name}/{path.name}"
    errors: list[str] = []
    if not isinstance(doc, dict):
        return [f"{where}: 최상위가 객체가 아님"]
    keys = set(doc)
    if keys != DOC_KEYS:
        missing, extra = DOC_KEYS - keys, keys - DOC_KEYS
        errors.append(f"{where}: 키 불일치 (빠짐 {sorted(missing)}, 추가 {sorted(extra)})")
        return errors

    sid = doc["source_id"]
    if not (isinstance(sid, str) and SOURCE_ID.match(sid)):
        errors.append(f"{where}: source_id 형식 오류 {sid!r}")
    elif path.stem != sid:
        errors.append(f"{where}: 파일 이름과 source_id가 다름 ({sid})")
    if path.parent.name not in FOLDERS:
        errors.append(f"{where}: 허용되지 않은 폴더")
    if doc["kind"] not in KINDS:
        errors.append(f"{where}: kind {doc['kind']!r}")
    elif doc["kind"] not in FOLDER_KINDS.get(path.parent.name, set()):
        errors.append(f"{where}: kind {doc['kind']!r}는 {path.parent.name}/에 둘 수 없음")
    for key in ("title", "issuer", "license"):
        if not _nonempty_str(doc[key]):
            errors.append(f"{where}: {key} 비어 있음")
    if not (isinstance(doc["url"], str) and doc["url"].startswith("https://")):
        errors.append(f"{where}: url은 https:// 로 시작해야 함")
    for key in ("version", "effective_from", "retrieved_at"):
        if not _is_date(doc[key]):
            errors.append(f"{where}: {key} 날짜 형식(YYYY-MM-DD) 아님: {doc[key]!r}")
    if doc["effective_until"] is not None and not _is_date(doc["effective_until"]):
        errors.append(f"{where}: effective_until 은 null 또는 YYYY-MM-DD")
    if doc["repealed"] is not False and doc["repealed"] is not True:
        errors.append(f"{where}: repealed 는 true/false")
    if _is_date(doc["effective_from"]) and _is_date(doc["retrieved_at"]):
        if doc["effective_from"] > doc["retrieved_at"]:
            errors.append(f"{where}: 수집일보다 늦게 시행되는 판은 아직 넣지 않음")
    if _is_date(doc["effective_from"]) and _is_date(doc["effective_until"] or ""):
        if doc["effective_until"] <= doc["effective_from"]:
            errors.append(f"{where}: effective_until 이 effective_from 보다 앞섬")

    articles = doc["articles"]
    if not isinstance(articles, list) or not articles:
        errors.append(f"{where}: articles 가 비어 있음")
        return errors
    for n, art in enumerate(articles):
        at = f"{where} articles[{n}]"
        if not isinstance(art, dict) or set(art) != ARTICLE_KEYS:
            got = sorted(art) if isinstance(art, dict) else type(art).__name__
            errors.append(f"{at}: 키 불일치 {got}")
            continue
        match = ARTICLE_ID.match(art["article_id"]) if isinstance(art["article_id"], str) else None
        if not match:
            errors.append(f"{at}: article_id 형식 오류 {art['article_id']!r}")
        elif match.group("sid") != sid:
            errors.append(f"{at}: article_id 앞부분이 source_id 와 다름")
        for key in ("article", "text"):
            if not _nonempty_str(art[key]):
                errors.append(f"{at}: {key} 비어 있음")
        if not isinstance(art["heading"], str):
            errors.append(f"{at}: heading 은 문자열")
        applies = art["applies_to"]
        if not isinstance(applies, list) or not applies or not set(applies) <= APPLIES_TO:
            errors.append(f"{at}: applies_to {applies!r}")
        claims = art["claims"]
        if not isinstance(claims, list) or not set(claims) <= CLAIMS:
            bad = set(claims) - CLAIMS if isinstance(claims, list) else claims
            hint = " (공지 사실 태그는 코퍼스에 붙이지 않음)" if FACT_CLAIMS & set(bad) else ""
            errors.append(f"{at}: 정의되지 않은 claims {sorted(bad)}{hint}")
        elif len(set(claims)) != len(claims):
            errors.append(f"{at}: claims 중복")
        elif any(c.startswith("loan_") for c in claims) and "loan" not in applies:
            errors.append(f"{at}: loan_* 태그는 applies_to 에 loan 이 있어야 함")
    return errors


def load_all(root: Path = SOURCES_DIR) -> list[tuple[Path, object]]:
    return [
        (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(root.glob("*/*.json"))
    ]


def validate(root: Path = SOURCES_DIR) -> list[str]:
    errors: list[str] = []
    seen_sources: dict[str, Path] = {}
    seen_articles: dict[str, Path] = {}
    for path in sorted(root.glob("*/*")):
        if path.name != ".gitkeep" and path.suffix != ".json":
            errors.append(f"{path.parent.name}/{path.name}: .json 이 아닌 파일")
    for path, doc in load_all(root):
        errors += check_document(path, doc)
        if not isinstance(doc, dict):
            continue
        sid = doc.get("source_id")
        if sid in seen_sources:
            errors.append(f"source_id 중복: {sid} ({seen_sources[sid].name}, {path.name})")
        seen_sources[sid] = path
        for art in doc.get("articles") or []:
            aid = art.get("article_id") if isinstance(art, dict) else None
            if aid in seen_articles:
                errors.append(f"article_id 중복: {aid}")
            seen_articles[aid] = path
    return errors


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    errors = validate()
    for line in errors:
        print(line)
    docs = load_all()
    count = sum(len(d["articles"]) for _, d in docs if isinstance(d, dict))
    print(f"{len(docs)}개 문서, {count}개 조항, 문제 {len(errors)}건")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
