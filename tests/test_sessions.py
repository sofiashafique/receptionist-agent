from app.sessions import SessionStore


def test_unknown_session_is_empty():
    assert SessionStore().get("nope") == []


def test_set_and_get():
    store = SessionStore()
    store.set("a", [{"role": "user", "content": "hi"}])
    assert store.get("a") == [{"role": "user", "content": "hi"}]


def test_oldest_session_evicted_at_capacity():
    store = SessionStore(capacity=2)
    store.set("a", [])
    store.set("b", [])
    store.set("c", [])
    assert len(store) == 2 and store.get("a") == []


def test_reading_a_session_keeps_it_alive():
    store = SessionStore(capacity=2)
    store.set("a", [{"role": "user", "content": "keep me"}])
    store.set("b", [])
    store.get("a")  # a is now most recently used
    store.set("c", [])
    assert store.get("a") == [{"role": "user", "content": "keep me"}]
    assert store.get("b") == []
