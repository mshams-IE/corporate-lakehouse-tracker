"""Cloudera AI Inference (OpenAI-compatible, NVIDIA NIM) client."""

import asyncio
import json
import logging
import re
from typing import Any, AsyncIterator, Callable

import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings

logger = logging.getLogger(__name__)

_semaphores: dict[int, asyncio.Semaphore] = {}


class InferenceError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _semaphore() -> asyncio.Semaphore:
    loop_id = id(asyncio.get_running_loop())
    sem = _semaphores.get(loop_id)
    if sem is None:
        _semaphores.clear()
        sem = _semaphores[loop_id] = asyncio.Semaphore(max(1, get_settings().caii_max_concurrency))
    return sem


def bearer_token() -> str | None:
    """Re-read on every call: the Workbench rotates /tmp/jwt."""
    settings = get_settings()
    jwt_path = settings.caii_jwt_path
    if jwt_path.exists():
        try:
            token = json.loads(jwt_path.read_text())["access_token"]
            if token:
                return token
        except (json.JSONDecodeError, KeyError, OSError, TypeError):
            pass
    return settings.cdp_token


def connection_info() -> dict:
    s = get_settings()
    return {
        "endpoint": s.caii_base_url,
        "model": s.caii_model,
        "configured": bool(s.caii_base_url and s.caii_model),
        "embed_configured": bool(s.caii_embed_base_url and s.caii_embed_model),
        "token_source": "jwt" if s.caii_jwt_path.exists() else ("CDP_TOKEN" if s.cdp_token else "none"),
    }


def _client() -> httpx.AsyncClient:
    s = get_settings()
    verify: Any = s.caii_ca_bundle if s.caii_ca_bundle else True
    return httpx.AsyncClient(timeout=60.0, verify=verify)


def _headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    token = bearer_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _hint(status: int) -> str:
    if status in (401, 403):
        return f"Inference HTTP {status}: no access. The app owner's token (/tmp/jwt or CDP_TOKEN) needs access to the endpoint."
    if status == 404:
        return "Inference HTTP 404: check that CAII_BASE_URL ends in /v1 and CAII_MODEL matches the endpoint's model name."
    if status == 503:
        return "The model endpoint is still scaling up or has no ready replicas. Retry in a minute."
    return f"Inference HTTP {status}: check the Cloudera AI Inference endpoint and model name."


def _require_configured() -> None:
    s = get_settings()
    if not s.caii_base_url or not s.caii_model:
        raise InferenceError("Set CAII_BASE_URL and CAII_MODEL to enable AI features.", 400)


async def _post(client: httpx.AsyncClient, url: str, body: dict) -> httpx.Response:
    """POST with a 401 token re-read and backoff on 429/503."""
    reread = False
    delays = [2, 5, 12]
    attempt = 0
    while True:
        try:
            resp = await client.post(url, headers=_headers(), json=body)
        except httpx.HTTPError:
            raise InferenceError("Could not reach Cloudera AI Inference. Check CAII_BASE_URL and network egress.", 502)
        if resp.status_code == 401 and not reread:
            reread = True
            continue
        if resp.status_code in (429, 503) and attempt < len(delays):
            await asyncio.sleep(delays[attempt])
            attempt += 1
            continue
        return resp


_REASONING_KEYS = ("reasoning_content", "reasoning", "reasoning_text", "thinking", "thought")


def _text_from_part(part: Any) -> str:
    if isinstance(part, str):
        return part
    if isinstance(part, dict):
        for key in ("text", "content", "output", "value"):
            val = part.get(key)
            if isinstance(val, str):
                return val
        if isinstance(part.get("type"), str):
            nested = part.get(part["type"])
            if isinstance(nested, str):
                return nested
    return ""


