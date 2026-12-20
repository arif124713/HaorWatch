import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../lib/api-client';
import { STUDY_AREA_SLUG } from '../lib/config';
import { LayerKey, ReportLanguage } from '../types/api';

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => apiClient.getHealth(),
    refetchInterval: 30000,
  });
}

export function useStudyAreas() {
  return useQuery({
    queryKey: ['study-areas'],
    queryFn: () => apiClient.getStudyAreas(),
  });
}

export function useStudyAreaDetail(slug: string | undefined) {
  return useQuery({
    queryKey: ['study-area', slug],
    queryFn: () => (slug ? apiClient.getStudyAreaDetail(slug) : null),
    enabled: !!slug,
  });
}

export function useLatestAnalysis(slug: string | undefined = STUDY_AREA_SLUG) {
  return useQuery({
    queryKey: ['analyses', 'latest', slug],
    queryFn: () => apiClient.getLatestAnalysis(slug),
    enabled: !!slug,
    refetchInterval: (query) => {
      const status = (query.state.data as { status?: string } | null | undefined)?.status;
      return status === 'queued' || status === 'processing' ? 5000 : false;
    },
  });
}

export function useLayerCatalogue(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'layers'],
    queryFn: () => (analysisId ? apiClient.getLayerCatalogue(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useLayerGeoJson(analysisId: string | undefined, layerKey: LayerKey, enabled = true) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'layers', layerKey],
    queryFn: () => (analysisId ? apiClient.getLayerGeoJson(analysisId, layerKey) : null),
    enabled: !!analysisId && enabled,
    staleTime: Infinity, // GeoJSON geometries are static once processed
  });
}

export function useEvaluationMetrics(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'metrics'],
    queryFn: () => (analysisId ? apiClient.getEvaluationMetrics(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useDataSources(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'sources'],
    queryFn: () => (analysisId ? apiClient.getDataSources(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useAnalysesList(slug: string | undefined = STUDY_AREA_SLUG, limit = 50) {
  return useQuery({
    queryKey: ['analyses', 'list', slug, limit],
    queryFn: () => apiClient.getAnalysesList(slug, limit),
    enabled: !!slug,
  });
}

export function useAnalysisDetail(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId],
    queryFn: () => (analysisId ? apiClient.getAnalysisDetail(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useTimeline(slug: string | undefined = STUDY_AREA_SLUG) {
  return useQuery({
    queryKey: ['timeline', slug],
    queryFn: () => apiClient.getTimeline(slug),
    enabled: !!slug,
  });
}

export function useHistorySummary(slug: string | undefined = STUDY_AREA_SLUG) {
  return useQuery({
    queryKey: ['history-summary', slug],
    queryFn: () => apiClient.getHistorySummary(slug),
    enabled: !!slug,
  });
}

export function useComparison(comparisonId: string | undefined) {
  return useQuery({
    queryKey: ['comparison', comparisonId],
    queryFn: () => (comparisonId ? apiClient.getComparison(comparisonId) : null),
    enabled: !!comparisonId,
  });
}

export function useComparisonLayers(comparisonId: string | undefined) {
  return useQuery({
    queryKey: ['comparison', comparisonId, 'layers'],
    queryFn: () => (comparisonId ? apiClient.getComparisonLayers(comparisonId) : null),
    enabled: !!comparisonId,
    staleTime: Infinity,
  });
}

export function useAssetExposures(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'exposures'],
    queryFn: () => (analysisId ? apiClient.getAssetExposures(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useRegionSummary(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'regions'],
    queryFn: () => (analysisId ? apiClient.getRegionSummary(analysisId) : null),
    enabled: !!analysisId,
  });
}

export function useAssetExposureGeoJson(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'exposures', 'geojson'],
    queryFn: () => (analysisId ? apiClient.getAssetExposureGeoJson(analysisId) : null),
    enabled: !!analysisId,
    staleTime: Infinity,
  });
}

export function useRegionsGeoJson(analysisId: string | undefined) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'regions', 'geojson'],
    queryFn: () => (analysisId ? apiClient.getRegionsGeoJson(analysisId) : null),
    enabled: !!analysisId,
    staleTime: Infinity,
  });
}

export function useReportStructured(analysisId: string | undefined, language: ReportLanguage) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'report-json', language],
    queryFn: () => (analysisId ? apiClient.getReportJson(analysisId, language) : null),
    enabled: !!analysisId,
  });
}

export function useReport(analysisId: string | undefined, language: ReportLanguage) {
  return useQuery({
    queryKey: ['analyses', analysisId, 'report', language],
    queryFn: () => (analysisId ? apiClient.getReport(analysisId, language) : null),
    enabled: !!analysisId,
  });
}
