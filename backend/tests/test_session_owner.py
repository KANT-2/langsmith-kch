"""세션 → owner_id · 세션 끝 알림 (환불 데이터 삭제와 연결). 그 밖은 test_session.py."""

from pathlib import Path

from app.session import SessionRegistry, owner_for

FIX = Path(__file__).parent / "fixtures"


def test_owner_for_is_stable_and_not_the_session_id():
    assert owner_for("s1") == owner_for("s1") != owner_for("s2")
    assert "s1" not in owner_for("s1") and owner_for("s1").startswith("guest-")


def test_drop_notifies_listeners_with_owner():
    reg = SessionRegistry(FIX, ttl_s=100, max_sessions=10)
    dropped = []
    reg.add_drop_listener(dropped.append)
    sid, _ = reg.create()
    assert reg.drop(sid) is True and reg.drop(sid) is False
    assert dropped == [owner_for(sid)]


def test_expiry_notifies_used_and_fresh_sessions():
    t = [0.0]
    reg = SessionRegistry(FIX, ttl_s=100, max_sessions=10, fresh_ttl_s=10, clock=lambda: t[0])
    dropped = []
    reg.add_drop_listener(dropped.append)
    used, _ = reg.create()
    fresh, _ = reg.create()
    assert reg.get(used) is not None
    t[0] = 11  # 안 쓴 세션만 짧게 만료
    assert reg.get(used) is not None and reg.get(fresh) is None
    t[0] = 112
    assert reg.get(used) is None
    assert dropped == [owner_for(fresh), owner_for(used)]


def test_capacity_full_still_notifies_expired_first():
    t = [0.0]
    reg = SessionRegistry(FIX, ttl_s=10, max_sessions=1, clock=lambda: t[0])
    dropped = []
    reg.add_drop_listener(dropped.append)
    old, _ = reg.create()
    t[0] = 20
    new, _ = reg.create()  # 만료된 자리를 비우고 새로 만든다
    assert dropped == [owner_for(old)] and reg.get(new) is not None
