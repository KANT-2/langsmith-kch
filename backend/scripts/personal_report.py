"""Turn a LIVE evaluation JSON into the submission Markdown report.

Every number comes from the JSON. Anything absent is printed as '미측정' — never
estimated. Usage: PYTHONPATH=. python scripts/personal_report.py run.json > report.md
"""

import json
import sys

MISSING = "미측정"


def v(value, fmt="{}"):
    return MISSING if value is None else fmt.format(value)


def pct(value):
    return MISSING if value is None else f"{value * 100:.1f}%"


def summary_row(name, s):
    s = s or {}
    return (
        f"| {name} | {v(s.get('count'))} | {pct(s.get('accuracy'))} | "
        f"{v(s.get('execution_errors'))} | {v(s.get('p50_ms'))} | {v(s.get('p95_ms'))} | "
        f"{v(s.get('input_tokens'))} | {v(s.get('output_tokens'))} |"
    )


def verdict(passed):
    return {True: "통과", False: "실패"}.get(passed, MISSING)


def render(report):
    steps = report.get("steps", {})
    lines = [
        "# 약속씨 Personal 평가 보고서",
        "",
        f"- 실행 모드: {report.get('mode')} · 모델: {report.get('model')}",
        f"- 커밋: {v(report.get('commit'))} · 작업 트리 변경: {v(report.get('dirty'))}",
        f"- 실행 시각(UTC): {report.get('started_at')} ~ {v(report.get('finished_at'))}",
        f"- 데이터 범위: {report.get('split')} (합성 데이터, 실제 사용자 데이터 아님)",
        f"- 최종 판정: {verdict(report.get('passed'))}",
        "",
        "## 요약",
        "",
        "| 평가 | 건수 | 정확도 | 실행 오류 | P50 ms | P95 ms | 입력 토큰 | 출력 토큰 |",
        "|---|---|---|---|---|---|---|---|",
        summary_row("분류(실제 모델)", steps.get("classifier", {}).get("summary")),
        summary_row(
            "공지 파이프라인 · 에이전트", steps.get("pipeline", {}).get("agent", {}).get("summary")
        ),
        summary_row(
            "공지 파이프라인 · Single-call",
            steps.get("pipeline", {}).get("single_call", {}).get("summary"),
        ),
        summary_row("정책 그래프(결정형)", steps.get("policy_vs_single_call", {}).get("summary")),
        summary_row(
            "정책 · Single-call", steps.get("policy_vs_single_call", {}).get("single_call_summary")
        ),
        "",
        "## 품질 기준",
        "",
        "| 기준 | 결과 | 관측값 | 기준값 | 필수 안전 |",
        "|---|---|---|---|---|",
    ]
    for name, g in (report.get("gates") or {}).items():
        observed = json.dumps(g.get("observed"), ensure_ascii=False)
        lines.append(
            f"| {name} | {'통과' if g['passed'] else '실패'} | {observed[:80]} | "
            f"{g.get('threshold')} | {'예' if g.get('mandatory_safety') else ''} |"
        )
    if not report.get("gates"):
        lines.append(f"| (없음) | {MISSING} | | | |")
    lines += ["", "## 실패 분석", ""]
    for name, failures in (
        ("분류", steps.get("classifier", {}).get("failures")),
        ("파이프라인 · 에이전트", steps.get("pipeline", {}).get("agent", {}).get("failures")),
    ):
        if failures:
            lines.append(
                f"- {name}: 실패 {failures['failed']}건, 혼동 {failures['confusion']}, "
                f"오류 {failures['error_types']}"
            )
        else:
            lines.append(f"- {name}: {MISSING}")
    runs = report.get("langsmith_runs")
    lines += [
        "",
        "## LangSmith",
        "",
        f"- 보고된 Run ID {v((runs or {}).get('reported'))}개, "
        f"조회 확인 {v((runs or {}).get('verified'))}개",
    ]
    if report.get("comparison"):
        c = report["comparison"]
        lines += ["", "## 개선 전후", ""]
        if c.get("comparable"):
            lines.append(
                f"- 고쳐진 케이스 {len(c['fixed'])}개, 나빠진 케이스 {len(c['regressed'])}개 "
                f"(이전 커밋 {c.get('previous_commit')})"
            )
        else:
            lines.append(f"- 비교 불가: {c.get('reason')}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    from pathlib import Path

    print(render(json.loads(Path(sys.argv[1]).read_text())), end="")
