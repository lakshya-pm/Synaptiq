"""Language models. Gemini first, Groq as backup; None when neither can answer."""
import json
import logging
import re
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Usage, Workspace, utcnow
from app.services.events import use_quota

log = logging.getLogger("synaptiq.llm")
T = TypeVar("T", bound=BaseModel)
TIMEOUT = httpx.Timeout(60, connect=10)


def _parse[T: BaseModel](text: str, schema: type[T]) -> T:
    text = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip())
    return schema.model_validate(json.loads(text))


async def _gemini[T: BaseModel](client: httpx.AsyncClient, system: str, prompt: str, schema: type[T]) -> T:
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema.model_json_schema()}}
        },
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{s.gemini_model}:generateContent"
    res = await client.post(url, json=body, headers={"x-goog-api-key": s.gemini_api_key})
    if res.status_code == 400:  # a model that does not take a schema: the prompt already describes the JSON
        body.pop("generationConfig")
        res = await client.post(url, json=body, headers={"x-goog-api-key": s.gemini_api_key})
    res.raise_for_status()
    parts = res.json()["candidates"][0]["content"]["parts"]
    return _parse("".join(p.get("text", "") for p in parts if not p.get("thought")), schema)


async def _groq[T: BaseModel](client: httpx.AsyncClient, system: str, prompt: str, schema: type[T]) -> T:
    s = get_settings()
    res = await client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {s.groq_api_key}"},
        json={
            "model": s.groq_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
        },
    )
    res.raise_for_status()
    return _parse(res.json()["choices"][0]["message"]["content"], schema)


DEMO_LIMIT = 150  # AI requests one demo visitor can use


async def _within_quota(db: AsyncSession, workspace_id: int) -> bool:
    s = get_settings()
    if not await db.scalar(select(Workspace.is_demo).where(Workspace.id == workspace_id)):
        return await use_quota(db, workspace_id, "ai", s.ai_daily_limit)
    used = await db.scalar(
        select(func.coalesce(func.sum(Usage.count), 0)).join(Workspace, Workspace.id == Usage.workspace_id)
        .where(Workspace.is_demo, Usage.kind == "ai", Usage.day == utcnow().date().isoformat()))
    return used < s.demo_ai_daily_limit and await use_quota(db, workspace_id, "ai", DEMO_LIMIT)


async def ask[T: BaseModel](db: AsyncSession, workspace_id: int, system: str, prompt: str, schema: type[T]) -> T | None:
    """Answer in the shape of `schema`, or None. Callers must have an honest fallback for None."""
    s = get_settings()
    providers = [f for f, key in ((_gemini, s.gemini_api_key), (_groq, s.groq_api_key)) if key]
    if not providers:
        return None
    if not await _within_quota(db, workspace_id):
        log.warning("workspace %s reached its daily AI limit", workspace_id)
        return None
    prompt += f"\n\nAnswer with one JSON object matching this JSON Schema:\n{json.dumps(schema.model_json_schema())}"
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for provider in providers:
            try:
                return await provider(client, system, prompt, schema)
            except httpx.HTTPStatusError as exc:
                log.warning("%s answered %s", provider.__name__, exc.response.status_code)
            except (httpx.HTTPError, ValidationError, ValueError, KeyError, IndexError, TypeError) as exc:
                log.warning("%s failed: %s", provider.__name__, type(exc).__name__)
    return None
