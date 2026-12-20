# APIs, Security & Integrations — HaorWatch AI

Base path: `/api/v1`. All timestamps UTC ISO-8601. JSON unless GeoJSON endpoint. Backend is source of truth. Null means unavailable; zero means measured zero.

## 1. Error format
```json
{
  "error": {
    "code": "ANALYSIS_NOT_FOUND",
    "message": "No analysis is available for this study area.",
    "request_id": "optional-correlation-id"
  }
}
```

## 2. Endpoints

### Health
`GET /health`
```json
{
  "status": "ok",
  "service": "haorwatch-api",
  "version": "0.1.0",
  "timestamp": "2026-11-18T00:00:00Z"
}
```

### List study areas
`GET /study-areas`
```json
{
  "items": [{
    "id": "uuid",
    "slug": "pilot-haor",
    "name": "Pilot Haor Study Area",
    "division": "Sylhet",
    "districts": [],
    "country_code": "BD",
    "area_km2": null,
    "bounds": [91.0, 24.0, 92.0, 25.0],
    "is_active": true
  }]
}
```
Bounds order is `[west,south,east,north]`; example coordinates are illustrative only.

### Study area detail
`GET /study-areas/{slug}`
Returns `id`, `slug`, `name`, `division`, `districts`, `country_code`, `area_km2`, `boundary_geojson`, and `metadata`. Geometry must be actual AOI or omitted if unavailable.

### Latest analysis
`GET /study-areas/{slug}/analyses/latest`
```json
{
  "id": "uuid",
  "study_area": {"slug": "pilot-haor", "name": "Pilot Haor Study Area"},
  "status": "completed",
  "analysis_label": "Latest available observation",
  "observation_start": "2026-05-01T00:00:00Z",
  "observation_end": "2026-05-13T00:00:00Z",
  "created_at": "2026-11-18T00:00:00Z",
  "completed_at": "2026-11-18T00:00:00Z",
  "progress_percent": 100,
  "progress_message": null,
  "is_stale": false,
  "model": {"name": "HaorWatch Flood Classifier", "version": "0.1.0"},
  "baseline": {"method": "otsu_thresholding", "display_name": "Otsu SAR Thresholding"},
  "permanent_water_mask": {"applied": true, "source": "JRC Global Surface Water", "threshold": null, "note": null},
  "validation": {"status": "not_available", "note": "No independent reference layer was available."},
  "summary": {
    "study_area_km2": null,
    "detected_flood_area_km2": null,
    "baseline_flood_area_km2": null,
    "mapped_agricultural_area_km2": null,
    "potentially_exposed_agricultural_area_km2": null,
    "potentially_exposed_agricultural_share_percent": null,
    "valid_pixel_count": null,
    "nodata_pixel_count": null
  },
  "available_layers": ["study_area", "ml_flood", "baseline_flood", "agricultural_exposure"]
}
```
Example values are schema examples, not real findings. If none exists, return 404 `ANALYSIS_NOT_FOUND`.

### List analyses
`GET /study-areas/{slug}/analyses?limit=10`
```json
{"items":[{"id":"uuid","status":"completed","analysis_label":"Observation period label","observation_start":null,"observation_end":null,"created_at":"2026-11-18T00:00:00Z","completed_at":null}],"total":1}
```

### Analysis detail
`GET /analyses/{analysis_id}`
Returns the latest-analysis object plus full provenance/configuration.

### Layer catalogue
`GET /analyses/{analysis_id}/layers`
```json
{
  "analysis_id": "uuid",
  "layers": [{
    "layer_key": "ml_flood",
    "display_name": "ML-detected flood extent",
    "available": true,
    "format": "geojson",
    "area_km2": null,
    "feature_count": null,
    "source_date": null,
    "model_version": "0.1.0",
    "description": "Flood-class pixels from custom ML model after configured masking."
  },{
    "layer_key": "baseline_flood",
    "display_name": "Thresholding baseline",
    "available": true,
    "format": "geojson",
    "area_km2": null,
    "feature_count": null,
    "source_date": null,
    "model_version": null,
    "description": "Flood-class pixels from documented SAR thresholding baseline."
  },{
    "layer_key": "agricultural_exposure",
    "display_name": "Potentially exposed agricultural land",
    "available": true,
    "format": "geojson",
    "area_km2": null,
    "feature_count": null,
    "source_date": null,
    "model_version": null,
    "description": "Intersection of detected flood extent and selected agricultural land-cover classes."
  },{
    "layer_key": "permanent_water",
    "display_name": "Permanent water mask",
    "available": false,
    "format": "geojson",
    "area_km2": null,
    "feature_count": null,
    "source_date": null,
    "model_version": null,
    "description": "Unavailable for this run."
  }]
}
```

