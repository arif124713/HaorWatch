import React from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { Navbar } from './Navbar';
import { Footer } from './Footer';
import { DemoModeBanner } from './DemoModeBanner';

export const AppShell: React.FC = () => {
  const location = useLocation();
  const isMapRoute = location.pathname === '/map';

  return (
    <div className={`flex flex-col bg-canvas text-ink font-sans ${isMapRoute ? 'h-dvh' : 'min-h-dvh'}`}>
      <Navbar />
      <DemoModeBanner />
      {isMapRoute ? (
        // Full-bleed cartographic canvas: flex-1 + min-h-0 so the map always
        // fits the remaining viewport height (nav/banner heights vary by
        // breakpoint and demo-mode banner), on desktop and mobile alike.
        <main
          key={location.pathname}
          className="flex min-h-0 flex-1 flex-col w-full overflow-hidden relative animate-tab-switch motion-reduce:animate-none"
        >
          <Outlet />
        </main>
      ) : (
        // Standard editorial reading layout with container padding and footer
        <>
          <main className="flex-1">
            <div
              key={location.pathname}
              className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-6 sm:py-8 animate-tab-switch motion-reduce:animate-none"
            >
              <Outlet />
            </div>
          </main>
          <Footer />
        </>
      )}
    </div>
  );
};
