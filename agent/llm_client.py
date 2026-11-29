from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from .config import AgentConfig


@dataclass
class LLMResponse:
    text: str
    parsed_json: Optional[dict[str, Any]] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    model: str = "offline-rule-engine"


class LLMClient(ABC):
    @abstractmethod
    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        ...


class OpenAILLMClient(LLMClient):
    """
    Zero-dependency OpenAI Chat Completions client via stdlib urllib.
    Enforces strict network allowlist and retry/backoff (Section 19).
    """

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.endpoint = f"{config.openai_base_url.rstrip('/')}/chat/completions"

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if not self.config.is_url_allowed(self.endpoint):
            raise RuntimeError(f"LLM endpoint blocked by network allowlist: {self.endpoint}")
        if not self.config.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is missing for OpenAILLMClient.")

        payload: dict[str, Any] = {
            "model": self.config.openai_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.openai_api_key}",
        }

        last_err: Optional[Exception] = None
        for attempt in range(self.config.max_retries):
            req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.config.http_timeout_seconds) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    content = data["choices"][0]["message"]["content"]
                    usage = data.get("usage", {})
                    pt = int(usage.get("prompt_tokens", 0))
                    ct = int(usage.get("completion_tokens", 0))
                    # Approximate gpt-4o-mini cost tracking for Section 18 logs
                    cost = (pt * 0.15 + ct * 0.60) / 1_000_000.0
                    parsed = None
                    if expect_json:
                        try:
                            parsed = json.loads(content)
                        except ValueError:
                            parsed = None
                    return LLMResponse(
                        text=content,
                        parsed_json=parsed,
                        prompt_tokens=pt,
                        completion_tokens=ct,
                        estimated_cost_usd=round(cost, 6),
                        model=self.config.openai_model,
                    )
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
                last_err = exc
                time.sleep(self.config.retry_base_delay * (2**attempt))

        raise RuntimeError(f"OpenAILLMClient failed after retries: {last_err}")


class OfflineSalesLLM(LLMClient):
    """
    Deterministic offline LLM fallback so the full agent, simulator, guardrails,
    and deneme.py run with zero API keys or network access.
    """

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if expect_json:
            return LLMResponse(
                text=json.dumps({"mode": "offline_fallback"}),
                parsed_json={"mode": "offline_fallback"},
                model="offline-deterministic",
            )
        return LLMResponse(text=user_prompt, model="offline-deterministic")


def build_llm_client(config: AgentConfig) -> LLMClient:
    if config.llm_provider == "openai" and config.openai_api_key:
        return OpenAILLMClient(config)
    return OfflineSalesLLM()