def _text_from_content_field(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks = [_text_from_part(p).strip() for p in content]
        return "\n".join(c for c in chunks if c)
    return ""


def _text_from_reasoning_fields(message: dict) -> str:
    chunks: list[str] = []
    for key in _REASONING_KEYS:
        val = message.get(key)
        if isinstance(val, str) and val.strip():
            chunks.append(val.strip())
        elif isinstance(val, list):
            for part in val:
                t = _text_from_part(part).strip()
                if t:
                    chunks.append(t)
    return "\n".join(chunks)


def _extract_completion_text(choice_or_message: Any, *, strip: bool = True) -> str:
    """Read assistant text from OpenAI-style choices, messages, or stream deltas."""
    if not isinstance(choice_or_message, dict):
        return ""

    def _finish(text: str) -> str:
        if not text:
            return ""
        return text.strip() if strip else text

    container = choice_or_message
    message = choice_or_message
    if "message" in choice_or_message:
        message = choice_or_message["message"]
    elif "delta" in choice_or_message:
        message = choice_or_message["delta"]

    legacy_text = choice_or_message.get("text")
    if isinstance(legacy_text, str) and legacy_text:
        return _finish(legacy_text)

    raw_content = message.get("content")
    if isinstance(raw_content, str):
        if raw_content or not strip:
            return _finish(raw_content)
    else:
        answer = _text_from_content_field(raw_content)
        if answer or (not strip and raw_content):
            return _finish(answer)

    reasoning = _text_from_reasoning_fields(message)
    if reasoning.strip():
        return _finish(reasoning)

    for key in ("output", "generated_text", "completion"):
        val = container.get(key) if key in container else message.get(key)
        if isinstance(val, str) and val:
            return _finish(val)

    return ""


def _completion_shape_hint(data: dict) -> str:
    """Summarize a chat-completion body for debugging (no credentials or raw payloads)."""
    try:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return "response had no choices"
        first = choices[0] if isinstance(choices[0], dict) else {}
        msg = first.get("message") or first.get("delta") or {}
        if not isinstance(msg, dict):
            return "choice had no message object"
        keys = sorted(k for k in msg if k != "role")
        content = msg.get("content")
        hint = f"message keys={keys}, content_type={type(content).__name__}"
        if isinstance(content, list):
            kinds = []
            for part in content[:6]:
                if isinstance(part, dict):
                    kinds.append(part.get("type") or sorted(part.keys())[:3])
                else:
                    kinds.append(type(part).__name__)
            hint += f", content_parts={kinds}"
        present = [k for k in (*_REASONING_KEYS, "text") if msg.get(k) or first.get(k)]
        if present:
            hint += f", also_present={present}"
        return hint
    except (TypeError, AttributeError):
        return "could not summarize response shape"


def _chat_attempts(body: dict, schema: dict | None) -> list[dict]:
    attempts: list[dict] = []
    if schema:
        attempts.append({**body, "response_format": {"type": "json_schema", "json_schema": {"name": schema["name"], "schema": schema["schema"]}}})
        attempts.append({**body, "nvext": {"guided_json": schema["schema"]}})
    attempts.append(body)
    return attempts


async def complete(messages: list[dict], *, schema: dict | None = None, max_tokens: int = 4096, temperature: float = 0.2) -> str:
    _require_configured()
    settings = get_settings()
    url = settings.caii_base_url.rstrip("/") + "/chat/completions"
    body: dict[str, Any] = {"model": settings.caii_model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    async with _semaphore():
        async with _client() as client:
            last = ""
            for attempt_body in _chat_attempts(body, schema):
                resp = await _post(client, url, attempt_body)
                if resp.status_code in (401, 403, 404, 429, 503):
                    raise InferenceError(_hint(resp.status_code), resp.status_code if resp.status_code != 401 else 502)
                if not resp.is_success:
                    last = _hint(resp.status_code)
                    logger.info("Inference attempt failed with HTTP %s", resp.status_code)
                    continue
                payload = resp.json()
                try:
                    choice = payload["choices"][0]
                except (KeyError, IndexError, TypeError):
                    last = f"Empty completion from model ({_completion_shape_hint(payload)})."
                    continue
                content = _extract_completion_text(choice)
                if content.strip():
                    return content.strip()
                last = f"Empty completion from model ({_completion_shape_hint(payload)})."
            raise InferenceError(last or "Inference failed.", 502)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json(raw: str) -> Any:
    text = _FENCE.sub("", raw.strip()).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
        if not starts:
            raise
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[start : end + 1])


async def complete_json(
    messages: list[dict],
    model: type[BaseModel],
    *,
    validate: Callable[[Any], None] | None = None,
    max_tokens: int = 4096,
) -> Any:
    """Structured output: schema-constrained call, Pydantic validation, caller checks, one repair retry."""
    schema = {"name": model.__name__, "schema": model.model_json_schema()}
    raw = await complete(messages, schema=schema, max_tokens=max_tokens)
    error = ""
    for attempt in range(2):
        try:
            parsed = model.model_validate(extract_json(raw))
            if validate:
                validate(parsed)
            return parsed
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            error = str(exc)[:600]
            if attempt == 1:
                break
            raw = await complete(
                [
                    *messages,
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"That output was rejected: {error}\nReturn only valid JSON that matches the schema. No markdown."},
                ],
                schema=schema,
                max_tokens=max_tokens,
            )
    raise InferenceError(f"The model returned output that could not be validated ({error}). Try again.", 502)


async def stream_complete(messages: list[dict], max_tokens: int = 2048) -> AsyncIterator[str]:
    _require_configured()
    settings = get_settings()
    url = settings.caii_base_url.rstrip("/") + "/chat/completions"
    body = {"model": settings.caii_model, "messages": messages, "stream": True, "max_tokens": max_tokens, "temperature": 0.2}
    async with _semaphore():
        async with _client() as client:
            try:
                async with client.stream("POST", url, headers=_headers(), json=body) as resp:
                    if not resp.is_success:
                        raise InferenceError(_hint(resp.status_code), resp.status_code if resp.status_code != 401 else 502)
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            chunk = json.loads(payload).get("choices", [{}])[0]
                            delta = _extract_completion_text(chunk, strip=False)
                        except (json.JSONDecodeError, IndexError, AttributeError, TypeError):
                            continue
                        if delta:
                            yield delta
            except httpx.HTTPError:
                raise InferenceError("Could not reach Cloudera AI Inference. Check CAII_BASE_URL and network egress.", 502)


async def embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    if not (s.caii_embed_base_url and s.caii_embed_model):
        raise InferenceError("Embedding endpoint is not configured.", 400)
    url = s.caii_embed_base_url.rstrip("/") + "/embeddings"
    async with _semaphore():
        async with _client() as client:
            resp = await _post(client, url, {"model": s.caii_embed_model, "input": texts, "input_type": "query"})
            if not resp.is_success:
                raise InferenceError(_hint(resp.status_code), 502)
            return [d["embedding"] for d in resp.json()["data"]]