### GeoJSON map layer
`GET /analyses/{analysis_id}/layers/{layer_key}`
Returns `application/geo+json` FeatureCollection:
```json
{
  "type": "FeatureCollection",
  "features": [{
    "type": "Feature",
    "id": "feature-id",
    "geometry": {"type": "MultiPolygon", "coordinates": []},
    "properties": {"layer_key": "ml_flood", "area_km2": null, "class_name": "flood"}
  }]
}
```
Coordinates are illustrative placeholders. Return actual valid geometry. Supported keys: `study_area`, `ml_flood`, `baseline_flood`, `agricultural_exposure`, `permanent_water`, `validation_reference`. If unavailable, return 404 `LAYER_NOT_AVAILABLE`. Simplify geometry for browser if large; retain full raster internally.

### Evaluation metrics
`GET /analyses/{analysis_id}/metrics`
```json
{
  "analysis_id": "uuid",
  "validation_status": "internal_test_only",
  "positive_class": "flood",
  "test_dataset": {
    "name": "Public labelled flood dataset",
    "version": null,
    "split_strategy": "geographic_or_event_holdout",
    "test_pixel_count": null
  },
  "methods": [{
    "method_key": "custom_ml",
    "method_name": "Custom ML Model",
    "precision": null, "recall": null, "f1": null, "iou": null,
    "confusion_matrix": {"true_positive": null, "false_positive": null, "true_negative": null, "false_negative": null},
    "evaluated_at": null, "notes": null
  },{
    "method_key": "otsu_baseline",
    "method_name": "Otsu SAR Thresholding",
    "precision": null, "recall": null, "f1": null, "iou": null,
    "confusion_matrix": {"true_positive": null, "false_positive": null, "true_negative": null, "false_negative": null},
    "evaluated_at": null, "notes": null
  }],
  "limitations": ["Public training labels may not fully represent haor conditions."]
}
```
Null metrics mean unavailable, not zero. If no evaluation, methods may be empty and status `not_available`.

`validation_status` is one of:
- `not_available` — no validation reference available.
- `internal_test_only` — internal held-out test evaluation only.
- `operator_annotated_positive_only` — operator hand labels with **positive polygons only**; positive-class agreement, not a full binary classification validation (false positives outside drawn polygons are not observable).
- `operator_annotated` — operator hand labels with both positive and negative annotations; full binary metrics.
- `proxy_validated` — optical satellite (e.g. Sentinel-2 MNDWI) **proxy** comparison; not ground truth.
- `external_reference_checked` — independent external reference (e.g. Copernicus EMS/UNOSAT) actually used.

Metric definitions: positive class is `flood`; `precision = TP/(TP+FP)`, `recall = TP/(TP+FN)`, `F1 = 2TP/(2TP+FP+FN)`, `IoU = TP/(TP+FP+FN)`, computed over explicitly annotated/valid pixels only. Unannotated pixels are excluded and never treated as background.

### Sentinel-1 observation semantics (provenance)
Analysis detail (`processing_config.observation`) and sources record whether the SAR input is a single acquisition or a temporal composite, the compositing method, value domain (dB), image count, acquisition dates, orbit direction, polarisation, product/scene IDs, and the observation window. Multi-date mean composites are not single-date observations and do not represent peak flood extent.

### Reproducibility metadata (analysis detail `processing_config`)
- `sar_input`: `declared_unit` (`dB`/`linear`), `converted_to_db`, conversion formula, preprocessed raster name, `units_never_inferred`.
- `grid`: `crs`, `transform`, `width`, `height`, `resolution_m`, `nodata`.
- `ml`: `model_dir`, `model_version`, `checkpoint_sha256`, `probability_threshold`.
- `code_git_sha`: pipeline commit SHA (null if unavailable).
- `permanent_water`: applied flag, JRC source/version, occurrence threshold, rule.
- `agricultural_classes`, `worldcover_version`, `agricultural_class_name`.
Missing metadata is returned as `null`/unavailable, never fabricated.

