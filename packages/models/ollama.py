"""Local-only Ollama chat. Require an installed, pinned, completion-capable model."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass

import httpx

from packages.models.base import Adapter, Delta, Done, GenerationError, Request, Usage


@dataclass(frozen=True)
class Inventory:
    version: str
    model: str
    digest: str
    size: int
    capabilities: tuple[str, ...]


class Ollama(Adapter):
    def __init__(
        self, model: str, digest: str, *, endpoint: str = "http://127.0.0.1:11434"
    ) -> None:
        super().__init__()
        if endpoint != "http://ollama:11434" and not re.fullmatch(
            r"http://127\.0\.0\.1:[1-9]\d{0,4}", endpoint
        ):
            raise GenerationError("policy")
        if not re.fullmatch("[a-zA-Z0-9._:-]{1,128}", model) or "cloud" in model.lower():
            raise GenerationError("policy")
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise GenerationError("policy")
        self.model = model
        self.digest = digest
        self.endpoint = endpoint

    def probe(self, timeout: float = 5) -> Inventory:
        try:
            with httpx.Client(base_url=self.endpoint, timeout=timeout, trust_env=False) as client:
                version = client.get("/api/version").raise_for_status().json()["version"]
                models = client.get("/api/tags").raise_for_status().json()["models"]
                row = next((item for item in models if item["name"] == self.model), None)
                if not row or row["digest"] != self.digest or row["size"] <= 0:
                    raise GenerationError("policy")
                details = (
                    client.post("/api/show", json={"model": self.model}).raise_for_status().json()
                )
                if details.get("remote_model") or details.get("remote_host"):
                    raise GenerationError("policy")
                caps = tuple(details["capabilities"])
                if "completion" not in caps:
                    raise GenerationError("capacity")
                return Inventory(version, self.model, self.digest, row["size"], caps)
        except httpx.TimeoutException:
            raise GenerationError("timeout") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise GenerationError("unavailable") from None

    def events(self, request: Request) -> Iterator[Delta | Done]:
        if request.model != self.model:
            raise GenerationError("policy")
        self.probe(min(5, request.remaining(self.clock())))
        body = {
            "model": self.model,
            "stream": True,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "options": {"temperature": request.temperature, "num_predict": request.limit},
            "keep_alive": 0,
        }
        if request.output == "json":
            body["format"] = "json"
        try:
            with httpx.stream(
                "POST",
                self.endpoint + "/api/chat",
                json=body,
                trust_env=False,
                timeout=request.remaining(self.clock()),
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    request.remaining(self.clock())
                    item = json.loads(line)
                    if "error" in item:
                        raise GenerationError("unavailable")
                    if item["model"] != self.model:
                        raise GenerationError("policy")
                    text = item["message"]["content"]
                    if not isinstance(text, str):
                        raise GenerationError("invalid_json")
                    if text:
                        yield Delta(text)
                    if item["done"] is True:
                        usage = None
                        if "prompt_eval_count" in item and "eval_count" in item:
                            usage = Usage(int(item["prompt_eval_count"]), int(item["eval_count"]))
                        yield Done(
                            self.model + "@" + self.digest,
                            "stop" if item.get("done_reason") == "stop" else "length",
                            usage,
                        )
                        return
        except httpx.TimeoutException:
            raise GenerationError("timeout") from None
        except httpx.HTTPError:
            raise GenerationError("unavailable") from None
        except (KeyError, ValueError, TypeError):
            raise GenerationError("invalid_json") from None
