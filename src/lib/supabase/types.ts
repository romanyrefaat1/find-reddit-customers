/**
 * Clean interfaces for future Supabase authentication and persistence.
 * Supports both NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY (current Supabase convention)
 * and NEXT_PUBLIC_SUPABASE_ANON_KEY (legacy fallback).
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

export function getSupabasePublishableKey(): string | undefined {
  return (
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim() ||
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim() ||
    undefined
  );
}

export function isSupabaseConfigured(): boolean {
  return Boolean(
    process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() && getSupabasePublishableKey()
  );
}
