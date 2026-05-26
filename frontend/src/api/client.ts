export type Ticker = {
  canonical_id: string;
  ticker: string;
  name: string;
  exchange: string;
  sector: string;
  industry: string;
  country: string;
};

export type PricePoint = {
  ticker: string;
  date: string;
  price: number;
  adjusted_close: number;
  volume: number;
  known_at: string;
};

export type NewsArticle = {
  article_id: string;
  title: string;
  content: string;
  published_at: string;
  known_at: string;
  sentiment_score: number;
};

export type EventRow = {
  event_id: string;
  event_type: string;
  event_date: string;
  known_at: string;
  summary: string;
  confidence: number;
  source_article_id: string;
};

export type RelatedStock = {
  feature_id: string;
  as_of_ts: string;
  target_ticker: string;
  related_ticker: string;
  corr_20d: number;
  corr_60d: number;
  rolling_corr_score: number;
  news_cooccurrence_score: number;
  event_coexposure_score: number;
  graph_proximity_score: number;
  combined_score: number;
  explanation: string;
  explanation_json: {
    sentence: string;
    contributions: Record<string, unknown>;
    top_event_evidence: Array<Record<string, unknown>>;
    top_kg_path: Array<Record<string, unknown>>;
    input_article_ids: string[];
    input_event_ids: string[];
    source_known_at: string[];
  } | string;
};

export type KgNode = {
  id: string;
  label: string;
  type: string;
  name: string;
  ticker: string | null;
  degree: number;
  recent_events: EventRow[];
};

export type KgEdge = {
  edge_id: string;
  subject_id: string;
  subject_type: string;
  relation: string;
  object_id: string;
  object_type: string;
  evidence_text: string;
  event_id: string;
  source_article_id: string;
  confidence: number;
  known_at: string;
  valid_from?: string | null;
  valid_to?: string | null;
};

export type KgResponse = {
  as_of_ts: string;
  nodes: KgNode[];
  edges: KgEdge[];
};

export type DqCheck = {
  check_id: string;
  run_id: string;
  check_name: string;
  status: 'PASS' | 'FAIL';
  severity: string;
  failed_count: number;
};

export type LineageResponse = {
  feature: RelatedStock;
  lineage: Array<{
    feature_id?: string;
    input_type: string;
    input_id: string;
    input_known_at: string;
    contribution_name: string;
    contribution_value: number;
  }>;
};

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';
const API_MODE = import.meta.env.VITE_API_MODE ?? 'api';

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

const qs = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : '';
};

type StaticDataset = {
  tickers: Ticker[];
  as_of_dates: string[];
  prices: PricePoint[];
  news: NewsArticle[];
  article_tickers: Array<{ article_id: string; ticker: string }>;
  events: EventRow[];
  event_entities: Array<{ event_id: string; canonical_id: string; entity_role: string }>;
  kg_edges: KgEdge[];
  related_stock_features: RelatedStock[];
  feature_lineage: LineageResponse['lineage'];
  dq_checks: DqCheck[];
  pipeline_runs: Array<{ run_id: string; started_at: string }>;
};

let staticDatasetPromise: Promise<StaticDataset> | null = null;

function asTime(value: string) {
  return new Date(value.replace(' ', 'T')).getTime();
}

function validAsOf(knownAt: string, asOfTs: string) {
  return asTime(knownAt) <= asTime(asOfTs);
}

function validRange(row: { valid_from?: string | null; valid_to?: string | null }, asOfTs: string) {
  const asOf = asTime(asOfTs);
  const fromOk = !row.valid_from || asTime(row.valid_from) <= asOf;
  const toOk = !row.valid_to || asOf < asTime(row.valid_to);
  return fromOk && toOk;
}

async function staticDataset() {
  if (!staticDatasetPromise) {
    staticDatasetPromise = fetch('/data/dashboard.json').then((response) => {
      if (!response.ok) {
        throw new Error(`${response.status} ${response.statusText}`);
      }
      return response.json() as Promise<StaticDataset>;
    });
  }
  return staticDatasetPromise;
}

