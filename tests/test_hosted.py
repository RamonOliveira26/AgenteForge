import json
from dataclasses import replace
from time import monotonic
from typing import Any

import pytest
from model_server import serve
from pydantic import SecretStr

from packages.models.base import GenerationError, Request, Usage
from packages.models.hosted import Hosted, HostedConfig

CONFIG = HostedConfig(
    "http://127.0.0.1:1",
    "fixture-1",
    "lab",
    frozenset({"lab"}),
    SecretStr("synthetic"),
    json_mode=True,
)


@pytest.mark.parametrize(
    "status,error",
    [
        (200, ""),
        (206, "truncated"),
        (401, "authorization"),
        (429, "capacity"),
        (503, "unavailable"),
    ],
)
def test_hosted(status: int, error: str) -> None:
    def respond(route: str, payload: dict[str, Any], auth: str) -> tuple[int, str]:
        assert route == "/v1/chat/completions" and auth == "Bearer synthetic"
        assert "temperature" not in payload and payload["max_completion_tokens"] == 12
        assert payload["stream_options"]["include_usage"] and payload["store"] is False
        chunks = [
            {
                "model": "fixture-1",
                "choices": [{"index": 0, "delta": {"content": "{}"}, "finish_reason": "stop"}],
            },
            {
                "model": "fixture-1",
                "choices": [],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        ]
        stream = "".join("data: " + json.dumps(c) + "\n\n" for c in chunks)
        if status == 206:
            return 200, stream
        return status, stream + "data: [DONE]\n\n"

    with serve(respond) as url:
        provider = Hosted(replace(CONFIG, endpoint=url))
        req = Request("json", "[]", "fixture-1", monotonic() + 15, limit=12)
        if error:
            with pytest.raises(GenerationError, match=error):
                provider.generate(req)
        else:
            assert provider.generate(req).done.usage == Usage(3, 1)


def test_egress() -> None:
    assert "synthetic" not in repr(CONFIG)
    for cfg in (
        replace(CONFIG, profile="production"),
        replace(CONFIG, region="unknown"),
        replace(CONFIG, endpoint="https://example.org"),
    ):
        with pytest.raises(GenerationError, match="policy"):
            Hosted(cfg)
