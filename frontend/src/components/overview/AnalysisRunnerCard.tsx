import React, { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Play, Loader2, CheckCircle2, AlertTriangle, Clock } from 'lucide-react';
import { apiClient, ApiError } from '../../lib/api-client';

const OPERATOR_KEY_STORAGE = 'haorwatch_operator_key';

function defaultStart(): string {
  return new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
}

function defaultEnd(): string {
  return new Date().toISOString().slice(0, 10);
}

export const AnalysisRunnerCard: React.FC<{ slug: string }> = ({ slug }) => {
  const queryClient = useQueryClient();
  const [startDate, setStartDate] = useState(defaultStart());
  const [endDate, setEndDate] = useState(defaultEnd());
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleRun() {
    let operatorKey = localStorage.getItem(OPERATOR_KEY_STORAGE) || '';
    if (!operatorKey) {
      const entered = window.prompt('Enter the operator API key (saved in this browser):');
      if (!entered) return;
      operatorKey = entered.trim();
      localStorage.setItem(OPERATOR_KEY_STORAGE, operatorKey);
    }

    setSubmitting(true);
    setError(null);
    setMessage('Queuing analysis on live Sentinel-1 data…');
    try {
      await apiClient.requestAnalysis(
        {
          study_area_slug: slug,
          observation_start: `${startDate}T00:00:00Z`,
          observation_end: `${endDate}T23:59:59Z`,
          run_ml: true,
          run_baseline: true,
          run_exposure: true,
        },
        operatorKey
      );
      setMessage(
        `Analysis queued for ${startDate} → ${endDate}. The pipeline is running on live satellite data — this page updates automatically (typically 1–3 minutes).`
      );
      await queryClient.invalidateQueries({ queryKey: ['analyses'] });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.code === 'ANALYSIS_ALREADY_RUNNING') {
          setError('An analysis is already running for this study area — wait for it to finish.');
        } else if (err.status === 401) {
          localStorage.removeItem(OPERATOR_KEY_STORAGE);
          setError('Operator key rejected — a new one will be requested on the next run.');
        } else {
          setError(`${err.code}: ${err.message}`);
        }
      } else {
        setError('Request failed.');
      }
      setMessage(null);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="rounded-2xl border border-ink-border bg-white shadow-xs p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-sans font-bold text-ink">
            <Play className="h-4 w-4 text-haor-600" />
            Run New Analysis
          </h2>
          <p className="text-xs text-stone-500 mt-0.5">
            Sentinel-1 flood mapping for any date window — results appear below when processed.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs text-stone-500">
            From
            <input
              type="date"
              value={startDate}
              max={defaultEnd()}
              onChange={(event) => setStartDate(event.target.value)}
              className="ml-1 rounded-lg border border-ink-border px-2 py-1 text-sm text-ink bg-white"
            />
          </label>
          <label className="text-xs text-stone-500">
            To
            <input
              type="date"
              value={endDate}
              min={startDate}
              onChange={(event) => setEndDate(event.target.value)}
              className="ml-1 rounded-lg border border-ink-border px-2 py-1 text-sm text-ink bg-white"
            />
          </label>
          <button
            type="button"
            onClick={handleRun}
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-xl bg-haor-600 px-4 py-2 text-sm font-semibold text-white hover:bg-haor-700 disabled:opacity-50"
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {submitting ? 'Queuing…' : 'Run Analysis'}
          </button>
        </div>
      </div>
      {message && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
          {status_hint_icon(message)}
          <span>{message}</span>
        </div>
      )}
      {error && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}
    </section>
  );
};

function status_hint_icon(message: string): React.ReactNode {
  if (message.startsWith('Analysis queued')) return <Clock className="h-4 w-4 shrink-0 text-emerald-600" />;
  return <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />;
}