### Data sources/provenance
`GET /analyses/{analysis_id}/sources`
```json
{
  "analysis_id": "uuid",
  "sources": [{
    "dataset_key": "sentinel1_sar",
    "display_name": "Sentinel-1 SAR",
    "provider": "Copernicus",
    "role": "Flood detection input imagery",
    "version": null, "acquired_at": null,
    "period_start": null, "period_end": null,
    "resolution_m": null, "crs": null, "source_url": null,
    "status": "used", "notes": null
  },{
    "dataset_key": "jrc_gsw",
    "display_name": "JRC Global Surface Water",
    "provider": "European Commission Joint Research Centre",
    "role": "Permanent-water exclusion mask",
    "version": null, "acquired_at": null,
    "period_start": null, "period_end": null,
    "resolution_m": null, "crs": null, "source_url": null,
    "status": "used", "notes": null
  },{
    "dataset_key": "esa_worldcover",
    "display_name": "ESA WorldCover",
    "provider": "European Space Agency",
    "role": "Agricultural land-cover overlay",
    "version": null, "acquired_at": null,
    "period_start": null, "period_end": null,
    "resolution_m": 10, "crs": null, "source_url": null,
    "status": "used", "notes": "Land-cover class is not crop-specific."
  }]
}
```
Include only sources actually used. `status`: used/unavailable/reference_only.

### Report
`GET /analyses/{analysis_id}/reports/{language}` where language is `bn` or `en`.
```json
{
  "analysis_id": "uuid",
  "language": "bn",
  "generation_method": "template",
  "status": "completed",
  "title": "হাওর এলাকার বন্যা ও কৃষিজমির সম্ভাব্য ঝুঁকি",
  "body": "Report text generated from stored analysis values.",
  "created_at": "2026-11-18T00:00:00Z",
  "data_as_of": null,
  "caveats": ["এই ফলাফল সম্ভাব্য কৃষিজমির সংস্পর্শ নির্দেশ করে; নিশ্চিত ফসলের ক্ষতি নয়।"]
}
```
Behavior:
- Reports are persisted per `(analysis_run_id, language)`; repeated requests return the stored report without regenerating it. Bangla (`bn`) and English (`en`) are stored independently.
- `created_at` is the time the report was first persisted.
- Concurrent requests for the same language are race-safe: the unique constraint `uq_report_run_language` guarantees a single stored report; a losing request returns the winner's report.
- If a report cannot be persisted (unexpected database error, or a conflict with no stored report), the API returns `REPORT_PERSISTENCE_FAILED` (HTTP 500) rather than an unsaved body.
- Unsupported language returns `422 UNSUPPORTED_LANGUAGE`; unknown analysis returns `404 ANALYSIS_NOT_FOUND`.

### Trigger analysis (optional/operator only)
`POST /admin/analyses` with `X-Operator-Key: <secret>`.
Request (live-data window):
```json
{
  "study_area_slug": "pilot-haor",
  "observation_start": "2026-05-01T00:00:00Z",
  "observation_end": "2026-05-15T00:00:00Z",
  "run_ml": true,
  "run_baseline": true,
  "run_exposure": true
}
```
Request (prepared data — explicit, separately validated workflow):
```json
{
  "study_area_slug": "pilot-haor",
  "prepared_dir": "data/prepared/hakaluki-live"
}
```
Returns `202`:
```json
{"analysis_id":"uuid","status":"queued","message":"Analysis request accepted."}
```
Validation rules:
- A live-data run **requires** both `observation_start` and `observation_end`; otherwise `422 OBSERVATION_WINDOW_REQUIRED`. `observation_start` must be strictly before `observation_end` (`422 INVALID_OBSERVATION_WINDOW`).
- `prepared_dir` must be an existing directory containing `s1.tif`; otherwise `422 PREPARED_BUNDLE_INVALID`.
- A study area already `queued`/`processing` rejects a new trigger with `409 ANALYSIS_ALREADY_RUNNING`.
- Every accepted run is executed by a background subprocess. The worker records the subprocess exit code, stdout, stderr, timeout, and launch status; failures are marked `failed` with a safe code (`SUBPROCESS_NONZERO_EXIT`, `SUBPROCESS_TIMEOUT`, `SUBPROCESS_LAUNCH_FAILED`) and a run that is not `queued` is never re-executed.
- Protect with operator key. If no queue is implemented, omit this endpoint and run the pipeline via CLI.

