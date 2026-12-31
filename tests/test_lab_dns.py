from pathlib import Path

import pytest
from kube_lab import Lab, wait_for_storage_dns


@pytest.mark.parametrize("failure", ["", "unavailable", "wrong-service"])
def test_storage_names_resolve_before_migrations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: str
) -> None:
    calls = []
    addresses = {"db": "10.42.0.2", "queue": "10.42.0.3"}

    def kubectl(self: Lab, *args: str, ns: str) -> str:
        calls.append((ns, args[0]))
        if args[0] == "wait":
            assert ns == "kube-system" and "deployment/coredns" in args
            if failure == "unavailable":
                raise RuntimeError("DNS unavailable")
            return "ready"
        assert ns == "promotion"
        if args[0] == "get":
            return addresses[args[2]]
        assert args[:3] == ("exec", "db", "--") and "getent hosts" in args[5]
        assert args[-1].endswith(".promotion.svc.cluster.local")
        key = args[-1].split(".")[0]
        return addresses["db" if failure else key] + "   " + key

    monkeypatch.setattr(Lab, "kubectl", kubectl)
    lab = Lab("af-0011223344", tmp_path)
    if failure:
        with pytest.raises(RuntimeError, match="DNS unavailable|Unexpected storage"):
            wait_for_storage_dns(lab, "promotion")
    else:
        wait_for_storage_dns(lab, "promotion")
    assert calls[0] == ("kube-system", "wait")
    assert len(calls) == (1 if failure == "unavailable" else 5)
