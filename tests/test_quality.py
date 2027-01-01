import pytest
from quality import SUITES, suites_for


def test_defined_suites() -> None:
    assert "scripts/check_demo.py" in suites_for(1)
    with pytest.raises(ValueError):
        suites_for(0)
    with pytest.raises(ValueError):
        suites_for(11)
    assert suites_for(10) == [*suites_for(9), "scripts/check_freeze.py"]
    assert set(suites_for(8)) < set(suites_for(9))
    assert set(suites_for(7)) < set(suites_for(8))
    assert set(suites_for(6)) < set(suites_for(7))
    assert set(suites_for(5)) < set(suites_for(6))
    assert set(suites_for(4)) < set(suites_for(5))
    assert set(suites_for(3)) < set(suites_for(4))
    assert set(suites_for(2)) < set(suites_for(3))
    assert set(suites_for(1)) < set(suites_for(2))


def test_empty_phase_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(SUITES, 10, [])
    with pytest.raises(ValueError, match="Missing suites"):
        suites_for(10)