### Flood change comparison (Feature A)
`POST /analyses/compare` (operator key `X-Operator-Key`) with `{"earlier_analysis_id", "later_analysis_id"}` returns `201` and a persisted comparison. Validation: same study area (`422 COMPARISON_STUDY_AREA_MISMATCH`), both `completed` (`COMPARISON_RUN_NOT_COMPLETED`), ML layer available (`COMPARISON_LAYER_UNAVAILABLE`), later observed after earlier (`COMPARISON_TEMPORAL_ORDER_INVALID`), compatible grids (`COMPARISON_GRID_MISMATCH`). Re-posting the same pair returns the existing comparison.
`GET /comparisons/{id}` and `GET /comparisons/{id}/metrics` return: `earlier/later_flood_area_km2`, `newly_detected_area_km2`, `retreat_area_km2`, `persistent_area_km2`, `net_change_km2`, `percent_change` (null when jointly-observed earlier area is 0), `jointly_observed_fraction`, `category_areas_km2`, `available_layers`, `limitations`, `methodology`, `grid`, model versions and observation timestamps. Nodata is never dry land: pixels unobserved in either run are the `unobserved` category and net/percent change use jointly observed pixels only.
`GET /comparisons/{id}/layers` returns the category catalogue (`persistent_water`, `newly_detected_water`, `water_retreat`, `stable_non_water`, `unobserved`) with inline WGS84 GeoJSON geometry per available category, recomputed on read from retained run rasters. `metrics_consistent` cross-checks the recomputed category areas against the persisted comparison metrics (`false` + `metrics_note` means the metrics endpoint may be out of date, e.g. rasters changed after the comparison was stored). Comparisons are refused when the two runs share no jointly observed pixel (`422 COMPARISON_NO_OVERLAP`); within a run, the flood mask, SAR/validity raster and probability raster must share one grid (shape, CRS, affine transform), and area change requires a north-up projected metre grid (rotated/sheared or geographic grids are rejected, `COMPARISON_GRID_MISMATCH`).

### Model confidence layers (Feature B)
New analysis layers (in the layer catalogue when present): `valid_coverage`, `high_confidence_water` (score >= 0.9), `low_confidence_prediction` (score within ±0.15 of the run threshold), `model_disagreement` (U-Net XOR Otsu). Scores are *model confidence scores*, not calibrated flood probabilities. `processing_config.ml.confidence_summary` and `summary_metadata.confidence_summary` / `model_baseline_disagreement` carry category areas, the score distribution over valid pixels, and disagreement area/fraction. Disagreement does not imply either method is correct.

### Historical timeline (Feature D)
`GET /study-areas/{slug}/timeline?start&end&model_version&observation_type&quality_status&limit` returns one point per completed persisted run (observation window/type, model version, flood/exposure areas, valid/nodata counts, derived `quality_status`: `observed|unobserved|coverage_unknown|no_summary`, per-point warnings), plus series `gaps` (days between consecutive observations), `max_gap_days`, freshness/`is_stale`, and a `mixed_observation_types` warning when single/composite/prepared semantics are mixed. Nothing is interpolated.
`GET /study-areas/{slug}/history/summary` returns counts by observation type/model version/quality, first/latest observation, gaps, and monthly means over observed acquisitions only.

### Asset exposure (Feature C)
Assets are operator-imported; no asset dataset is bundled. Import: `POST /admin/assets/import` (operator key) or `python -m scripts.import_assets --file assets.geojson --dataset-key <key> --attribution <...>` — GeoJSON FeatureCollection, EPSG:4326, properties `asset_id`, `asset_type` (`settlement_polygon|road|bridge|school|health_facility|other`), optional `name`. Duplicate IDs/invalid geometries reject the import. Each dataset import is **atomic**: all features are validated first and persisted in one transaction, so a failure (including a database constraint failure → `409 ASSET_IMPORT_CONFLICT`) leaves no partial dataset. Optional `replace: true` (or `--replace`) removes assets of that dataset missing from the payload. Exposure rows cache per (run, asset) and are invalidated automatically when an asset's geometry or type changes (`asset_fingerprint`, migration `0006`); a NULL/mismatched fingerprint forces safe recomputation.
`GET /study-areas/{slug}/assets` lists the catalogue. `GET /analyses/{id}/exposures` computes (first read) and thereafter returns persisted per-asset results: polygon area + intersected area/fraction within the AOI, road intersected length, point intersection + distance to detected water (metres, null when intersecting/unobserved), with `intersects_detected_water` null = unknown. `GET /analyses/{id}/exposures/{asset_id}` and `GET /analyses/{id}/exposures/geojson` (GeoJSON features with metrics in properties) are also available. Intersection is potential exposure only — never damage; settlement exposure is not population impact.

