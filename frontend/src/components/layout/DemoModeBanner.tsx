import React, { useEffect, useState } from 'react';
import { FlaskConical } from 'lucide-react';
import { subscribeFixtureState } from '../../lib/api-client';

/**
 * Visible whenever fixture (mock) data is being served. Mock mode is
 * explicit opt-in only (VITE_USE_MOCK_FIXTURES=true); this banner makes
 * demo data impossible to mistake for live API results.
 */
export const DemoModeBanner: React.FC = () => {
  const [active, setActive] = useState(false);
  useEffect(() => subscribeFixtureState(setActive), []);
  if (!active) return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 border-b border-amber-300 bg-amber-100 px-4 py-1.5 text-center text-[11px] font-semibold text-amber-950"
    >
      <FlaskConical className="h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>
        Demo mode — showing fixture data, not live API results. Set
        VITE_USE_MOCK_FIXTURES=false to use the live backend.
      </span>
    </div>
  );
};
