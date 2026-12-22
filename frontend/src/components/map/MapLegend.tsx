import React from 'react';
import { Layers, ShieldCheck } from 'lucide-react';
import { LayerCatalogueItem, LayerKey } from '../../types/api';
import { LayerState } from './LayerDrawer';
import { formatArea } from '../../lib/formatters';
import { layerStyleToken } from '../../lib/layer-styles';

interface MapLegendProps {
  layers: LayerCatalogueItem[];
  layerStates: Record<LayerKey, LayerState>;
}

export const MapLegend: React.FC<MapLegendProps> = ({ layers, layerStates }) => {
  const activeLayers = layers.filter(
    (l) => l.available && layerStates[l.layer_key]?.visible
  );

  const getSwatch = (key: LayerKey) => (
    <span className={`h-2.5 w-4 shrink-0 rounded-xs ${layerStyleToken(key).swatchClass}`} />
  );

  return (
    <div className="absolute bottom-3 left-3 sm:bottom-6 sm:left-4 z-[1000] flex flex-col gap-2 max-w-[calc(100vw-1.5rem)] sm:max-w-sm pointer-events-auto">
      {/* Dynamic Active Layers Legend */}
      <div className="rounded-xl border border-ink-border bg-white/95 px-3.5 py-2.5 text-xs shadow-xs backdrop-blur-xs">
        <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink mb-2 pb-1 border-b border-stone-100 text-[11px]">
          <Layers className="h-3.5 w-3.5 text-haor-600" />
          <span>Active Cartography Legend</span>
        </div>

        {activeLayers.length === 0 ? (
          <div className="text-[11px] text-stone-500 italic py-0.5">
            No layers currently visible
          </div>
        ) : (
          <ul className="space-y-1.5">
            {activeLayers.map((layer) => (
              <li
                key={layer.layer_key}
                className="flex items-center justify-between gap-3 text-xs"
              >
                <div className="flex items-center gap-2">
                  {getSwatch(layer.layer_key)}
                  <span className="text-ink font-medium leading-none">
                    {layer.display_name}
                  </span>
                </div>
                <span className="font-sans text-[11px] font-bold text-ink-muted tabular-nums">
                  {formatArea(layer.area_km2)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Subtle 1-line Domain Scope Pill */}
      <div className="flex items-center gap-1.5 rounded-full border border-stone-200 bg-white/95 px-3 py-1 text-[11px] text-stone-700 shadow-2xs backdrop-blur-xs">
        <ShieldCheck className="h-3.5 w-3.5 text-amber-700 shrink-0" />
        <span>
          Sentinel-1 SAR observation &bull; Potential agricultural exposure only (not confirmed crop loss)
        </span>
      </div>
    </div>
  );
};