### Administrative regions (Feature E)
Boundaries are operator-imported; no Bangladesh boundary dataset is bundled. Import: `POST /admin/admin-regions/import` (operator key) or `python -m scripts.import_admin_regions --file regions.geojson --dataset-key <key> --attribution <...>`, properties `region_code`, `region_name`, `admin_level` (`division|district|upazila|union|other`), EPSG:4326 polygons.
`GET /study-areas/{slug}/admin-regions` lists regions. `GET /analyses/{id}/regions` returns per-region `total_area_km2`, `area_within_aoi_km2`, `aoi_coverage_fraction`, `partially_covered_by_aoi`, detected-water and potentially-exposed-cropland areas, `valid_observed_area_km2`/`unobserved_area_km2` (null when the valid-coverage layer was not persisted), and overlap shares. `regions_overlap` is `true` when imported region polygons overlap: rows are then independent per-region summaries and must not be summed. `GET /analyses/{id}/regions/geojson` returns region features with the same metrics in properties.

### Report JSON + PDF (Feature F)
`GET /analyses/{id}/reports/{language}/json` returns the narrative plus `structured_data` (the persisted snapshot: observation semantics, coverage, checkpoint hash/threshold, confidence/disagreement, comparison, infrastructure exposure, methodology, generation prompt version/model). `GET /analyses/{id}/reports/{language}/pdf` downloads a PDF; English renders directly, Bangla returns `503 PDF_FONT_UNAVAILABLE` (no Bengali font in the dependency-free renderer — use the JSON endpoint or a Bangla font toolchain).

## 3. Third-party integrations
- **Sentinel-1:** obtain SAR via confirmed route such as Google Earth Engine or Copernicus Data Space. Record product IDs, acquisition date, polarization, orbit, preprocessing.
- **Sen1Floods11:** primary candidate training dataset for the custom U-Net model. Verify and record the exact release, access/license terms, label semantics, VV/VH compatibility, and split strategy before training; distinguish hand-labelled and weakly-labelled samples.
- **JRC Global Surface Water:** permanent-water mask; record product and threshold.
- **ESA WorldCover:** land-cover overlay; record version and class mapping.
- **Copernicus EMS / UNOSAT:** optional independent reference maps if spatially and temporally matched.
- **Sentinel-2:** optional cloud-free reference proxy, not automatically ground truth.
- **LLM:** optional Gemini or another provider. Send structured results only. Prompt must prohibit invented values, forecasting, crop-loss claims, and unsupported causes. Validate or use template fallback.
- **Map tiles:** frontend may use OSM-compatible provider; comply with attribution and usage policy.

## 4. Security
- No public user auth in MVP.
- Operator analysis trigger must use server-side secret.
- Never commit `.env`, credentials, private data, or large model weights.
- Validate slugs and paths; never accept arbitrary filesystem paths from client.
- Restrict CORS to known frontend origins.
- Rate-limit public report generation and operator endpoints if exposed.
- Sanitize LLM output; render safe text/Markdown, never raw HTML.
- Do not expose stack traces, internal paths, database URLs, or provider tokens.
- Use HTTPS in deployment.

## 5. Environment variables

Backend `.env.example`:
```env
APP_ENV=development
APP_NAME=HaorWatch AI API
API_V1_PREFIX=/api/v1
HOST=0.0.0.0
PORT=8000
LOG_LEVEL=INFO
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/haorwatch
CORS_ORIGINS=http://localhost:5173
DATA_ROOT=./data
MODEL_ROOT=./models
DEFAULT_STUDY_AREA_SLUG=pilot-haor
OPERATOR_API_KEY=replace-with-long-random-secret

GOOGLE_EARTH_ENGINE_PROJECT=
COPERNICUS_CLIENT_ID=
COPERNICUS_CLIENT_SECRET=

LLM_PROVIDER=none
GEMINI_API_KEY=
GEMINI_MODEL=
```
Frontend `.env.example`:
```env
VITE_API_BASE_URL=http://localhost:8000/api/v1
VITE_APP_ENV=development
```
Never put secrets in `VITE_` variables; they are exposed to browser.

## 6. Status codes
200 success; 202 accepted async run; 400 malformed request; 401 missing/invalid operator key; 403 forbidden; 404 resource/layer missing; 422 validation; 429 rate limit; 500 safe unexpected error; 503 provider unavailable.

## 7. Frontend integration checklist
- Use `VITE_API_BASE_URL`.
- Call health, study areas, latest analysis.
- Fetch layer catalogue before rendering toggles.
- Fetch GeoJSON only for available layers.
- Fetch metrics and sources independently so one failure does not blank entire dashboard.
- Fetch report by selected language.
- Render null as unavailable, not zero.
- Show stale flag, mask status, and validation status.
- Handle the standard error envelope consistently.
