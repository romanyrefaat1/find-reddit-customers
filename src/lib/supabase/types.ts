/**
 * Clean interfaces for future Supabase authentication and persistence.
 * We intentionally do not invent a database schema or migrations before
 * the backend contract is finalized.
 */

export interface AuthUserSummary {
  id: string;
  email: string | null;
  displayName?: string | null;
}

export interface SupabaseStatus {
  configured: boolean;
  hasServiceRole: boolean;
}

export function isSupabaseConfigured(): boolean {
  return Boolean(
    process.env.NEXT_PUBLIC_SUPABASE_URL &&
      process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY
  );
}
