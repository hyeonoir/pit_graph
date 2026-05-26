from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Any

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, field_validator

from pipelines.canonicalization import canonicalize


load_dotenv()


EVENT_TYPES = {
    "earnings",
    "guidance",
    "product_launch",
    "partnership",
    "acquisition",
    "regulation",
    "macro",
    "litigation",
    "supply_chain",
    "capex",
    "analyst_rating",
    "management_change",
    "export_control",
    "cloud_ai_infra",
    "other",
}

RELATIONS = {
    "SUPPLIES_TO",
    "CUSTOMER_OF",
    "COMPETES_WITH",
    "PARTNERS_WITH",
    "ACQUIRES",
    "INVESTS_IN",
    "USES_TECHNOLOGY",
    "PRODUCES",
    "EXPOSED_TO_THEME",
    "AFFECTED_BY_EVENT",
    "BELONGS_TO_SECTOR",
    "ANNOUNCES",
    "MENTIONED_WITH",
    "OTHER",
}


class ExtractedEvent(BaseModel):
    event_type: str
    event_date: date
    announced_at: datetime | None = None
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    subject_entities: list[str]
    object_entities: list[str] = []
    tickers: list[str]
    source_article_id: str
    evidence_text: str

    @field_validator("event_type")
    @classmethod
    def allowed_event_type(cls, value: str) -> str:
        if value not in EVENT_TYPES:
            raise ValueError(f"Unsupported event_type: {value}")
        return value

    @field_validator("tickers")
    @classmethod
    def known_tickers_only(cls, values: list[str]) -> list[str]:
        return [value for value in values if canonicalize(value) is not None]


class ExtractedTriple(BaseModel):
    subject_name: str
    subject_type: str
    relation: str
    object_name: str
    object_type: str
    event_date: date
    published_at: datetime
    known_at: datetime
    source_article_id: str
    evidence_text: str
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("relation")
    @classmethod
    def allowed_relation(cls, value: str) -> str:
        if value not in RELATIONS:
            raise ValueError(f"Unsupported relation: {value}")
        return value


class ExtractionBatch(BaseModel):
    events: list[ExtractedEvent]
    triples: list[ExtractedTriple]


def parse_llm_json(payload: str) -> ExtractionBatch:
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("LLM response was not valid JSON.") from exc
    try:
        return ExtractionBatch.model_validate(parsed)
    except ValidationError as exc:
        raise ValueError(f"LLM response did not match extraction schema: {exc}") from exc


def _api_settings() -> tuple[str, str, str]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for live LLM extraction.")
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    return api_key, base_url, model


def _request_payload(article_id: str, title: str, content: str, model: str) -> dict[str, Any]:
    prompt = (
        "Extract only explicitly supported financial events and knowledge graph triples from the article. "
        "Return JSON only with this exact top-level shape: {\"events\": [], \"triples\": []}. "
        "For events, use fields event_type, event_date, announced_at, summary, confidence, "
        "subject_entities, object_entities, tickers, source_article_id, evidence_text. "
        "For triples, use fields subject_name, subject_type, relation, object_name, object_type, "
        "event_date, published_at, known_at, source_article_id, evidence_text, confidence. "
        f"Allowed event_type values: {sorted(EVENT_TYPES)}. "
        f"Allowed relation values: {sorted(RELATIONS)}. "
        "Only extract events relevant to AI semiconductors, GPU/accelerator demand, cloud AI infrastructure, "
        "foundry dependency, lithography, HBM or memory constraints, export controls, custom AI silicon, "
        "or hyperscaler AI capex. If the article is not relevant to these themes, return empty arrays. "
        "Do not hallucinate tickers; include a ticker/entity only if the text explicitly supports it "
        "and it maps to the known semiconductor/cloud universe. "
        "If evidence is weak, return empty arrays. "
        f"Article ID: {article_id}\nTitle: {title}\nContent: {content[:3500]}"
    )
    return {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a deterministic financial event extraction engine."},
            {"role": "user", "content": prompt},
        ],
    }


def extract_article_events(article_id: str, title: str, content: str, max_retries: int = 2) -> ExtractionBatch:
    api_key, base_url, model = _api_settings()
    last_error: Exception | None = None
    for _ in range(max_retries + 1):
        with httpx.Client(timeout=60.0) as client:
            response = client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=_request_payload(article_id, title, content, model),
            )
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"]
        try:
            return parse_llm_json(text)
        except ValueError as exc:
            last_error = exc
    raise ValueError(f"LLM extraction failed schema validation after retries: {last_error}")


async def async_extract_article_events(article_id: str, title: str, content: str, max_retries: int = 0) -> ExtractionBatch:
    api_key, base_url, model = _api_settings()
    last_error: Exception | None = None
    for _ in range(max_retries + 1):
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=_request_payload(article_id, title, content, model),
            )
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"]
        try:
            return parse_llm_json(text)
        except ValueError as exc:
            last_error = exc
    raise ValueError(f"LLM extraction failed schema validation after retries: {last_error}")
