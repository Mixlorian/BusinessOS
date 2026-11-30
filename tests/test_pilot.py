from businessos.pilot import TASKS, seed
from businessos.store import Store


def test_pilot(tmp_path):
    store = Store(tmp_path / "queue.sqlite3")
    store.init()
    store.set_stop(True)
    assert seed(store) == []
    store.set_stop(False)
    assert len(seed(store)) == len(TASKS)
    assert seed(store) == []
    first = store.claim()
    assert first["agent"] == "00"
    assert first["timeout"] == 1800
    assert first["max_attempts"] == 2
    assert store.claim() is None
    store.finish(first, result="OK")
    assert store.claim()["agent"] == "07"
