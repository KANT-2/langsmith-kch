"""data/fixtures · data/events · eval/datasets 형식·ID 무결성·스키마 검증, 검색 평가 지표 계산."""

import hashlib
import importlib.util
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest

from app.schemas.event import EventEnvelope, EventKind
from app.schemas.loan import LoanAgreement, Repayment
from app.schemas.notice import Notice
from app.schemas.pass_ import Pass

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "data" / "fixtures"
EVENTS = ROOT / "data" / "events"
QUESTIONS = ROOT / "eval" / "datasets" / "retrieval_questions.json"

# PM 기대값(team/feat/pm-personal-policy: docs/pm/expected_cases_v1_4.json)의 case ID 중 쓰는 것
PM_CASE_IDS = {
    "S01",
    "S03",
    "S04",
    "S09-A",
    "S09-B",
    "S09-C",
    "S12",
    "S12-interest",
    "S12-conflict",
}
ARTICLE_ID = re.compile(r"^[a-z][a-z0-9_]*:(art\d+(_\d+)?(-p\d+)?(-i\d+)?)?$")


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _hash(obj) -> str:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(s.encode("utf-8")).hexdigest()


# ---------- 이용권 · 결제 ----------

PASSES = sorted(FIX.glob("pass_user_*.json"))


def test_four_users_exist():
    names = {p.name for p in PASSES}
    assert {f"pass_user_{x}.json" for x in "abcd"} <= names


@pytest.mark.parametrize("path", PASSES, ids=lambda p: p.name)
def test_pass_fixture_schema(path):
    Pass.model_validate(_load(path))


def test_user_a_matches_backend_fixture():
    """기존 backend/tests/fixtures/pass_user_a.json과 값 일치 (조항 문구만 채움)."""
    ours = _load(FIX / "pass_user_a.json")
    base = _load(ROOT / "backend" / "tests" / "fixtures" / "pass_user_a.json")
    for key in ("pass_id", "member", "business", "payment", "usage", "resolutions"):
        assert ours[key] == base[key], key
    oc, bc = dict(ours["contract"]), dict(base["contract"])
    oc.pop("clauses"), bc.pop("clauses")
    assert oc == bc
    assert "c7" in {c["clause_id"] for c in ours["contract"]["clauses"]}


def test_user_a_amounts():
    p = Pass.model_validate(_load(FIX / "pass_user_a.json"))
    total, price, used = p.contract.total_sessions, p.contract.price, p.usage.used_sessions
    assert (total, price, used) == (40, 2_400_000, 8)
    assert price * (total - used) // total == 1_920_000  # 미사용 192만 원
    inst = p.payment.installment
    assert p.payment.amount - p.payment.amount // inst.months * inst.paid_count == 1_600_000


def test_users_differ_only_where_s05_says():
    a, b, c, d = (Pass.model_validate(_load(FIX / f"pass_user_{x}.json")) for x in "abcd")
    assert b.payment.installment.paid_count == b.payment.installment.months  # 완납
    assert c.payment.method == "bank_transfer" and c.payment.installment is None
    assert d.usage.used_sessions == d.contract.total_sessions  # 다 씀
    for p in (b, c, d):
        assert p.contract.price == a.contract.price and p.business == a.business


def test_s04_fixture_is_missing_sessions():
    p = Pass.model_validate(_load(FIX / "scenarios" / "pass_user_a_s04_missing_sessions.json"))
    assert p.missing_amount_inputs() == ["contract.total_sessions"]


def test_default_pass_fixtures_have_unique_ids():
    ids = [Pass.model_validate(_load(path)).pass_id for path in PASSES]
    assert len(ids) == len(set(ids))


