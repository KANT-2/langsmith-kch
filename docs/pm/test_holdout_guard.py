import unittest

from holdout_guard import source_key, validate


def row(id, group, doc=1, text="필라테스 선결제 이용권 영업 종료 안내", event=None):
    return {"id": id, "group_id": group, "source_url": f"https://www.kca.go.kr/view?no={doc}",
            "event_summary": text, "event_ids": [event] if event else []}


class Guard(unittest.TestCase):
    def test_report_and_derived_qa_share_family(self):
        self.assertEqual(source_key("https://www.kca.go.kr/view?no=1003844037"),
                         source_key("https://kca.go.kr/qa?no=1003858869&from=feed"))

    def test_source_cannot_span_groups(self):
        self.assertIn("split_or_group_leak", [f[0] for f in validate(
            [row("a", "g"), row("b", "other")], [])])

    def test_event_cannot_span_splits(self):
        self.assertIn("split_or_group_leak", [f[0] for f in validate(
            [row("a", "g", event="incident")], [row("b", "h", 2, event="incident")])])

    def test_aliases_trigger_review(self):
        self.assertIn("near_duplicate_review", [f[0] for f in validate(
            [row("a", "g")], [row("b", "h", 2, "필라테스 선결제 이용권 폐업 안내")])])

    def test_distinct_rows(self):
        self.assertEqual([], validate([row("a", "g"), row("b", "g")],
                                     [row("c", "h", 2, "미용실 날짜 변경 일정 통지")]))
