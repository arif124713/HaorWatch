/**
 * Runtime configuration (single source of truth).
 *
 * Canonical study-area slug: `hakaluki-haor` (matches the backend seed in
 * `scripts/seed_demo.py` and `DEFAULT_STUDY_AREA_SLUG`). Override only via
 * VITE_STUDY_AREA_SLUG.
 *
 * Mock fixtures are served ONLY when VITE_USE_MOCK_FIXTURES is exactly
 * 'true'. In live mode an API failure surfaces as an error state — the
 * client never silently substitutes fixture data.
 */

export function envValue(key: 'VITE_API_BASE_URL' | 'VITE_STUDY_AREA_SLUG' | 'VITE_USE_MOCK_FIXTURES'): string | undefined {
  const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
  return env?.[key];
}

export const API_BASE_URL: string = envValue('VITE_API_BASE_URL') || 'http://localhost:8000/api/v1';

export const STUDY_AREA_SLUG: string = envValue('VITE_STUDY_AREA_SLUG') || 'hakaluki-haor';

/** Mock mode is opt-in only: exactly the string 'true' enables fixtures. */
export function isMockModeEnabled(value: string | undefined): boolean {
  return value === 'true';
}

export const MOCK_MODE: boolean = isMockModeEnabled(envValue('VITE_USE_MOCK_FIXTURES'));
