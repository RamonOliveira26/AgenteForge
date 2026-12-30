import json
from time import monotonic
from typing import Any

import pytest
from model_server import serve

from packages.models.base import GenerationError, Request, Result, Usage
from packages.models.ollama import Ollama

DIGEST = "a" * 64


def respond(route: str, payload: dict[str, Any], auth: str) -> tuple[int, str]:
    if route == "/api/chat":
        assert payload["options"]["num_predict"] == 40
        assert not auth and payload["format"] == "json"
        return 200, "\n".join(
            json.dumps(row)
            for row in [
                {"model": "lab", "message": {"content": "{"}, "done": False},
                {
                    "model": "lab",
                    "message": {"content": "}"},
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 9,
                    "eval_count": 2,
                },
            ]
        )
    return 200, json.dumps(
        {
            "/api/version": {"version": "fixture"},
            "/api/tags": {"models": [{"name": "lab", "size": 512, "digest": DIGEST}]},
            "/api/show": {"capabilities": ["completion"]},
        }[route]
    )


def test_local_wire() -> None:
    with serve(respond) as url:
        adapter = Ollama("lab", DIGEST, endpoint=url)
        assert adapter.probe().version == "fixture"
        request = Request("json", "[]", "lab", monotonic() + 20, limit=40)
        result = adapter.generate(request)
        assert result.parsed == {} and result.done.usage == Usage(9, 2)
        assert result.done.model == "lab@" + DIGEST
        # Streaming starts an independent HTTP generation with its own deadline.
        streamed = Request("json", "[]", "lab", monotonic() + 20, limit=40)
        last = list(adapter.stream(streamed))[-1]
        assert isinstance(last, Result) and last.done == result.done
        with pytest.raises(GenerationError, match="timeout"):
            adapter.generate(Request("json", "[]", "lab", monotonic() - 1, limit=40))
        with pytest.raises(GenerationError, match="policy"):
            Ollama("lab", "b" * 64, endpoint=url).probe()


def test_local_allowlist() -> None:
    for endpoint in (
        "http://127.0.0.1:1@elsewhere",
        "https://elsewhere",
        "http://ollama:11434/path",
    ):
        with pytest.raises(GenerationError, match="policy"):
            Ollama("lab", DIGEST, endpoint=endpoint)
    with pytest.raises(GenerationError, match="policy"):
        Ollama("model:cloud", DIGEST)