def test_effective_end_is_exclusive():
    spec = importlib.util.spec_from_file_location(
        "hit_at_3_boundary", ROOT / "eval/experiments/hit_at_3.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    row = {"effective_from": "2026-01-01", "effective_until": "2026-12-18"}
    assert not module.effective_violation(row, "2026-12-17")
    assert module.effective_violation(row, "2026-12-18")
    assert module.effective_violation({"repealed": True}, "2026-12-17")


@pytest.mark.parametrize("path", sorted((FIX / "payments").glob("*.json")), ids=lambda p: p.name)
def test_payment_history_matches_pass(path):
    h = _load(path)
    p = Pass.model_validate(_load(FIX / f"pass_user_{h['pass_id'][-1]}.json"))
    assert h["owner_id"] == p.member.member_id
    if h["kind"] == "card_statement":
        assert sum(b["amount"] for b in h["billings"]) == h["approved_amount"] == p.payment.amount
        billed = sum(b["status"] == "billed" for b in h["billings"])
        assert len(h["billings"]) == p.payment.installment.months
        assert billed == p.payment.installment.paid_count
    else:
        assert sum(t["amount"] for t in h["transfers"]) == p.payment.amount


@pytest.mark.parametrize("path", sorted(FIX.glob("loan_*.json")), ids=lambda p: p.name)
def test_loan_fixture_schema(path):
    LoanAgreement.model_validate(_load(path))


def test_no_real_contact_info():
    phone = re.compile(r"01[016789]-?\d{3,4}-?\d{4}")
    rrn = re.compile(r"\d{6}-[1-4]\d{6}")
    for f in list(FIX.rglob("*.json")) + list(EVENTS.glob("*.json")):
        text = f.read_text(encoding="utf-8")
        assert not phone.search(text) and not rrn.search(text), f.name


# ---------- 이벤트 재생 ----------

REPLAYS = sorted(EVENTS.glob("*.json"))


def test_replays_cover_assigned_scenarios():
    cases = {c for f in REPLAYS for c in _load(f)["case_ids"]}
    assert {"S01", "S03", "S04", "S09-A", "S09-B", "S09-C", "S12"} <= cases
    assert cases <= PM_CASE_IDS


@pytest.mark.parametrize("path", REPLAYS, ids=lambda p: p.name)
def test_replay_file(path):
    doc = _load(path)
    agreement = _load(ROOT / doc["agreement_fixture"])
    sources = {}
    for bucket, items in doc["sources"].items():
        for item in items:
            key = (
                item.get("notice_id")
                or item.get("message_id")
                or item.get("repayment_id")
                or item.get("deadline_id")
            )
            assert key and key not in sources, (bucket, key)
            sources[key] = item
            if bucket == "notices":
                Notice.model_validate(item)
            elif bucket == "repayments":
                Repayment.model_validate(item)
    assert set(doc["pm_expected"]) == set(doc["case_ids"])

    seen_notices = set()
    for i, raw in enumerate(doc["events"], start=1):
        e = EventEnvelope.model_validate(raw)
        assert e.sequence == i and e.replay_id == doc["replay_id"]
        assert e.event_id == f"{doc['replay_id']}-e{i}"
        src = sources[e.source_ref]
        assert e.payload_hash == _hash(src), "payload_hash가 원본과 다름"
        assert e.received_at >= e.occurred_at
        if e.kind is EventKind.NOTICE:
            assert e.ref.ref_id == agreement["pass_id"]
            assert e.owner_id == agreement["member"]["member_id"]
            if src.get("corrects_notice_id"):
                assert src["corrects_notice_id"] in seen_notices
            seen_notices.add(src["notice_id"])
        else:
            assert e.ref.ref_id == agreement["loan_id"] and e.owner_id == agreement["owner_id"]
    times = [EventEnvelope.model_validate(r).occurred_at for r in doc["events"]]
    assert times == sorted(times)
    assert len({r["event_id"] for r in doc["events"]}) == len(doc["events"])


def test_event_ids_unique_across_replays():
    ids = [e["event_id"] for f in REPLAYS for e in _load(f)["events"]]
    assert len(ids) == len(set(ids))


# ---------- 검색 평가 문항 ----------


@pytest.fixture(scope="module")
def questions():
    return _load(QUESTIONS)


def test_question_counts(questions):
    qs = questions["questions"]
    assert len(qs) >= 30
    assert len({q["id"] for q in qs}) == len(qs)
    answerable = [q for q in qs if q["answerable"]]
    by_domain = defaultdict(int)
    for q in answerable:
        by_domain[q["domain"]] += 1
    assert abs(by_domain["pass"] - by_domain["loan"]) <= 2, dict(by_domain)
    assert any(not q["answerable"] for q in qs)
    assert {q["split"] for q in qs} == {"dev", "holdout"}
    assert any(q["effective_date_check"] for q in qs)


def test_question_fields(questions):
    for q in questions["questions"]:
        assert q["domain"] in ("pass", "loan")
        assert q["filters"]["applies_to"] == [q["domain"]]
        date.fromisoformat(q["filters"]["as_of"])
        if q["answerable"]:
            assert q["gold"], q["id"]
        else:
            assert q["gold"] == [], q["id"]
        for g in q["gold"]:
            assert ARTICLE_ID.match(g), (q["id"], g)


def test_family_not_split(questions):
    splits = defaultdict(set)
    for q in questions["questions"]:
        if q["family"] != "no-evidence":
            splits[q["family"]].add(q["split"])
    assert all(len(s) == 1 for s in splits.values()), dict(splits)


# ---------- 평가 스크립트 지표 ----------


@pytest.fixture(scope="module")
def h3():
    path = ROOT / "eval" / "experiments" / "hit_at_3.py"
    spec = importlib.util.spec_from_file_location("hit_at_3", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_matching_rules(h3):
    assert h3.matches("installment_act:art16-p2", "installment_act:art16")
    assert h3.matches("installment_act:art16", "installment_act:art16-p2")
    assert not h3.matches("installment_act:art160", "installment_act:art16")
    assert h3.matches("pilates_terms:art7", "pilates_terms:")
    assert h3.apply_alias("civil_act:art479", {"civil_act": "civil_code"}) == "civil_code:art479"
    assert h3.matches("installment_act:art16-p2#p1", "installment_act:art16")  # 검색기 청크 ID


def test_gold_presence_respects_as_of(h3):
    corpus = {"terms:art9-p1": {"effective_from": "2026-07-20"}}
    assert h3.gold_in_corpus(["terms:art9"], corpus, "2026-12-18") == ["terms:art9"]
    assert h3.gold_in_corpus(["terms:art9"], corpus, "2026-05-01") == []


def test_mode_fallback_is_not_measured(h3):
    """hybrid가 임베딩 없이 bm25로 내려가면 hybrid 수치로 쓰지 않는다."""

    class Resp:
        def __init__(self, used):
            self.rows, self.mode_used, self.notes = [{"id": "a:art1"}], used, ["no key"]

    def fake(query, k, mode, applies_to=None, as_of=None):
        return Resp("bm25")

    data = {
        "name": "t",
        "version": 1,
        "questions": [
            {
                "id": "a",
                "question": "q",
                "answerable": True,
                "gold": ["a:art1"],
                "split": "dev",
                "domain": "pass",
                "filters": {"as_of": "2026-12-18"},
            }
        ],
    }
    r = h3.evaluate(fake, "fake", data, {"a:art1": {}}, ["bm25", "hybrid"], 3)
    assert r["modes"]["bm25"]["summary"]["all"]["hit@3"] == 1.0
    assert r["modes"]["hybrid"]["status"] == "not_measured"
    assert "bm25로 실행됨" in r["modes"]["hybrid"]["reason"]


def test_evaluate_with_fake_searcher(h3):
    corpus = {
        "installment_act:art16-p1": {"effective_from": "2026-01-01"},
        "civil_act:art479": {"effective_from": "2026-01-01"},
        "terms:art1": {"effective_from": "2026-07-20"},
    }
    data = {
        "name": "t",
        "version": 1,
        "questions": [
            {
                "id": "a",
                "question": "항변",
                "answerable": True,
                "gold": ["installment_act:art16"],
                "split": "dev",
                "domain": "pass",
                "filters": {"as_of": "2026-12-18"},
            },
            {
                "id": "b",
                "question": "충당",
                "answerable": True,
                "gold": ["civil_act:art479"],
                "split": "holdout",
                "domain": "loan",
                "filters": {"as_of": "2026-12-18"},
            },
            {
                "id": "c",
                "question": "없음",
                "answerable": True,
                "gold": ["nope:art1"],
                "split": "dev",
                "domain": "loan",
                "filters": {"as_of": "2026-12-18"},
            },
            {
                "id": "n",
                "question": "세금",
                "answerable": False,
                "gold": [],
                "split": "dev",
                "domain": "pass",
                "filters": {"as_of": "2026-05-01"},
            },
        ],
    }
    answers = {
        "항변": ["x:art1", "installment_act:art16-p1"],  # rank 2
        "충당": ["x:art1", "x:art2", "x:art3"],  # miss
        "세금": ["terms:art1"],  # 근거 없는데 반환 + 시행 전 판본
    }

    def fake(query, k, mode, applies_to=None, as_of=None):
        if mode == "dense":
            raise RuntimeError("no embedding key")
        return [
            {"id": i, "score": 1.0, "effective_from": corpus.get(i, {}).get("effective_from")}
            for i in answers.get(query, [])
        ]

    r = h3.evaluate(fake, "fake", data, corpus, ["bm25", "dense"], 3)
    assert r["modes"]["dense"]["status"] == "not_measured"
    s = r["modes"]["bm25"]["summary"]["all"]
    assert s["n_scored"] == 2 and s["gold_missing"] == ["c"]
    assert s["hit@3"] == 0.5 and s["mrr@3"] == 0.25
    assert s["no_evidence_wrong_return_rate"] == 1.0
    assert s["effective_violation_rows"] == 1
    kinds = {f["id"]: f["kind"] for f in r["modes"]["bm25"]["failures"]}
    assert kinds == {"b": "miss", "n": "no_evidence_returned"}
    assert "미측정" in h3.to_markdown(r)


def test_evaluate_without_searcher(h3):
    data = {"name": "t", "version": 1, "questions": []}
    r = h3.evaluate(None, "모듈 없음", data, {}, ["bm25"], 3)
    assert r["modes"]["bm25"] == {"status": "not_measured", "reason": "모듈 없음"}
