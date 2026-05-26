import { useEffect, useMemo, useState } from 'react';
import CytoscapeComponent from 'react-cytoscapejs';
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis
} from 'recharts';
import { api, DqCheck, EventRow, KgEdge, KgResponse, LineageResponse, NewsArticle, PricePoint, RelatedStock, Ticker } from './api/client';

type ChartEventRow = EventRow & { marker_ticker?: string };

const nodeColors: Record<string, string> = {
  Company: '#61dafb',
  Theme: '#f8c14a',
  Technology: '#8ee88e',
  Product: '#c792ea',
  Industry: '#f78c6c',
  Event: '#ff6b7a',
  Sector: '#7dd3fc',
  Country: '#f9a8d4',
  Regulator: '#fca5a5',
  MacroIndicator: '#a7f3d0',
  Person: '#d8b4fe'
};

const nodeTypeLabels: Record<string, string> = {
  company: 'Company',
  theme: 'Theme',
  technology: 'Technology',
  product: 'Product',
  industry: 'Industry',
  event: 'Event',
  sector: 'Sector',
  country: 'Country',
  regulator: 'Regulator',
  macroindicator: 'MacroIndicator',
  person: 'Person',
  customersegment: 'Theme',
  producttechnology: 'Technology'
};

function normalizeNodeType(value: string) {
  const key = value.replace(/\s+/g, '').toLowerCase();
  return nodeTypeLabels[key] ?? value;
}

function score(value: number) {
  return Number.isFinite(value) ? value.toFixed(1) : '0.0';
}

function pct(value: number) {
  return `${Math.round(value * 100)}%`;
}

function fmt(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(2) : String(value ?? '');
}

function isoDate(value: Date) {
  return value.toISOString().slice(0, 10);
}

function chartDateLabel(value: unknown) {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return new Date(value).toISOString().slice(0, 10);
  }
  return String(value ?? '');
}

function dateFromAsOf(value: string) {
  return new Date(value.replace(' ', 'T'));
}

function asTime(value: string) {
  return dateFromAsOf(value).getTime();
}

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const eventPayload = payload.find((item: any) => item.payload?.events)?.payload as { events: ChartEventRow[] } | undefined;
  const firstEvent = eventPayload?.events[0];
  return (
    <div className="chart-tooltip">
      <strong>{chartDateLabel(label)}</strong>
      {payload
        .filter((item: any) => (item.dataKey === 'target' || item.dataKey === 'related') && !item.payload?.events)
        .map((item: any) => (
          <span key={item.name} style={{ color: item.color }}>
            {item.name}: {fmt(item.value)}
          </span>
        ))}
      {eventPayload && (
        <div className="tooltip-event">
          <b>
            {firstEvent?.marker_ticker ? `${firstEvent.marker_ticker} · ` : ''}
            {firstEvent?.event_type.replaceAll('_', ' ')}
            {eventPayload.events.length > 1 ? ` +${eventPayload.events.length - 1}` : ''}
          </b>
          <span>{firstEvent?.summary}</span>
          <small>known_at {firstEvent?.known_at}</small>
        </div>
      )}
    </div>
  );
}

