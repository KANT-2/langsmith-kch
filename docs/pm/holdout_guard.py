"""Precheck independent holdout provenance without models, network, or scoring."""
import argparse
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

ALIASES = {
    "kca:1003844037": "kca:1003858869",
}


def source_key(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("source URLs must be HTTPS")
    host = parts.hostname.lower().removeprefix("www.")
    query = {k.lower(): v for k, v in parse_qsl(parts.query)}
    if host == "kca.go.kr":
        doc = query.get("no") or query.get("seq") or query.get("brdata_no")
        if doc and doc.isdecimal():
            key = f"kca:{doc}"
            return ALIASES.get(key, key)
    retained = sorted((k, v) for k, v in query.items() if not k.startswith("utm_"))
    return host, parts.path.rstrip("/"), tuple(retained)


def signature(summary):
    s = unicodedata.normalize("NFKC", summary).casefold()
    for alias, canonical in {
        "운영 종료": "폐업",
        "문을 닫": "폐업",
        "영업 종료": "폐업",
        "이용료 반환": "환급",
        "환불": "환급",
        "정기권": "이용권",
    }.items():
        s = s.replace(alias, canonical)
    return "".join(c for c in s if c.isalnum())


def similarity(a, b):
    def grams(s):
        return {s[i:i + 3] for i in range(len(s) - 2)}
    x, y = grams(a), grams(b)
    return len(x & y) / len(x | y) if x and y else 0


def validate(holdout, development, threshold=0.70):
    """Detect hard leakage and flag lexical/alias near duplicates for human review."""
    if not 0 < threshold <= 1:
        raise ValueError("threshold must be within (0, 1]")
    findings = []
    registered = {}
    known = set()
    for split, rows in (("holdout", holdout), ("development", development)):
        for row in rows:
            ident = row["id"]
            if ident in known:
                findings.append(("duplicate_id", row["id"], split))
            known.add(ident)
            group = row["group_id"]
            if not isinstance(group, str) or not group.strip():
                raise ValueError("group_id required")
            identities = row.get("event_ids", [])
            if not isinstance(identities, list) or not all(
                isinstance(item, str) and item.strip() for item in identities
            ):
                raise ValueError("event_ids must be a list of nonempty strings")
            for key in [("group", group), ("source", source_key(row["source_url"])),
                        *(("event", e) for e in identities)]:
                if key in registered and registered[key] != (split, group):
                    findings.append(("split_or_group_leak", row["id"], str(key)))
                registered[key] = (split, group)
    for left in holdout:
        lhs = signature(left["event_summary"])
        if not lhs:
            raise ValueError("holdout summary required")
        for right in development:
            rhs = signature(right["event_summary"])
            if lhs == rhs or similarity(lhs, rhs) >= threshold:
                findings.append(("near_duplicate_review", left["id"], right["id"]))
    return findings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("holdout", type=Path)
    p.add_argument("development", type=Path)
    p.add_argument("--legacy-public-notices", action="store_true")
    a = p.parse_args()
    holdout = json.loads(a.holdout.read_text(encoding="utf-8"))["rows"]
    source = json.loads(a.development.read_text(encoding="utf-8"))
    development = (
        [{"id": row["id"], "group_id": str(source_key(row["url"])),
          "source_url": row["url"], "event_summary": row["text"]}
         for row in source["cases"]]
        if a.legacy_public_notices else source["rows"]
    )
    findings = validate(holdout, development)
    print(json.dumps({"holdout_rows": len(holdout), "development_rows": len(development),
                      "holdout_groups": len({r["group_id"] for r in holdout}),
                      "findings": findings, "manual_semantic_review_required": True},
                     ensure_ascii=False, indent=2))
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
