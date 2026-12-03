import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export interface UrlValidationResult {
  valid: boolean;
  normalized: string;
  error?: string;
}

/**
 * Validates and normalizes user-entered website URLs.
 * Supports URLs with or without https:// while rejecting invalid hostnames or non-http(s) schemes.
 */
export function validateAndNormalizeWebsiteUrl(raw: string): UrlValidationResult {
  const trimmed = raw.trim();
  if (!trimmed) {
    return {
      valid: false,
      normalized: "",
      error: "Enter your website URL so the agent can understand what you offer.",
    };
  }

  if (/\s/.test(trimmed)) {
    return {
      valid: false,
      normalized: trimmed,
      error: "Website URL cannot contain spaces.",
    };
  }

  const lower = trimmed.toLowerCase();
  if (
    lower.startsWith("javascript:") ||
    lower.startsWith("data:") ||
    lower.startsWith("ftp:") ||
    lower.startsWith("mailto:")
  ) {
    return {
      valid: false,
      normalized: trimmed,
      error: "Please enter a valid http:// or https:// website address.",
    };
  }

  const withProtocol = /^https?:\/\//i.test(trimmed)
    ? trimmed
    : `https://${trimmed}`;

  try {
    const parsed = new URL(withProtocol);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return {
        valid: false,
        normalized: trimmed,
        error: "Only http:// and https:// website URLs are supported.",
      };
    }

    const host = parsed.hostname;
    if (!host || !host.includes(".") || host.startsWith(".") || host.endsWith(".")) {
      return {
        valid: false,
        normalized: trimmed,
        error: "Enter a full domain name such as https://yourcompany.com.",
      };
    }

    const tld = host.split(".").pop() ?? "";
    if (tld.length < 2) {
      return {
        valid: false,
        normalized: trimmed,
        error: "The domain extension appears incomplete (e.g. .com, .io, .co).",
      };
    }

    return {
      valid: true,
      normalized: parsed.toString().replace(/\/$/, "") === parsed.origin
        ? parsed.origin
        : parsed.toString(),
    };
  } catch {
    return {
      valid: false,
      normalized: trimmed,
      error: "Enter a valid website URL such as yourproduct.com or https://yourproduct.com.",
    };
  }
}

/**
 * Validates external Reddit / web URLs before rendering clickable links.
 */
export function isSafeExternalUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function formatScore(score: number | null | undefined): string {
  if (score === null || score === undefined || Number.isNaN(score)) {
    return "—";
  }
  return `${score.toFixed(2)} / 10`;
}

export function formatShortDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "Unknown date";
  const parsed = new Date(dateStr);
  if (Number.isNaN(parsed.getTime())) {
    return dateStr;
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(parsed);
}

export function formatDateTime(dateStr: string | null | undefined): string {
  if (!dateStr) return "—";
  const parsed = new Date(dateStr);
  if (Number.isNaN(parsed.getTime())) {
    return dateStr;
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(parsed);
}
