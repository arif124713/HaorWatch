import React from 'react';
import { Gauge } from 'lucide-react';
import type { AnalysisDetail, LayerCatalogueResponse } from '../../types/api';
import { formatArea } from '../../lib/formatters';

interface ConfidencePanelProps {
  analysis: AnalysisDetail;
  catalogue: LayerCatalogueResponse;
}

/**
 * Feature B confidence summary. Values come from the backend layer catalogue
 * (areas) and analysis-detail processing_config (score distribution); when
 * neither is present the panel says so instead of inventing a chart.
 * Scores are model confidence scores — never labelled probabilities of flood.
 */
export const ConfidencePanel: React.FC<ConfidencePanelProps> = ({ analysis, catalogue }) => {
  const layers = Object.fromEntries(catalogue.layers.map((l) => [l.layer_key, l]));
  const ml = (analysis.processing_config?.ml ?? {}) as Record<string, unknown>;
  const conf = (ml.confidence_summary ?? {}) as Record<string, unknown>;
  const distribution = (conf.distribution ?? {}) as Record<string, unknown>;
  const binCounts = Array.isArray(distribution.bin_counts)
    ? (distribution.bin_counts as unknown[]).filter((v): v is number => typeof v === 'number')
    : [];
  const threshold = typeof ml.probability_threshold === 'number' ? ml.probability_threshold : null;

  const high = layers['high_confidence_water'];
  const low = layers['low_confidence_prediction'];
  const disagree = layers['model_disagreement'];
  const hasData =
    binCounts.length > 0 ||
    high?.available || low?.available || disagree?.available;

  if (!hasData) {
    return (
      <div className="absolute right-4 top-36 z-[1000] hidden w-72 rounded-lg border border-ink-border bg-white/95 p-3 text-xs text-ink-muted shadow-xs backdrop-blur-xs lg:block">
        <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink">
          <Gauge className="h-3.5 w-3.5 text-geo-uncertainty" aria-hidden />
          <span>Model confidence</span>
        </div>
        <p className="mt-1.5 leading-relaxed">
          Confidence products were not persisted for this run. Enable the
          confidence layers in the layer catalogue when available.
        </p>
      </div>
    );
  }

  const maxBin = Math.max(...binCounts, 1);
  const sumBins = binCounts.reduce((a, b) => a + b, 0);

  return (
    <section
      aria-label="Model confidence summary"
      className="absolute right-4 top-36 z-[1000] hidden w-72 rounded-lg border border-ink-border bg-white/95 p-3 shadow-xs backdrop-blur-xs lg:block"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-ink">
          <Gauge className="h-3.5 w-3.5 text-geo-uncertainty" aria-hidden />
          Model confidence
        </h3>
        <span className="font-mono text-[10px] text-stone-500">
          {analysis.model.version ?? 'version unavailable'}
        </span>
      </div>

      <dl className="mt-2 space-y-1 text-xs">
        <div className="flex justify-between gap-2">
          <dt className="text-ink-muted">Classification threshold (score)</dt>
          <dd className="font-semibold tabular-nums">
            {threshold === null ? 'Unavailable' : threshold.toFixed(2)}
          </dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-ink-muted">High-confidence water</dt>
          <dd className="font-semibold tabular-nums">{formatArea(high?.available ? high.area_km2 : null)}</dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-ink-muted">Low-confidence zone</dt>
          <dd className="font-semibold tabular-nums">{formatArea(low?.available ? low.area_km2 : null)}</dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-ink-muted">Model/Otsu disagreement</dt>
          <dd className="font-semibold tabular-nums">
            {formatArea(disagree?.available ? disagree.area_km2 : null)}
          </dd>
        </div>
      </dl>

      {binCounts.length > 0 && (
        <div className="mt-3">
          <div className="flex items-baseline justify-between">
            <span className="text-[11px] font-semibold text-ink">Score distribution (valid pixels)</span>
            <span className="font-mono text-[10px] text-stone-500">{sumBins.toLocaleString('en-US')} px</span>
          </div>
          <div
            className="mt-1.5 flex h-14 items-end gap-[2px]"
            role="img"
            aria-label={`Prediction-score distribution across ${binCounts.length} bins over valid pixels`}
          >
            {binCounts.map((count, i) => (
              <div
                key={i}
                className="flex-1 rounded-t-sm bg-geo-water/70"
                style={{ height: `${Math.max(4, (count / maxBin) * 100)}%` }}
                title={`Score bin ${i}: ${count.toLocaleString('en-US')} pixels`}
              />
            ))}
          </div>
          <div className="mt-1 flex justify-between font-mono text-[9px] text-stone-400">
            <span>0.0</span>
            <span>low-conf. band</span>
            <span>1.0</span>
          </div>
        </div>
      )}

      <p className="mt-2.5 border-t border-stone-100 pt-2 text-[11px] leading-relaxed text-stone-600">
        Scores near the threshold are low-confidence. Disagreement does not show
        which method is correct. Scores are model confidence scores, not
        calibrated probabilities of flood occurrence.
      </p>
    </section>
  );
};
