import React, { useEffect, useState } from 'react';
import { MapContainer, TileLayer, GeoJSON, useMap, CircleMarker } from 'react-leaflet';
import { Building2, AlertTriangle } from 'lucide-react';
import {
  useAssetExposureGeoJson,
  useAssetExposures,
  useLatestAnalysis,
  useRegionSummary,
  useRegionsGeoJson,
  useStudyAreaDetail,
} from '../hooks/useHaorWatch';
import { STUDY_AREA_SLUG } from '../lib/config';
import { ErrorState } from '../components/ui/ErrorState';
import { Skeleton } from '../components/ui/Skeleton';
import { formatArea, formatDate, formatPercent } from '../lib/formatters';
import type { BoundingBox } from '../types/api';

function BoundsFitter({ bounds }: { bounds: BoundingBox }) {
  const map = useMap();
  useEffect(() => {
    const [west, south, east, north] = bounds;
    map.fitBounds([[south, west], [north, east]], { padding: [24, 24], maxZoom: 13, animate: false });
  }, [map, bounds]);
  return null;
}

const ASSET_TYPE_LABELS: Record<string, string> = {
  settlement_polygon: 'Village / settlement',
  road: 'Road',
  bridge: 'Bridge',
  school: 'School',
  health_facility: 'Health facility',
  other: 'Other asset',
};

function statusChip(intersects: boolean | null) {
  if (intersects === null) {
    return <span className="rounded bg-stone-200 px-1.5 py-0.5 text-[10px] font-bold text-stone-700">Unknown</span>;
  }
  return intersects ? (
    <span className="rounded bg-orange-100 px-1.5 py-0.5 text-[10px] font-bold text-orange-900">Intersects detected water</span>
  ) : (
    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] font-bold text-stone-600">No intersection</span>
  );
}

