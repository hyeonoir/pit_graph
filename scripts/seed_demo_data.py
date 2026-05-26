from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH, connect, initialize_schema
from pipelines.canonicalization import aliases_for_seed
from pipelines.dq_checks import run_dq_checks
from pipelines.feature_builder import build_related_stock_features


RUN_ID = "seed_demo_2024"


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _price_known_at(day: pd.Timestamp) -> datetime:
    return datetime.combine(day.date(), time(21, 0, 0))


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def reset_database(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    path = Path(db_path)
    if path.exists():
        path.unlink()
    wal = path.with_suffix(path.suffix + ".wal")
    if wal.exists():
        wal.unlink()
    initialize_schema(path)


def seed_companies_and_aliases(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    companies = [
        ("NVDA.US", "NVDA.US", "NVIDIA Corporation", "NASDAQ", "Information Technology", "Semiconductors", "United States", True),
        ("AMD.US", "AMD.US", "Advanced Micro Devices, Inc.", "NASDAQ", "Information Technology", "Semiconductors", "United States", True),
        ("TSM.US", "TSM.US", "Taiwan Semiconductor Manufacturing Company", "NYSE", "Information Technology", "Semiconductor Foundry", "Taiwan", True),
        ("ASML.US", "ASML.US", "ASML Holding N.V.", "NASDAQ", "Information Technology", "Semiconductor Equipment", "Netherlands", True),
        ("AVGO.US", "AVGO.US", "Broadcom Inc.", "NASDAQ", "Information Technology", "Semiconductors", "United States", True),
        ("MSFT.US", "MSFT.US", "Microsoft Corporation", "NASDAQ", "Information Technology", "Cloud Infrastructure", "United States", True),
        ("GOOGL.US", "GOOGL.US", "Alphabet Inc.", "NASDAQ", "Communication Services", "Cloud and AI Platforms", "United States", True),
        ("AAPL.US", "AAPL.US", "Apple Inc.", "NASDAQ", "Information Technology", "Consumer Devices", "United States", True),
        ("AMZN.US", "AMZN.US", "Amazon.com, Inc.", "NASDAQ", "Consumer Discretionary", "Cloud Infrastructure", "United States", True),
        ("META.US", "META.US", "Meta Platforms, Inc.", "NASDAQ", "Communication Services", "Social Platforms", "United States", True),
        ("SAMSUNG_ELECTRONICS", None, "Samsung Electronics", "KRX", "Information Technology", "Memory Semiconductors", "South Korea", False),
        ("SK_HYNIX", None, "SK hynix", "KRX", "Information Technology", "Memory Semiconductors", "South Korea", False),
    ]
    with connect(db_path) as con:
        con.executemany("INSERT INTO companies VALUES (?, ?, ?, ?, ?, ?, ?, ?)", companies)
        con.executemany("INSERT INTO entity_aliases VALUES (?, ?, ?, ?, ?)", aliases_for_seed())


def seed_prices(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2024-01-01", "2024-12-31")
    base_prices = {
        "NVDA.US": 49.5,
        "AMD.US": 147.0,
        "TSM.US": 101.0,
        "ASML.US": 745.0,
        "AVGO.US": 111.0,
        "MSFT.US": 375.0,
        "GOOGL.US": 139.0,
        "AAPL.US": 184.0,
        "AMZN.US": 151.0,
        "META.US": 355.0,
    }
    betas = {
        "NVDA.US": (1.65, 0.35, 0.18),
        "AMD.US": (1.30, 0.18, 0.12),
        "TSM.US": (1.05, 0.28, 0.08),
        "ASML.US": (1.00, 0.32, 0.05),
        "AVGO.US": (1.10, 0.24, 0.12),
        "MSFT.US": (0.55, 0.10, 0.32),
        "GOOGL.US": (0.45, 0.07, 0.28),
        "AAPL.US": (0.20, 0.05, 0.10),
        "AMZN.US": (0.45, 0.08, 0.30),
        "META.US": (0.50, 0.06, 0.26),
    }
    prices = {ticker: price for ticker, price in base_prices.items()}
    rows = []
    for i, day in enumerate(dates):
        market = rng.normal(0.00045, 0.006)
        ai_semi = rng.normal(0.0012, 0.013)
        cloud_capex = rng.normal(0.0008, 0.009)
        export_control = -0.028 if day.date().isoformat() == "2024-06-21" else 0.0
        packaging_supply = 0.018 if day.date().isoformat() in {"2024-04-18", "2024-08-09"} else 0.0
        for ticker, base in base_prices.items():
            ai_beta, equipment_beta, cloud_beta = betas[ticker]
            idio = rng.normal(0.0, 0.009 if ticker in {"NVDA.US", "AMD.US"} else 0.006)
            drift = 0.00025
            shock = ai_beta * ai_semi + equipment_beta * packaging_supply + cloud_beta * cloud_capex + market + idio + drift
            if ticker in {"NVDA.US", "AMD.US", "TSM.US", "ASML.US", "AVGO.US"}:
                shock += 0.65 * export_control
            prices[ticker] = max(prices[ticker] * float(np.exp(shock)), base * 0.4)
            adjusted_close = round(prices[ticker], 2)
            close = round(adjusted_close * (1.0 + rng.normal(0, 0.0015)), 2)
            open_price = round(close * (1.0 + rng.normal(0, 0.006)), 2)
            high = round(max(open_price, close) * (1.0 + abs(rng.normal(0.006, 0.004))), 2)
            low = round(min(open_price, close) * (1.0 - abs(rng.normal(0.006, 0.004))), 2)
            volume = int((8_000_000 + abs(rng.normal(0, 3_000_000))) * (1.8 if ticker in {"NVDA.US", "AMD.US"} else 1.0))
            known_at = _price_known_at(day)
            rows.append(
                (
                    ticker,
                    day.date(),
                    open_price,
                    high,
                    low,
                    close,
                    adjusted_close,
                    volume,
                    "synthetic_seed_eod",
                    known_at,
                    known_at,
                    known_at + timedelta(minutes=5),
                )
            )
    with connect(db_path) as con:
        con.executemany("INSERT INTO prices_eod VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def seed_events_news_and_graph(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    scenarios = [
        {
            "article_id": "art_2024_001_nvda_gpu_demand",
            "title": "NVIDIA signals strong AI GPU demand as hyperscalers expand accelerator clusters",
            "published_at": "2024-02-22 13:30:00",
            "known_at": "2024-02-22 13:45:00",
            "tickers": ["NVDA.US", "TSM.US", "MSFT.US", "AMZN.US"],
            "sentiment": 0.82,
            "event_id": "evt_2024_001_nvda_gpu_demand",
            "event_type": "guidance",
            "event_date": "2024-02-22",
            "summary": "NVIDIA described broad AI GPU demand from hyperscale customers and constrained accelerator supply.",
            "confidence": 0.94,
            "entities": [("NVDA.US", "subject"), ("TSM.US", "supplier"), ("MSFT.US", "customer"), ("AMZN.US", "customer")],
            "edges": [
                ("TSM.US", "Company", "SUPPLIES_TO", "NVDA.US", "Company", "TSM advanced-node manufacturing supports NVIDIA AI accelerator supply."),
                ("NVDA.US", "Company", "PRODUCES", "PRODUCT_AI_GPU", "Product", "NVIDIA AI GPUs are the direct product exposure in the event."),
                ("NVDA.US", "Company", "EXPOSED_TO_THEME", "THEME_AI_ACCELERATORS", "Theme", "NVIDIA is exposed to the AI accelerator demand theme."),
                ("MSFT.US", "Company", "CUSTOMER_OF", "NVDA.US", "Company", "Microsoft is represented as a major AI infrastructure GPU customer."),
                ("AMZN.US", "Company", "CUSTOMER_OF", "NVDA.US", "Company", "AWS demand is linked to NVIDIA accelerator procurement."),
            ],
        },
        {
            "article_id": "art_2024_002_tsm_packaging",
            "title": "TSMC expands advanced packaging capacity for AI accelerators",
            "published_at": "2024-04-18 10:20:00",
            "known_at": "2024-04-18 10:40:00",
            "tickers": ["TSM.US", "NVDA.US", "AMD.US", "AVGO.US"],
            "sentiment": 0.71,
            "event_id": "evt_2024_002_tsm_packaging",
            "event_type": "supply_chain",
            "event_date": "2024-04-18",
            "summary": "TSMC expanded advanced packaging capacity to address AI accelerator demand and supply bottlenecks.",
            "confidence": 0.91,
            "entities": [("TSM.US", "subject"), ("NVDA.US", "customer"), ("AMD.US", "customer"), ("AVGO.US", "customer")],
            "edges": [
                ("TSM.US", "Company", "INVESTS_IN", "TECH_ADVANCED_PACKAGING", "Technology", "TSMC capacity investment targets advanced packaging bottlenecks."),
                ("TSM.US", "Company", "SUPPLIES_TO", "AMD.US", "Company", "AMD AI accelerators depend on leading foundry and packaging supply."),
                ("TSM.US", "Company", "SUPPLIES_TO", "AVGO.US", "Company", "Broadcom custom AI silicon benefits from advanced packaging availability."),
                ("TSM.US", "Company", "EXPOSED_TO_THEME", "THEME_FOUNDRY_DEPENDENCY", "Theme", "TSMC is the foundry dependency node for AI accelerators."),
                ("AMD.US", "Company", "EXPOSED_TO_THEME", "THEME_AI_ACCELERATORS", "Theme", "AMD shares the AI accelerator theme."),
            ],
        },
        {
            "article_id": "art_2024_003_asml_lithography",
            "title": "ASML lithography demand rises with leading-edge semiconductor capex",
            "published_at": "2024-04-24 12:00:00",
            "known_at": "2024-04-24 12:25:00",
            "tickers": ["ASML.US", "TSM.US", "NVDA.US"],
            "sentiment": 0.64,
            "event_id": "evt_2024_003_asml_lithography",
            "event_type": "capex",
            "event_date": "2024-04-24",
            "summary": "ASML saw stronger lithography demand tied to leading-edge semiconductor capacity expansion.",
            "confidence": 0.88,
            "entities": [("ASML.US", "subject"), ("TSM.US", "customer"), ("NVDA.US", "beneficiary")],
            "edges": [
                ("ASML.US", "Company", "PRODUCES", "PRODUCT_EUV_TOOLS", "Product", "ASML produces EUV lithography tools required for leading-edge fabs."),
                ("TSM.US", "Company", "CUSTOMER_OF", "ASML.US", "Company", "TSMC depends on ASML equipment for leading-edge capacity."),
                ("ASML.US", "Company", "EXPOSED_TO_THEME", "THEME_LITHOGRAPHY_BOTTLENECK", "Theme", "ASML is tied to the lithography bottleneck theme."),
                ("NVDA.US", "Company", "EXPOSED_TO_THEME", "THEME_FOUNDRY_DEPENDENCY", "Theme", "NVIDIA is exposed to foundry capacity constraints."),
            ],
        },
        {
            "article_id": "art_2024_004_msft_ai_infra",
            "title": "Microsoft increases AI infrastructure spending for cloud training workloads",
            "published_at": "2024-05-01 14:00:00",
            "known_at": "2024-05-01 14:25:00",
            "tickers": ["MSFT.US", "NVDA.US", "AMD.US"],
            "sentiment": 0.77,
            "event_id": "evt_2024_004_msft_ai_infra",
            "event_type": "cloud_ai_infra",
            "event_date": "2024-05-01",
            "summary": "Microsoft raised AI infrastructure spending to expand cloud training and inference capacity.",
            "confidence": 0.92,
            "entities": [("MSFT.US", "subject"), ("NVDA.US", "supplier"), ("AMD.US", "supplier")],
            "edges": [
                ("MSFT.US", "Company", "INVESTS_IN", "THEME_CLOUD_AI_CAPEX", "Theme", "Microsoft increased AI infrastructure capex."),
                ("MSFT.US", "Company", "CUSTOMER_OF", "AMD.US", "Company", "Microsoft is a potential customer for competitive AI accelerators."),
                ("NVDA.US", "Company", "EXPOSED_TO_THEME", "THEME_CLOUD_AI_CAPEX", "Theme", "NVIDIA demand is linked to hyperscaler AI infrastructure spending."),
                ("AMD.US", "Company", "EXPOSED_TO_THEME", "THEME_CLOUD_AI_CAPEX", "Theme", "AMD accelerator demand is linked to cloud AI capex."),
            ],
        },
        {
            "article_id": "art_2024_005_amd_accelerator",
            "title": "AMD launches competitive AI accelerator platform for hyperscaler inference",
            "published_at": "2024-06-03 15:10:00",
            "known_at": "2024-06-03 15:35:00",
            "tickers": ["AMD.US", "NVDA.US", "TSM.US", "MSFT.US"],
            "sentiment": 0.69,
            "event_id": "evt_2024_005_amd_accelerator",
            "event_type": "product_launch",
            "event_date": "2024-06-03",
            "summary": "AMD launched a competitive AI accelerator aimed at hyperscaler inference workloads.",
            "confidence": 0.9,
            "entities": [("AMD.US", "subject"), ("NVDA.US", "competitor"), ("TSM.US", "supplier"), ("MSFT.US", "customer")],
            "edges": [
                ("AMD.US", "Company", "PRODUCES", "PRODUCT_AI_ACCELERATOR", "Product", "AMD launched a competitive AI accelerator platform."),
                ("AMD.US", "Company", "COMPETES_WITH", "NVDA.US", "Company", "AMD competes with NVIDIA in AI accelerators."),
                ("TSM.US", "Company", "SUPPLIES_TO", "AMD.US", "Company", "TSMC supplies manufacturing capacity for AMD accelerators."),
                ("AMD.US", "Company", "EXPOSED_TO_THEME", "THEME_AI_ACCELERATORS", "Theme", "AMD has direct AI accelerator exposure."),
            ],
        },
        {
            "article_id": "art_2024_006_export_controls",
            "title": "Export-control update raises risk across the AI semiconductor supply chain",
            "published_at": "2024-06-21 16:00:00",
            "known_at": "2024-06-21 16:20:00",
            "tickers": ["NVDA.US", "AMD.US", "TSM.US", "ASML.US"],
            "sentiment": -0.62,
            "event_id": "evt_2024_006_export_controls",
            "event_type": "export_control",
            "event_date": "2024-06-21",
            "summary": "A regulatory export-control update increased uncertainty for AI semiconductor shipments and equipment demand.",
            "confidence": 0.87,
            "entities": [("NVDA.US", "risk_exposed"), ("AMD.US", "risk_exposed"), ("TSM.US", "risk_exposed"), ("ASML.US", "risk_exposed")],
            "edges": [
                ("NVDA.US", "Company", "AFFECTED_BY_EVENT", "evt_2024_006_export_controls", "Event", "NVIDIA is exposed to export-control constraints."),
                ("AMD.US", "Company", "AFFECTED_BY_EVENT", "evt_2024_006_export_controls", "Event", "AMD is exposed to export-control constraints."),
                ("ASML.US", "Company", "AFFECTED_BY_EVENT", "evt_2024_006_export_controls", "Event", "ASML equipment demand is exposed to export controls."),
                ("TSM.US", "Company", "AFFECTED_BY_EVENT", "evt_2024_006_export_controls", "Event", "TSMC supply-chain planning is exposed to export controls."),
            ],
        },
        {
            "article_id": "art_2024_007_broadcom_custom_ai",
            "title": "Broadcom benefits from custom AI accelerator demand at large cloud customers",
            "published_at": "2024-08-09 11:35:00",
            "known_at": "2024-08-09 11:55:00",
            "tickers": ["AVGO.US", "GOOGL.US", "META.US", "TSM.US"],
            "sentiment": 0.73,
            "event_id": "evt_2024_007_broadcom_custom_ai",
            "event_type": "supply_chain",
            "event_date": "2024-08-09",
            "summary": "Broadcom benefited from custom AI accelerator demand from large cloud and platform customers.",
            "confidence": 0.89,
            "entities": [("AVGO.US", "subject"), ("GOOGL.US", "customer"), ("META.US", "customer"), ("TSM.US", "supplier")],
            "edges": [
                ("AVGO.US", "Company", "PRODUCES", "PRODUCT_CUSTOM_AI_ASIC", "Product", "Broadcom produces custom AI accelerator silicon."),
                ("GOOGL.US", "Company", "CUSTOMER_OF", "AVGO.US", "Company", "Google is represented as a custom AI silicon customer."),
                ("META.US", "Company", "CUSTOMER_OF", "AVGO.US", "Company", "Meta is represented as a custom AI silicon customer."),
                ("AVGO.US", "Company", "EXPOSED_TO_THEME", "THEME_CUSTOM_AI_SILICON", "Theme", "Broadcom is exposed to custom AI silicon demand."),
                ("TSM.US", "Company", "SUPPLIES_TO", "AVGO.US", "Company", "TSMC foundry capacity supports Broadcom custom silicon."),
            ],
        },
        {
            "article_id": "art_2024_008_meta_amzn_capex",
            "title": "Meta and Amazon increase AI capex for inference and training clusters",
            "published_at": "2024-09-26 13:05:00",
            "known_at": "2024-09-26 13:25:00",
            "tickers": ["META.US", "AMZN.US", "NVDA.US", "AVGO.US"],
            "sentiment": 0.68,
            "event_id": "evt_2024_008_meta_amzn_capex",
            "event_type": "cloud_ai_infra",
            "event_date": "2024-09-26",
            "summary": "Meta and Amazon increased AI capex for inference and training clusters.",
            "confidence": 0.9,
            "entities": [("META.US", "subject"), ("AMZN.US", "subject"), ("NVDA.US", "supplier"), ("AVGO.US", "supplier")],
            "edges": [
                ("META.US", "Company", "INVESTS_IN", "THEME_CLOUD_AI_CAPEX", "Theme", "Meta increased AI infrastructure spending."),
                ("AMZN.US", "Company", "INVESTS_IN", "THEME_CLOUD_AI_CAPEX", "Theme", "Amazon increased AI infrastructure spending."),
                ("META.US", "Company", "CUSTOMER_OF", "NVDA.US", "Company", "Meta AI capex links to NVIDIA accelerator demand."),
                ("AMZN.US", "Company", "CUSTOMER_OF", "AVGO.US", "Company", "Amazon AI capex links to custom AI silicon demand."),
            ],
        },
        {
            "article_id": "art_2024_009_apple_on_device_ai",
            "title": "Apple announces on-device AI initiatives that may lift advanced memory demand",
            "published_at": "2024-10-14 15:45:00",
            "known_at": "2024-10-14 16:05:00",
            "tickers": ["AAPL.US", "TSM.US", "NVDA.US"],
            "sentiment": 0.52,
            "event_id": "evt_2024_009_apple_on_device_ai",
            "event_type": "product_launch",
            "event_date": "2024-10-14",
            "summary": "Apple announced on-device AI initiatives, highlighting edge AI and advanced memory requirements.",
            "confidence": 0.82,
            "entities": [("AAPL.US", "subject"), ("TSM.US", "supplier"), ("NVDA.US", "mentioned")],
            "edges": [
                ("AAPL.US", "Company", "USES_TECHNOLOGY", "TECH_ON_DEVICE_AI", "Technology", "Apple on-device AI initiatives use edge AI technology."),
                ("AAPL.US", "Company", "CUSTOMER_OF", "TSM.US", "Company", "Apple depends on TSMC manufacturing for advanced devices."),
                ("AAPL.US", "Company", "EXPOSED_TO_THEME", "THEME_ON_DEVICE_AI", "Theme", "Apple is exposed to on-device AI adoption."),
            ],
        },
        {
            "article_id": "art_2024_010_google_tpu",
            "title": "Google expands TPU and AI infrastructure roadmap for cloud customers",
            "published_at": "2024-11-07 12:10:00",
            "known_at": "2024-11-07 12:30:00",
            "tickers": ["GOOGL.US", "AVGO.US", "NVDA.US", "TSM.US"],
            "sentiment": 0.66,
            "event_id": "evt_2024_010_google_tpu",
            "event_type": "cloud_ai_infra",
            "event_date": "2024-11-07",
            "summary": "Google expanded TPU and AI infrastructure plans for cloud customers.",
            "confidence": 0.88,
            "entities": [("GOOGL.US", "subject"), ("AVGO.US", "partner"), ("NVDA.US", "competitor"), ("TSM.US", "supplier")],
            "edges": [
                ("GOOGL.US", "Company", "PRODUCES", "PRODUCT_TPU", "Product", "Google expands TPU infrastructure for AI workloads."),
                ("GOOGL.US", "Company", "PARTNERS_WITH", "AVGO.US", "Company", "Google and Broadcom are linked through custom TPU silicon."),
                ("GOOGL.US", "Company", "EXPOSED_TO_THEME", "THEME_CLOUD_AI_CAPEX", "Theme", "Google AI infrastructure expansion is part of cloud AI capex."),
                ("TSM.US", "Company", "SUPPLIES_TO", "GOOGL.US", "Company", "TSMC foundry capacity supports custom AI silicon programs."),
            ],
        },
    ]

    articles = []
    article_tickers = []
    events = []
    event_entities = []
    edges = []
    for index, scenario in enumerate(scenarios, start=1):
        content = (
            f"{scenario['summary']} The article discusses AI semiconductor supply-chain exposure, "
            "GPU demand, cloud capex, foundry dependency, and institutional point-in-time evidence."
        )
        published_at = _ts(scenario["published_at"])
        known_at = _ts(scenario["known_at"])
        ingested_at = known_at + timedelta(minutes=5)
        articles.append(
            (
                scenario["article_id"],
                scenario["title"],
                content,
                published_at,
                known_at,
                f"https://example.local/research/{scenario['article_id']}",
                "synthetic_seed_news",
                _hash(content),
                scenario["sentiment"],
                ingested_at,
            )
        )
        for ticker in scenario["tickers"]:
            article_tickers.append((scenario["article_id"], ticker))
        events.append(
            (
                scenario["event_id"],
                scenario["event_type"],
                datetime.fromisoformat(scenario["event_date"]).date(),
                published_at,
                published_at,
                known_at,
                scenario["summary"],
                scenario["confidence"],
                scenario["article_id"],
            )
        )
        for canonical_id, role in scenario["entities"]:
            event_entities.append((scenario["event_id"], canonical_id, role))
        for edge_index, edge in enumerate(scenario["edges"], start=1):
            subject_id, subject_type, relation, object_id, object_type, evidence_text = edge
            edges.append(
                (
                    f"edge_{index:03d}_{edge_index:02d}",
                    subject_id,
                    subject_type,
                    relation,
                    object_id,
                    object_type,
                    scenario["event_id"],
                    scenario["article_id"],
                    evidence_text,
                    scenario["confidence"],
                    datetime.fromisoformat(scenario["event_date"]).date(),
                    published_at,
                    known_at,
                    ingested_at,
                    known_at,
                    None,
                )
            )

    sector_edges = []
    sector_map = {
        "NVDA.US": "INDUSTRY_SEMICONDUCTORS",
        "AMD.US": "INDUSTRY_SEMICONDUCTORS",
        "TSM.US": "INDUSTRY_FOUNDRY",
        "ASML.US": "INDUSTRY_SEMICONDUCTOR_EQUIPMENT",
        "AVGO.US": "INDUSTRY_SEMICONDUCTORS",
        "MSFT.US": "INDUSTRY_CLOUD_INFRA",
        "GOOGL.US": "INDUSTRY_CLOUD_INFRA",
        "AAPL.US": "INDUSTRY_CONSUMER_AI_DEVICES",
        "AMZN.US": "INDUSTRY_CLOUD_INFRA",
        "META.US": "INDUSTRY_AI_PLATFORMS",
    }
    for index, (ticker, industry) in enumerate(sector_map.items(), start=1):
        sector_edges.append(
            (
                f"edge_sector_{index:03d}",
                ticker,
                "Company",
                "BELONGS_TO_SECTOR",
                industry,
                "Industry",
                "evt_2024_001_nvda_gpu_demand",
                "art_2024_001_nvda_gpu_demand",
                f"{ticker} belongs to the seeded {industry.lower().replace('_', ' ')} industry node.",
                1.0,
                datetime.fromisoformat("2024-01-01").date(),
                _ts("2024-01-01 00:00:00"),
                _ts("2024-01-01 00:00:00"),
                _ts("2024-01-01 00:05:00"),
                _ts("2024-01-01 00:00:00"),
                None,
            )
        )
    edges.extend(sector_edges)

    with connect(db_path) as con:
        con.executemany("INSERT INTO news_articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", articles)
        con.executemany("INSERT INTO article_tickers VALUES (?, ?)", article_tickers)
        con.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", events)
        con.executemany("INSERT INTO event_entities VALUES (?, ?, ?)", event_entities)
        con.executemany("INSERT INTO kg_edges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", edges)


def seed_features_and_quality(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    as_of_values = [
        "2024-03-29 22:00:00",
        "2024-06-28 22:00:00",
        "2024-09-30 22:00:00",
        "2024-12-31 22:00:00",
    ]
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    with connect(db_path) as con:
        con.execute(
            "INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?)",
            [
                RUN_ID,
                "seeded_pit_demo_pipeline",
                "RUNNING",
                started_at,
                None,
                json.dumps({"date_range": ["2024-01-01", "2024-12-31"], "mode": "seeded"}),
            ],
        )
    for as_of_ts in as_of_values:
        build_related_stock_features(db_path, as_of_ts, RUN_ID)
    checks = run_dq_checks(db_path, RUN_ID)
    status = "SUCCESS" if all(check["status"] == "PASS" for check in checks) else "FAILED"
    with connect(db_path) as con:
        con.execute(
            "UPDATE pipeline_runs SET status = ?, finished_at = ? WHERE run_id = ?",
            [status, datetime.now(timezone.utc).replace(tzinfo=None), RUN_ID],
        )


def seed_database(db_path: str | Path = DEFAULT_DB_PATH) -> Path:
    path = Path(db_path)
    reset_database(path)
    seed_companies_and_aliases(path)
    seed_prices(path)
    seed_events_news_and_graph(path)
    seed_features_and_quality(path)
    return path


if __name__ == "__main__":
    output_path = seed_database()
    print(f"Seeded DuckDB demo database at {output_path}")
