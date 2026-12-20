import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { queryClient } from './lib/query-client';
import { AppShell } from './components/layout/AppShell';
import { OverviewPage } from './pages/OverviewPage';
import { ReportPage } from './pages/ReportPage';
import { MapExplorerPage } from './pages/MapExplorerPage';
import { ModelEvaluationPage } from './pages/ModelEvaluationPage';
import { MethodologyPage } from './pages/MethodologyPage';
import { ChangePage } from './pages/ChangePage';
import { TimelinePage } from './pages/TimelinePage';
import { ExposurePage } from './pages/ExposurePage';

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/report" element={<ReportPage />} />
            <Route path="/map" element={<MapExplorerPage />} />
            <Route path="/change" element={<ChangePage />} />
            <Route path="/timeline" element={<TimelinePage />} />
            <Route path="/exposure" element={<ExposurePage />} />
            <Route path="/evaluation" element={<ModelEvaluationPage />} />
            <Route path="/methodology" element={<MethodologyPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
};

export default App;
