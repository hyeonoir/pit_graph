# 같은 뉴스를 다시 수집하면 과거 점수가 달라질까?

[현재 구현과 점수 산식](../README.md#score)

이 실험은 같은 기사를 두 번 수집했을 때 첫 번째 수집 직후의 점수를 재현할 수 있는지 확인한다. 1절은 현재 코드에서 확인할 수 있는 결과다. 2절은 재수집과 정정을 구분해 과거 버전을 보존하는 설계 제안이다.

## 1. 현재 동작을 먼저 재현한다

[뉴스 수집기](../pipelines/eodhd_ingestion.py)는 URL이 같으면 기사와 매핑을 교체하고 수집 시각을 갱신한다. [피처 빌더](../pipelines/feature_builder.py)는 현재 기사 중 기준 시각까지 알려진 것만 선택한다. [검사](../pipelines/dq_checks.py)는 선택된 입력의 시각을 검사한다. 이 세 동작이 겹치면 같은 원문을 재수집하는 것만으로도 과거 기사 하나가 사라진다.

| 합성 실험 · NVDA–TSM | 10시 첫 수집 | 11시 동일 기사 재수집 |
|---|---:|---:|
| 계산 기준 시각 | 10시 30분 | 10시 30분 |
| 기사 참조 수 | 1 | 0 |
| 뉴스 동시 언급 지표 | 0.00747195 | 0.00000000 |
| 기존 검사 통과 | 14/14 | 14/14 |

<details>
<summary>실험을 재현하는 명령 · 임시 DB, API 키 불필요</summary>

저장소 루트에서 실행한다. 합성 가격만 넣고 동일한 기사를 두 차례 주입한다. 감성값은 0이다. 새 실행 ID로 같은 시점을 계산한 뒤 두 행을 비교한다.

```bash
uv run python - <<'PY'
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from db.duckdb import connect, initialize_schema
from pipelines.dq_checks import run_dq_checks
from pipelines.eodhd_ingestion import ingest_eodhd_news
from pipelines.feature_builder import build_related_stock_features
from scripts.seed_demo_data import seed_companies_and_aliases, seed_prices

tickers = ["NVDA.US", "TSM.US"]
day = date(2024, 12, 31)
client = Mock()
client.financial_news.return_value = [{
    "date": "2024-12-31T09:00:00Z", "title": "Synthetic news",
    "content": "NVIDIA and TSMC.", "symbols": tickers,
    "link": "https://example.invalid/story"
}]

with TemporaryDirectory() as directory:
    db = Path(directory) / "demo.duckdb"
    initialize_schema(db)
    seed_companies_and_aliases(db)
    seed_prices(db)
    for hour in (10, 11):
        run = f"ingest_{hour}"
        now = datetime(2024, 12, 31, hour)
        with patch("pipelines.eodhd_ingestion._utc_now_naive", return_value=now):
            ingest_eodhd_news(db, tickers, day, day, client=client)
        build_related_stock_features(db, "2024-12-31 10:30:00", run)
        checks = run_dq_checks(db, run)
        with connect(db) as con:
            score, refs = con.execute("""
                SELECT f.news_cooccurrence_score, count(l.input_id)
                FROM related_stock_features f
                LEFT JOIN feature_lineage l
                  ON f.feature_id = l.feature_id AND l.input_type = 'article'
                WHERE f.run_id = ? AND target_ticker = ? AND related_ticker = ?
                GROUP BY f.news_cooccurrence_score
            """, [run, *tickers]).fetchone()
        print(run, round(score, 8), refs, sum(c["status"] == "PASS" for c in checks))
PY
```

</details>

## 2. 설계 제안 · 기사 버전과 점수 재현

**성공 조건**은 위 두 열의 점수와 기사 버전 집합이 같아지는 것이다. 정정이 도착했을 때는 과거 결과를 유지하면서 새 시점에만 정정을 반영해야 한다. 가격·사건·그래프 입력은 고정하고 뉴스 지표를 독립적으로 비교한다. 최종 100점은 후보군 정규화 때문에 입력 변화를 가릴 수 있다.

### 설계 선택

| 방식 | 얻는 것 | 놓치는 것 |
|---|---|---|
| 기존 행의 최초 수집 시각만 유지 | 동일 본문 재수집을 간단히 처리 | 이후 정정한 본문을 과거에도 보이게 할 수 있다. |
| **변경된 관측값마다 버전 추가** | 중복과 정정을 구분하고 한 시점에 한 버전 선택 | 조회 시점 필터, 버전별 종목 매핑, 저장 비용이 늘어난다. |
| 실행마다 입력 전체 스냅샷 | 당시 실행을 통째로 복사해 조사하기 쉽다. | 중복 저장이 많고 임의 시점에 어떤 정정이 반영됐는지 따로 계산해야 한다. |

두 번째 방식을 택한다. 다음은 **제안 스키마**이며 현재 [DDL](../db/schema.sql)에는 없다.

| 저장 대상 | 제안 키와 규칙 |
|---|---|
| `article_versions` | `version_id` 기본 키, `article_id`와 `revision_no` 조합은 유일하다. 제목·본문·발행 시각·감성·정렬된 종목 집합을 포함해 변경을 판단한다. `first_seen_at`과 `known_at = max(published_at, first_seen_at)`을 보존한다. |
| `article_version_tickers` | `version_id`, `ticker` 복합 키. 한 버전의 매핑을 다른 버전으로 덮어쓰지 않는다. |
| `feature_article_inputs` | `feature_id`, `version_id` 복합 키. 뉴스 계산에 실제로 쓴 모든 버전과 가중치를 저장한다. 화면에는 상위 3개만 표시한다. |

1. 한 배치 안에서 기사별 종목을 합친다. 실험에서는 항상 동일한 종목 범위를 조회한다. 부분 수집으로 티커가 누락된 경우를 정정으로 단정하지 않는다.
2. 직전 버전과 내용이 동일하면 재사용한다. 달라지면 새 버전과 매핑을 한 트랜잭션에서 쓴다. A → B → A처럼 내용이 돌아온 경우도 세 번째 관측을 보존한다. 공급자 정정 순서를 알 수 없는 경우 시스템 관측 순서라는 한계를 표시한다.
3. 기사별로 `known_at <= as_of_ts`를 **먼저** 적용한 뒤 `known_at DESC, revision_no DESC` 순으로 첫 행을 고른다. 최신 행부터 고르면 늦은 정정이 과거 버전을 가린다.
4. 동일 기준 시각으로 다시 계산한 실행끼리 종목 쌍·버전 집합·뉴스 점수를 대조한다. 비교에서 실행 ID와 생성 시각은 뺀다. 원본이 남지 않은 과거 행은 ‘버전 미확인’으로 표시한다. 기존 데이터의 이전은 별도로 다룬다.

### 회귀 테스트와 합격선

| 시나리오 | 기대 결과 |
|---|---|
| 10시 최초 관측, 11시 같은 내용 | 버전 1개, 10시 30분 재계산 점수 차이 ≤ 1e-9, 버전 집합 동일 |
| 11시 정정으로 TSM 제외 | 10시 59분에는 v1과 두 종목, 11시 정각에는 v2와 NVDA만 존재 |
| 오전 9시 발행, 정오 최초 수집 | 11시 59분에는 제외하고 정오에 포함 |
| 본문은 같고 감성 또는 매핑만 변경 | 새 버전으로 분리하고 이전 시점의 점수 유지 |
| 같은 초에 두 번 정정, 마지막 값은 최초 값과 동일 | 고유 변경 세 번을 보존하고 동시각에는 큰 변경 순번 선택 |
| 기사 4건 이상이 함께 기여 | 감사용 입력은 전부 저장하고 화면에는 상위 3건만 노출 |

예상 기사 버전 목록은 테스트 데이터에 직접 적어 둔다. 피처를 계산한 함수로 정답을 다시 만들지 않는다. 검증을 위해 일부러 입력 한 건을 빠뜨린 결과도 준비해 새 검사가 이를 잡는지 확인한다.