export const ExposurePage: React.FC = () => {
  const { data: analysis, isLoading: aLoading, error: aError } = useLatestAnalysis(STUDY_AREA_SLUG);
  const { data: studyArea } = useStudyAreaDetail(STUDY_AREA_SLUG);
  const exposures = useAssetExposures(analysis?.id);
  const regions = useRegionSummary(analysis?.id);
  const exposuresGeo = useAssetExposureGeoJson(analysis?.id);
  const regionsGeo = useRegionsGeoJson(analysis?.id);
  const [showRegions, setShowRegions] = useState(true);

  const bounds = studyArea?.bounds ?? [91.98, 24.6, 92.12, 24.74];
  const centerLat = (bounds[1] + bounds[3]) / 2;
  const centerLng = (bounds[0] + bounds[2]) / 2;

  if (aLoading || exposures.isLoading || regions.isLoading) {
    return (
      <div className="space-y-4 animate-pulse" aria-busy="true">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-[420px] w-full rounded-lg" />
        <Skeleton className="h-40 w-full rounded-lg" />
      </div>
    );
  }

  if (aError || !analysis) {
    return (
      <ErrorState
        title="Unable to load exposure analysis"
        message={aError ? (aError as Error).message : 'No latest analysis is available to attribute exposure to.'}
        onRetry={() => window.location.reload()}
      />
    );
  }

  const assets = exposures.data?.assets ?? [];
  const regionRows = regions.data?.regions ?? [];
  const exposureError = exposures.error;
  const regionError = regions.error;

  return (
    <div className="space-y-5 animate-fade-in">
      <header className="border-b border-stone-200 pb-4">
        <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-haor-700">
          <Building2 className="h-4 w-4" aria-hidden />
          <span>Infrastructure &amp; administrative exposure</span>
        </div>
        <h1 className="mt-1 text-2xl font-black tracking-tight text-ink">Exposure Breakdown</h1>
        <p className="mt-1 max-w-3xl text-sm text-ink-muted">
          Observation {formatDate(analysis.observation_end)} · Spatial intersection with detected water
          indicates potential exposure only — never confirmed damage, and settlement exposure is not
          population impact.
        </p>
      </header>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <div className="relative h-[320px] sm:h-[440px] w-full overflow-hidden rounded-lg border border-ink-border bg-stone-100">
            <MapContainer center={[centerLat, centerLng]} zoom={11} attributionControl={false} className="h-full w-full">
              <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19} />
              <BoundsFitter bounds={bounds} />
              {showRegions && regionsGeo.data && (
                <GeoJSON
                  key="regions"
                  data={regionsGeo.data as unknown as GeoJSON.GeoJsonObject}
                  style={() => ({ color: '#1E40AF', weight: 1.5, dashArray: '4,3', fillOpacity: 0 })}
                  onEachFeature={(f, layer) => {
                    layer.bindPopup(
                      `<strong>${f.properties?.region_name ?? f.properties?.region_code ?? 'Region'}</strong><br/>Detected water: ${formatArea(f.properties?.detected_water_area_km2)}`,
                    );
                  }}
                />
              )}
              {exposuresGeo.data &&
                exposuresGeo.data.features.map((f, i) => {
                  const props = f.properties as unknown as Record<string, unknown>;
                  const hit = props.intersects_detected_water === true;
                  const unknown = props.intersects_detected_water === null;
                  const color = unknown ? '#9CA3AF' : hit ? '#C2410C' : '#64748B';
                  if (f.geometry.type === 'Point') {
                    const [lng, lat] = f.geometry.coordinates as [number, number];
                    return (
                      <CircleMarker
                        key={i}
                        center={[lat, lng]}
                        radius={7}
                        pathOptions={{ color, weight: 2, fillColor: color, fillOpacity: 0.6 }}
                      />
                    );
                  }
                  return (
                    <GeoJSON
                      key={i}
                      data={{ type: 'FeatureCollection', features: [f] } as unknown as GeoJSON.GeoJsonObject}
                      style={() => ({ color, weight: 2, fillColor: color, fillOpacity: unknown ? 0.15 : 0.4, dashArray: unknown ? '4,3' : undefined })}
                      onEachFeature={(_feature, layer) => {
                        layer.bindPopup(
                          `<strong>${String(props.name ?? props.asset_id ?? 'Asset')}</strong><br/>` +
                          `${ASSET_TYPE_LABELS[String(props.asset_type)] ?? String(props.asset_type)}<br/>` +
                          `Intersected: ${props.intersected_area_km2 !== null && props.intersected_area_km2 !== undefined ? formatArea(props.intersected_area_km2 as number) : props.intersected_length_km !== null && props.intersected_length_km !== undefined ? `${Number(props.intersected_length_km).toFixed(2)} km of road` : 'n/a'}`,
                        );
                      }}
                    />
                  );
                })}
            </MapContainer>
            <label className="absolute bottom-3 left-3 z-[1000] flex items-center gap-1.5 rounded-lg border border-ink-border bg-white/95 px-2.5 py-1.5 text-[11px] font-semibold shadow-xs">
              <input
                type="checkbox"
                checked={showRegions}
                onChange={(e) => setShowRegions(e.target.checked)}
                aria-label="Toggle administrative region boundaries"
              />
              Admin regions
            </label>
          </div>
          <p className="mt-2 flex items-start gap-1.5 text-[11px] leading-relaxed text-stone-500">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>
              Orange = intersects detected water · grey dashed = unknown (no detected-water geometry) ·
              slate = no intersection. Intersection is potential exposure of the geometry only.
            </span>
          </p>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <section aria-label="Asset exposure table" className="rounded-lg border border-ink-border bg-white shadow-xs">
            <h2 className="border-b border-stone-100 px-3 py-2.5 text-[11px] font-bold uppercase tracking-wider text-ink">
              Assets ({assets.length})
            </h2>
            {exposureError ? (
              <p className="p-3 text-xs text-red-800">Asset exposure unavailable: {(exposureError as Error).message}</p>
            ) : assets.length === 0 ? (
              <p className="p-3 text-xs leading-relaxed text-ink-muted">
                No infrastructure asset dataset has been imported for this study area. An operator must
                import attributed GeoJSON (villages, roads, bridges, schools, health facilities) via
                <code className="mx-1 rounded bg-stone-100 px-1 py-0.5 font-mono text-[10px]">scripts/import_assets.py</code>
                before exposure can be calculated. No asset locations are fabricated here.
              </p>
            ) : (
              <div className="max-h-80 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-stone-50 text-[10px] uppercase tracking-wider text-stone-500">
                    <tr>
                      <th className="px-3 py-2 font-bold">Asset</th>
                      <th className="px-3 py-2 font-bold">Status</th>
                      <th className="px-3 py-2 text-right font-bold">Intersected</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {assets.map((a) => (
                      <tr key={a.asset_id} className="hover:bg-stone-50">
                        <td className="px-3 py-2">
                          <div className="font-semibold">{a.name ?? a.asset_id}</div>
                          <div className="text-[10px] text-stone-400">{ASSET_TYPE_LABELS[a.asset_type] ?? a.asset_type}</div>
                        </td>
                        <td className="px-3 py-2">{statusChip(a.intersects_detected_water)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">
                          {a.intersected_area_km2 !== null
                            ? `${formatArea(a.intersected_area_km2)} (${formatPercent(a.intersected_fraction ? a.intersected_fraction * 100 : null)})`
                            : a.intersected_length_km !== null
                              ? `${a.intersected_length_km.toFixed(2)} km road`
                              : a.distance_to_detected_water_m !== null
                                ? `${Math.round(a.distance_to_detected_water_m)} m away`
                                : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section aria-label="Administrative region summary" className="rounded-lg border border-ink-border bg-white shadow-xs">
            <h2 className="border-b border-stone-100 px-3 py-2.5 text-[11px] font-bold uppercase tracking-wider text-ink">
              Administrative regions ({regionRows.length})
            </h2>
            {regionError ? (
              <p className="p-3 text-xs text-red-800">Region summary unavailable: {(regionError as Error).message}</p>
            ) : regionRows.length === 0 ? (
              <p className="p-3 text-xs leading-relaxed text-ink-muted">
                No administrative boundaries have been imported. Import an authoritative, attributed
                boundary dataset (upazila/union) — no Bangladesh boundary data is bundled or invented.
              </p>
            ) : (
              <div className="max-h-80 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-stone-50 text-[10px] uppercase tracking-wider text-stone-500">
                    <tr>
                      <th className="px-3 py-2 font-bold">Region</th>
                      <th className="px-3 py-2 text-right font-bold">Detected water</th>
                      <th className="px-3 py-2 text-right font-bold">Exposed cropland</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {regionRows.map((r) => (
                      <tr key={r.region_code} className="hover:bg-stone-50">
                        <td className="px-3 py-2">
                          <div className="font-semibold">{r.region_name ?? r.region_code}</div>
                          <div className="text-[10px] text-stone-400">
                            {ASSET_TYPE_LABELS[r.admin_level] ?? r.admin_level}
                            {r.partially_covered_by_aoi ? ' · partially in AOI' : ''}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatArea(r.detected_water_area_km2)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatArea(r.potentially_exposed_cropland_area_km2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {regions.data && <p className="border-t border-stone-100 p-3 text-[10px] leading-relaxed text-stone-400">{regions.data.note}</p>}
          </section>
        </div>
      </div>
    </div>
  );
};