function latestFeatureAsOf(rows: RelatedStock[], ticker: string, asOfTs: string) {
  const candidates = rows
    .filter((row) => row.target_ticker === ticker && asTime(row.as_of_ts) <= asTime(asOfTs))
    .map((row) => row.as_of_ts)
    .sort((a, b) => asTime(b) - asTime(a));
  return candidates[0];
}

function buildStaticKg(dataset: StaticDataset, ticker: string, asOfTs: string, depth: number): KgResponse {
  const allEdges = dataset.kg_edges.filter((edge) => validAsOf(edge.known_at, asOfTs) && validRange(edge, asOfTs));
  let selectedEdges = allEdges;
  if (ticker) {
    const featureAsOf = latestFeatureAsOf(dataset.related_stock_features, ticker, asOfTs);
    const topFeatures = dataset.related_stock_features
      .filter((row) => row.target_ticker === ticker && row.as_of_ts === featureAsOf)
      .map((row) => ({
        ...row,
        explanation_json: typeof row.explanation_json === 'string' ? JSON.parse(row.explanation_json as unknown as string) : row.explanation_json
      }))
      .sort((a, b) => b.combined_score - a.combined_score)
      .slice(0, 4);
    const coreCompanies = new Set([ticker, ...topFeatures.map((row) => row.related_ticker)]);
    const evidenceEdgeIds = new Set<string>();
    const evidenceEventIds = new Set<string>();
    for (const feature of topFeatures) {
      for (const edge of feature.explanation_json.top_kg_path ?? []) {
        if (typeof edge.edge_id === 'string') evidenceEdgeIds.add(edge.edge_id);
      }
      for (const event of feature.explanation_json.top_event_evidence ?? []) {
        if (typeof event.event_id === 'string') evidenceEventIds.add(event.event_id);
      }
    }
    const selectedById = new Map<string, KgEdge>();
    for (const edge of allEdges) {
      const connectsCore = coreCompanies.has(edge.subject_id) && coreCompanies.has(edge.object_id);
      const explainsEvent = edge.relation === 'AFFECTED_BY_EVENT'
        && coreCompanies.has(edge.subject_id)
        && (evidenceEventIds.has(edge.event_id) || evidenceEventIds.has(edge.object_id));
      const explainsTheme = coreCompanies.has(edge.subject_id)
        && ['EXPOSED_TO_THEME', 'USES_TECHNOLOGY', 'PRODUCES', 'SUPPLIES_TO', 'CUSTOMER_OF', 'COMPETES_WITH', 'PARTNERS_WITH'].includes(edge.relation);
      if (evidenceEdgeIds.has(edge.edge_id) || connectsCore || explainsEvent || explainsTheme) {
        selectedById.set(edge.edge_id, edge);
      }
    }
    selectedEdges = [...selectedById.values()]
      .sort((a, b) => {
        const aEvidence = evidenceEdgeIds.has(a.edge_id) ? 0 : 1;
        const bEvidence = evidenceEdgeIds.has(b.edge_id) ? 0 : 1;
        if (aEvidence !== bEvidence) return aEvidence - bEvidence;
        const aEvent = a.relation === 'AFFECTED_BY_EVENT' ? 1 : 0;
        const bEvent = b.relation === 'AFFECTED_BY_EVENT' ? 1 : 0;
        if (aEvent !== bEvent) return aEvent - bEvent;
        const confidenceOrder = (b.confidence ?? 0) - (a.confidence ?? 0);
        if (confidenceOrder !== 0) return confidenceOrder;
        const knownAtOrder = asTime(a.known_at) - asTime(b.known_at);
        if (knownAtOrder !== 0) return knownAtOrder;
        return a.edge_id.localeCompare(b.edge_id);
      })
      .slice(0, 24);

    if (!selectedEdges.length) {
      const graph = new Map<string, Array<{ node: string; edge: KgEdge }>>();
      for (const edge of allEdges) {
        graph.set(edge.subject_id, [...(graph.get(edge.subject_id) ?? []), { node: edge.object_id, edge }]);
        graph.set(edge.object_id, [...(graph.get(edge.object_id) ?? []), { node: edge.subject_id, edge }]);
      }
      const queue: Array<{ node: string; level: number }> = [{ node: ticker, level: 0 }];
      const seenNodes = new Set([ticker]);
      const edgeMap = new Map<string, KgEdge>();
      while (queue.length && edgeMap.size < 24) {
        const current = queue.shift()!;
        if (current.level >= Math.max(depth, 1)) continue;
        for (const next of graph.get(current.node) ?? []) {
          edgeMap.set(next.edge.edge_id, next.edge);
          if (edgeMap.size >= 24) break;
          if (next.edge.relation === 'BELONGS_TO_SECTOR') continue;
          if (!seenNodes.has(next.node)) {
            seenNodes.add(next.node);
            queue.push({ node: next.node, level: current.level + 1 });
          }
        }
      }
      selectedEdges = [...edgeMap.values()];
    }
  }

  const companies = new Map(dataset.tickers.map((row) => [row.canonical_id, row]));
  const eventById = new Map(dataset.events.filter((event) => validAsOf(event.known_at, asOfTs)).map((event) => [event.event_id, event]));
  const recentEvents = new Map<string, EventRow[]>();
  for (const entity of dataset.event_entities) {
    const event = eventById.get(entity.event_id);
    if (!event) continue;
    const rows = recentEvents.get(entity.canonical_id) ?? [];
    if (rows.length < 3) rows.push(event);
    recentEvents.set(entity.canonical_id, rows);
  }

  const nodeTypes = new Map<string, string>();
  const degree = new Map<string, number>();
  for (const edge of selectedEdges) {
    nodeTypes.set(edge.subject_id, edge.subject_type);
    nodeTypes.set(edge.object_id, edge.object_type);
    degree.set(edge.subject_id, (degree.get(edge.subject_id) ?? 0) + 1);
    degree.set(edge.object_id, (degree.get(edge.object_id) ?? 0) + 1);
  }
  const nodes = [...nodeTypes.entries()].sort().map(([id, type]) => {
    const company = companies.get(id);
    const event = type === 'Event' ? eventById.get(id) : undefined;
    const fallbackName = id.replaceAll('_', ' ');
    return {
      id,
      label: company?.ticker ?? (event ? `${event.event_type.replaceAll('_', ' ')} · ${event.event_date}` : fallbackName.replace(/\b\w/g, (char) => char.toUpperCase())),
      type,
      name: company?.name ?? event?.summary ?? fallbackName,
      ticker: company?.ticker ?? null,
      degree: degree.get(id) ?? 0,
      recent_events: recentEvents.get(id) ?? []
    };
  });
  return { as_of_ts: asOfTs, nodes, edges: selectedEdges };
}

