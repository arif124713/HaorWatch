import React, { useEffect, useMemo, useRef, useState } from 'react';
import { MapContainer, TileLayer, GeoJSON, useMap } from 'react-leaflet';
import { useLayerGeoJson } from '../../hooks/useHaorWatch';
import { leafletStyleFor, layerStyleToken } from '../../lib/layer-styles';
import { SplitCurtainSlider } from '../map/SplitCurtainSlider';
import { formatArea } from '../../lib/formatters';
import type { BoundingBox, ComparisonLayerItem } from '../../types/api';

export type ComparisonViewMode = 'change' | 'earlier' | 'later' | 'swipe';

function BoundsFitter({ bounds }: { bounds: BoundingBox }) {
  const map = useMap();
  useEffect(() => {
    const [west, south, east, north] = bounds;
    map.fitBounds([[south, west], [north, east]], { padding: [24, 24], maxZoom: 13, animate: false });
  }, [map, bounds]);
  return null;
}

function SwipeClipController({ active, position }: { active: boolean; position: number }) {
  const map = useMap();
  useEffect(() => {
    if (!map.getPane('earlierPane')) {
      const pane = map.createPane('earlierPane');
      pane.style.zIndex = '410';
    }
    if (!map.getPane('laterPane')) {
      const pane = map.createPane('laterPane');
      pane.style.zIndex = '420';
    }
    const earlier = map.getPane('earlierPane');
    const later = map.getPane('laterPane');
    if (active) {
      if (earlier) earlier.style.clipPath = `polygon(0 0, ${position}% 0, ${position}% 100%, 0 100%)`;
      if (later) later.style.clipPath = `polygon(${position}% 0, 100% 0, ${position}% 100%, 100% 100%)`;
    } else {
      if (earlier) earlier.style.clipPath = '';
      if (later) later.style.clipPath = '';
    }
  }, [map, active, position]);
  return null;
}

interface ComparisonMapProps {
  bounds: BoundingBox;
  mode: ComparisonViewMode;
  earlierId?: string;
  laterId?: string;
  changeLayers: ComparisonLayerItem[];
  earlierLabel: string;
  laterLabel: string;
}

export const ComparisonMap: React.FC<ComparisonMapProps> = ({
  bounds,
  mode,
  earlierId,
  laterId,
  changeLayers,
  earlierLabel,
  laterLabel,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [splitPosition, setSplitPosition] = useState(50);
  const centerLat = (bounds[1] + bounds[3]) / 2;
  const centerLng = (bounds[0] + bounds[2]) / 2;

  const studyArea = useLayerGeoJson(laterId, 'study_area', !!laterId);
  const earlierFlood = useLayerGeoJson(earlierId, 'ml_flood', !!earlierId && (mode === 'earlier' || mode === 'swipe'));
  const laterFlood = useLayerGeoJson(laterId, 'ml_flood', !!laterId && (mode === 'later' || mode === 'swipe'));

  const changeFeatures = useMemo(
    () =>
      changeLayers
        .filter((l) => l.available && l.geometry)
        .map((l) => ({
          type: 'Feature' as const,
          geometry: l.geometry as GeoJSON.Geometry,
          properties: { layer_key: l.layer_key, area_km2: l.area_km2, class_name: l.layer_key },
        })),
    [changeLayers],
  );

  const popup = (title: string, area: number | null | undefined) =>
    `<div class="p-1"><div class="font-semibold text-xs text-stone-900">${title}</div>` +
    `<div class="text-xs text-stone-600 mt-0.5">Area: <strong>${formatArea(area)}</strong></div></div>`;

  return (
    <div ref={containerRef} className="relative h-[340px] sm:h-[480px] w-full overflow-hidden rounded-lg border border-ink-border bg-stone-100">
      <MapContainer center={[centerLat, centerLng]} zoom={11} attributionControl={false} className="h-full w-full">
        <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19} />
        <BoundsFitter bounds={bounds} />
        <SwipeClipController active={mode === 'swipe'} position={splitPosition} />

        {studyArea.data && (
          <GeoJSON
            key="cmp-study-area"
            data={studyArea.data as unknown as GeoJSON.GeoJsonObject}
            style={() => leafletStyleFor('study_area', 1)}
          />
        )}

        {mode === 'change' &&
          changeFeatures.map((f) => (
            <GeoJSON
              key={`change-${f.properties.layer_key}`}
              data={{ type: 'FeatureCollection', features: [f] } as unknown as GeoJSON.GeoJsonObject}
              style={() => leafletStyleFor(f.properties.layer_key, 1)}
              onEachFeature={(feature, layer) => {
                layer.bindPopup(popup(feature.properties.layer_key, feature.properties.area_km2));
              }}
            />
          ))}

        {(mode === 'earlier' || mode === 'swipe') && earlierFlood.data && (
          <GeoJSON
            key="earlier-flood"
            pane={mode === 'swipe' ? 'earlierPane' : undefined}
            data={earlierFlood.data as unknown as GeoJSON.GeoJsonObject}
            style={() => leafletStyleFor('ml_flood', 1)}
            onEachFeature={(_f, layer) => layer.bindPopup(popup(`Earlier flood — ${earlierLabel}`, _f.properties?.area_km2))}
          />
        )}
        {(mode === 'later' || mode === 'swipe') && laterFlood.data && (
          <GeoJSON
            key="later-flood"
            pane={mode === 'swipe' ? 'laterPane' : undefined}
            data={laterFlood.data as unknown as GeoJSON.GeoJsonObject}
            style={() => leafletStyleFor('ml_flood', 1)}
            onEachFeature={(_f, layer) => layer.bindPopup(popup(`Later flood — ${laterLabel}`, _f.properties?.area_km2))}
          />
        )}
      </MapContainer>

      {mode === 'swipe' && (
        <>
          <SplitCurtainSlider splitPosition={splitPosition} onPositionChange={setSplitPosition} containerRef={containerRef} />
          <div className="absolute left-3 top-3 z-[1000] rounded bg-white/95 px-2 py-1 text-[11px] font-semibold shadow-xs">
            Earlier — {earlierLabel}
          </div>
          <div className="absolute right-3 top-3 z-[1000] rounded bg-white/95 px-2 py-1 text-[11px] font-semibold shadow-xs">
            Later — {laterLabel}
          </div>
        </>
      )}

      {/* Legend */}
      <div className="absolute bottom-3 left-3 z-[1000] rounded-lg border border-ink-border bg-white/95 px-3 py-2 text-[11px] shadow-xs">
        {mode === 'change' ? (
          <ul className="space-y-1">
            {changeLayers.filter((l) => l.available).map((l) => (
              <li key={l.layer_key} className="flex items-center gap-2">
                <span className={`h-2.5 w-4 rounded-xs ${layerStyleToken(l.layer_key).swatchClass}`} />
                <span>{l.display_name}</span>
                <span className="ml-auto pl-3 font-semibold tabular-nums">{formatArea(l.area_km2)}</span>
              </li>
            ))}
            {changeLayers.filter((l) => l.available).length === 0 && (
              <li className="text-stone-500">No change-category layers returned.</li>
            )}
          </ul>
        ) : (
          <div className="flex items-center gap-2">
            <span className={`h-2.5 w-4 rounded-xs ${layerStyleToken('ml_flood').swatchClass}`} />
            <span>Detected flood extent (ML)</span>
          </div>
        )}
      </div>
    </div>
  );
};
