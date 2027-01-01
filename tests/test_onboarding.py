import socket

import pytest
from check_ollama import main
from lab import verify_ports


@pytest.mark.parametrize("port", ["0", "22", "5173", "18180", "65536", "host:8100"])
def test_reject_invalid_api_port(port: str) -> None:
    with pytest.raises(ValueError):
        verify_ports("agentforge-lab", port)


def test_occupied_console() -> None:
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 5173))
            listener.listen()
        except OSError:
            pass
        with pytest.raises(RuntimeError, match="5173"):
            verify_ports("agentforge-lab", "8100")


def test_real_demo_refuses_missing_weights(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AF_LOCAL_MODEL", raising=False)
    monkeypatch.delenv("AF_LOCAL_DIGEST", raising=False)
    with pytest.raises(SystemExit, match="AF_LOCAL_MODEL"):
        main()
