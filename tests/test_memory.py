import pytest

from businessos.store import Store


def test_memory_limits(tmp_path):
    store = Store(tmp_path / 'queue.sqlite3')
    store.init()
    for key, value in [('', 'x'), ('x' * 101, 'x'), ('x', 'x' * 2001)]:
        with pytest.raises(ValueError):
            store.put_memory(key, value)
    for i in range(100):
        store.put_memory(str(i), 'dato')
    with pytest.raises(ValueError):
        store.put_memory('extra', 'dato')
    store.put_memory('0', 'actualizado')
    assert Store(store.path).context(0)['memoria']['0'] == 'actualizado'
    assert len(store.context(0)['memoria']) == 100
