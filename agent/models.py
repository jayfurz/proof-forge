"""
models.py — LLM client abstraction for multiple providers.
Supports OpenAI-compatible APIs, local vLLM, and Ollama.
"""

import os
import json
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Optional, Literal

ProviderType = Literal["openai", "vllm", "ollama", "openrouter", "deepseek"]


@dataclass
class LLMConfig:
    """Configuration for an LLM provider."""
    provider: ProviderType = "openrouter"
    model: str = "openrouter/auto"
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    temperature: float = 0.1
    max_tokens: int = 2048

    def __post_init__(self):
        if self.api_key is None:
            self.api_key = self._resolve_api_key()

    def _resolve_api_key(self) -> Optional[str]:
        env_map = {
            "openai": "OPENAI_API_KEY",
            "vllm": "VLLM_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "deepseek": "DEEPSEEK_API_KEY",
        }
        key = env_map.get(self.provider)
        if key:
            return os.environ.get(key)
        return None

    def _resolve_base_url(self) -> str:
        defaults = {
            "openai": "https://api.openai.com/v1",
            "vllm": os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1"),
            "ollama": os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
            "openrouter": "https://openrouter.ai/api/v1",
            "deepseek": "https://api.deepseek.com/v1",
        }
        return self.base_url or defaults.get(self.provider, "https://api.openai.com/v1")


@dataclass
class LLMResponse:
    """Response from an LLM completion request."""
    content: str
    model: str
    token_usage: dict = field(default_factory=dict)
    duration_ms: float = 0.0
    success: bool = True
    error: Optional[str] = None


def chat_completion(
    messages: list[dict[str, str]],
    config: Optional[LLMConfig] = None,
) -> LLMResponse:
    """
    Send a chat completion request to the configured LLM.

    Args:
        messages: List of {"role": "system"|"user"|"assistant", "content": "..."}
        config: LLM configuration or default.

    Returns:
        LLMResponse with the model's response.
    """
    import time

    if config is None:
        config = LLMConfig()

    base_url = config._resolve_base_url()
    url = f"{base_url}/chat/completions"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.api_key}",
    }

    body = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
    }

    start = time.time()
    try:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        duration_ms = (time.time() - start) * 1000
        content = result["choices"][0]["message"]["content"]
        usage = result.get("usage", {})

        return LLMResponse(
            content=content,
            model=result.get("model", config.model),
            token_usage=usage,
            duration_ms=duration_ms,
            success=True,
        )

    except urllib.error.HTTPError as e:
        duration_ms = (time.time() - start) * 1000
        error_body = e.read().decode("utf-8") if e.fp else str(e)
        return LLMResponse(
            content="",
            model=config.model,
            duration_ms=duration_ms,
            success=False,
            error=f"HTTP {e.code}: {error_body}",
        )
    except Exception as e:
        duration_ms = (time.time() - start) * 1000
        return LLMResponse(
            content="",
            model=config.model,
            duration_ms=duration_ms,
            success=False,
            error=str(e),
        )


def generate_proof(
    system_prompt: str,
    user_prompt: str,
    config: Optional[LLMConfig] = None,
) -> LLMResponse:
    """
    Convenience: generate a single-turn proof from system + user prompts.
    """
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    return chat_completion(messages, config)


def repair_proof(
    errors: str,
    code: str,
    system_prompt: str = "You are a Lean 4 proof expert.",
    repair_prompt: str = "",
    config: Optional[LLMConfig] = None,
) -> LLMResponse:
    """
    Send a repair request with error feedback.
    """
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": repair_prompt},
    ]
    return chat_completion(messages, config)
