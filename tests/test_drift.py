import pytest

from packages.core.drift import Window, examine, observations


def day(i: int, **changes: object) -> Window:
    row = {
        "start": f"2026-02-{i:02}T00:00:00Z",
        "end": f"2026-02-{i + 1:02}T00:00:00Z",
        "revision": "f" * 64,
        "model": "synthetic",
        "strategy": "single",
        "environment": "lab",
        "n": 50,
        "supported": 48,
        "groups": {"queue": 40, "other": 10},
        "spend": "2.00",
        "currency": "BRL",
    }
    return Window.model_validate({**row, **changes})


def test_empty_small_or_mixed() -> None:
    for n in (0, 1, 29):
        assert observations(day(1), day(2, n=n, supported=n, groups={"other": n})) == {}
    for incompatible in (
        day(1),
        day(2, model="changed"),
        day(2, revision="a" * 64),
        day(2, strategy="multi"),
    ):
        with pytest.raises(ValueError):
            observations(day(1), incompatible)
    assert "spend" not in observations(day(1), day(2, currency="EUR"))
    assert "labeled_accuracy" not in observations(day(1), day(2))


def test_two_periods_and_deduplication() -> None:
    sequence = [
        day(i, supported=30, spend="2.50", groups={"queue": 10, "destination": 40})
        for i in (2, 3, 4)
    ]
    assert not examine(day(1), sequence[:1])
    assert not examine(day(1), [sequence[0], sequence[2]])
    changes = examine(day(1), [*sequence, day(5, n=0, supported=0, groups={}), day(6), day(7)])
    assert len(changes) == 6
    assert [r["state"] for r in changes] == ["firing"] * 3 + ["resolved"] * 3
    assert {r["indicator"] for r in changes} == {"spend", "mix", "support"}
    assert all(r["evidence"] == "observational" for r in changes)


def test_accuracy_only_on_labeled_sample() -> None:
    x = day(1, labeled_version="frozen", labeled=40, correct=38)
    y = day(2, labeled_version="frozen", labeled=40, correct=32)
    assert observations(x, y)["labeled_accuracy"]
    assert "labeled_accuracy" not in observations(
        x, day(2, labeled_version="other", labeled=40, correct=30)
    )
