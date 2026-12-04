"""AI provider abstraction.

- MockProvider: deterministic, offline, no credentials. Used for DEMO mode. Each call site supplies
  its own deterministic fallback, so mock output is reproducible and grounded in database data.
- GeminiProvider / OpenAIProvider: call the real REST APIs with JSON-schema structured output.

Live providers never silently fall back to mock output: failures raise AIProviderError.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)

HASH_EMBED_DIM = 256
_TOKEN_RE = re.compile(r"[a-z0-9؀-ۿ]+")


class AIProviderError(RuntimeError):
    pass


def json_schema_for(model: type[BaseModel]) -> dict:
    """Pydantic schema with $refs inlined and titles stripped (accepted by Gemini and OpenAI)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].split("/")[-1]])
            return {k: resolve(v) for k, v in node.items() if k not in ("title", "default")}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


def hash_embed(text: str) -> list[float]:
    """Deterministic feature-hashing embedding (unigrams + bigrams), L2-normalised.
    A real vector representation, not semantic like a neural model, but enables genuine
    cosine-similarity retrieval offline."""
    tokens = _TOKEN_RE.findall(text.lower())
    grams = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    vec = [0.0] * HASH_EMBED_DIM
    for g in grams:
        h = int(hashlib.md5(g.encode()).hexdigest(), 16)
        vec[h % HASH_EMBED_DIM] += 1.0 if (h >> 8) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class AIProvider:
    name = "base"
    is_live = False
    embedding_model = "hash-256"

    def structured(self, system: str, prompt: str, model: type[T], mock: Callable[[], T]) -> T:
        raise NotImplementedError

    def text(self, system: str, prompt: str, mock: Callable[[], str]) -> str:
        raise NotImplementedError

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [hash_embed(t) for t in texts]


class MockProvider(AIProvider):
    name = "mock"
    is_live = False

    def structured(self, system, prompt, model, mock):
        return mock()

    def text(self, system, prompt, mock):
        return mock()


class _HttpProvider(AIProvider):
    is_live = True
    timeout = httpx.Timeout(45.0, connect=10.0)

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise AIProviderError(f"{self.name} request failed: {type(exc).__name__}") from exc
        if resp.status_code >= 400:
            detail = resp.text[:300]
            raise AIProviderError(f"{self.name} API error {resp.status_code}: {detail}")
        return resp.json()

    def _validate(self, raw: str, model: type[T]) -> T:
        try:
            return model.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise AIProviderError(f"{self.name} returned output that failed schema validation") from exc


class GeminiProvider(_HttpProvider):
    name = "gemini"
    base = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: str, model: str, embedding_model: str):
        self.api_key, self.model, self.embedding_model = api_key, model, embedding_model

    @property
    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key, "content-type": "application/json"}

    def _generate(self, system: str, prompt: str, generation_config: dict) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, **generation_config},
        }
        data = self._post(f"{self.base}/models/{self.model}:generateContent", self._headers, body)
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError) as exc:
            raise AIProviderError("Gemini returned no candidates (possibly blocked by safety filters)") from exc

    def structured(self, system, prompt, model, mock):
        raw = self._generate(system, prompt, {
            "responseMimeType": "application/json",
            "responseJsonSchema": json_schema_for(model),
        })
        return self._validate(raw, model)

    def text(self, system, prompt, mock):
        return self._generate(system, prompt, {}).strip()

    def embed(self, texts):
        if not texts:
            return []
        reqs = [{"model": f"models/{self.embedding_model}", "content": {"parts": [{"text": t}]},
                 "outputDimensionality": 768} for t in texts]
        out: list[list[float]] = []
        for i in range(0, len(reqs), 100):
            data = self._post(f"{self.base}/models/{self.embedding_model}:batchEmbedContents",
                              self._headers, {"requests": reqs[i:i + 100]})
            out.extend(e["values"] for e in data.get("embeddings", []))
        return out


class OpenAIProvider(_HttpProvider):
    name = "openai"
    base = "https://api.openai.com/v1"

    def __init__(self, api_key: str, model: str, embedding_model: str):
        self.api_key, self.model, self.embedding_model = api_key, model, embedding_model

    @property
    def _headers(self) -> dict:
        return {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}

    def _chat(self, system: str, prompt: str, response_format: dict | None) -> str:
        body: dict = {
            "model": self.model,
            "temperature": 0.3,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if response_format:
            body["response_format"] = response_format
        data = self._post(f"{self.base}/chat/completions", self._headers, body)
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as exc:
            raise AIProviderError("OpenAI returned no choices") from exc

    def structured(self, system, prompt, model, mock):
        raw = self._chat(system, prompt, {
            "type": "json_schema",
            "json_schema": {"name": model.__name__, "schema": json_schema_for(model), "strict": False},
        })
        return self._validate(raw, model)

    def text(self, system, prompt, mock):
        return self._chat(system, prompt, None).strip()

    def embed(self, texts):
        if not texts:
            return []
        data = self._post(f"{self.base}/embeddings", self._headers,
                          {"model": self.embedding_model, "input": texts})
        return [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]


def get_provider() -> AIProvider:
    s = get_settings()
    choice = (s.ai_provider or "mock").lower()
    if choice == "gemini" and s.gemini_api_key:
        return GeminiProvider(s.gemini_api_key, s.gemini_model, s.gemini_embedding_model)
    if choice == "openai" and s.openai_api_key:
        return OpenAIProvider(s.openai_api_key, s.openai_model, s.openai_embedding_model)
    if choice in ("gemini", "openai"):
        log.warning("AI_PROVIDER=%s but its API key is missing; using deterministic mock provider", choice)
    return MockProvider()


def provider_status() -> dict:
    p = get_provider()
    return {"provider": p.name, "live": p.is_live, "embedding_model": p.embedding_model}
