import json
import logging
import os
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings

logger = logging.getLogger(__name__)


class InferenceError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def bearer_token() -> str | None:
    settings = get_settings()
    jwt_path = settings.caii_jwt_path
    if jwt_path.exists():
        try:
            return json.loads(jwt_path.read_text())["access_token"]
        except (json.JSONDecodeError, KeyError, OSError):
            pass
    return settings.cdp_token


def connection_info() -> dict:
    s = get_settings()
    configured = bool(s.caii_base_url and s.caii_model)
    return {
        "endpoint": s.caii_base_url,
        "model": s.caii_model,
        "configured": configured,
        "embed_configured": bool(s.caii_embed_base_url and s.caii_embed_model),
    }


def _client() -> httpx.AsyncClient:
    s = get_settings()
    verify = s.caii_ca_bundle if s.caii_ca_bundle else True
    return httpx.AsyncClient(timeout=50.0, verify=verify)


async def complete(messages: list[dict], *, schema: dict | None = None, max_tokens: int = 4096) -> str:
    settings = get_settings()
    if not settings.caii_base_url or not settings.caii_model:
        raise InferenceError("CAII_BASE_URL and CAII_MODEL must be set.", 400)
    token = bearer_token()
    url = settings.caii_base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    body: dict[str, Any] = {"model": settings.caii_model, "messages": messages, "max_tokens": max_tokens}
    attempts: list[dict] = []
    if schema:
        attempts.append({**body, "response_format": {"type": "json_schema", "json_schema": schema}})
        attempts.append(
            {
                **body,
                "extra_body": {"nvext": {"guided_json": json.dumps(schema)}},
            }
        )
    attempts.append(body)

    async with _client() as client:
        last_error = ""
        for attempt_body in attempts:
            for retry in range(3):
                try:
                    resp = await client.post(url, headers=headers, json=attempt_body)
                except httpx.HTTPError:
                    raise InferenceError(
                        "Could not reach Cloudera AI Inference. Check CAII_BASE_URL and network egress.",
                        502,
                    )
                if resp.status_code == 401 and retry == 0:
                    token = bearer_token()
                    if token:
                        headers["Authorization"] = f"Bearer {token}"
                    continue
                if resp.status_code == 429:
                    import asyncio

                    await asyncio.sleep(2 ** retry)
                    continue
                if resp.status_code == 503:
                    raise InferenceError("Model endpoint is scaling up. Retry in a minute.", 503)
                if not resp.is_success:
                    last_error = _hint(resp.status_code, resp.text)
                    break
                data = resp.json()
                content = data.get("choices", [{}])[0].get("message", {}).get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
                last_error = "Empty completion from model."
                break
        raise InferenceError(last_error or "Inference failed.", 502)


async def complete_json(messages: list[dict], model: type[BaseModel], *, repair: bool = True) -> BaseModel:
    raw = await complete(messages, schema={"name": model.__name__, "schema": model.model_json_schema()})
    text = raw.strip().replace("```json", "").replace("```", "")
    try:
        data = json.loads(text)
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        if not repair:
            raise InferenceError("Model returned invalid JSON.", 502)
        repair_messages = messages + [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": "Return only valid JSON matching the schema. No markdown."},
        ]
        raw2 = await complete(repair_messages)
        return model.model_validate(json.loads(raw2.strip().replace("```json", "").replace("```", "")))


async def stream_complete(messages: list[dict]) -> AsyncIterator[str]:
    settings = get_settings()
    if not settings.caii_base_url or not settings.caii_model:
        raise InferenceError("AI not configured.", 400)
    token = bearer_token()
    url = settings.caii_base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {"model": settings.caii_model, "messages": messages, "stream": True}
    async with _client() as client:
        async with client.stream("POST", url, headers=headers, json=body) as resp:
            if not resp.is_success:
                raise InferenceError(_hint(resp.status_code, await resp.aread()), resp.status_code)
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                payload = line[6:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                    delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content")
                    if delta:
                        yield delta
                except json.JSONDecodeError:
                    continue


def _hint(status: int, body: str) -> str:
    if status in (401, 403):
        return f"Inference HTTP {status}. Check /tmp/jwt or CDP_TOKEN and endpoint access."
    if status == 404:
        return f"Inference HTTP 404. Verify CAII_BASE_URL ends with /v1 and CAII_MODEL matches the endpoint."
    return f"Inference HTTP {status}. Check Cloudera AI Inference endpoint and model name."