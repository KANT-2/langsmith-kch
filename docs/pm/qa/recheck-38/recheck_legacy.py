"""Reconcile original regression IDs against a fresh JUnit file, without inferring passes."""

import argparse
import csv
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def testcase_id(node):
    full = (
        node.get("classname").replace("tests.", "tests/", 1)
        + ".py::"
        + node.get("name")
    )
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), full)


def reconcile(old_csv, junit):
    current = {testcase_id(row): row for row in ET.parse(junit).iter("testcase")}
    for row in csv.DictReader(old_csv):
        if row["origin"] != "dd712a4 original":
            continue
        found = current.get(row["test_id"])
        if found is None:
            status = "not_collected"
        elif found.find("failure") is not None or found.find("error") is not None:
            status = "fail"
        elif found.find("skipped") is not None:
            status = "blocked"
        else:
            status = "pass"
        yield {**row, "rerun_status": status}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("junit", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    legacy = Path(__file__).resolve().parents[1] / "regression-62/failures.csv"
    with legacy.open(newline="", encoding="utf-8-sig") as fin:
        rows = list(reconcile(fin, args.junit))
    if len(rows) != 62 or len({row["test_id"] for row in rows}) != 62:
        raise ValueError("Expected 62 distinct original test IDs")
    with args.output.open("w", newline="", encoding="utf-8-sig") as fout:
        writer = csv.DictWriter(fout, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(dict(Counter(row["rerun_status"] for row in rows)))
    return 0 if all(row["rerun_status"] == "pass" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
