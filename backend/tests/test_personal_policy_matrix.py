"""Policy matrix: every row must point at tests that exist, plus the gaps it exposed."""

import ast
import re
import threading
from pathlib import Path

from test_personal_policy import BASE

from app.agents.personal_identity import semantic_key
from app.agents.personal_policy import evaluate

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "docs/pm/PERSONAL_POLICY_MATRIX.md"
DEADLINE = dict(
    owner_id="a",
    authorized_owner_id="a",
    agreement_id="loan-1",
    kind="deadline",
    principal=1000000,
    due_on="2027-01-25",
    interest_kind="none_explicit",
    interest_basis="계약서",
    terms_version=1,
    preference=dict(confirmed=True, reminder_enabled=True, reminder_days=3, tone="warm"),
)


def test_matrix_references_only_existing_tests():
    refs = re.findall(r"`(test_[a-z_]+\.py)::(test_[a-z0-9_]+)`", MATRIX.read_text())
    rows = [line for line in MATRIX.read_text().splitlines() if re.match(r"\| \d+ \|", line)]
    assert len(rows) == 21 and len(refs) >= 21
    for module, name in refs:
        tree = ast.parse((Path(__file__).parent / module).read_text())
        names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        assert name in names, f"{module}::{name} missing"


def test_overdue_is_silent_never_a_late_reminder():
    for as_of in ("2027-01-26T09:00:00+09:00", "2027-03-01T00:00:00+09:00"):
        plan = evaluate(dict(DEADLINE, as_of=as_of))
        assert (plan.decision, plan.reason) == ("SILENT", "deadline_passed")
    # D0 with an unpaid balance is the HOLD that surfaces the problem instead.
    d0 = evaluate(dict(DEADLINE, as_of="2027-01-25T09:00:00+09:00", payment_check_required=True))
    assert d0.decision == "HOLD" and d0.reason == "payment_check_required"


def test_concurrent_identical_events_share_one_identity():
    facts = dict(BASE, kind="notice", verified_impact=True)
    plans, keys = [], []

    def worker():
        plans.append(evaluate(dict(facts)))
        keys.append(
            semantic_key(
                owner_id="a",
                agreement_id="p",
                kind="notice",
                terms_version=1,
                verified_facts={"status": "폐업", "remaining": 3},
            )
        )

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # Pure and deterministic: one identity, one plan. The host's unique key on that
    # identity is what lets exactly one of the concurrent events be committed.
    assert len(set(keys)) == 1 and len(set(plans)) == 1


def test_personal_modules_have_no_transport():
    banned = {"httpx", "requests", "smtplib", "urllib", "aiohttp", "socket", "slack_sdk"}
    for path in (ROOT / "backend/app/agents").glob("personal_*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                mods = {(node.module or "").split(".")[0]}
            else:
                continue
            assert not mods & banned, f"{path.name} imports {mods & banned}"


def test_personal_graphs_are_acyclic_and_terminate():
    from test_personal_checklist import ScriptedModel, candidate

    from app.agents.personal_graph import build_notice_graph, build_personal_graph

    for graph in (build_personal_graph(), build_notice_graph(ScriptedModel(candidate()))):
        g = graph.get_graph()
        edges = {}
        for e in g.edges:
            edges.setdefault(e.source, set()).add(e.target)
        seen, stack = set(), set()

        def visit(node, edges=edges, seen=seen, stack=stack):
            assert node not in stack, f"cycle through {node}"
            if node in seen:
                return
            stack.add(node)
            for nxt in edges.get(node, ()):
                visit(nxt)
            stack.discard(node)
            seen.add(node)

        visit("__start__")
        assert "__end__" in seen and seen >= set(g.nodes) - {"__end__"} | {"__end__"}
