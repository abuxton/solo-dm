"""Model clients: the protocol the engine uses, Ollama, and a scripted fake for tests."""

from __future__ import annotations

from typing import Any, Protocol

import ollama


class ModelUnavailable(RuntimeError):
    """Ollama cannot be reached, or the configured model is not pulled."""


class ModelClient(Protocol):
    def generate(self, messages: list[dict], schema: dict | None = None) -> str: ...


class OllamaClient:
    def __init__(
        self,
        host: str,
        model: str,
        temperature: float,
        num_ctx: int,
        think: bool | None = None,
    ) -> None:
        self.host = host
        self.model = model
        self.think = think
        self._think_unsupported = False
        self.options: dict[str, Any] = {"temperature": temperature, "num_ctx": num_ctx}
        self._client = ollama.Client(host=host)

    def preflight(self) -> None:
        try:
            listing = self._client.list()
        except Exception as exc:  # connection errors surface as several types
            raise ModelUnavailable(
                f"Cannot reach Ollama at {self.host} — is it running? (ollama serve)"
            ) from exc
        names = {m.model for m in listing.models}
        wanted = {self.model} if ":" in self.model else {self.model, f"{self.model}:latest"}
        if not names & wanted:
            raise ModelUnavailable(
                f"Model '{self.model}' is not pulled — run: ollama pull {self.model}"
            )

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "format": schema,
            "options": self.options,
        }
        if self.think is not None and not self._think_unsupported:
            kwargs["think"] = self.think
        try:
            response = self._client.chat(**kwargs)
        except ollama.ResponseError as exc:
            if "think" not in kwargs or "thinking" not in str(exc).lower():
                raise
            # Non-thinking models reject the flag: remember, and carry on without it.
            self._think_unsupported = True
            del kwargs["think"]
            response = self._client.chat(**kwargs)
        return response.message.content or ""


class ScriptedClient:
    """Returns canned replies in order and records every call."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[list[dict], dict | None]] = []

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        self.calls.append((messages, schema))
        if not self.replies:
            raise AssertionError("ScriptedClient exhausted")
        return self.replies.pop(0)
