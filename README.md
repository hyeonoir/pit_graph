# Grapher · 금융 뉴스에서 관련 종목까지

**“2024년 말에 엔비디아와 가장 관련이 깊었던 종목은 무엇이며, 어떤 근거로 그렇게 판단했을까?”**

Grapher는 AI 반도체 관련 10개 종목의 가격과 뉴스에서 이 질문에 답하는 배치 분석 데모다. 가격이 얼마나 비슷하게 움직였는지, 기사와 사건에 얼마나 자주 함께 등장했는지, 공급망 등으로 얼마나 가깝게 연결됐는지를 계산한다. 사용자는 순위에서 출발해 원문과 관계 경로를 따라갈 수 있다.

[공개 대시보드](https://hyeonoir.com/) · [실행](#quickstart) · [ERD](#erd) · [기사 분석](#nlp) · [점수 계산](#score) · [SQL 실습](#queries) · [검증과 한계](#audit) · [뉴스 재수집 실험](docs/news-replay.md)

## 한 종목 쌍으로 이해하기

아래 수치는 저장소의 **합성 데이터**로 재현한 예시다. 공개 사이트의 스냅샷과는 데이터 범위가 다를 수 있다.

1. **기사** — 2월 22일 13시 30분(UTC)에 발행된 GPU 수요 기사를 13시 45분부터 사용할 수 있다고 가정한다. 기사에는 NVDA, TSM, MSFT, AMZN이 연결돼 있다.
2. **사건과 관계** — 수요 전망이라는 사건에 여러 기업이 참여한다. 별도로 `TSM.US → SUPPLIES_TO → NVDA.US`라는 방향 있는 관계가 있다. 두 기업이 같은 기사에 등장했다는 사실만으로 공급 방향을 알 수는 없다.
3. **기준 시점** — 12월 31일 22시까지 알려진 정보로 NVDA와 나머지 9개 종목을 각각 비교한다. 이 기사는 여러 입력 중 하나다.
4. **결과** — TSM의 가중합은 약 0.7554로 후보 중 가장 높아 100점이다. AMD는 약 74.9점이다. **100은 이 후보군에서 1위라는 뜻**이다. 상승 확률이나 기대 수익률로 해석하면 안 된다.

```mermaid
flowchart TB
    Seed["합성 시나리오 · 가격, 뉴스, 사건, 관계"] --> DB[("DuckDB")]
    Vendor["EODHD · 일봉과 뉴스"] --> DB
    DB -->|"아직 이벤트가 없는 외부 기사"| LLM["LLM 추출 → Pydantic 검증"]
    LLM -->|"사건, 참여 기업, 관계와 근거"| DB
    DB --> PIT["기준 시점 필터 → 종목 쌍별 4개 지표"]
    PIT --> Result["DuckDB에 점수와 근거 저장 → 품질 검사"]
    Result --> API["로컬 FastAPI"]
    Result --> File["정적 dashboard.json"]
    API --> UI["React 대시보드"]
    File --> UI
```

합성 데이터에는 사건과 관계가 미리 정의돼 있다. 외부 뉴스에서 사건을 추출할 때 LLM을 호출한다. 두 경로가 같은 [피처 계산 코드](pipelines/feature_builder.py)를 사용하므로 모델 호출 없이도 랭킹과 조회를 실험할 수 있다.

<a id="quickstart"></a>
## 기존 데이터를 보존하며 실행하기

Python 3.12 환경을 관리할 `uv`와 Node.js/npm이 필요하다. 저장소 루트에서 실행한다. API 키는 필요 없다.

```bash
make setup
export DEMO_DB_PATH="$(mktemp -d)/grapher.duckdb"
uv run python -c 'from scripts.seed_demo_data import seed_database; from db.duckdb import db_path; print(seed_database(db_path()))'
make backend
```

두 번째 터미널에서 `make frontend`를 실행하고 [대시보드](http://localhost:5173)에서 `NVDA.US`, `2024-12-31 22:00:00`을 선택한다. [API 문서](http://localhost:8000/docs)와 [현재 DB 경로](http://localhost:8000/health)도 확인할 수 있다.

```bash
curl -s 'http://localhost:8000/related-stocks/NVDA.US?as_of_ts=2024-12-31T22:00:00&limit=2'
```

> **기존 DB 주의** — `make seed`와 기본 `docker compose up --build`는 `data/demo.duckdb`를 삭제 후 다시 만든다. `DEMO_DB_PATH`만 설정해도 이 두 명령의 초기화 경로는 바뀌지 않는다. 위 예시는 `seed_database`에 임시 경로를 명시한다. 기존 DB를 그대로 보려면 새 터미널에서 `make backend`만 실행한다.

### 화면에서 읽을 값

| 화면 | 해석 |
|---|---|
| 기준 시각(As-of) | 랭킹은 선택 시각 이하에서 **가장 최근에 계산한 시점**을 쓴다. 뉴스·사건은 선택 시각까지 조회한다. 첫 계산 전에는 기사가 있어도 랭킹은 비어 있다. |
| 조회 기간과 가격 차트 | 기간을 바꾸면 기사와 가격 표시가 바뀐다. 각 종목의 첫 표시 가격을 100으로 두고 `100 × 현재 수정종가 / 첫 수정종가`를 그린다. 기간 변경으로 순위를 다시 계산하지 않는다. |
| 관계 그래프 | 상위 후보의 근거를 중심으로 간선을 선별한 부분 그래프다. 화살표는 원래 관계 방향을 나타낸다. |
| 근거와 품질 | `feature_id`로 점수의 입력을 추적한다. 기본 품질 패널은 최신 실행 기준이다. 선택한 결과의 검사는 해당 `run_id`로 조회한다. |

<a id="erd"></a>
## DuckDB 데이터 모델 · 12개 테이블

테이블 정의의 기준은 [db/schema.sql](db/schema.sql)이다. 아래 전체도는 **논리적인 참조 관계**를 보여 준다. `||`는 하나, `|o`는 0개 또는 하나, `o{`는 0개 이상이다. DDL에는 외래 키 제약이 없다. 상세도에서 `PK`가 여러 컬럼에 붙으면 복합 기본 키이고 `UK`는 유일 제약이다.

```mermaid
erDiagram
    direction LR
    companies ||--o{ entity_aliases : canonical_id
    companies ||--o{ prices_eod : ticker
    companies ||--o{ article_tickers : ticker
    news_articles ||--o{ article_tickers : article_id
    news_articles ||--o{ events : source_article_id
    events ||--o{ event_entities : event_id
    companies ||--o{ event_entities : canonical_id
    news_articles ||--o{ kg_edges : source_article_id
    events |o--o{ kg_edges : event_id
    companies ||--o{ related_stock_features : target_ticker
    companies ||--o{ related_stock_features : related_ticker
    pipeline_runs ||--o{ related_stock_features : run_id
    pipeline_runs ||--o{ dq_checks : run_id
    related_stock_features ||--o{ feature_lineage : feature_id
```

`kg_edges`의 양 끝과 `feature_lineage`의 입력은 유형에 따라 참조 대상이 달라진다. 아래에서 영역별 상세도를 펼치면 전체 컬럼과 키를 볼 수 있다.

### 1. 기업과 원천 데이터

`companies`의 12개 기업 중 `is_public`이 참이고 티커가 있는 10개만 순위 후보가 된다. 나머지 2개는 그래프에 등장할 수 있다. `entity_aliases`는 이름 대응표이며 런타임 정규화는 [Python 사전](pipelines/canonicalization.py)을 사용한다.

<details>
<summary>상세 ERD · 컬럼과 키 보기</summary>

```mermaid
erDiagram
    companies ||--o{ entity_aliases : canonical_id
    companies ||--o{ prices_eod : ticker
    companies ||--o{ article_tickers : ticker
    news_articles ||--o{ article_tickers : article_id
    companies {
        TEXT canonical_id PK
        TEXT ticker UK
        TEXT name
        TEXT exchange
        TEXT sector
        TEXT industry
        TEXT country
        BOOLEAN is_public
    }
    entity_aliases {
        TEXT alias
        TEXT canonical_id
        TEXT alias_type
        DOUBLE confidence
        TEXT source
    }
    prices_eod {
        TEXT ticker PK
        DATE date PK
        DOUBLE open
        DOUBLE high
        DOUBLE low
        DOUBLE close
        DOUBLE adjusted_close
        BIGINT volume
        TEXT source PK
        TIMESTAMP published_at
        TIMESTAMP known_at
        TIMESTAMP ingested_at
    }
    news_articles {
        TEXT article_id PK
        TEXT title
        TEXT content
        TIMESTAMP published_at
        TIMESTAMP known_at
        TEXT source_url
        TEXT source
        TEXT content_hash
        DOUBLE sentiment_score
        TIMESTAMP ingested_at
    }
    article_tickers {
        TEXT article_id PK
        TEXT ticker PK
    }
```

</details>

- `prices_eod` 한 행은 종목·날짜·출처별 일봉이다. 합성 데이터는 2024년 평일 262일 × 10종목으로 2,620행이다.
- `news_articles` 한 행은 기사 하나다. 외부 기사의 ID는 링크 또는 URL, 둘 다 없으면 날짜와 제목으로 만든다. 제목과 본문의 해시가 별도로 있으나 같은 기사 ID의 이전 버전은 남기지 않는다.
- `article_tickers`는 기사와 종목의 다대다 연결이다. 외부 기사에서는 제공자의 심볼과 조회에 쓴 티커를 합쳐 대상 종목으로 제한한다. 본문에서 두 기업명을 직접 찾아 센 횟수와 다를 수 있다.

### 2. 사건과 지식그래프

`events`는 무슨 일이 있었는지, `event_entities`는 누가 어떤 역할로 참여했는지, `kg_edges`는 두 개체가 어떻게 연결되는지를 저장한다.

<details>
<summary>상세 ERD · 컬럼과 키 보기</summary>

```mermaid
erDiagram
    news_articles ||--o{ events : source_article_id
    news_articles ||--o{ kg_edges : source_article_id
    events ||--o{ event_entities : event_id
    companies ||--o{ event_entities : canonical_id
    events |o--o{ kg_edges : event_id
    events {
        TEXT event_id PK
        TEXT event_type
        DATE event_date
        TIMESTAMP announced_at
        TIMESTAMP published_at
        TIMESTAMP known_at
        TEXT summary
        DOUBLE confidence
        TEXT source_article_id
    }
    event_entities {
        TEXT event_id PK
        TEXT canonical_id PK
        TEXT entity_role PK
    }
    kg_edges {
        TEXT edge_id PK
        TEXT subject_id
        TEXT subject_type
        TEXT relation
        TEXT object_id
        TEXT object_type
        TEXT event_id
        TEXT source_article_id
        TEXT evidence_text
        DOUBLE confidence
        DATE event_date
        TIMESTAMP published_at
        TIMESTAMP known_at
        TIMESTAMP ingested_at
        TIMESTAMP valid_from
        TIMESTAMP valid_to
    }
```

</details>

`event_entities`의 키에 역할이 포함되므로 한 기업이 같은 사건에서 여러 역할을 가질 수 있다. `kg_edges`는 `subject_id → relation → object_id` 하나가 한 행이다. 기업 외에 이벤트·테마·제품·산업 등도 끝점이 된다. 별도 노드 테이블 없이 각 끝점의 ID와 유형을 저장한다. 기사에서 직접 뽑은 관계는 `event_id`가 비어 있을 수 있다.

### 3. 계산 결과와 감사 기록

<details>
<summary>상세 ERD · 컬럼과 키 보기</summary>

```mermaid
erDiagram
    pipeline_runs ||--o{ related_stock_features : run_id
    pipeline_runs ||--o{ dq_checks : run_id
    related_stock_features ||--o{ feature_lineage : feature_id
    pipeline_runs {
        TEXT run_id PK
        TEXT pipeline_name
        TEXT status
        TIMESTAMP started_at
        TIMESTAMP finished_at
        TEXT params_json
    }
    related_stock_features {
        TEXT feature_id PK
        TEXT run_id
        TIMESTAMP as_of_ts
        TEXT target_ticker
        TEXT related_ticker
        DOUBLE corr_20d
        DOUBLE corr_60d
        DOUBLE rolling_corr_score
        DOUBLE news_cooccurrence_score
        DOUBLE event_coexposure_score
        DOUBLE graph_proximity_score
        DOUBLE combined_score
        TEXT explanation
        TEXT explanation_json
        TIMESTAMP created_at
    }
    feature_lineage {
        TEXT feature_id
        TEXT input_type
        TEXT input_id
        TIMESTAMP input_known_at
        TEXT contribution_name
        DOUBLE contribution_value
    }
    dq_checks {
        TEXT check_id PK
        TEXT run_id
        TEXT check_name
        TEXT status
        TEXT severity
        INTEGER failed_count
        TEXT details_json
        TIMESTAMP created_at
    }
```

</details>

- `pipeline_runs`는 실행마다 하나, `dq_checks`는 실행과 검사 이름마다 한 행이다. 한 실행에서 여러 기준 시점을 계산할 수 있다.
- `related_stock_features`의 `feature_id`는 `run_id:YYYYMMDDHHMMSS:target_ticker:related_ticker`다. 합성 실행은 4개 시점 × 10개 기준 종목 × 9개 후보로 360행이다. NVDA → TSM과 TSM → NVDA는 각각 한 행이다.
- `feature_lineage`의 한 행은 지표 계산에 사용된 입력을 가리킨다. `input_known_at`은 계산 당시 기록한 값이다. `contribution_value`는 해당 지표의 점수가 반복 기록되므로 **행별로 더하면 안 된다.**

| `input_type` | `input_id`가 가리키는 값 | 보존 범위 |
|---|---|---|
| `price` | `prices_eod`의 티커·날짜·출처 문자열 | 종목별 최근 60행. 현재 출처가 `seed_eod`로 고정된다. |
| `article` | `news_articles.article_id` | 동시 언급 가중치 상위 3개 |
| `event` | `events.event_id` | 공동 노출 가중치 상위 3개 |
| `kg_edge` | `kg_edges.edge_id` | 선택된 경로의 간선 |

점수 계산에는 모든 해당 기사와 사건이 쓰이지만 저장한 근거는 일부다. 예를 들어 60개 수익률에는 보통 종가 61개가 필요하다. 지금의 계보만으로 모든 입력을 복원할 수는 없다.

<a id="nlp"></a>
## 기사 한 건이 사건과 관계가 되기까지

### 1. 분석 대상 선택

[수집기](pipelines/eodhd_ingestion.py)가 EODHD 일봉과 뉴스를 적재한다. [추출 파이프라인](pipelines/llm_event_pipeline.py)은 외부 기사 중 이미 연결된 이벤트가 있는 기사를 제외하고 발행일 하한을 적용한다. 매 실행에서 방금 받은 기사만 고르는 방식은 아니다.

제목과 본문에 `ai`가 포함되면 2점, `semiconductor`, `chip`, `gpu`, `accelerator`, `memory`, `tsmc`, `nvidia`, `broadcom`은 포함된 키워드마다 3점을 더한다. 부분 문자열 비교이며 점수와 발행 시각 내림차순으로 상위 N건을 선택한다. 이 점수는 **모델에 보낼 순서**에만 영향을 준다.

### 2. 모델 입출력 계약

[LLM 클라이언트](pipelines/llm_extractor.py)는 기사 ID, 제목, 본문 앞 3,500자를 전달한다. 응답은 `ExtractionBatch`로 검증하며 `events`와 `triples` 배열이 모두 필요하다. 기사에서 뒷받침할 정보가 없다면 두 배열이 모두 비어도 된다.

예문은 “TSMC supplies chips to NVIDIA.”이다. 아래는 형식을 설명하기 위해 만든 가상 응답이다.

```json
{
  "events": [
    {
      "event_type": "supply_chain",
      "event_date": "2024-02-22",
      "announced_at": null,
      "summary": "TSMC supplies chips to NVIDIA.",
      "confidence": 0.94,
      "subject_entities": ["TSMC"],
      "object_entities": ["NVIDIA"],
      "tickers": ["TSM.US", "NVDA.US"],
      "source_article_id": "example_01",
      "evidence_text": "TSMC supplies chips to NVIDIA."
    }
  ],
  "triples": [
    {
      "subject_name": "TSMC",
      "subject_type": "Company",
      "relation": "SUPPLIES_TO",
      "object_name": "NVIDIA",
      "object_type": "Company",
      "event_date": "2024-02-22",
      "published_at": null,
      "known_at": null,
      "confidence": 0.94,
      "source_article_id": "example_01",
      "evidence_text": "TSMC supplies chips to NVIDIA."
    }
  ]
}
```

| 필드 | 파싱과 저장 규칙 |
|---|---|
| `event_type`, `summary` | 사건 분류와 요약. 유형을 소문자와 밑줄로 정규화하고 미등록 값은 `other`로 보낸다. |
| `event_date`, `announced_at` | 날짜와 발표 시각은 선택 사항이다. 사건 저장 시 없으면 각각 기사 발행일과 발행 시각을 사용한다. 분기처럼 불완전한 날짜가 기간 첫날로 변환될 수 있다. |
| `subject_entities`, `object_entities`, `tickers` | 이름 목록을 표준 ID로 변환해 `subject`, `object`, `mentioned` 역할로 저장한다. `object_entities` 기본값은 빈 배열이다. 매핑 가능한 기업이 하나도 없으면 기사 티커로 보완한다. |
| `subject_name`, `subject_type`, `relation`, `object_name`, `object_type` | 주어와 목적어의 이름·유형, 둘 사이의 방향 있는 관계다. 기업은 별칭 사전으로 찾고 그 외에는 유형과 이름으로 노드 ID를 만든다. 허용되지 않은 관계는 응답 검증에 실패한다. |
| `confidence` | 사건과 관계 각각 0~1 범위다. 모델이 제시한 값으로, 정답과 대조해 보정한 확률은 아니다. |
| `source_article_id`, `evidence_text` | 둘 다 필수 문자열이다. 저장 시 기사 ID는 실제 입력 기사에서 가져온다. 근거는 간선에 저장된다. 문자열이 원문을 정확히 인용하는지, 관계를 지지하는지까지는 검사하지 않는다. |

<details>
<summary>허용하는 사건 유형과 관계 전체 보기</summary>

- 사건 유형은 `earnings`, `guidance`, `product_launch`, `partnership`, `acquisition`, `regulation`, `macro`, `litigation`, `supply_chain`, `capex`, `analyst_rating`, `management_change`, `export_control`, `cloud_ai_infra`, `other`다.
- 관계는 `SUPPLIES_TO`, `CUSTOMER_OF`, `COMPETES_WITH`, `PARTNERS_WITH`, `ACQUIRES`, `INVESTS_IN`, `USES_TECHNOLOGY`, `PRODUCES`, `EXPOSED_TO_THEME`, `AFFECTED_BY_EVENT`, `BELONGS_TO_SECTOR`, `ANNOUNCES`, `MENTIONED_WITH`, `OTHER`다.

</details>

### 3. 정규화한 뒤 저장

예문에서는 `TSMC`가 `TSM.US`, `NVIDIA`가 `NVDA.US`가 된다. 파이프라인은 같은 회사가 여러 역할을 가진 경우에도 기업과 사건을 잇는 간선을 하나만 만든다.

| 테이블 | 예문에서 생기는 행 |
|---|---|
| `events` | 공급망 이벤트 1개. 이벤트 ID는 기사 ID·응답 내 순서·요약으로 결정한다. |
| `event_entities` | TSM의 `subject`와 `mentioned`, NVDA의 `object`와 `mentioned`로 총 4행 |
| `kg_edges` | 각 기업에서 사건으로 가는 `AFFECTED_BY_EVENT` 2개와 TSM에서 NVDA로 가는 `SUPPLIES_TO` 1개. 마지막 간선은 기사에 직접 연결되며 `event_id`는 NULL이다. |

따라서 **뉴스 동시 언급**은 기사 메타데이터, **공동 사건**은 추출된 참여 기업, **그래프 거리**는 관계 경로를 사용한다. LLM이 빈 배열을 반환해도 기사 자체는 동시 언급 점수에 반영될 수 있다.

## 시간 기준과 시점 일관성(Point-in-Time, PIT)

`as_of_ts`는 “이 시각에 무엇을 알 수 있었는가?”를 묻는 기준 시각이다. DB는 시간대가 없는 UTC 시각을 사용한다. API에는 UTC로 변환한 값이나 `Z` 표기를 전달한다.

| 시각 | 의미와 현재 구현 |
|---|---|
| `event_date`, `announced_at` | 사건이 일어난 날짜와 발표 시각. 과거 사건이 오늘 기사화될 수 있다. |
| `published_at`, `ingested_at` | 원천 발행 시각과 수집 시각. 외부 뉴스는 수집 루프 시작 시간을 배치 전체에 사용한다. |
| `known_at` | 이용 가능 시각. 외부 뉴스는 `max(published_at, ingested_at)`, 일봉은 해당 날짜 21시 UTC를 사용한다. 합성 뉴스는 시나리오의 지정 시각을 쓴다. |
| 추출 결과의 `known_at` | 사건은 기사 시각과 코드의 `completed_at` 중 늦은 값이다. 직접 추출한 관계는 모델이 제공한 `known_at`도 고려한다. 현재 `completed_at`은 실제 모델 호출 **전**에 기록된다. |
| `valid_from`, `valid_to` | 관계 자체의 유효 기간이다. 시작은 포함하고 끝은 제외한다. NULL인 쪽은 경계를 두지 않는다. |

피처 빌더는 가격·뉴스·사건·간선에서 `known_at <= as_of_ts`를 적용하고, 간선에는 유효 기간 조건도 적용한다. 13시 30분 발행, 13시 45분 인지인 기사는 13시 44분에 제외되고 13시 45분에 포함된다. 이 필터의 정확성은 저장한 시각과 과거 버전 보존에 달려 있다.

<a id="score"></a>
## 관련도 점수는 어떻게 계산하는가

[계산 코드](pipelines/feature_builder.py)에서 기준 종목 A와 각 후보 B의 지표 네 개를 구한 뒤 같은 A와 같은 계산 시점 안에서 정규화한다. 가중치는 고정한 실험값이다. 아래 `d`는 기준 시각과 각 입력의 `known_at` 차이에서 구한 정수 일수다.

### ① 가격 동조성 C · 35%

각 종목의 수정종가 `P`로 로그수익률 `ln(P_t / P_prev)`을 계산한 뒤 두 종목에 공통으로 있는 날짜를 맞춘다. 최근 20개와 60개 관측치의 피어슨 상관계수를 각각 `r20`, `r60`으로 둔다.

```text
C = 0.4 × (r20 + 1) / 2 + 0.6 × (r60 + 1) / 2
```

관측치가 적으면 가용한 행을 사용하고, 상관계수가 NaN이면 0으로 대체한다. 상관이 0이면 변환된 점수는 0.5다. 외부 일봉에서 수정종가가 없으면 종가를 사용한다.

### ② 뉴스 동시 언급 N · 20%

`article_tickers`에 A와 B가 모두 연결된 기사마다 아래 가중치를 한 번씩 더한다.

```text
w_article = exp(-d / 120) × (0.75 + abs(sentiment_score))
N = 1 - exp(-Σ w_article / 100)
```

감성값은 외부 공급자 또는 합성 시나리오에서 온다. 절댓값을 쓰므로 긍정과 부정의 강도가 같으면 기여도도 같다. 오늘 들어온 감성값 -0.5인 기사 하나만 있다면 가중치는 1.25, N은 약 0.0124다.

### ③ 사건 공동 노출 E · 25%

같은 `event_id`에 두 기업이 모두 있으면 역할 수와 무관하게 한 번만 센다. 공급망·수출 통제·클라우드 AI 인프라·설비투자 사건에는 가중치를 더 준다.

```text
m = 1.2  (supply_chain, export_control, cloud_ai_infra, capex)
m = 1.0  (나머지)
w_event = confidence × exp(-d / 180) × m
E = 1 - exp(-(Σ w_event + 0.15 × 공통 대상 수))
```

공통 대상은 두 기업에서 `EXPOSED_TO_THEME` 또는 `USES_TECHNOLOGY`로 향하는 목적지 ID 집합의 교집합이다. 뉴스와 사건의 120일·180일은 지수 감쇠의 시간 상수다. 이 기간이 지나면 시간 가중치가 최초의 약 36.8%가 된다.

### ④ 그래프 근접도 G · 20%

시점 조건을 통과한 간선을 양방향으로 탐색한다. 너비 우선 탐색(BFS)으로 최대 3단계 안에서 처음 찾은 최단 경로를 쓴다. 같은 길이의 경로를 신뢰도순으로 비교하지 않으므로 탐색 순서에 영향을 받는다.

```text
G = max(0, 1 - 0.18 × (간선 수 - 1)) × 경로 내 평균 confidence
```

경로가 없으면 0이다. 신뢰도가 0.94인 직접 연결은 0.94, 평균 신뢰도가 같은 2단계 경로는 0.7708이다. NVDA에서 TSM을 찾아가더라도 공급 관계의 원래 방향은 TSM → NVDA로 유지된다.

### 가중합과 최종 순위

```text
raw = 0.35 × C + 0.20 × N + 0.25 × E + 0.20 × G
combined_score = 100 × (raw - min_raw) / (max_raw - min_raw)
```

모든 후보의 가중합이 같을 때만 `100 × raw`를 쓴다. 아래는 `seed_demo_2024` 실행의 12월 31일 22시 UTC, 기준 종목 NVDA에 대한 9개 후보 중 세 행이다.

| 후보 | C | N | E | G | 가중합 | 최종 점수 |
|---|---:|---:|---:|---:|---:|---:|
| TSM.US | 0.9365 | 0.0251 | 0.9385 | 0.9400 | 0.7554 | 100.0 |
| AMD.US | 0.9165 | 0.0089 | 0.7729 | 0.9000 | 0.6958 | 74.9 |
| AAPL.US | 0.7688 | 0.0066 | 0.4124 | 0.7216 | 0.5178 | 0.0 |

AMD의 74.9는 `100 × (0.6958 - 0.5178) / (0.7554 - 0.5178)`로 근사할 수 있다. AAPL의 0점도 네 요소가 전부 0이라는 의미는 아니다. 후보군이나 시점을 바꿔 비교할 때는 각 요소와 가중합도 함께 본다.

<a id="queries"></a>
## SQL 실습 · 순위에서 원문까지

빠른 실행에 사용한 터미널에서 백엔드를 종료한 뒤 아래 명령으로 DuckDB를 연다. 파이썬 프롬프트에서 각 SQL을 `con.sql("""여기에 SQL 붙여넣기""").show()`로 실행한다.

```bash
uv run python -i -c 'import os, duckdb; con = duckdb.connect(os.environ["DEMO_DB_PATH"], read_only=True)'
```

**1. 순위 확인.** 가중합은 저장하지 않으므로 네 컬럼에서 다시 계산한다.

```sql
SELECT related_ticker, round(corr_20d, 4) AS r20, round(corr_60d, 4) AS r60,
       round(0.35 * rolling_corr_score + 0.20 * news_cooccurrence_score
           + 0.25 * event_coexposure_score + 0.20 * graph_proximity_score, 4) AS raw_score,
       round(combined_score, 1) AS score
FROM related_stock_features
WHERE run_id = 'seed_demo_2024' AND target_ticker = 'NVDA.US'
  AND as_of_ts = TIMESTAMP '2024-12-31 22:00:00'
ORDER BY score DESC;
```

**2. TSM의 직접 연결 근거 확인.** 선택된 경로의 간선을 따라가면 `edge_001_01`과 2월 22일 기사 제목이 나온다. 기사의 이용 가능 시각과 계산 당시 저장한 간선의 이용 가능 시각을 함께 확인한다.

```sql
SELECT g.edge_id, g.subject_id, g.relation, g.object_id, g.evidence_text,
       a.title, a.known_at AS article_known_at, l.input_known_at AS edge_known_at
FROM related_stock_features f
JOIN feature_lineage l USING (feature_id)
JOIN kg_edges g ON l.input_type = 'kg_edge' AND l.input_id = g.edge_id
JOIN news_articles a ON a.article_id = g.source_article_id
WHERE f.run_id = 'seed_demo_2024' AND f.as_of_ts = TIMESTAMP '2024-12-31 22:00:00'
  AND f.target_ticker = 'NVDA.US' AND f.related_ticker = 'TSM.US';
```

**3. 재수집 뒤의 불일치 진단.** 계산 당시 참조한 기사와 현재 기사의 시각을 비교한다. 새 합성 DB에서는 세 카운트 모두 0이다. `later_now`가 양수라면 현재 데이터로 과거 입력을 복원할 수 있는지 조사한다. 이 결과만으로 당시 미래 정보가 사용됐다고 단정할 수 없다.

```sql
SELECT count(*) FILTER (WHERE l.input_known_at > f.as_of_ts) AS later_at_build,
       count(*) FILTER (WHERE a.known_at > f.as_of_ts) AS later_now,
       count(*) FILTER (WHERE a.article_id IS NULL) AS missing_now
FROM feature_lineage l
JOIN related_stock_features f USING (feature_id)
LEFT JOIN news_articles a ON a.article_id = l.input_id
WHERE l.input_type = 'article';
```

<a id="audit"></a>
## 품질 검사와 현재 한계

[14개 검사](pipelines/dq_checks.py)는 실행별 결과와 DB 전체를 검사하는 항목이 섞여 있다. 실패 개수는 `dq_checks.failed_count`, 검사 범위는 `details_json`에 남는다.

| 범위 | 개수 | 검사 내용 |
|---|---:|---|
| 실행별 | 5 | 기사·사건·간선·가격 각각과 전체 계보에서 `input_known_at > as_of_ts` 탐지 |
| 실행별 | 2 | 결과마다 설명 JSON이 비어 있지 않고 계보가 존재하는지 확인 |
| DB 전체 | 4 | 수정종가 누락, 기사 ID·기업 티커·관계 사실 중복 |
| DB 전체 | 3 | 간선의 근거 문구 또는 기사 ID, 사건의 기사 ID, 별칭의 기업 참조 확인 |

**시점 검사의 한계**

오전 10시에 기사를 수집하고 10시 30분 기준 결과를 만들었다고 하자. 11시에 같은 기사를 다시 받으면 [현재 적재 방식](pipelines/eodhd_ingestion.py)은 같은 ID의 기사를 교체한다. 이제 10시 30분으로 다시 계산하면 기사가 빠질 수 있다. 사라진 입력은 검사할 계보 행도 사라지므로 두 실행 모두 14개 검사를 통과할 수 있다. [재현 실험과 개선 계획](docs/news-replay.md)에 이 문제를 다룬다.

그 밖에 결과를 해석할 때 다음 제약을 고려한다.

- 원문 수정 이력과 과거 수정주가 버전을 저장하지 않는다. 서로 다른 출처의 가격이 같은 종목·날짜에 겹치면 계산 전 출처 선택 규칙도 필요하다.
- 외부 수집 실행은 시작할 때 기준 시각을 먼저 정한다. 이번에 받은 기사나 추출 결과가 그보다 늦으면 같은 실행의 랭킹에는 반영되지 않는다.
- `explanation_json`에는 가중치와 지표, 상위 근거와 경로가 들어 있다. 설명 문구는 사건 → 경로 → 수익률 순으로 선택한다. 가중 기여도가 가장 큰 요소를 판정한 문구는 아니다.
- `pipeline_runs.status`가 `SUCCESS`여도 개별 기사 추출 실패가 있을 수 있다. 외부 실행의 `params_json.llm.articles_failed`도 확인한다.

## 실행 경로와 코드 위치

| 작업 | 진입점 |
|---|---|
| 합성 시나리오와 DB 초기화 | [seed_demo_data.py](scripts/seed_demo_data.py) · [duckdb.py](db/duckdb.py) |
| 외부 일봉·뉴스 → LLM → 피처 → 검사 | [ingest_live_data.py](scripts/ingest_live_data.py) |
| 조회 API 및 화면 | [FastAPI](backend/main.py) · [데이터 클라이언트](frontend/src/api/client.ts) · [React 화면](frontend/src/App.tsx) |
| 정적 배포 | [JSON 추출기](scripts/export_public_dashboard_data.py) · [Cloudflare 배포 안내](DEPLOY_CLOUDFLARE.md) |
| 선택적 연동 | [수동 Airflow DAG 예제](dags/) · [Neo4j 내보내기](pipelines/neo4j_export.py) |

### 로컬 Docker 설정

기본 프로필은 합성 데이터로 백엔드와 프런트엔드를 실행한다. 별도 API 키나 DB 비밀번호는 필요 없다. 호스트 포트는 로컬에서만 접근할 수 있도록 `127.0.0.1`에 바인딩한다. 기존 `data/demo.duckdb`를 보존하려면 [임시 DB 실행 방법](#quickstart)을 이용한다.

선택 사항인 `phase2` 프로필에는 Airflow와 Neo4j 연동 예제가 들어 있다. 사용하려면 프로젝트 루트의 `.env`에 [예시 파일](.env.example)의 `AIRFLOW_POSTGRES_PASSWORD`와 `NEO4J_PASSWORD`를 직접 설정한다. 두 값은 각각 `openssl rand -hex 24`로 생성할 수 있다. PostgreSQL 비밀번호는 연결 URI에 들어가므로 영문자와 숫자로 구성한다. 아래 명령은 설정만 검사한다.

```bash
docker compose config --quiet
docker compose --profile phase2 config --quiet
```

`.env`와 로컬 DB는 이미지 빌드 대상에서 제외한다. 환경변수 값이 포함될 수 있는 Compose 설정 출력과 실제 데이터로 만든 정적 파일은 공유 전에 내용을 확인한다.

### 외부 데이터 추가

먼저 스키마와 종목이 준비된 DB가 필요하다. 위의 임시 DB를 쓰려면 백엔드와 SQL 셸을 종료한 뒤 **같은 터미널**에서 실행한다. EODHD 키와 LLM 호출용 OpenAI 키가 필요하고 비용이 발생할 수 있다. [환경변수 예시](.env.example)에 따라 로컬에 설정한다.

```bash
uv run python scripts/ingest_live_data.py \
  --db-path "${DEMO_DB_PATH:?임시 DB 경로를 먼저 설정하세요}" \
  --from 2025-01-01 --to 2026-05-26 \
  --news-limit-per-ticker 2 --max-llm-articles 5 \
  --llm-max-retries 0 --llm-concurrency 3 --progress-every 10
```

- `--skip-llm`은 모델 호출을 생략한다. `--skip-news`만 사용하면 DB에 있는 기존 기사는 분석 대상이 될 수 있다.
- `make ingest-live`는 기본 DB를 변경한다. 기본 종료일은 실행 당일이다. 모델과 API 주소는 `OPENAI_MODEL`, `OPENAI_BASE_URL`로 바꿀 수 있다.
- `make export-static`은 기본 DB를 `frontend/public/data/dashboard.json`으로 내보낸다. `VITE_API_MODE=static`은 이 파일을 읽는다. 계보는 최근 3개 계산 시점만 내보내며 기사 본문도 포함하므로 공개할 수 있는 데이터로 빌드한다.
- Neo4j 내보내기에는 별도 `neo4j` 패키지와 `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`가 필요하다. 현재 점수 계산은 DuckDB에서 읽은 간선을 메모리에서 탐색한다.

### 테스트

```bash
make test
```

[테스트](tests/)는 임시 DB에서 별칭 정규화, 외부 데이터 모의 적재, LLM JSON 파싱 실패, 시점 검사, 관련 종목·그래프·가격 API를 확인한다. 이어서 프런트엔드 타입 검사를 실행한다.
