import type { ApiResponse } from "./types";

/**
 * Server-side HTTP client for communicating with the unhosted/local research backend.
 * Uses BACKEND_API_URL from server environment variables (never exposed to client bundles).
 */
export function getBackendBaseUrl(): string | null {
  const url = process.env.BACKEND_API_URL?.trim();
  return url ? url.replace(/\/$/, "") : null;
}

export async function backendFetch<T>(
  path: string,
  init?: RequestInit
): Promise<ApiResponse<T>> {
  const baseUrl = getBackendBaseUrl();
  if (!baseUrl) {
    return {
      ok: false,
      statusCode: 503,
      error: "BACKEND_API_URL is not configured.",
    };
  }

  try {
    const response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      cache: "no-store",
    });

    if (!response.ok) {
      const errorText = await response.text().catch(() => "");
      return {
        ok: false,
        statusCode: response.status,
        error: errorText || `Backend responded with status ${response.status}.`,
      };
    }

    const data = (await response.json()) as T;
    return {
      ok: true,
      statusCode: response.status,
      data,
    };
  } catch (err) {
    return {
      ok: false,
      statusCode: 503,
      error:
        err instanceof Error
          ? `Unable to reach research backend: ${err.message}`
          : "Unable to reach research backend.",
    };
  }
}
