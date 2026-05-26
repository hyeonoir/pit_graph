from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx
from dotenv import load_dotenv


load_dotenv()


@dataclass
class EODHDClient:
    api_key: str | None = None
    base_url: str = "https://eodhd.com/api"
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        self.api_key = self.api_key or os.getenv("EODHD_API_KEY")

    def _require_key(self) -> str:
        if not self.api_key:
            raise RuntimeError("EODHD_API_KEY is required for live EODHD ingestion.")
        return self.api_key

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        params = {**params, "api_token": self._require_key(), "fmt": "json"}
        with httpx.Client(base_url=self.base_url, timeout=self.timeout_seconds) as client:
            response = client.get(path, params=params)
            response.raise_for_status()
            return response.json()

    def historical_eod_prices(self, ticker: str, from_date: date, to_date: date) -> list[dict[str, Any]]:
        return self._get(f"/eod/{ticker}", {"from": from_date.isoformat(), "to": to_date.isoformat()})

    def financial_news(self, ticker: str, from_date: date, to_date: date, limit: int = 100) -> list[dict[str, Any]]:
        return self._get(
            "/news",
            {
                "s": ticker,
                "from": from_date.isoformat(),
                "to": to_date.isoformat(),
                "limit": limit,
            },
        )

    def corporate_actions(self, ticker: str, from_date: date, to_date: date) -> list[dict[str, Any]]:
        return self._get(
            f"/splits/{ticker}",
            {"from": from_date.isoformat(), "to": to_date.isoformat()},
        )
