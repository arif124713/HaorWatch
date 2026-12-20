import type { ValidationStatusCode } from '../types/api';

/**
 * Formats a square kilometer area metric strictly adhering to domain rules:
 * - null => "Unavailable" (NEVER 0)
 * - 0 => "0.00 km²"
 * - positive => formatted to 2 decimal places with tabular grouping
 */
export function formatArea(val: number | null | undefined): string {
  if (val === null || val === undefined || isNaN(val)) {
    return 'Unavailable';
  }
  return `${val.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} km²`;
}

/**
 * Formats a percentage metric:
 * - null => "Unavailable"
 * - 0 => "0.0%"
 * - positive => formatted with 1 decimal place
 */
export function formatPercent(val: number | null | undefined, decimals = 1): string {
  if (val === null || val === undefined || isNaN(val)) {
    return 'Unavailable';
  }
  return `${val.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}%`;
}

/**
 * Formats evaluation scores (IoU, F1, Precision, Recall):
 * - null => "Unavailable"
 * - 0 => "0.000"
 */
export function formatScore(val: number | null | undefined, decimals = 3): string {
  if (val === null || val === undefined || isNaN(val)) {
    return 'Unavailable';
  }
  return val.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/**
 * Formats an ISO-8601 UTC timestamp to a human-readable UTC date:
 * e.g., "13 May 2026 UTC"
 */
export function formatDate(isoStr: string | null | undefined): string {
  if (!isoStr) return 'Unavailable';
  try {
    const d = new Date(isoStr);
    if (isNaN(d.getTime())) return 'Unavailable';
    const day = String(d.getUTCDate()).padStart(2, '0');
    const month = d.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' });
    const year = d.getUTCFullYear();
    return `${day} ${month} ${year} UTC`;
  } catch {
    return 'Unavailable';
  }
}

/**
 * Formats observation start & end dates cleanly in UTC.
 * e.g., "01 May – 13 May 2026 UTC"
 */
export function formatDateRange(
  startStr: string | null | undefined,
  endStr: string | null | undefined
): string {
  if (!startStr && !endStr) return 'Date range unavailable';
  if (startStr && !endStr) return `From ${formatDate(startStr)}`;
  if (!startStr && endStr) return `Until ${formatDate(endStr)}`;

  try {
    const s = new Date(startStr!);
    const e = new Date(endStr!);
    if (isNaN(s.getTime()) || isNaN(e.getTime())) return 'Date range unavailable';

    const sDay = String(s.getUTCDate()).padStart(2, '0');
    const eDay = String(e.getUTCDate()).padStart(2, '0');
    const sMonth = s.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' });
    const eMonth = e.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' });
    const sYear = s.getUTCFullYear();
    const eYear = e.getUTCFullYear();

    if (sYear === eYear && sMonth === eMonth) {
      return `${sDay} – ${eDay} ${sMonth} ${sYear} UTC`;
    }
    if (sYear === eYear) {
      return `${sDay} ${sMonth} – ${eDay} ${eMonth} ${sYear} UTC`;
    }
    return `${sDay} ${sMonth} ${sYear} – ${eDay} ${eMonth} ${eYear} UTC`;
  } catch {
    return 'Date range unavailable';
  }
}

/**
 * Formats validation status codes into honest, user-friendly labels.
 */
export function formatValidationStatus(status: ValidationStatusCode | string | null | undefined): {
  label: string;
  badgeClass: string;
  description: string;
} {
  switch (status) {
    case 'external_reference_checked':
      return {
        label: 'External Reference Checked',
        badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
        description: 'Cross-validated against an independent date-matched reference map.',
      };
    case 'internal_test_only':
      return {
        label: 'Internal Test Only',
        badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
        description: 'Evaluated on held-out test splits. No external ground-truth validation.',
      };
    case 'operator_annotated':
      return {
        label: 'Operator Annotated',
        badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
        description: 'Evaluated against operator annotations with positive and negative classes.',
      };
    case 'operator_annotated_positive_only':
      return {
        label: 'Operator Positive-Only Agreement',
        badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
        description: 'Positive-class agreement over drawn water polygons only; not full binary accuracy.',
      };
    case 'proxy_validated':
      return {
        label: 'Optical Proxy Compared',
        badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
        description: 'Compared with an optical satellite proxy (e.g. Sentinel-2 MNDWI); a proxy is not ground truth.',
      };
    case 'not_available':
    default:
      return {
        label: 'External Validation Unavailable',
        badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
        description: 'No verified ground truth or independent reference map available for this run.',
      };
  }
}

/**
 * Formats an area delta between ML and baseline flood extent.
 */
export function formatAreaDelta(
  mlArea: number | null | undefined,
  baselineArea: number | null | undefined
): { deltaFormatted: string; sign: 'positive' | 'negative' | 'neutral' | 'unknown' } {
  if (mlArea === null || mlArea === undefined || baselineArea === null || baselineArea === undefined) {
    return { deltaFormatted: 'No baseline comparison', sign: 'unknown' };
  }
  const delta = mlArea - baselineArea;
  const absDelta = Math.abs(delta).toFixed(2);
  if (Math.abs(delta) < 0.01) {
    return { deltaFormatted: 'Matches baseline', sign: 'neutral' };
  }
  if (delta > 0) {
    return { deltaFormatted: `+${absDelta} km² vs baseline`, sign: 'positive' };
  }
  return { deltaFormatted: `-${absDelta} km² vs baseline`, sign: 'negative' };
}

/** Signed percent change (Feature A): null denominator => Unavailable. */
export function formatPercentChange(val: number | null | undefined): string {
  if (val === null || val === undefined || isNaN(val)) return 'Unavailable';
  const sign = val > 0 ? '+' : val < 0 ? '−' : '';
  return `${sign}${Math.abs(val).toFixed(1)}%`;
}

/**
 * Age of an observation in whole days (UTC). Returns null when the date is
 * missing/unparseable. Future-dated observations clamp to 0.
 */
export function observationAgeDays(
  isoStr: string | null | undefined,
  now: Date = new Date(),
): number | null {
  if (!isoStr) return null;
  const t = new Date(isoStr).getTime();
  if (isNaN(t)) return null;
  return Math.max(0, Math.floor((now.getTime() - t) / 86400000));
}

/** Staleness per the backend rule (default 45 days after observation end). */
export function isStaleObservation(
  isoStr: string | null | undefined,
  staleAfterDays = 45,
  now: Date = new Date(),
): boolean {
  const age = observationAgeDays(isoStr, now);
  return age !== null && age > staleAfterDays;
}

/** Human freshness label: "Observed 12 days ago" / "Unavailable". */
export function formatFreshness(
  isoStr: string | null | undefined,
  now: Date = new Date(),
): string {
  const age = observationAgeDays(isoStr, now);
  if (age === null) return 'Observation date unavailable';
  if (age === 0) return 'Observed today (UTC)';
  if (age === 1) return 'Observed 1 day ago';
  return `Observed ${age} days ago`;
}

/** Valid-observed coverage fraction from pixel counts (null-safe). */
export function formatCoverage(
  valid: number | null | undefined,
  nodata: number | null | undefined,
): string {
  if (valid === null || valid === undefined || nodata === null || nodata === undefined) {
    return 'Unavailable';
  }
  const total = valid + nodata;
  if (total <= 0) return 'Unavailable';
  return `${((valid / total) * 100).toFixed(1)}% of pixels valid`;
}
