/**
 * Central cartographic style tokens. Every map surface (layer drawer swatch,
 * legend, Leaflet style, mini-map) reads colours from here so categories can
 * never drift apart across components.
 *
 * Colour semantics (design tokens):
 * - water / U-Net detected water: cerulean blue
 * - baseline (Otsu): muted slate-indigo, dashed (method contrast, not a class)
 * - cropland exposure: harvest amber (potential exposure, never "damage")
 * - permanent water: deep basin blue
 * - valid coverage: neutral slate outline only
 * - high-confidence water: strong water blue; low-confidence: pale amber-blue
 * - model disagreement: violet-grey hatch colour (uncertainty, not a class)
 * - change — newly detected: blue; retreat: burnt orange; persistent: deep
 *   navy-teal; unobserved: grey hatch (never rendered as dry land)
 */
import type { LayerKey } from '../types/api';

export const TOKENS = {
  water: '#0284C7',
  waterStrong: '#0369A1',
  baseline: '#6366F1',
  baselineStrong: '#4338CA',
  cropland: '#B45309',
  croplandFill: '#D97706',
  permanentWater: '#1E40AF',
  boundary: '#111827',
  validation: '#059669',
  validCoverage: '#64748B',
  highConfidence: '#075985',
  lowConfidence: '#7C9CBF',
  disagreement: '#7C6AAE',
  newlyDetected: '#0284C7',
  retreat: '#C2410C',
  persistent: '#134E4A',
  unobserved: '#9CA3AF',
} as const;

export interface LayerStyleToken {
  stroke: string;
  fill: string;
  fillOpacity: number;
  weight: number;
  dashArray?: string;
  swatchClass: string;
}

const FALLBACK: LayerStyleToken = {
  stroke: '#6B7280',
  fill: '#6B7280',
  fillOpacity: 0.3,
  weight: 1,
  swatchClass: 'border-stone-500 bg-stone-400',
};

const STYLES: Record<string, LayerStyleToken> = {
  study_area: {
    stroke: TOKENS.boundary, fill: TOKENS.boundary, fillOpacity: 0, weight: 2,
    dashArray: '5, 5', swatchClass: 'border-2 border-dashed border-stone-900 bg-transparent',
  },
  ml_flood: {
    stroke: TOKENS.water, fill: TOKENS.water, fillOpacity: 0.55, weight: 1.5,
    swatchClass: 'border border-sky-700 bg-[#0284C7]',
  },
  baseline_flood: {
    stroke: TOKENS.baseline, fill: TOKENS.baseline, fillOpacity: 0.45, weight: 1.5,
    dashArray: '4, 4', swatchClass: 'border border-dashed border-indigo-700 bg-[#6366F1]',
  },
  agricultural_exposure: {
    stroke: TOKENS.cropland, fill: TOKENS.croplandFill, fillOpacity: 0.65, weight: 1.5,
    swatchClass: 'border border-amber-700 bg-[#D97706]',
  },
  permanent_water: {
    stroke: TOKENS.permanentWater, fill: TOKENS.permanentWater, fillOpacity: 0.45, weight: 1.5,
    swatchClass: 'border border-blue-900 bg-[#1E40AF]',
  },
  validation_reference: {
    stroke: TOKENS.validation, fill: TOKENS.validation, fillOpacity: 0, weight: 2,
    swatchClass: 'border-2 border-emerald-600 bg-transparent',
  },
  valid_coverage: {
    stroke: TOKENS.validCoverage, fill: TOKENS.validCoverage, fillOpacity: 0.06, weight: 1.5,
    dashArray: '2, 4', swatchClass: 'border border-dashed border-slate-500 bg-slate-100',
  },
  high_confidence_water: {
    stroke: TOKENS.highConfidence, fill: TOKENS.highConfidence, fillOpacity: 0.7, weight: 1.5,
    swatchClass: 'border border-sky-900 bg-[#075985]',
  },
  low_confidence_prediction: {
    stroke: TOKENS.lowConfidence, fill: TOKENS.lowConfidence, fillOpacity: 0.5, weight: 1.5,
    dashArray: '3, 3', swatchClass: 'border border-dashed border-sky-300 bg-[#7C9CBF]',
  },
  model_disagreement: {
    stroke: TOKENS.disagreement, fill: TOKENS.disagreement, fillOpacity: 0.5, weight: 1.5,
    dashArray: '6, 3', swatchClass: 'border border-dashed border-violet-700 bg-[#7C6AAE]',
  },
  // Change-comparison categories (Feature A)
  persistent_water: {
    stroke: TOKENS.persistent, fill: TOKENS.persistent, fillOpacity: 0.6, weight: 1.5,
    swatchClass: 'border border-teal-900 bg-[#134E4A]',
  },
  newly_detected_water: {
    stroke: TOKENS.newlyDetected, fill: TOKENS.newlyDetected, fillOpacity: 0.6, weight: 1.5,
    swatchClass: 'border border-sky-700 bg-[#0284C7]',
  },
  water_retreat: {
    stroke: TOKENS.retreat, fill: TOKENS.retreat, fillOpacity: 0.6, weight: 1.5,
    swatchClass: 'border border-orange-800 bg-[#C2410C]',
  },
  stable_non_water: {
    stroke: '#D1D5DB', fill: '#F3F4F6', fillOpacity: 0.35, weight: 1,
    swatchClass: 'border border-stone-300 bg-stone-100',
  },
  unobserved: {
    stroke: TOKENS.unobserved, fill: TOKENS.unobserved, fillOpacity: 0.25, weight: 1,
    dashArray: '2, 3', swatchClass: 'border border-dashed border-stone-400 bg-stone-200',
  },
};

export function layerStyleToken(key: LayerKey | string): LayerStyleToken {
  return STYLES[key] ?? FALLBACK;
}

/** Leaflet style for a catalogue layer at a given UI opacity (0–1). */
export function leafletStyleFor(
  key: LayerKey | string,
  opacity: number,
  selected = false,
): Record<string, unknown> {
  const token = layerStyleToken(key);
  // UI opacity (0–1, default ~0.55 for flood layers) scales the token fill.
  const baseOpacity = token.fillOpacity === 0 ? 0 : Math.max(0, Math.min(0.95, token.fillOpacity * opacity));
  return {
    color: token.stroke,
    weight: selected ? token.weight + 1.5 : token.weight,
    dashArray: token.dashArray,
    fillColor: token.fill,
    fillOpacity: baseOpacity,
  };
}
