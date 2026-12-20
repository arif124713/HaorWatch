import React, { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { History, AlertTriangle, MousePointerClick } from 'lucide-react';
import { useHistorySummary, useTimeline } from '../hooks/useHaorWatch';
import { STUDY_AREA_SLUG } from '../lib/config';
import { EmptyState } from '../components/ui/EmptyState';
import { ErrorState } from '../components/ui/ErrorState';
import { Skeleton } from '../components/ui/Skeleton';
import { formatArea, formatCoverage, formatDate, formatFreshness } from '../lib/formatters';
import type { TimelinePoint } from '../types/api';

const W = 820;
const H = 240;
const PAD = { l: 48, r: 16, t: 16, b: 34 };

function xFor(point: TimelinePoint, index: number, points: TimelinePoint[]): number {
  const ref = point.observation_reference ?? point.observation_end ?? point.observation_start;
  const times = points.map((p) => new Date(p.observation_reference ?? p.observation_end ?? p.observation_start ?? '').getTime()).filter((v) => !isNaN(v));
  if (ref && times.length >= 2) {
    const t = new Date(ref).getTime();
    const min = Math.min(...times);
    const max = Math.max(...times);
    if (max > min) return PAD.l + ((t - min) / (max - min)) * (W - PAD.l - PAD.r);
  }
  const n = Math.max(points.length - 1, 1);
  return PAD.l + (index / n) * (W - PAD.l - PAD.r);
}

function typeLabel(type: string): string {
  if (type === 'temporal_composite') return 'Temporal composite';
  if (type === 'single') return 'Single acquisition';
  if (type === 'prepared') return 'Prepared data';
  return 'Unspecified';
}

export const TimelinePage: React.FC = () => {
  const navigate = useNavigate();
  const { data: timeline, isLoading, error } = useTimeline(STUDY_AREA_SLUG);
  const { data: summary } = useHistorySummary(STUDY_AREA_SLUG);

  const chart = useMemo(() => {
    const points = (timeline?.points ?? []).filter(
      (p) => p.status === 'completed' && p.detected_flood_area_km2 !== null,
    );
    const maxY = Math.max(
      1,
      ...points.map((p) => p.detected_flood_area_km2 ?? 0),
      ...points.map((p) => p.potentially_exposed_agricultural_area_km2 ?? 0),
    );
    const y = (v: number) => H - PAD.b - (v / maxY) * (H - PAD.t - PAD.b);
    const series = (key: 'detected_flood_area_km2' | 'potentially_exposed_agricultural_area_km2') =>
      points
        .map((p, i) => (p[key] === null ? null : `${xFor(p, i, points)},${y(p[key] as number)}`))
        .filter(Boolean)
        .join(' ');
    return { points, maxY, y, series };
  }, [timeline]);

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse" aria-busy="true">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-64 w-full rounded-lg" />
        <Skeleton className="h-48 w-full rounded-lg" />
      </div>
    );
  }

  if (error) {
    return <ErrorState title="Unable to load timeline" message={(error as Error).message} onRetry={() => window.location.reload()} />;
  }

  if (!timeline) {
    return <ErrorState title="Unable to load timeline" message="Timeline data is unavailable." onRetry={() => window.location.reload()} />;
  }

  const points = timeline.points;
  if (points.length === 0) {
    return (
      <EmptyState
        title="No historical observations"
        description="No completed analyses are persisted for this study area yet. The timeline is built only from real observations — acquisitions are never interpolated."
        actionLabel="Go to Overview"
        onAction={() => navigate('/')}
      />
    );
  }

  const { series, y } = chart;

  return (
    <div className="space-y-5 animate-fade-in">
      <header className="border-b border-stone-200 pb-4">
        <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-haor-700">
          <History className="h-4 w-4" aria-hidden />
          <span>Historical observations</span>
        </div>
        <h1 className="mt-1 text-2xl font-black tracking-tight text-ink">Observation Timeline</h1>
        <p className="mt-1 max-w-3xl text-sm text-ink-muted">
          {timeline.observation_count} completed observation(s) for {STUDY_AREA_SLUG}. Gaps are shown
          explicitly; nothing is interpolated between Sentinel-1 acquisitions.
        </p>
      </header>

      {(timeline.is_stale || timeline.warnings.length > 0) && (
        <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          <span className="flex items-center gap-1.5 font-semibold">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
            {timeline.is_stale
              ? `Latest observation is stale (${formatFreshness(timeline.latest_observation_reference)}). This is not real-time monitoring.`
              : 'Series warnings below.'}
          </span>
          {timeline.warnings.map((w, i) => <span key={i}>{w}</span>)}
          {timeline.max_gap_days !== null && <span>Longest gap: {timeline.max_gap_days} days</span>}
        </div>
      )}

      <section aria-label="Flood extent trend" className="rounded-lg border border-ink-border bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center gap-4 text-[11px] font-semibold text-ink-muted">
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 bg-geo-water" /> Detected flood extent</span>
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 bg-geo-cropland" /> Potentially exposed mapped cropland</span>
          <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-full border-2 border-stone-500 bg-white" /> Hollow marker = temporal composite</span>
          <span className="ml-auto flex items-center gap-1 text-stone-400"><MousePointerClick className="h-3.5 w-3.5" aria-hidden /> Select a point or row to open its map</span>
        </div>

        {chart.points.length === 0 ? (
          <p className="py-10 text-center text-sm text-ink-muted">No points with a measured detected-flood area yet.</p>
        ) : (
          <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full" role="img" aria-label="Detected flood and potentially exposed cropland area by observation date">
            {[0.25, 0.5, 0.75, 1].map((f) => (
              <g key={f}>
                <line x1={PAD.l} x2={W - PAD.r} y1={y(chart.maxY * f)} y2={y(chart.maxY * f)} stroke="#E5E7EB" strokeWidth="1" />
                <text x={PAD.l - 6} y={y(chart.maxY * f) + 3} textAnchor="end" fontSize="10" fill="#6B7280">
                  {(chart.maxY * f).toFixed(0)}
                </text>
              </g>
            ))}
            <polyline points={series('detected_flood_area_km2')} fill="none" stroke="#0284C7" strokeWidth="2" />
            <polyline points={series('potentially_exposed_agricultural_area_km2')} fill="none" stroke="#B45309" strokeWidth="2" strokeDasharray="5,3" />
            {chart.points.map((p, i) => {
              const cx = xFor(p, i, chart.points);
              const composite = p.observation_type === 'temporal_composite';
              return (
                <g key={p.analysis_id}>
                  {p.detected_flood_area_km2 !== null && (
                    <circle
                      cx={cx} cy={y(p.detected_flood_area_km2)} r="5"
                      fill={composite ? '#FFFFFF' : '#0284C7'} stroke="#0284C7" strokeWidth="2"
                      className="cursor-pointer"
                      onClick={() => navigate(`/map?analysis=${p.analysis_id}`)}
                    >
                      <title>{`${formatDate(p.observation_reference)} — ${formatArea(p.detected_flood_area_km2)} (open map)`}</title>
                    </circle>
                  )}
                  {i % Math.max(1, Math.floor(chart.points.length / 6)) === 0 && (
                    <text x={cx} y={H - 10} textAnchor="middle" fontSize="10" fill="#6B7280">
                      {formatDate(p.observation_reference).replace(' UTC', '')}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        )}
        <p className="text-[11px] text-stone-400">km² · dashed = potentially exposed mapped cropland (potential exposure only, not crop damage).</p>
      </section>

      <section aria-label="Observation list" className="overflow-x-auto rounded-lg border border-ink-border bg-white shadow-xs">
        <table className="w-full min-w-[760px] text-left text-xs">
          <thead className="border-b border-stone-200 bg-stone-50 text-[11px] uppercase tracking-wider text-stone-500">
            <tr>
              <th className="px-3 py-2.5 font-bold">Observation</th>
              <th className="px-3 py-2.5 font-bold">Semantics</th>
              <th className="px-3 py-2.5 font-bold">Model</th>
              <th className="px-3 py-2.5 font-bold text-right">Detected flood</th>
              <th className="px-3 py-2.5 font-bold text-right">Exposed cropland</th>
              <th className="px-3 py-2.5 font-bold">Coverage / quality</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {points.map((p) => (
              <tr
                key={p.analysis_id}
                className="cursor-pointer hover:bg-stone-50"
                onClick={() => navigate(`/map?analysis=${p.analysis_id}`)}
                tabIndex={0}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') navigate(`/map?analysis=${p.analysis_id}`); }}
                aria-label={`Open map for observation ${formatDate(p.observation_reference)}`}
              >
                <td className="px-3 py-2.5 font-semibold tabular-nums">{formatDate(p.observation_reference ?? p.observation_end)}</td>
                <td className="px-3 py-2.5">
                  <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${p.observation_type === 'temporal_composite' ? 'bg-amber-100 text-amber-900' : 'bg-stone-100 text-stone-700'}`}>
                    {typeLabel(p.observation_type)}
                  </span>
                </td>
                <td className="px-3 py-2.5 font-mono">{p.model_version ?? 'Unavailable'}</td>
                <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{formatArea(p.detected_flood_area_km2)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">{formatArea(p.potentially_exposed_agricultural_area_km2)}</td>
                <td className="px-3 py-2.5 text-stone-500">
                  {formatCoverage(p.valid_pixel_count, p.nodata_pixel_count)} · {p.quality_status}
                  {p.warnings.length > 0 && <span className="text-amber-700"> · {p.warnings.join(', ')}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {summary && (
        <p className="text-[11px] leading-relaxed text-stone-500">
          {summary.note} Freshness: {formatFreshness(summary.latest_observation_reference)}.
          {summary.monthly.length > 0 && (
            <> Monthly means cover {summary.monthly.map((m) => `${m.month} (n=${m.observation_count})`).join(', ')}.</>
          )}
        </p>
      )}
    </div>
  );
};
