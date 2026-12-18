"""국가법령정보센터 본문 HTML을 data/sources 형식 계약의 JSON으로 옮긴다.

원문을 손으로 옮겨 적지 않기 위한 도구다. 조문 문장은 HTML에서 태그만 걷어내고
그대로 쓴다(숫자·기간·비율 의역 없음). ``<개정 ...>`` 같은 개정 이력 표시만 뺀다.

사용 (backend 폴더에서):
    # 1) 본문 HTML 받기: lsiSeq·efYd는 법령 페이지(lsInfoP.do)의 숨은 입력값에서 확인
    curl -s -X POST https://www.law.go.kr/LSW/lsInfoR.do \
      --data "lsiSeq=289407&efYd=20260908&chrClsCd=010202&urlMode=lsInfoP&efGubun=Y&ancYnChk=0" \
      -o act.html
    # 2) 필요한 조문만 뽑아 JSON으로
    uv run python scripts/build_law_source.py act.html spec.json ../data/sources/laws/<id>.json

spec.json 예:
    {"source_id": "installment_act", "title": "...", "kind": "law", "issuer": "...",
     "url": "...", "version": "2026-09-08", "effective_from": "2026-09-08",
     "retrieved_at": "2026-12-18", "license": "...",
     "pick": [{"article": "16", "applies_to": ["pass"],
               "claims": {"1": ["installment_defense"], "2": ["installment_defense"]}}]}

``pick``의 ``article``은 "16" 또는 "5의2", ``paragraphs``로 항을 고를 수 있다(없으면 전부).
``claims``는 항 번호(문자열) → 태그 목록, 항이 없는 조문은 "0".
``items``를 주면 그 호만 따로 조각낸다(키는 "항.호", 예: "0.10").
"""

import html
import json
import re
import sys
from pathlib import Path

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
HISTORY = re.compile(r"\s*<(개정|신설|전문개정|본조신설|제목개정|종전|삭제)[^>]*>")
BRACKET_HISTORY = re.compile(r"\s*\[(본조신설|전문개정|제목개정|본조제목개정|시행일)[^\]]*\]")
ANCHOR = re.compile(r'<a name="J(P?)(\d+):(\d+)"')
PARA = re.compile(r"<p[^>]*>(.*?)</p>", re.S)
LABEL = re.compile(r"^(제\d+조(?:의\d+)?)\(([^)]*)\)\s*")


def _clean(fragment: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", fragment))
    text = HISTORY.sub("", text)
    text = BRACKET_HISTORY.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_articles(page: str) -> dict[str, dict]:
    """{"16": {"label": "제16조", "heading": "소비자의 항변권", "paragraphs": {"1": "...", ...}}}"""
    marks = list(ANCHOR.finditer(page))
    out: dict[str, dict] = {}
    for n, mark in enumerate(marks):
        end = marks[n + 1].start() if n + 1 < len(marks) else len(page)
        chunk = page[mark.start() : end]
        body = chunk.find('class="lawcon"')
        if body < 0:
            continue
        chunk = chunk[body : chunk.find("</div>", body)]
        lines = [_clean(p) for p in PARA.findall(chunk)]
        lines = [line for line in lines if line]
        if not lines:
            continue
        head = LABEL.match(lines[0])
        if mark.group(1) == "P":  # 조문 번호가 없는 단일 규정 본문
            key, label, heading = "0", "본문", ""
        elif head:
            num, sub = mark.group(2), mark.group(3)
            key = num if sub == "0" else f"{num}의{sub}"
            label, heading = head.group(1), head.group(2)
            lines[0] = lines[0][head.end() :].strip()
        else:
            continue
        paragraphs: dict[str, list[str]] = {}
        current = "0"
        for line in lines:
            if line and line[0] in CIRCLED:
                current = str(CIRCLED.index(line[0]) + 1)
                line = line[1:].strip()
            if line:
                paragraphs.setdefault(current, []).append(line)
        out[key] = {
            "label": label,
            "heading": heading,
            "paragraphs": {k: "\n".join(v) for k, v in paragraphs.items()},
        }
    return out


def article_slug(key: str) -> str:
    """'16' -> 'art16', '5의2' -> 'art5_2' (조의N은 밑줄로)."""
    return "art" + key.replace("의", "_")


def split_items(text: str) -> dict[str, str]:
    """항(또는 조) 본문을 호 단위로 나눈다: {"10": "10. “계속거래”란 ..."} (목은 호에 붙임)."""
    items: dict[str, list[str]] = {}
    current = None
    for line in text.split("\n"):
        head = re.match(r"^(\d+(?:의\d+)?)\.\s", line)
        if head:
            current = head.group(1)
        if current:
            items.setdefault(current, []).append(line)
    return {k: "\n".join(v) for k, v in items.items()}


def build(page: str, spec: dict) -> dict:
    articles = parse_articles(page)
    doc = {k: spec[k] for k in ("source_id", "title", "kind", "issuer", "url", "version")}
    doc.update(
        effective_from=spec["effective_from"],
        effective_until=None,
        repealed=False,
        retrieved_at=spec["retrieved_at"],
        license=spec["license"],
        articles=[],
    )
    for pick in spec["pick"]:
        found = articles[pick["article"]]
        wanted = pick.get("paragraphs") or list(found["paragraphs"])
        for para in wanted:
            para = str(para)
            text = found["paragraphs"][para]
            if para == "0":
                aid = f"{spec['source_id']}:{article_slug(pick['article'])}"
                label = found["label"]
            else:
                aid = f"{spec['source_id']}:{article_slug(pick['article'])}-p{para}"
                label = f"{found['label']} 제{para}항"
            parts = [(aid, label, text, para)]
            if pick.get("items"):  # 긴 정의 조문은 필요한 호만
                items = split_items(text)
                parts = [
                    (
                        f"{aid}-i{item.replace('의', '_')}",
                        f"{label} 제{item}호",
                        items[item],
                        f"{para}.{item}",
                    )
                    for item in pick["items"]
                ]
            for part_id, part_label, part_text, key in parts:
                doc["articles"].append(
                    {
                        "article_id": part_id,
                        "article": part_label,
                        "heading": found["heading"],
                        "text": part_text,
                        "applies_to": pick["applies_to"],
                        "claims": pick.get("claims", {}).get(key, []),
                    }
                )
    return doc


def main(argv: list[str]) -> None:
    page = Path(argv[1]).read_text(encoding="utf-8")
    spec = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    out = json.dumps(build(page, spec), ensure_ascii=False, indent=2) + "\n"
    Path(argv[3]).write_text(out, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv)
