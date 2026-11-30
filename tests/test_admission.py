import pytest

from businessos.director import admit
from businessos.store import Store


def test_admission(tmp_path):
    store = Store(tmp_path / "queue.sqlite3")
    store.init()
    plan = '[{"agent":"02","prompt":"Diseñar prototipo","priority":80}]'
    store.set_stop(True)
    assert admit(store, plan) == []
    store.set_stop(False)
    assert len(admit(store, plan)) == 1
    assert admit(store, plan) == []
    with pytest.raises(ValueError):
        admit(store, plan.replace('"02"', '"01"'))
    assert len(store.read("SELECT * FROM tasks")) == 1
