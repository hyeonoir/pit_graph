from __future__ import annotations

import re


ALIAS_TO_CANONICAL = {
    "nvidia": "NVDA.US",
    "nvidia corporation": "NVDA.US",
    "nvda": "NVDA.US",
    "nvda.us": "NVDA.US",
    "amd": "AMD.US",
    "advanced micro devices": "AMD.US",
    "amd.us": "AMD.US",
    "tsmc": "TSM.US",
    "taiwan semiconductor": "TSM.US",
    "taiwan semiconductor manufacturing": "TSM.US",
    "tsm": "TSM.US",
    "tsm.us": "TSM.US",
    "asml": "ASML.US",
    "asml holding": "ASML.US",
    "asml.us": "ASML.US",
    "broadcom": "AVGO.US",
    "avgo": "AVGO.US",
    "avgo.us": "AVGO.US",
    "microsoft": "MSFT.US",
    "msft": "MSFT.US",
    "msft.us": "MSFT.US",
    "google": "GOOGL.US",
    "alphabet": "GOOGL.US",
    "googl": "GOOGL.US",
    "googl.us": "GOOGL.US",
    "apple": "AAPL.US",
    "aapl": "AAPL.US",
    "aapl.us": "AAPL.US",
    "amazon": "AMZN.US",
    "aws": "AMZN.US",
    "amzn": "AMZN.US",
    "amzn.us": "AMZN.US",
    "meta": "META.US",
    "facebook": "META.US",
    "meta.us": "META.US",
    "samsung electronics": "SAMSUNG_ELECTRONICS",
    "sk hynix": "SK_HYNIX",
}


def normalize_alias(value: str) -> str:
    normalized = value.strip().lower()
    normalized = re.sub(r"[^\w.\s-]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def canonicalize(value: str) -> str | None:
    return ALIAS_TO_CANONICAL.get(normalize_alias(value))


def require_canonical(value: str) -> str:
    canonical = canonicalize(value)
    if canonical is None:
        raise ValueError(f"Unknown entity alias: {value}")
    return canonical


def aliases_for_seed() -> list[tuple[str, str, str, float, str]]:
    rows = []
    for alias, canonical_id in ALIAS_TO_CANONICAL.items():
        alias_type = "ticker" if "." in alias or alias.upper() == alias else "name"
        rows.append((alias, canonical_id, alias_type, 1.0, "seeded_alias_map"))
    return rows
