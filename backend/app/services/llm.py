"""LLM client supporting Ollama (local) and Groq (hosted)."""

import json
import re
import time
from typing import Generator

import httpx

from backend.app.config import (
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    GROQ_BASE_URL,
    GROQ_MODEL,
    GROQ_API_KEY,
)


class LLMService:
    def __init__(self) -> None:
        self.provider = LLM_PROVIDER
        self.ollama_base_url = OLLAMA_BASE_URL.rstrip("/")
        self.ollama_model = OLLAMA_MODEL
        self.groq_base_url = GROQ_BASE_URL.rstrip("/")
        self.groq_model = GROQ_MODEL
        self.groq_api_key = GROQ_API_KEY

    def _groq_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.groq_api_key}",
            "Content-Type": "application/json",
        }

    def _parse_rate_limit_wait_seconds(self, headers: httpx.Headers, attempt: int) -> float:
        retry_after = headers.get("Retry-After")
        if retry_after:
            try:
                value = float(retry_after.strip())
                if value > 0:
                    return min(60.0, value)
            except Exception:
                pass

        # Groq docs expose these reset headers (examples: "7.66s", "2m59.56s").
        for key in ("x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
            raw = headers.get(key)
            if not raw:
                continue
            match = re.fullmatch(r"(?:(\d+)m)?([0-9]+(?:\.[0-9]+)?)s", raw.strip())
            if not match:
                continue
            minutes = int(match.group(1) or 0)
            seconds = float(match.group(2))
            wait_seconds = (minutes * 60) + seconds
            if wait_seconds > 0:
                return min(60.0, wait_seconds)

        return min(8.0, 2.0 ** attempt)

    def _groq_post_with_retry(self, payload: dict, timeout: float = 120.0, max_attempts: int = 3) -> httpx.Response:
        url = f"{self.groq_base_url}/chat/completions"
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(url, json=payload, headers=self._groq_headers())
                    if resp.status_code == 429 and attempt < max_attempts:
                        wait_seconds = self._parse_rate_limit_wait_seconds(resp.headers, attempt)
                        time.sleep(wait_seconds)
                        continue
                    resp.raise_for_status()
                    return resp
            except Exception as exc:
                last_error = exc
                if attempt < max_attempts:
                    time.sleep(min(8.0, 2.0 ** attempt))
                    continue
                raise

        if last_error:
            raise last_error
        raise RuntimeError("Groq request failed without a response")

    def _groq_stream_with_retry(self, payload: dict, timeout: float = 120.0, max_attempts: int = 3) -> httpx.Response:
        url = f"{self.groq_base_url}/chat/completions"

        for attempt in range(1, max_attempts + 1):
            with httpx.Client(timeout=timeout) as client:
                resp = client.build_request("POST", url, json=payload, headers=self._groq_headers())
                try:
                    stream = client.send(resp, stream=True)
                    if stream.status_code == 429 and attempt < max_attempts:
                        wait_seconds = self._parse_rate_limit_wait_seconds(stream.headers, attempt)
                        stream.close()
                        time.sleep(wait_seconds)
                        continue
                    stream.raise_for_status()
                    return stream
                except Exception:
                    if attempt < max_attempts:
                        time.sleep(min(8.0, 2.0 ** attempt))
                        continue
                    raise

        raise RuntimeError("Groq streaming request failed without a response")

    def chat_with_tools(self, messages: list[dict], tools: list[dict]) -> dict | None:
        """Call with tools (function calling). Returns the first tool call's parsed arguments or None."""
        if self.provider == "groq":
            if not self.groq_api_key:
                return None
            payload = {
                "model": self.groq_model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "required",
                "stream": False,
            }
            try:
                resp = self._groq_post_with_retry(payload, timeout=30.0)
                tool_calls = resp.json()["choices"][0]["message"].get("tool_calls", [])
                if tool_calls:
                    return json.loads(tool_calls[0]["function"]["arguments"])
            except Exception:
                pass
            return None

        # Ollama: attempt the same OpenAI-compatible tool call format
        url = f"{self.ollama_base_url}/api/chat"
        payload = {
            "model": self.ollama_model,
            "messages": messages,
            "tools": tools,
            "stream": False,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                tool_calls = resp.json().get("message", {}).get("tool_calls", [])
                if tool_calls:
                    return tool_calls[0].get("function", {}).get("arguments")
        except Exception:
            pass
        return None

    def chat(self, messages: list[dict]) -> str:
        """Blocking chat — returns full response string."""
        if self.provider == "groq":
            if not self.groq_api_key:
                raise RuntimeError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
            payload = {"model": self.groq_model, "messages": messages, "stream": False}
            resp = self._groq_post_with_retry(payload, timeout=120.0)
            return resp.json()["choices"][0]["message"]["content"]

        url = f"{self.ollama_base_url}/api/chat"
        payload = {"model": self.ollama_model, "messages": messages, "stream": False}
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()["message"]["content"]

    def stream_chat(self, messages: list[dict]) -> Generator[str, None, None]:
        """Streaming chat — yields text chunks as they arrive."""
        if self.provider == "groq":
            if not self.groq_api_key:
                raise RuntimeError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
            payload = {"model": self.groq_model, "messages": messages, "stream": True}
            with self._groq_stream_with_retry(payload, timeout=120.0) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[len("data:"):].strip()
                    if chunk == "[DONE]":
                        break
                    data = json.loads(chunk)
                    token = data.get("choices", [{}])[0].get("delta", {}).get("content", "")
                    if token:
                        yield token
            return

        url = f"{self.ollama_base_url}/api/chat"
        payload = {"model": self.ollama_model, "messages": messages, "stream": True}
        with httpx.stream("POST", url, json=payload, timeout=120.0) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if data.get("done"):
                    break
                token = data.get("message", {}).get("content", "")
                if token:
                    yield token

    def health(self) -> bool:
        """Return True if configured provider is reachable."""
        if self.provider == "groq":
            if not self.groq_api_key:
                return False
            try:
                with httpx.Client(timeout=8.0) as client:
                    r = client.get(f"{self.groq_base_url}/models", headers=self._groq_headers())
                    return r.status_code == 200
            except Exception:
                return False

        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.get(f"{self.ollama_base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list[str]:
        """Return model names for the active provider."""
        if self.provider == "groq":
            if not self.groq_api_key:
                return []
            try:
                with httpx.Client(timeout=10.0) as client:
                    r = client.get(f"{self.groq_base_url}/models", headers=self._groq_headers())
                    r.raise_for_status()
                    return [m["id"] for m in r.json().get("data", [])]
            except Exception:
                return []

        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(f"{self.ollama_base_url}/api/tags")
                r.raise_for_status()
                return [m["name"] for m in r.json().get("models", [])]
        except Exception:
            return []


llm_service = LLMService()
