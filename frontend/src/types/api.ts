/**
 * HaorWatch AI — Canonical API Type Definitions
 * Strictly matches docs/api.md and docs/schema.md
 */

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id?: string;
  };
}

export interface HealthResponse {
  status: 'ok' | string;
  service: string;
  version: string;
  timestamp: string;
}

export type BoundingBox = [west: number, south: number, east: number, north: number];

export interface StudyAreaSummary {
  id: string;
  slug: string;
  name: string;
  division: string | null;
  districts: string[];
  country_code: string;
  area_km2: number | null;
  bounds: BoundingBox;
  is_active: boolean;
}

export interface StudyAreasResponse {
  items: StudyAreaSummary[];
}

export interface StudyAreaDetail extends StudyAreaSummary {
  boundary_geojson?: GeoJSON.GeoJsonObject | null;
  metadata?: Record<string, unknown>;
}

export type AnalysisStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'not_available';

export type ValidationStatusCode =
  | 'not_available'
  | 'internal_test_only'
  | 'external_reference_checked'
  | 'operator_annotated'
  | 'operator_annotated_positive_only'
  | 'proxy_validated'
  | (string & {});

export interface AnalysisModelMeta {
  name: string;
  version: string | null;
}

export interface AnalysisBaselineMeta {
  method: string;
  display_name: string;
}

export interface PermanentWaterMaskMeta {
  applied: boolean;
  source: string | null;
  threshold: number | null;
  note: string | null;
}

export interface ValidationMeta {
  status: ValidationStatusCode;
  note: string | null;
}

export interface AnalysisSummaryData {
  study_area_km2: number | null;
  detected_flood_area_km2: number | null;
  baseline_flood_area_km2: number | null;
  mapped_agricultural_area_km2: number | null;
  potentially_exposed_agricultural_area_km2: number | null;
  potentially_exposed_agricultural_share_percent: number | null;
  valid_pixel_count: number | null;
  nodata_pixel_count: number | null;
}

export type LayerKey =
  | 'study_area'
  | 'ml_flood'
  | 'baseline_flood'
  | 'agricultural_exposure'
  | 'permanent_water'
  | 'validation_reference'
  | 'valid_coverage'
  | 'high_confidence_water'
  | 'low_confidence_prediction'
  | 'model_disagreement'
  | (string & {});

export interface AnalysisDetail {
  id: string;
  study_area: {
    slug: string;
    name: string;
  };
  status: AnalysisStatus;
  analysis_label: string;
  observation_start: string | null;
  observation_end: string | null;
  created_at: string;
  completed_at: string | null;
  progress_percent: number | null;
  progress_message: string | null;
  is_stale: boolean;
  model: AnalysisModelMeta;
  baseline: AnalysisBaselineMeta;
  permanent_water_mask: PermanentWaterMaskMeta;
  validation: ValidationMeta;
  summary: AnalysisSummaryData;
  available_layers: LayerKey[];
  /** Present on analysis detail (backend AnalysisDetail): provenance incl.
   *  `ml.confidence_summary`, observation semantics, grid, checkpoint hash. */
  processing_config?: Record<string, unknown> | null;
  error_code?: string | null;
  error_message_safe?: string | null;
  created_by?: string | null;
}

