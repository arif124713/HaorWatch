/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_USE_MOCK_FIXTURES?: string;
  readonly VITE_APP_ENV?: string;
readonly VITE_STUDY_AREA_SLUG?: string;
readonly VITE_CARTO_API_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