const staticApi = {
  tickers: async () => (await staticDataset()).tickers,
  asOfDates: async (ticker?: string) => {
    const dataset = await staticDataset();
    if (!ticker) return dataset.as_of_dates;
    const articleIds = new Set(dataset.article_tickers.filter((row) => row.ticker === ticker).map((row) => row.article_id));
    const eventIds = new Set(dataset.event_entities.filter((row) => row.canonical_id === ticker).map((row) => row.event_id));
    return [...new Set([
      ...dataset.related_stock_features.filter((row) => row.target_ticker === ticker).map((row) => row.as_of_ts),
      ...dataset.news.filter((row) => articleIds.has(row.article_id)).map((row) => row.known_at),
      ...dataset.events.filter((row) => eventIds.has(row.event_id)).map((row) => row.known_at)
    ])]
      .sort((a, b) => asTime(a) - asTime(b));
  },
  prices: async (ticker: string, from: string, to: string, asOfTs: string) => {
    const dataset = await staticDataset();
    return dataset.prices
      .filter((row) => row.ticker === ticker && row.date >= from && row.date <= to && validAsOf(row.known_at, asOfTs))
      .sort((a, b) => a.date.localeCompare(b.date));
  },
  news: async (ticker: string, from: string, to: string, asOfTs: string) => {
    const dataset = await staticDataset();
    const articleIds = new Set(dataset.article_tickers.filter((row) => !ticker || row.ticker === ticker).map((row) => row.article_id));
    return dataset.news
      .filter((row) => articleIds.has(row.article_id) && row.published_at.slice(0, 10) >= from && row.published_at.slice(0, 10) <= to && validAsOf(row.known_at, asOfTs))
      .sort((a, b) => asTime(b.known_at) - asTime(a.known_at));
  },
  events: async (ticker: string, asOfTs: string) => {
    const dataset = await staticDataset();
    const eventIds = new Set(dataset.event_entities.filter((row) => !ticker || row.canonical_id === ticker).map((row) => row.event_id));
    return dataset.events
      .filter((row) => eventIds.has(row.event_id) && validAsOf(row.known_at, asOfTs))
      .sort((a, b) => asTime(b.known_at) - asTime(a.known_at));
  },
  related: async (ticker: string, asOfTs: string, limit = 6) => {
    const dataset = await staticDataset();
    const featureAsOf = latestFeatureAsOf(dataset.related_stock_features, ticker, asOfTs);
    if (!featureAsOf) return [];
    return dataset.related_stock_features
      .filter((row) => row.target_ticker === ticker && row.as_of_ts === featureAsOf)
      .map((row) => ({
        ...row,
        explanation_json: typeof row.explanation_json === 'string' ? JSON.parse(row.explanation_json as unknown as string) : row.explanation_json
      }))
      .sort((a, b) => b.combined_score - a.combined_score)
      .slice(0, limit);
  },
  kg: async (ticker: string, asOfTs: string, depth = 2) => buildStaticKg(await staticDataset(), ticker, asOfTs, depth),
  dqChecks: async () => {
    const dataset = await staticDataset();
    const latestRunId = dataset.pipeline_runs[0]?.run_id;
    return dataset.dq_checks.filter((row) => row.run_id === latestRunId);
  },
  lineage: async (featureId: string) => {
    const dataset = await staticDataset();
    const feature = dataset.related_stock_features.find((row) => row.feature_id === featureId);
    if (!feature) throw new Error('Feature not found');
    return {
      feature: {
        ...feature,
        explanation_json: typeof feature.explanation_json === 'string' ? JSON.parse(feature.explanation_json as unknown as string) : feature.explanation_json
      },
      lineage: dataset.feature_lineage.filter((row) => row.feature_id === featureId)
    };
  }
};

