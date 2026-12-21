"""3. S05 목표 쌍: 같은 승계 공지에서 목표(계속 이용 / 끝내고 싶음 / 미설정)만 바꿨을 때
사용자에게 보이는 결과(요약·체크리스트·요청서·다음 행동)가 달라지는지.

기대: 목표별 차이가 화면에 보인다. 계약 사실·근거(인용)는 같아야 한다.
"""

from scripts.p0_repro._common import client, notice, verdict

BODY = "정정: B스튜디오가 회원권을 승계합니다. 남은 횟수는 그대로 이용 가능합니다."
OVR = {"payment": {"installment": {"months": 2, "paid_count": 2, "next_billing_on": None}}}
seen = {}
for goal in ["continue_using", "want_to_end", None]:
    with client(OVR, grounded=True) as (c, _):
        if goal:
            c.put("/api/passes/pass-a/preference", json={"goal": goal})
        k = notice(c, BODY)
    visible = (
        k.get("summary"),
        tuple(k.get("checklist") or []),
        tuple((d["route"], d["title"], d["body"]) for d in k["_drafts"]),
    )
    cites = tuple(
        sorted((x["source_id"], x.get("article")) for d in k["_drafts"] for x in d["citations"])
    )
    seen[str(goal)] = (visible, cites)
    print(
        f"goal={goal}: {k.get('decision')} {k.get('reasons')} "
        f"초안 {len(k['_drafts'])}건 · 요약={k.get('summary')!r}"
    )
vis = {v[0] for v in seen.values()}
cit = {v[1] for v in seen.values()}
print("화면 결과 종류 수:", len(vis), "(1이면 세 목표가 글자까지 같음) / 인용 종류 수:", len(cit))
verdict(len(vis) > 1 and len(cit) == 1)