export interface AnalysisListItem {
  id: string;
  status: AnalysisStatus;
  analysis_label: string;
  observation_start: string | null;
  observation_end: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface AnalysisListResponse {
  items: AnalysisListItem[];
  total: number;
}

export interface LayerCatalogueItem {
  layer_key: LayerKey;
  display_name: string;
  available: boolean;
  format: 'geojson' | string;
  area_km2: number | null;
  feature_count: number | null;
  source_date: string | null;
  model_version: string | null;
  description: string;
}

export interface LayerCatalogueResponse {
  analysis_id: string;
  layers: LayerCatalogueItem[];
}

export interface GeoJsonFeatureProperties {
  layer_key: LayerKey;
  area_km2: number | null;
  class_name?: string;
  [key: string]: unknown;
}

export interface LayerGeoJsonResponse {
  type: 'FeatureCollection';
  features: Array<{
    type: 'Feature';
    id?: string | number;
    geometry: GeoJSON.Geometry;
    properties: GeoJsonFeatureProperties;
  }>;
}

export interface ConfusionMatrix {
  true_positive: number | null;
  false_positive: number | null;
  true_negative: number | null;
  false_negative: number | null;
}

export interface EvaluationMethod {
  method_key: string;
  method_name: string;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  iou: number | null;
  confusion_matrix: ConfusionMatrix;
  evaluated_at: string | null;
  notes: string | null;
}

export interface TestDatasetMeta {
  name: string;
  version: string | null;
  split_strategy: string | null;
  test_pixel_count: number | null;
}

export interface EvaluationMetricsResponse {
  analysis_id: string;
  validation_status: ValidationStatusCode;
  positive_class: string;
  test_dataset: TestDatasetMeta;
  methods: EvaluationMethod[];
  limitations: string[];
}

export type SourceStatus = 'used' | 'unavailable' | 'reference_only';

export interface DataSourceItem {
  dataset_key: string;
  display_name: string;
  provider: string;
  role: string;
  version: string | null;
  acquired_at: string | null;
  period_start: string | null;
  period_end: string | null;
  resolution_m: number | null;
  crs: string | null;
  source_url: string | null;
  status: SourceStatus;
  notes: string | null;
}

export interface DataSourcesResponse {
  analysis_id: string;
  sources: DataSourceItem[];
}

export type ReportLanguage = 'bn' | 'en';

export interface ReportResponse {
  analysis_id: string;
  language: ReportLanguage;
  generation_method: 'template' | 'llm' | string;
  status: string;
  title: string;
  body: string;
  created_at: string;
  data_as_of: string | null;
  caveats: string[];
  /** Persisted structured snapshot the narrative was built from (Feature F). */
  structured_data?: Record<string, unknown> | null;
}

/** Machine-readable report (GET /analyses/{id}/reports/{lang}/json). */
export interface ReportJsonResponse extends Omit<ReportResponse, 'structured_data' | 'created_at'> {
  created_at: string | null;
  structured_data: Record<string, unknown> | null;
  prompt_version: string;
}

// ---- Feature A: flood change comparison ------------------------------------

export interface ComparisonResponse {
  comparison_id: string;
  study_area_id: string;
  earlier_analysis_id: string;
  later_analysis_id: string;
  status: string;
  earlier_observation_end: string | null;
  later_observation_end: string | null;
  earlier_model_version: string | null;
  later_model_version: string | null;
  earlier_flood_area_km2: number | null;
  later_flood_area_km2: number | null;
  newly_detected_area_km2: number | null;
  retreat_area_km2: number | null;
  persistent_area_km2: number | null;
  net_change_km2: number | null;
  percent_change: number | null;
  jointly_observed_fraction: number | null;
  category_areas_km2: Record<string, number>;
  available_layers: string[];
  limitations: string[];
  methodology: string | null;
  grid: Record<string, unknown> | null;
  created_at: string | null;
}

export type ComparisonCategoryKey =
  | 'persistent_water'
  | 'newly_detected_water'
  | 'water_retreat'
  | 'stable_non_water'
  | 'unobserved';

export interface ComparisonLayerItem {
  layer_key: ComparisonCategoryKey | string;
  display_name: string;
  available: boolean;
  format: string;
  area_km2: number | null;
  feature_count: number | null;
  source_date: string | null;
  model_version: string | null;
  description: string;
  geometry?: GeoJSON.GeometryObject | Record<string, unknown>;
}

export interface ComparisonLayersResponse {
  comparison_id: string;
  layers: ComparisonLayerItem[];
}

// ---- Feature D: historical timeline ----------------------------------------

export interface TimelinePoint {
  analysis_id: string;
  status: string;
  observation_start: string | null;
  observation_end: string | null;
  observation_reference: string | null;
  observation_type: string;
  model_version: string | null;
  validation_status: string;
  permanent_water_mask_applied: boolean;
  detected_flood_area_km2: number | null;
  baseline_flood_area_km2: number | null;
  potentially_exposed_agricultural_area_km2: number | null;
  valid_pixel_count: number | null;
  nodata_pixel_count: number | null;
  quality_status: string;
  warnings: string[];
}

export interface TimelineGap {
  from_analysis_id: string;
  to_analysis_id: string;
  gap_days: number;
}

export interface TimelineResponse {
  study_area_slug: string;
  points: TimelinePoint[];
  observation_count: number;
  mixed_observation_types: boolean;
  observation_types: string[];
  gaps: TimelineGap[];
  max_gap_days: number | null;
  latest_observation_reference: string | null;
  freshness_days: number | null;
  is_stale: boolean;
  warnings: string[];
  note: string;
}

export interface MonthlySummary {
  month: string;
  observation_count: number;
  mean_detected_flood_area_km2: number | null;
  mean_potentially_exposed_agricultural_area_km2: number | null;
}

export interface HistorySummaryResponse {
  study_area_slug: string;
  observation_count: number;
  first_observation_reference: string | null;
  latest_observation_reference: string | null;
  freshness_days: number | null;
  is_stale: boolean;
  observation_type_counts: Record<string, number>;
  model_version_counts: Record<string, number>;
  quality_status_counts: Record<string, number>;
  gaps: TimelineGap[];
  max_gap_days: number | null;
  monthly: MonthlySummary[];
  warnings: string[];
  note: string;
}

// ---- Feature C: asset exposure ----------------------------------------------

export interface AssetExposureOut {
  asset_id: string;
  asset_type: string;
  name: string | null;
  geometry_kind: string | null;
  intersects_detected_water: boolean | null;
  asset_area_km2: number | null;
  area_within_aoi_km2: number | null;
  intersected_area_km2: number | null;
  intersected_fraction: number | null;
  asset_length_km: number | null;
  intersected_length_km: number | null;
  intersected_length_fraction: number | null;
  distance_to_detected_water_m: number | null;
  within_aoi: boolean;
  partially_outside_aoi: boolean;
  method: string | null;
}

export interface AssetExposureListResponse {
  analysis_id: string;
  study_area_slug: string | null;
  observation_end: string | null;
  assets: AssetExposureOut[];
  summary: {
    total_assets: number;
    intersected_assets: number;
    unknown_assets: number;
    by_type: Record<string, number>;
  };
  note: string;
}

export interface AssetCatalogueItem {
  id: string | null;
  asset_id: string;
  asset_type: string;
  name: string | null;
  dataset_key: string;
  source_attribution: string | null;
  source_url: string | null;
}

// ---- Feature E: administrative regions --------------------------------------

export interface AdminRegionOut {
  id: string | null;
  region_code: string;
  region_name: string | null;
  admin_level: string;
  dataset_key: string;
  source_attribution: string | null;
  source_url: string | null;
}

export interface RegionSummaryOut {
  region_code: string;
  region_name: string | null;
  admin_level: string;
  total_area_km2: number | null;
  area_within_aoi_km2: number | null;
  aoi_coverage_fraction: number | null;
  partially_covered_by_aoi: boolean;
  detected_water_area_km2: number | null;
  potentially_exposed_cropland_area_km2: number | null;
  valid_observed_area_km2: number | null;
  unobserved_area_km2: number | null;
  detected_water_share_of_aoi_overlap_percent: number | null;
  potentially_exposed_share_of_aoi_overlap_percent: number | null;
}

export interface RegionSummaryResponse {
  analysis_id: string;
  study_area_slug: string | null;
  observation_end: string | null;
  regions: RegionSummaryOut[];
  dataset_keys: string[];
  note: string;
}
