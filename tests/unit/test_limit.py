import threading
from pathlib import Path

from mcp_curb.limit import LimitStore


def test_sliding_window(tmp_path: Path) -> None:
    store = LimitStore(tmp_path / "s.db")
    assert store.try_acquire("b", 2, 100, now=1000)
    assert store.try_acquire("b", 2, 100, now=1050)
    assert not store.try_acquire("b", 2, 100, now=1099)
    assert store.try_acquire("b", 2, 100, now=1101)  # the call at 1000 left the window
    assert store.usage("b", 100, now=1101).used == 2


def test_buckets_are_independent_and_resettable(tmp_path: Path) -> None:
    store = LimitStore(tmp_path / "s.db")
    store.try_acquire("a", 1, 100)
    assert store.try_acquire("b", 1, 100)
    assert not store.try_acquire("a", 1, 100)
    assert store.reset("a") == 1
    assert store.try_acquire("a", 1, 100)
    assert store.buckets() == ["a", "b"]


def test_persists_across_instances(tmp_path: Path) -> None:
    LimitStore(tmp_path / "s.db").try_acquire("a", 1, 3600)
    assert not LimitStore(tmp_path / "s.db").try_acquire("a", 1, 3600)


def test_concurrent_writers_never_exceed_max(tmp_path: Path) -> None:
    path = tmp_path / "s.db"
    LimitStore(path)
    results: list[bool] = []

    def worker() -> None:
        store = LimitStore(path)
        for _ in range(5):
            results.append(store.try_acquire("a", 10, 3600))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 10
    assert LimitStore(path).usage("a", 3600).used == 10
