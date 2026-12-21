"""전부 차례로 실행: uv run python -m scripts.p0_repro.run_all"""

import runpy

for m in [
    "r1_partial_keeps_business",
    "r2_cumulative_after_replan",
    "r3_goal_changes_output",
    "r4_s08b_new_refund_window",
    "r5_one_won_received",
    "r6_followups_inbox_records",
]:
    print(f"\n######## {m}")
    runpy.run_module(f"scripts.p0_repro.{m}", run_name="__main__")
