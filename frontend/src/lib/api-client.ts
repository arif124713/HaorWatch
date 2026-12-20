import type {
  AdminRegionOut,
  AnalysisDetail,
  AnalysisListResponse,
  AssetCatalogueItem,
  AssetExposureListResponse,
  ComparisonLayersResponse,
  ComparisonResponse,
  DataSourcesResponse,
  EvaluationMetricsResponse,
  HealthResponse,
  HistorySummaryResponse,
  LayerCatalogueResponse,
  LayerGeoJsonResponse,
  LayerKey,
  RegionSummaryResponse,
  ReportJsonResponse,
  ReportLanguage,
  ReportResponse,
  StudyAreaDetail,
  StudyAreasResponse,
  TimelineResponse,
} from '../types/api';
import { API_BASE_URL, MOCK_MODE } from './config';
import {
  MOCK_ASSETS,
  MOCK_ASSET_EXPOSURES,
  MOCK_COMPARISON,
  MOCK_COMPARISON_LAYERS,
  MOCK_DATA_SOURCES,
  MOCK_EVALUATION_METRICS,
  MOCK_GEOJSON_LAYERS,
  MOCK_HEALTH,
  MOCK_HISTORY_SUMMARY,
  MOCK_LATEST_ANALYSIS,
  MOCK_LAYER_CATALOGUE,
  MOCK_REGIONS,
  MOCK_REGION_SUMMARY,
  MOCK_REPORTS,
  MOCK_STUDY_AREA,
  MOCK_TIMELINE,
} from './mock-data';

export class ApiError extends Error {
  code: string;
  requestId?: string;
  status: number;

  constructor(code: string, message: string, status: number, requestId?: string) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.requestId = requestId;
  }
}

// Mock fixtures are served ONLY in explicit demo mode
// (VITE_USE_MOCK_FIXTURES === 'true'). In live mode failures surface as
// errors — fixture data is never silently substituted.
const FORCE_MOCK = MOCK_MODE;

let _isUsingFixtures = FORCE_MOCK;
const listeners = new Set<(isUsingFixtures: boolean) => void>();

export function isUsingFixtures(): boolean {
  return _isUsingFixtures;
}

export function subscribeFixtureState(listener: (isUsingFixtures: boolean) => void): () => void {
  listeners.add(listener);
  listener(_isUsingFixtures);
  return () => {
    listeners.delete(listener);
  };
}

