import unittest
from validate_ui_copy import violations

class CopyTests(unittest.TestCase):
    def test_safe(self):
        self.assertEqual(violations(["상대 화면 미리보기", "미이용 금액 단순 환산", "자동 점검"]), [])
    def test_forbidden(self):
        for value in ["가상 역할", "가\u200b상", "확정 환급액", "무조건 환급", "실제 발송 완료", "ACTION", "manual"]:
            with self.subTest(value=value):
                self.assertTrue(violations([value]))
    def test_invalid(self):
        for value in [[], {}, [1], "text"]:
            with self.assertRaises(ValueError):
                violations(value)
    def test_report(self):
        self.assertEqual(violations(["정상", "가상"])[0]["index"], 1)

    def test_blank_and_privacy(self):
        for value in [[""], ["  "], ["\u200b"]]:
            with self.assertRaises(ValueError):
                violations(value)
        self.assertNotIn("text", violations(["상태 ACTION"])[0])

class BrowserCoverageTests(unittest.TestCase):
    def test_missing_screens_fail_even_when_copy_clean(self):
        from validate_ui_copy import check_capture
        result=check_capture({"scope":"local_synthetic_browser",
                              "states":[{"id":"UI-01","strings":["안내"]}]})
        self.assertEqual(result["status"],"fail")
        self.assertEqual(len(result["missing_states"]),11)

    def test_all_screens_and_violation(self):
        from validate_ui_copy import check_capture
        states=[{"id":f"UI-{i:02d}","strings":["상대 화면 미리보기"]} for i in range(1,13)]
        self.assertEqual(check_capture({"scope":"local_synthetic_browser","states":states})["status"],"pass")
        states[0]["strings"]=["가상 역할"]
        self.assertEqual(check_capture({"scope":"local_synthetic_browser","states":states})["status"],"fail")
