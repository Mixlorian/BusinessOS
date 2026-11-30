import pytest

from businessos.director import preview
from businessos.store import Store


class Runner:
    def run(self, prompt, timeout, interrupted):
        assert "Resultados:" in prompt
        assert timeout == 300
        assert not interrupted()
        return '[{"agent":"03","prompt":"Revisar costes","priority":80}]'


def test_preview(tmp_path):
    store = Store(tmp_path / "queue.sqlite3")
    store.init()
    task = store.add("00", "Plan", 1, [], 1, 10, 0)
    with pytest.raises(ValueError):
        preview(store, Runner())
    claimed = store.claim()
    assert claimed["id"] == task
    store.finish(claimed, result="Plan terminado")
    before = store.read("SELECT * FROM tasks")
    assert preview(store, Runner())[0].agent == "03"
    assert store.read("SELECT * FROM tasks") == before
    store.set_stop(True)
    with pytest.raises(ValueError):
        preview(store, Runner())
