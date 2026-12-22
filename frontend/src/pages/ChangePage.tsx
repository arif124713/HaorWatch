import React, { useEffect, useMemo, useState } from 'react';
import { GitCompare, Play, AlertTriangle, Info } from 'lucide-react';
import {
  useAnalysesList,
  useComparisonLayers,
  useStudyAreaDetail,
} from '../hooks/useHaorWatch';
import { STUDY_AREA_SLUG } from '../lib/config';
import { apiClient, ApiError } from '../lib/api-client';
import { ComparisonMap, ComparisonViewMode } from '../components/change/ComparisonMap';
import { EmptyState } from '../components/ui/EmptyState';
import { ErrorState } from '../components/ui/ErrorState';
import { Skeleton } from '../components/ui/Skeleton';
import { formatArea, formatDate, formatPercentChange, formatScore } from '../lib/formatters';
import type { ComparisonResponse } from '../types/api';

const OPERATOR_KEY_STORAGE = 'haorwatch_operator_key';

function MetricRow({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-stone-100 py-2 text-xs last:border-0">
      <dt className="text-ink-muted">{label}</dt>
      <dd className={`font-semibold tabular-nums ${tone ?? 'text-ink'}`}>{value}</dd>
    </div>
  );
}

export const ChangePage: React.FC = () => {
  const { data: list, isLoading, error } = useAnalysesList(STUDY_AREA_SLUG, 50);
  const { data: studyArea } = useStudyAreaDetail(STUDY_AREA_SLUG);
  const bounds = studyArea?.bounds ?? [91.98, 24.6, 92.12, 24.74];

  const completed = useMemo(() => {
    const items = (list?.items ?? []).filter((a) => a.status === 'completed');
    return [...items].sort((a, b) =>
      (a.observation_end ?? a.created_at).localeCompare(b.observation_end ?? b.created_at),
    );
  }, [list]);

  const [earlierId, setEarlierId] = useState<string>('');
  const [laterId, setLaterId] = useState<string>('');
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [mode, setMode] = useState<ComparisonViewMode>('change');
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);

  useEffect(() => {
    if (completed.length >= 2) {
      setLaterId((prev) => prev || completed[completed.length - 1].id);
      setEarlierId((prev) => prev || completed[completed.length - 2].id);
    }
  }, [completed]);

  const { data: layersData } = useComparisonLayers(comparison?.comparison_id);

  const earlier = completed.find((a) => a.id === earlierId);
  const later = completed.find((a) => a.id === laterId);

  const earlierRef = earlier?.observation_end ?? earlier?.observation_start ?? null;
  const laterRef = later?.observation_end ?? later?.observation_start ?? null;
  const temporalOrderInvalid =
    !!earlierRef && !!laterRef && new Date(laterRef).getTime() <= new Date(earlierRef).getTime();

  async function handleCompare() {
    if (!earlierId || !laterId || earlierId === laterId) {
      setRunError('Select two different completed observations.');
      return;
    }
    if (earlierRef && laterRef && new Date(laterRef).getTime() <= new Date(earlierRef).getTime()) {
      setRunError(
        `These observations share the same timestamp (${formatDate(laterRef)}). ` +
        'Change detection needs a strictly later observation — process another date window from the Overview first.',
      );
      return;
    }
    let operatorKey = localStorage.getItem(OPERATOR_KEY_STORAGE) || '';
    if (!operatorKey) {
      const entered = window.prompt('Enter the operator API key (saved in this browser) to create a comparison:');
      if (!entered) return;
      operatorKey = entered.trim();
      localStorage.setItem(OPERATOR_KEY_STORAGE, operatorKey);
    }
    setRunning(true);
    setRunError(null);
    try {
      const result = await apiClient.compareAnalyses(
        { earlier_analysis_id: earlierId, later_analysis_id: laterId },
        operatorKey,
      );
      setComparison(result);
      setMode('change');
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) localStorage.removeItem(OPERATOR_KEY_STORAGE);
        setRunError(`${err.code}: ${err.message}`);
      } else {
        setRunError('Comparison request failed. Check the backend is reachable.');
      }
    } finally {
      setRunning(false);
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse" aria-busy="true">
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-[480px] w-full rounded-lg" />
      </div>
    );
  }

  if (error) {
    return <ErrorState title="Unable to load analyses" message={(error as Error).message} onRetry={() => window.location.reload()} />;
  }

  if (completed.length < 2) {
    return (
      <EmptyState
        title="Change comparison unavailable"
        description={`Change detection needs two completed observations of ${STUDY_AREA_SLUG}. ${completed.length} completed observation(s) exist so far — no earlier observation is fabricated. Process another analysis window from the Overview, then return here.`}
        actionLabel="Go to Overview"
        onAction={() => { window.location.href = '/'; }}
      />
    );
  }

  const selectClass =
    'h-9 w-full min-w-0 rounded-lg border border-ink-border bg-white px-2 text-xs font-semibold shadow-2xs sm:max-w-xs';

  return (
    <div className="space-y-5 animate-fade-in">
      <header className="border-b border-stone-200 pb-4">
        <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-haor-700">
          <GitCompare className="h-4 w-4" aria-hidden />
          <span>Observation-to-observation change</span>
        </div>
        <h1 className="mt-1 text-2xl font-black tracking-tight text-ink">Flood Change Detection</h1>
        <p className="mt-1 max-w-3xl text-sm text-ink-muted">
          Compares the thresholded ML flood masks of two completed analyses on their common grid.
          Unobserved pixels are never treated as dry land.
        </p>
      </header>

      <section aria-label="Comparison controls" className="flex flex-wrap items-end gap-3 rounded-lg border border-ink-border bg-white p-4 shadow-xs">
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs font-semibold text-ink sm:flex-none">
          Earlier observation
          <select className={selectClass} value={earlierId} onChange={(e) => setEarlierId(e.target.value)} aria-label="Earlier observation">
            {completed.map((a) => (
              <option key={a.id} value={a.id}>
                {formatDate(a.observation_end ?? a.observation_start)} — {a.analysis_label} ({a.id.slice(0, 8)})
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs font-semibold text-ink sm:flex-none">
          Later observation
          <select className={selectClass} value={laterId} onChange={(e) => setLaterId(e.target.value)} aria-label="Later observation">
            {completed.map((a) => (
              <option key={a.id} value={a.id}>
                {formatDate(a.observation_end ?? a.observation_start)} — {a.analysis_label} ({a.id.slice(0, 8)})
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={handleCompare}
          disabled={running || !earlierId || !laterId || temporalOrderInvalid}
          title={temporalOrderInvalid ? 'The later observation must be strictly after the earlier one' : undefined}
          className="inline-flex h-9 items-center gap-2 rounded-lg bg-haor-600 px-4 text-xs font-bold text-white shadow-2xs hover:bg-haor-700 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" aria-hidden />
          {running ? 'Comparing…' : 'Run comparison'}
        </button>
        <div className="ml-auto flex gap-1" role="group" aria-label="Map view mode">
          {(['change', 'earlier', 'later', 'swipe'] as ComparisonViewMode[]).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              aria-pressed={mode === m}
              className={`h-8 rounded-md px-2.5 text-[11px] font-bold capitalize ${mode === m ? 'bg-ink text-white' : 'border border-ink-border bg-white text-ink-muted hover:bg-stone-50'}`}
            >
              {m === 'swipe' ? 'Swipe' : m}
            </button>
          ))}
        </div>
      </section>

      {temporalOrderInvalid && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>
            Both selected runs share the same observation timestamp ({formatDate(laterRef)}), so no
            temporal change can be computed between them. Process a different date window from the
            Overview to create a comparable observation. The Earlier/Later/Swipe views below still work.
          </span>
        </div>
      )}

      {runError && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>{runError}</span>
        </div>
      )}

      {comparison ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <ComparisonMap
              bounds={bounds}
              mode={mode}
              earlierId={comparison.earlier_analysis_id}
              laterId={comparison.later_analysis_id}
              changeLayers={layersData?.layers ?? []}
              earlierLabel={formatDate(comparison.earlier_observation_end)}
              laterLabel={formatDate(comparison.later_observation_end)}
            />
            {comparison.methodology && (
              <p className="mt-2 flex items-start gap-1.5 text-[11px] leading-relaxed text-stone-500">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                <span>{comparison.methodology}</span>
              </p>
            )}
          </div>
          <aside className="lg:col-span-4" aria-label="Comparison summary">
            <dl className="rounded-lg border border-ink-border bg-white p-4 shadow-xs">
              <MetricRow label={`Earlier flood (${formatDate(comparison.earlier_observation_end)})`} value={formatArea(comparison.earlier_flood_area_km2)} />
              <MetricRow label={`Later flood (${formatDate(comparison.later_observation_end)})`} value={formatArea(comparison.later_flood_area_km2)} />
              <MetricRow label="Newly detected water" value={formatArea(comparison.newly_detected_area_km2)} tone="text-geo-water" />
              <MetricRow label="Water retreat" value={formatArea(comparison.retreat_area_km2)} tone="text-geo-retreat" />
              <MetricRow label="Persistent water" value={formatArea(comparison.persistent_area_km2)} tone="text-geo-persistent" />
              <MetricRow
                label="Net change (jointly observed)"
                value={comparison.net_change_km2 === null ? 'Unavailable' : `${comparison.net_change_km2 > 0 ? '+' : ''}${formatArea(comparison.net_change_km2)}`}
              />
              <MetricRow label="Percent change" value={formatPercentChange(comparison.percent_change)} />
              <MetricRow
                label="Jointly observed share"
                value={comparison.jointly_observed_fraction === null ? 'Unavailable' : formatScore(comparison.jointly_observed_fraction, 3)}
              />
              <MetricRow label="Model versions" value={`${comparison.earlier_model_version ?? 'Unavailable'} → ${comparison.later_model_version ?? 'Unavailable'}`} />
              <MetricRow label="Grid CRS" value={typeof comparison.grid?.crs === 'string' ? comparison.grid.crs : 'Unavailable'} />
            </dl>
            {comparison.limitations.length > 0 && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11px] leading-relaxed text-amber-950">
                <strong>Limitations.</strong>
                <ul className="mt-1 list-disc space-y-1 pl-4">
                  {comparison.limitations.map((lim, i) => <li key={i}>{lim}</li>)}
                </ul>
              </div>
            )}
          </aside>
        </div>
      ) : earlierId && laterId && mode !== 'change' ? (
        <ComparisonMap
          bounds={bounds}
          mode={mode}
          earlierId={earlierId}
          laterId={laterId}
          changeLayers={[]}
          earlierLabel={formatDate(earlierRef)}
          laterLabel={formatDate(laterRef)}
        />
      ) : (
        <div className="rounded-lg border border-dashed border-stone-300 bg-white p-8 text-center text-sm text-ink-muted">
          {temporalOrderInvalid
            ? 'Run the comparison after processing a later observation window. The Earlier, Later and Swipe views work immediately with the selected runs.'
            : 'Select two observations and run the comparison to compute change categories. Earlier, Later and Swipe views are available without running a comparison.'}
          {earlier && later && !temporalOrderInvalid
            ? ` (${formatDate(earlier.observation_end)} → ${formatDate(later.observation_end)})`
            : ''}
        </div>
      )}
    </div>
  );
};
