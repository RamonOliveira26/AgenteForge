"""Server-owned Chat Completions v1 configuration with no implicit remote access."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import SecretStr

from packages.models.base import Adapter, Delta, Done, Finish, GenerationError, Request, Usage


@dataclass(frozen=True)
class HostedConfig:
    endpoint: str
    model_version: str
    region: str
    allowed_regions: frozenset[str]
    token: SecretStr = field(repr=False)
    profile: Literal["test", "lab", "staging", "production"] = "test"
    authorized: bool = False
    json_mode: bool = False
    allowed_origins: frozenset[str] = frozenset()


class Hosted(Adapter):
    def __init__(self, config: HostedConfig) -> None:
        super().__init__()
        if config.profile == "test":
            allowed = bool(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", config.endpoint))
        else:
            allowed = (
                config.authorized
                and config.endpoint in config.allowed_origins
                and bool(re.fullmatch(r"https://[a-z0-9.-]+", config.endpoint))
            )
        if not allowed or not config.region or config.region not in config.allowed_regions:
            raise GenerationError("policy")
        if not config.token.get_secret_value() or not config.model_version:
            raise GenerationError("authorization")
        self.config = config

    def events(self, request: Request) -> Iterator[Delta | Done]:
        cfg = self.config
        if request.model != cfg.model_version or (request.output == "json" and not cfg.json_mode):
            raise GenerationError("policy")
        body = {
            "model": request.model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": request.limit,
            "store": False,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
        }
        if request.output == "json":
            body["response_format"] = {"type": "json_object"}
        key = {"Authorization": "Bearer " + cfg.token.get_secret_value()}
        usage = None
        finish: Finish | None = None
        try:
            with httpx.stream(
                "POST",
                cfg.endpoint + "/v1/chat/completions",
                json=body,
                headers=key,
                trust_env=False,
                follow_redirects=False,
                timeout=request.remaining(self.clock()),
            ) as response:
                if response.status_code in (401, 403):
                    raise GenerationError("authorization")
                if response.status_code == 429:
                    raise GenerationError("capacity")
                if response.status_code >= 500:
                    raise GenerationError("unavailable")
                if response.status_code != 200:
                    raise GenerationError("invalid_request")
                for line in response.iter_lines():
                    request.remaining(self.clock())
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        if not finish:
                            raise GenerationError("truncated")
                        yield Done(request.model, finish, usage)
                        return
                    part = json.loads(payload)
                    if part.get("model") != request.model:
                        raise GenerationError("policy")
                    if meta := part.get("usage"):
                        usage = Usage(int(meta["prompt_tokens"]), int(meta["completion_tokens"]))
                    for option in part["choices"]:
                        if finish or option["index"] != 0:
                            raise GenerationError("invalid_json")
                        value = option["delta"].get("content")
                        if value:
                            if not isinstance(value, str):
                                raise GenerationError("invalid_json")
                            yield Delta(value)
                        reason = option.get("finish_reason")
                        if reason is not None:
                            finish = (
                                "stop"
                                if reason == "stop"
                                else "length"
                                if reason == "length"
                                else "filtered"
                            )
        except httpx.TimeoutException:
            raise GenerationError("timeout") from None
        except httpx.HTTPError:
            raise GenerationError("unavailable") from None
        except (AttributeError, ValueError, TypeError, KeyError):
            raise GenerationError("invalid_json") from None