function App() {
  const [tickers, setTickers] = useState<Ticker[]>([]);
  const [asOfDates, setAsOfDates] = useState<string[]>([]);
  const [selectedTicker, setSelectedTicker] = useState('NVDA.US');
  const [selectedAsOf, setSelectedAsOf] = useState('');
  const [fromDate, setFromDate] = useState('2024-01-01');
  const [toDate, setToDate] = useState('2024-12-31');
  const [news, setNews] = useState<NewsArticle[]>([]);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [kg, setKg] = useState<KgResponse>({ as_of_ts: '', nodes: [], edges: [] });
  const [related, setRelated] = useState<RelatedStock[]>([]);
  const [selectedRelated, setSelectedRelated] = useState('');
  const [targetPrices, setTargetPrices] = useState<PricePoint[]>([]);
  const [relatedPrices, setRelatedPrices] = useState<PricePoint[]>([]);
  const [relatedEvents, setRelatedEvents] = useState<EventRow[]>([]);
  const [dqChecks, setDqChecks] = useState<DqCheck[]>([]);
  const [lineage, setLineage] = useState<LineageResponse | null>(null);
  const [auditLineage, setAuditLineage] = useState<LineageResponse | null>(null);
  const [edgeDetail, setEdgeDetail] = useState<KgEdge | null>(null);
  const [eventDetail, setEventDetail] = useState<ChartEventRow[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([api.tickers(), api.dqChecks()])
      .then(([tickerRows, checks]) => {
        setTickers(tickerRows);
        setSelectedTicker(tickerRows.find((row) => row.ticker === 'NVDA.US')?.ticker ?? tickerRows[0]?.ticker ?? '');
        setDqChecks(checks);
      })
      .catch((err) => setError(`Initial load failed: ${err.message}`));
  }, []);

  useEffect(() => {
    if (!selectedTicker) return;
    api.asOfDates(selectedTicker)
      .then((dates) => {
        const latestAsOf = dates[dates.length - 1] ?? '';
        setAsOfDates(dates);
        setSelectedAsOf((current) => (dates.includes(current) ? current : latestAsOf));
        if (latestAsOf && !selectedAsOf) {
          setFromDate('2024-01-01');
          setToDate(isoDate(dateFromAsOf(latestAsOf)));
        }
      })
      .catch((err) => setError(`As-of load failed: ${err.message}`));
  }, [selectedTicker, selectedAsOf]);

  useEffect(() => {
    if (!selectedTicker || !selectedAsOf) return;
    setNews([]);
    setEvents([]);
    setKg({ as_of_ts: '', nodes: [], edges: [] });
    setRelated([]);
    setTargetPrices([]);
    setRelatedPrices([]);
    setRelatedEvents([]);
    setSelectedRelated('');
    Promise.all([
      api.news(selectedTicker, fromDate, toDate, selectedAsOf),
      api.events(selectedTicker, selectedAsOf),
      api.kg(selectedTicker, selectedAsOf, 2),
      api.related(selectedTicker, selectedAsOf, 6),
      api.prices(selectedTicker, fromDate, toDate, selectedAsOf),
      api.dqChecks()
    ])
      .then(([newsRows, eventRows, kgRows, relatedRows, priceRows, checks]) => {
        setNews(newsRows);
        setEvents(eventRows);
        setKg(kgRows);
        setRelated(relatedRows);
        setTargetPrices(priceRows);
        setDqChecks(checks);
        const nextRelated = relatedRows[0]?.related_ticker ?? '';
        setSelectedRelated((current) => (relatedRows.some((row) => row.related_ticker === current) ? current : nextRelated));
        setLineage(null);
        setAuditLineage(null);
        setEdgeDetail(null);
        setEventDetail(null);
      })
      .catch((err) => setError(`Data load failed: ${err.message}`));
  }, [selectedTicker, selectedAsOf, fromDate, toDate]);

  useEffect(() => {
    if (!selectedRelated || !selectedAsOf) {
      setRelatedPrices([]);
      setRelatedEvents([]);
      return;
    }
    setRelatedPrices([]);
    setRelatedEvents([]);
    Promise.all([
      api.prices(selectedRelated, fromDate, toDate, selectedAsOf),
      api.events(selectedRelated, selectedAsOf)
    ])
      .then(([priceRows, eventRows]) => {
        setRelatedPrices(priceRows);
        setRelatedEvents(eventRows);
      })
      .catch((err) => setError(`Related load failed: ${err.message}`));
  }, [selectedRelated, selectedAsOf, fromDate, toDate]);

  const chartData = useMemo(() => {
    const sortedTargetPrices = [...targetPrices].sort((a, b) => a.date.localeCompare(b.date));
    const sortedRelatedPrices = [...relatedPrices].sort((a, b) => a.date.localeCompare(b.date));
    const targetBase = sortedTargetPrices[0]?.price ?? 1;
    const relatedBase = sortedRelatedPrices[0]?.price ?? 1;
    const relatedByDate = new Map(sortedRelatedPrices.map((point) => [point.date, point]));
    return sortedTargetPrices.map((point) => {
      const relatedPoint = relatedByDate.get(point.date);
      return {
        date: point.date,
        dateTs: new Date(`${point.date}T00:00:00Z`).getTime(),
        target: (point.price / targetBase) * 100,
        related: relatedPoint ? (relatedPoint.price / relatedBase) * 100 : null
      };
    });
  }, [targetPrices, relatedPrices]);

  const yDomain = useMemo(() => {
    const values = chartData.flatMap((point) => [point.target, point.related]).filter((value) => typeof value === 'number' && Number.isFinite(value)) as number[];
    if (!values.length) return [0, 100];
    const min = Math.min(...values);
    const max = Math.max(...values);
    const padding = Math.max(5, (max - min) * 0.08);
    return [Math.max(0, min - padding), max + padding];
  }, [chartData]);

  const visibleEvents = useMemo(
    () => events.filter((event) => event.event_date >= fromDate && event.event_date <= toDate),
    [events, fromDate, toDate]
  );

  const visibleRelatedEvents = useMemo(
    () => relatedEvents.filter((event) => event.event_date >= fromDate && event.event_date <= toDate),
    [relatedEvents, fromDate, toDate]
  );

  const targetMarkerData = useMemo(() => {
    const chartByDate = new Map(chartData.map((point) => [point.date, point]));
    const eventsByDate = new Map<string, ChartEventRow[]>();
    for (const event of visibleEvents) {
      const point = chartByDate.get(event.event_date);
      if (!point) continue;
      eventsByDate.set(event.event_date, [...(eventsByDate.get(event.event_date) ?? []), { ...event, marker_ticker: selectedTicker }]);
    }
    return [...eventsByDate.entries()].map(([date, dateEvents]) => ({
      date,
      dateTs: new Date(`${date}T00:00:00Z`).getTime(),
      target: chartByDate.get(date)!.target,
      events: dateEvents
    }));
  }, [visibleEvents, chartData, selectedTicker]);

  const relatedMarkerData = useMemo(() => {
    const chartByDate = new Map(chartData.map((point) => [point.date, point]));
    const eventsByDate = new Map<string, ChartEventRow[]>();
    for (const event of visibleRelatedEvents) {
      const point = chartByDate.get(event.event_date);
      if (!point || typeof point.related !== 'number') continue;
      eventsByDate.set(event.event_date, [...(eventsByDate.get(event.event_date) ?? []), { ...event, marker_ticker: selectedRelated }]);
    }
    return [...eventsByDate.entries()].map(([date, dateEvents]) => ({
      date,
      dateTs: new Date(`${date}T00:00:00Z`).getTime(),
      related: chartByDate.get(date)!.related,
      events: dateEvents
    }));
  }, [visibleRelatedEvents, chartData, selectedRelated]);

  const cytoscapeElements = useMemo(() => {
    const nodes = kg.nodes.map((node) => {
      const type = normalizeNodeType(node.type);
      return {
        data: { id: node.id, label: node.label, type },
        classes: type
      };
    });
    const edges = kg.edges.map((edge) => ({
      data: {
        id: edge.edge_id,
        source: edge.subject_id,
        target: edge.object_id,
        label: edge.relation
      }
    }));
    return [...nodes, ...edges];
  }, [kg]);

  const selectedCompany = tickers.find((row) => row.ticker === selectedTicker);
  const topRelated = related.find((row) => row.related_ticker === selectedRelated) ?? related[0];

  useEffect(() => {
    if (!topRelated?.feature_id) {
      setAuditLineage(null);
      return;
    }
    api.lineage(topRelated.feature_id)
      .then(setAuditLineage)
      .catch((err) => setError(`Audit lineage load failed: ${err.message}`));
  }, [topRelated?.feature_id]);

  const latestInputKnownAt = useMemo(() => {
    const values = auditLineage?.lineage.map((row) => row.input_known_at) ?? [];
    return values.length ? [...values].sort((a, b) => asTime(b) - asTime(a))[0] : '';
  }, [auditLineage]);
  const topFeaturePitClean = !latestInputKnownAt || asTime(latestInputKnownAt) <= asTime(selectedAsOf);
  const nodeLabelById = useMemo(() => new Map(kg.nodes.map((node) => [node.id, node.label])), [kg.nodes]);
  const chartKey = `${selectedTicker}:${selectedRelated}:${selectedAsOf}:${fromDate}:${toDate}`;

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>PIT-Aware AI Semiconductor Event Graph</h1>
          <p>{selectedCompany?.name ?? selectedTicker} · Related-stock discovery with lineage and data quality controls</p>
        </div>
        <div className="controls">
          <label>
            Ticker
            <select value={selectedTicker} onChange={(event) => setSelectedTicker(event.target.value)}>
              {tickers.map((ticker) => (
                <option key={ticker.ticker} value={ticker.ticker}>
                  {ticker.ticker}
                </option>
              ))}
            </select>
          </label>
          <label>
            PIT As-Of
            <select value={selectedAsOf} onChange={(event) => setSelectedAsOf(event.target.value)}>
              {asOfDates.map((date) => (
                <option key={date} value={date}>
                  {date}
                </option>
              ))}
            </select>
          </label>
          <label>
            Chart/News From
            <input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} />
          </label>
          <label>
            Chart/News To
            <input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} />
          </label>
          <span className="badge">Seeded + EODHD/GPT PIT-safe demo</span>
        </div>
      </header>

      {error && <div className="error">{error}</div>}

      <main className="grid">
        <section className="panel news-panel">
          <div className="panel-title">
            <h2>News & Events</h2>
            <span>{news.length} articles · {visibleEvents.length} events</span>
          </div>
          <div className="section-list">
            {visibleEvents.map((event) => (
              <button key={event.event_id} className="event-row" onClick={() => setEventDetail([event])}>
                <strong>{event.event_type.replaceAll('_', ' ')}</strong>
                <span>{event.summary}</span>
                <small>{event.known_at} · confidence {pct(event.confidence)}</small>
              </button>
            ))}
            {news.map((article) => (
              <article key={article.article_id} className="article-row">
                <strong>{article.title}</strong>
                <span>{article.content}</span>
                <small>known_at {article.known_at} · sentiment {article.sentiment_score.toFixed(2)}</small>
              </article>
            ))}
          </div>
        </section>

        <section className="panel graph-panel">
          <div className="panel-title">
            <h2>Evidence KG</h2>
            <span>{kg.nodes.length} nodes · {kg.edges.length} edges</span>
          </div>
          <div className="legend">
            {Object.entries(nodeColors).map(([type, color]) => (
              <span key={type}><i style={{ background: color }} />{type}</span>
            ))}
          </div>
          <CytoscapeComponent
            elements={cytoscapeElements}
            className="cytoscape"
            layout={{ name: 'concentric', animate: false, fit: true, padding: 34, minNodeSpacing: 42 }}
            stylesheet={[
              {
                selector: 'node',
                style: {
                  label: 'data(label)',
                  'background-color': (node: any) => nodeColors[node.data('type')] ?? '#9aa7b2',
                  color: '#dbe7ef',
                  'font-size': 10,
                  'text-valign': 'bottom',
                  'text-margin-y': 8,
                  'text-wrap': 'wrap',
                  'text-max-width': 80,
                  width: 24,
                  height: 24,
                  'border-width': 1,
                  'border-color': '#1d2b35'
                }
              },
              {
                selector: 'edge',
                style: {
                  label: 'data(label)',
                  width: 1.4,
                  'line-color': '#51616d',
                  'target-arrow-color': '#51616d',
                  'target-arrow-shape': 'triangle',
                  'curve-style': 'bezier',
                  color: '#91a1ae',
                  'font-size': 8,
                  'text-rotation': 'autorotate',
                  'text-background-color': '#0b1117',
                  'text-background-opacity': 0.82,
                  'text-background-padding': 2
                }
              }
            ]}
            cy={(cy: any) => {
              window.setTimeout(() => {
                cy.resize();
                cy.layout({ name: 'concentric', animate: false, fit: true, padding: 34, minNodeSpacing: 42 }).run();
                cy.fit(undefined, 34);
              }, 100);
              cy.removeAllListeners('tap');
              cy.on('tap', 'edge', (event: any) => {
                const id = event.target.id();
                setEdgeDetail(kg.edges.find((edge) => edge.edge_id === id) ?? null);
              });
            }}
          />
          <div className="detail-strip">
            {edgeDetail ? (
              <>
                <strong>
                  {nodeLabelById.get(edgeDetail.subject_id) ?? edgeDetail.subject_id} → {edgeDetail.relation} → {nodeLabelById.get(edgeDetail.object_id) ?? edgeDetail.object_id}
                </strong>
                <span>{edgeDetail.evidence_text}</span>
                <small>event {edgeDetail.event_id} · article {edgeDetail.source_article_id} · known_at {edgeDetail.known_at}</small>
              </>
            ) : (
              <span>Click an edge for evidence, article, event, and known_at.</span>
            )}
          </div>
        </section>

        <section className="panel ranking-panel">
          <div className="panel-title">
            <h2>Related Stock Ranking</h2>
            <span>{related.length} candidates · universe-bounded</span>
          </div>
          <div className="ranking-list">
            {related.map((row) => (
              <button
                key={row.feature_id}
                className={`rank-card ${selectedRelated === row.related_ticker ? 'active' : ''}`}
                onClick={() => setSelectedRelated(row.related_ticker)}
              >
                <div className="rank-head">
                  <strong>{row.related_ticker}</strong>
                  <b>{score(row.combined_score)}</b>
                </div>
                <div className="metric-grid">
                  <span>Corr {pct(row.rolling_corr_score)}</span>
                  <span>News {pct(row.news_cooccurrence_score)}</span>
                  <span>Events {pct(row.event_coexposure_score)}</span>
                  <span>Graph {pct(row.graph_proximity_score)}</span>
                </div>
                <p>{row.explanation}</p>
                <span
                  className="lineage-button"
                  onClick={(event) => {
                    event.stopPropagation();
                    api.lineage(row.feature_id).then(setLineage).catch((err) => setError(`Lineage load failed: ${err.message}`));
                  }}
                >
                  Show lineage
                </span>
              </button>
            ))}
          </div>
        </section>

        <section className="panel chart-panel">
          <div className="panel-title">
            <h2>Adjusted Close Index (Base=100)</h2>
            <span>{selectedTicker} vs {topRelated?.related_ticker ?? selectedRelated}</span>
          </div>
          <ResponsiveContainer key={chartKey} width="100%" height={260}>
            <ComposedChart data={chartData} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#21303a" />
              <XAxis
                dataKey="dateTs"
                type="number"
                scale="time"
                domain={['dataMin', 'dataMax']}
                tick={{ fill: '#80909c', fontSize: 11 }}
                minTickGap={28}
                tickFormatter={chartDateLabel}
              />
              <YAxis
                tick={{ fill: '#80909c', fontSize: 11 }}
                domain={yDomain}
                tickFormatter={(value) => Number(value).toFixed(1)}
              />
              <Tooltip content={<ChartTooltip />} cursor={{ stroke: '#314553', strokeDasharray: '3 3' }} />
              <Legend />
              <Line type="linear" dataKey="target" name={selectedTicker} stroke="#61dafb" dot={false} activeDot={false} strokeWidth={2} isAnimationActive={false} />
              <Line type="linear" dataKey="related" name={topRelated?.related_ticker ?? selectedRelated} stroke="#f8c14a" dot={false} activeDot={false} strokeWidth={2} isAnimationActive={false} />
              <Scatter
                data={targetMarkerData}
                dataKey="target"
                name={`${selectedTicker} event`}
                legendType="none"
                fill="#ff6b7a"
                activeShape={false}
                isAnimationActive={false}
                onClick={(payload: any) => setEventDetail(payload.events)}
              />
              <Scatter
                data={relatedMarkerData}
                dataKey="related"
                name={`${topRelated?.related_ticker ?? selectedRelated} event`}
                legendType="none"
                fill="#f8c14a"
                activeShape={false}
                isAnimationActive={false}
                onClick={(payload: any) => setEventDetail(payload.events)}
              />
            </ComposedChart>
          </ResponsiveContainer>
          <div className="detail-strip">
            {eventDetail ? (
              <>
                <strong>
                  {eventDetail[0].marker_ticker ? `${eventDetail[0].marker_ticker} · ` : ''}
                  {eventDetail[0].event_type.replaceAll('_', ' ')} · {eventDetail[0].event_date}
                  {eventDetail.length > 1 ? ` · ${eventDetail.length} events` : ''}
                </strong>
                <span>{eventDetail[0].summary}</span>
                <small>known_at {eventDetail[0].known_at} · article {eventDetail[0].source_article_id}</small>
              </>
            ) : (
              <span>Event markers use only known events for the selected as-of timestamp.</span>
            )}
          </div>
        </section>

        <section className="panel dq-panel">
          <div className="panel-title">
            <h2>Data Quality / PIT</h2>
            <span>{dqChecks.filter((check) => check.status === 'PASS').length}/{dqChecks.length} passing</span>
          </div>
          <div className="audit-strip">
            <div>
              <b>{topRelated?.related_ticker ?? '-'}</b>
              <span>Top related</span>
            </div>
            <div>
              <b>{topRelated ? score(topRelated.combined_score) : '-'}</b>
              <span>Combined score</span>
            </div>
            <div>
              <b>{latestInputKnownAt ? latestInputKnownAt.slice(0, 16) : '-'}</b>
              <span>Max input known_at</span>
            </div>
            <div className={topFeaturePitClean ? 'safe' : 'fail'}>
              <b>{topFeaturePitClean ? 'PIT clean' : 'Leak risk'}</b>
              <span>Top feature inputs</span>
            </div>
            <div>
              <b>{targetPrices.length + relatedPrices.length}</b>
              <span>Adj close points</span>
            </div>
            <div>
              <b>{news.length} / {visibleEvents.length + visibleRelatedEvents.length}</b>
              <span>Articles / events</span>
            </div>
          </div>
          <div className="dq-grid">
            {dqChecks.map((check) => (
              <div key={check.check_id} className={`dq-item ${check.status.toLowerCase()}`}>
                <b>{check.status === 'PASS' ? '✓' : '!'}</b>
                <span>{check.check_name.replaceAll('_', ' ')}</span>
                <small>{check.severity} · failed {check.failed_count}</small>
              </div>
            ))}
          </div>
        </section>
      </main>

      {lineage && (
        <div className="modal-backdrop" onClick={() => setLineage(null)}>
          <div className="modal" onClick={(event) => event.stopPropagation()}>
            <div className="panel-title">
              <h2>Feature Lineage</h2>
              <button onClick={() => setLineage(null)}>Close</button>
            </div>
            <p>{lineage.feature.explanation}</p>
            <div className="lineage-table">
              <div className="lineage-header">
                <span>Input</span>
                <span>ID</span>
                <span>known_at</span>
                <span>Contribution</span>
              </div>
              {lineage.lineage.slice(0, 120).map((row, index) => (
                <div key={`${row.input_type}-${row.input_id}-${index}`} className="lineage-row">
                  <span>{row.input_type}</span>
                  <span>{row.input_id}</span>
                  <span>{row.input_known_at}</span>
                  <span>{row.contribution_name} {pct(row.contribution_value)}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