const remoteApi = {
  tickers: () => request<Ticker[]>('/tickers'),
  asOfDates: (ticker?: string) => request<string[]>(`/as-of-dates${qs({ ticker })}`),
  prices: (ticker: string, from: string, to: string, asOfTs: string) =>
    request<PricePoint[]>(`/prices/${ticker}${qs({ from, to, as_of_ts: asOfTs })}`),
  news: (ticker: string, from: string, to: string, asOfTs: string) =>
    request<NewsArticle[]>(`/news${qs({ ticker, from, to, as_of_ts: asOfTs })}`),
  events: (ticker: string, asOfTs: string) => request<EventRow[]>(`/events${qs({ ticker, as_of_ts: asOfTs })}`),
  related: (ticker: string, asOfTs: string, limit = 6) =>
    request<RelatedStock[]>(`/related-stocks/${ticker}${qs({ as_of_ts: asOfTs, limit })}`),
  kg: (ticker: string, asOfTs: string, depth = 2) => request<KgResponse>(`/kg${qs({ ticker, as_of_ts: asOfTs, depth })}`),
  dqChecks: () => request<DqCheck[]>('/dq-checks'),
  lineage: (featureId: string) => request<LineageResponse>(`/feature-lineage/${encodeURIComponent(featureId)}`)
};

export const api = API_MODE === 'static' ? staticApi : remoteApi;