function setUsingFixtures(val: boolean) {
  if (_isUsingFixtures !== val) {
    _isUsingFixtures = val;
    listeners.forEach((fn) => fn(val));
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const url = `${API_BASE_URL}${path}`;

  if (FORCE_MOCK) {
    setUsingFixtures(true);
    const mockOnly = mockResponseForPath<T>(path, options);
    if (mockOnly !== undefined) {
      return mockOnly;
    }
    // No fixture for this path: fall through to the live request so demo
    // mode still surfaces real errors for unmocked endpoints.
  }

  const res = await fetch(url, {
    ...options,
    headers: {
      Accept: 'application/json, application/geo+json',
      'Content-Type': 'application/json',
      ...options.headers,
    },
  });

  if (!res.ok) {
    let errPayload: { error?: { code: string; message: string; request_id?: string } } | null = null;
    try {
      errPayload = await res.json();
    } catch {
      // Not a JSON error payload
    }
    if (errPayload?.error) {
      throw new ApiError(
        errPayload.error.code,
        errPayload.error.message,
        res.status,
        errPayload.error.request_id,
      );
    }
    throw new ApiError(
      `HTTP_${res.status}`,
      `Request failed with status ${res.status}: ${res.statusText}`,
      res.status,
    );
  }

  setUsingFixtures(false);
  return (await res.json()) as T;
}

/**
 * Fixture routing for demo mode. Exported for tests: returns the fixture for
 * a path, `undefined` when no fixture exists (live request proceeds), and
 * throws ApiError(404 LAYER_NOT_AVAILABLE) for unknown mock layers.
 */
export function mockResponseForPath<T>(path: string, options: RequestInit = {}): T | undefined {
  const method = (options.method || 'GET').toUpperCase();
  if (path === '/health') return MOCK_HEALTH as unknown as T;
  if (path === '/study-areas') return { items: [MOCK_STUDY_AREA] } as unknown as T;
  if (path.startsWith('/study-areas/') && path.endsWith('/analyses/latest')) {
    return MOCK_LATEST_ANALYSIS as unknown as T;
  }
  if (path.startsWith('/study-areas/') && path.includes('/timeline')) {
    return MOCK_TIMELINE as unknown as T;
  }
  if (path.startsWith('/study-areas/') && path.includes('/history/summary')) {
    return MOCK_HISTORY_SUMMARY as unknown as T;
  }
  if (path.startsWith('/study-areas/') && path.endsWith('/assets')) {
    return MOCK_ASSETS as unknown as T;
  }
  if (path.startsWith('/study-areas/') && path.endsWith('/admin-regions')) {
    return MOCK_REGIONS_CATALOGUE() as unknown as T;
  }
  if (path.startsWith('/study-areas/') && path.includes('/analyses')) {
    return {
      items: [
        {
          id: MOCK_LATEST_ANALYSIS.id,
          status: MOCK_LATEST_ANALYSIS.status,
          analysis_label: MOCK_LATEST_ANALYSIS.analysis_label,
          observation_start: MOCK_LATEST_ANALYSIS.observation_start,
          observation_end: MOCK_LATEST_ANALYSIS.observation_end,
          created_at: MOCK_LATEST_ANALYSIS.created_at,
          completed_at: MOCK_LATEST_ANALYSIS.completed_at,
        },
        {
          id: '9f23a887-c812-4cf4-91b6-d2459e4b7892',
          status: 'completed',
          analysis_label: 'Earlier observation (demo fixture)',
          observation_start: '2026-04-17T06:00:00Z',
          observation_end: '2026-04-29T18:00:00Z',
          created_at: '2026-04-30T02:00:00Z',
          completed_at: '2026-04-30T02:20:00Z',
        },
      ],
      total: 2,
    } as unknown as T;
  }
  if (path.startsWith('/study-areas/')) {
    const detail: StudyAreaDetail = {
      ...MOCK_STUDY_AREA,
      boundary_geojson: MOCK_GEOJSON_LAYERS.study_area,
      metadata: { pilot: true, catchment: 'Surma-Meghna Basin' },
    };
    return detail as unknown as T;
  }
  if (method === 'POST' && path === '/analyses/compare') {
    return MOCK_COMPARISON as unknown as T;
  }
  if (path.startsWith('/comparisons/') && path.endsWith('/layers')) {
    return MOCK_COMPARISON_LAYERS as unknown as T;
  }
  if (path.startsWith('/comparisons/')) {
    return MOCK_COMPARISON as unknown as T;
  }
  if (path.includes('/exposures/geojson')) {
    return MOCK_ASSET_EXPOSURES_GEOJSON() as unknown as T;
  }
  if (path.includes('/exposures/')) {
    const assetId = path.split('/exposures/')[1];
    const found = MOCK_ASSET_EXPOSURES.assets.find((a) => a.asset_id === assetId);
    if (found) return found as unknown as T;
    throw new ApiError('ASSET_NOT_FOUND', 'Asset exposure was not found for this analysis.', 404);
  }
  if (path.endsWith('/exposures')) {
    return MOCK_ASSET_EXPOSURES as unknown as T;
  }
  if (path.includes('/regions/geojson')) {
    return MOCK_REGIONS_GEOJSON() as unknown as T;
  }
  if (path.endsWith('/regions')) {
    return MOCK_REGION_SUMMARY as unknown as T;
  }
  if (path.includes('/layers/')) {
    const key = path.split('/').pop() || '';
    if (MOCK_GEOJSON_LAYERS[key]) return MOCK_GEOJSON_LAYERS[key] as unknown as T;
    throw new ApiError('LAYER_NOT_AVAILABLE', `Layer ${key} is not available.`, 404);
  }
  if (path.endsWith('/layers')) return MOCK_LAYER_CATALOGUE as unknown as T;
  if (path.endsWith('/metrics')) return MOCK_EVALUATION_METRICS as unknown as T;
  if (path.endsWith('/sources')) return MOCK_DATA_SOURCES as unknown as T;
  if (path.includes('/reports/bn/json') || path.includes('/reports/en/json')) {
    const lang = path.includes('/reports/bn/') ? 'bn' : 'en';
    return mockReportJson(lang) as unknown as T;
  }
  if (path.includes('/reports/bn')) return MOCK_REPORTS.bn as unknown as T;
  if (path.includes('/reports/en')) return MOCK_REPORTS.en as unknown as T;
  if (path.startsWith('/analyses/')) return MOCK_LATEST_ANALYSIS as unknown as T;
  return undefined;
}

function mockReportJson(lang: 'bn' | 'en'): ReportJsonResponse {
  const base = MOCK_REPORTS[lang];
  return {
    ...base,
    structured_data: {
      study_area_name: 'Hakaluki Haor (demo fixture)',
      detected_flood_area_km2: 84.62,
      potentially_exposed_agricultural_area_km2: 31.25,
      observation_type: 'temporal_composite',
      valid_pixel_count: 1811500,
      nodata_pixel_count: 1240,
      generation: { prompt_version: 'haorwatch-report-v2', llm_model: null },
    },
    prompt_version: 'haorwatch-report-v2',
  };
}

function MOCK_REGIONS_CATALOGUE(): AdminRegionOut[] {
  return MOCK_REGIONS;
}

function MOCK_ASSET_EXPOSURES_GEOJSON(): LayerGeoJsonResponse {
  return {
    type: 'FeatureCollection',
    features: MOCK_ASSET_EXPOSURES.assets
      .filter((a) => a.asset_id === 'synthetic-village-1')
      .map((a) => ({
        type: 'Feature' as const,
        id: a.asset_id,
        geometry: (MOCK_GEOJSON_LAYERS.agricultural_exposure.features[0].geometry as unknown) as GeoJSON.Geometry,
        properties: { layer_key: 'agricultural_exposure' as LayerKey, area_km2: a.intersected_area_km2, ...a },
      })),
  };
}

function MOCK_REGIONS_GEOJSON(): LayerGeoJsonResponse {
  return {
    type: 'FeatureCollection',
    features: MOCK_REGION_SUMMARY.regions.map((r) => ({
      type: 'Feature' as const,
      id: r.region_code,
      geometry: (MOCK_GEOJSON_LAYERS.study_area.features[0].geometry as unknown) as GeoJSON.Geometry,
      properties: { layer_key: 'study_area' as LayerKey, area_km2: r.detected_water_area_km2, ...r },
    })),
  };
}

export interface TriggerAnalysisPayload {
  study_area_slug: string;
  observation_start: string;
  observation_end: string;
  run_ml: boolean;
  run_baseline: boolean;
  run_exposure: boolean;
}

export interface TriggerAnalysisResponse {
  analysis_id: string;
  status: string;
  message: string;
}

export interface CompareAnalysesPayload {
  earlier_analysis_id: string;
  later_analysis_id: string;
}

function operatorPost(path: string, body: unknown, operatorKey: string): Promise<unknown> {
  return request(path, {
    method: 'POST',
    headers: { 'X-Operator-Key': operatorKey },
    body: JSON.stringify(body),
  });
}

// Client API Methods strictly bound to docs/api.md (backend is source of truth)
export const apiClient = {
  getHealth: (): Promise<HealthResponse> => request<HealthResponse>('/health'),

  getStudyAreas: (): Promise<StudyAreasResponse> => request<StudyAreasResponse>('/study-areas'),

  getStudyAreaDetail: (slug: string): Promise<StudyAreaDetail> =>
    request<StudyAreaDetail>(`/study-areas/${encodeURIComponent(slug)}`),

  getLatestAnalysis: (slug: string): Promise<AnalysisDetail> =>
    request<AnalysisDetail>(`/study-areas/${encodeURIComponent(slug)}/analyses/latest`),

  getAnalysesList: (slug: string, limit = 10): Promise<AnalysisListResponse> =>
    request<AnalysisListResponse>(`/study-areas/${encodeURIComponent(slug)}/analyses?limit=${limit}`),

  getAnalysisDetail: (analysisId: string): Promise<AnalysisDetail> =>
    request<AnalysisDetail>(`/analyses/${encodeURIComponent(analysisId)}`),

  getLayerCatalogue: (analysisId: string): Promise<LayerCatalogueResponse> =>
    request<LayerCatalogueResponse>(`/analyses/${encodeURIComponent(analysisId)}/layers`),

  getLayerGeoJson: (analysisId: string, layerKey: LayerKey): Promise<LayerGeoJsonResponse> =>
    request<LayerGeoJsonResponse>(`/analyses/${encodeURIComponent(analysisId)}/layers/${encodeURIComponent(layerKey)}`),

  getEvaluationMetrics: (analysisId: string): Promise<EvaluationMetricsResponse> =>
    request<EvaluationMetricsResponse>(`/analyses/${encodeURIComponent(analysisId)}/metrics`),

  getDataSources: (analysisId: string): Promise<DataSourcesResponse> =>
    request<DataSourcesResponse>(`/analyses/${encodeURIComponent(analysisId)}/sources`),

  getReport: (analysisId: string, language: ReportLanguage): Promise<ReportResponse> =>
    request<ReportResponse>(`/analyses/${encodeURIComponent(analysisId)}/reports/${encodeURIComponent(language)}`),

  getReportJson: (analysisId: string, language: ReportLanguage): Promise<ReportJsonResponse> =>
    request<ReportJsonResponse>(`/analyses/${encodeURIComponent(analysisId)}/reports/${encodeURIComponent(language)}/json`),

  /** Direct download URL for the backend-rendered PDF (no fixture in demo mode). */
  getReportPdfUrl: (analysisId: string, language: ReportLanguage): string =>
    `${API_BASE_URL}/analyses/${encodeURIComponent(analysisId)}/reports/${encodeURIComponent(language)}/pdf`,

  requestAnalysis: async (
    payload: TriggerAnalysisPayload,
    operatorKey: string,
  ): Promise<TriggerAnalysisResponse> =>
    operatorPost('/admin/analyses', payload, operatorKey) as Promise<TriggerAnalysisResponse>,

  // Feature A — change comparison (creation is operator-protected server-side)
  compareAnalyses: async (
    payload: CompareAnalysesPayload,
    operatorKey: string,
  ): Promise<ComparisonResponse> =>
    operatorPost('/analyses/compare', payload, operatorKey) as Promise<ComparisonResponse>,

  getComparison: (comparisonId: string): Promise<ComparisonResponse> =>
    request<ComparisonResponse>(`/comparisons/${encodeURIComponent(comparisonId)}`),

  getComparisonMetrics: (comparisonId: string): Promise<ComparisonResponse> =>
    request<ComparisonResponse>(`/comparisons/${encodeURIComponent(comparisonId)}/metrics`),

  getComparisonLayers: (comparisonId: string): Promise<ComparisonLayersResponse> =>
    request<ComparisonLayersResponse>(`/comparisons/${encodeURIComponent(comparisonId)}/layers`),

  // Feature D — timeline
  getTimeline: (slug: string, query = ''): Promise<TimelineResponse> =>
    request<TimelineResponse>(`/study-areas/${encodeURIComponent(slug)}/timeline${query}`),

  getHistorySummary: (slug: string): Promise<HistorySummaryResponse> =>
    request<HistorySummaryResponse>(`/study-areas/${encodeURIComponent(slug)}/history/summary`),

  // Feature C — assets & exposures
  getAssets: (slug: string): Promise<AssetCatalogueItem[]> =>
    request<AssetCatalogueItem[]>(`/study-areas/${encodeURIComponent(slug)}/assets`),

  getAssetExposures: (analysisId: string): Promise<AssetExposureListResponse> =>
    request<AssetExposureListResponse>(`/analyses/${encodeURIComponent(analysisId)}/exposures`),

  getAssetExposureGeoJson: (analysisId: string): Promise<LayerGeoJsonResponse> =>
    request<LayerGeoJsonResponse>(`/analyses/${encodeURIComponent(analysisId)}/exposures/geojson`),

  // Feature E — administrative regions
  getAdminRegions: (slug: string): Promise<AdminRegionOut[]> =>
    request<AdminRegionOut[]>(`/study-areas/${encodeURIComponent(slug)}/admin-regions`),

  getRegionSummary: (analysisId: string): Promise<RegionSummaryResponse> =>
    request<RegionSummaryResponse>(`/analyses/${encodeURIComponent(analysisId)}/regions`),

  getRegionsGeoJson: (analysisId: string): Promise<LayerGeoJsonResponse> =>
    request<LayerGeoJsonResponse>(`/analyses/${encodeURIComponent(analysisId)}/regions/geojson`),
};
