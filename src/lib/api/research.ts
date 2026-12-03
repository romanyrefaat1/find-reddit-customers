import { BRAND_CONFIG } from "@/config/brand";
import type {
  CreateResearchInput,
  ExecutionStage,
  ResearchDeliverables,
  ResearchRun,
} from "@/types/research";
import { backendFetch } from "./client";
import { DEMO_RUNS, getDemoDeliverables } from "./mock-data";
import type { ApiResponse } from "./types";

export const DEFAULT_EXECUTION_STAGES: ExecutionStage[] = [
  {
    id: "understand_website",
    label: "Understanding the website",
    description: "Analyzing product positioning, features, and value proposition.",
    status: "pending",
  },
  {
    id: "identify_audience",
    label: "Identifying the target audience",
    description: "Extracting buyer pain points and high-intent search queries.",
    status: "pending",
  },
  {
    id: "discover_conversations",
    label: "Discovering relevant Reddit conversations",
    description: "Searching relevant subreddits for active problem discussions.",
    status: "pending",
  },
  {
    id: "evaluate_opportunities",
    label: "Evaluating candidate opportunities",
    description: "Reviewing excerpts, intent signals, and validation flags.",
    status: "pending",
  },
  {
    id: "rank_prospects",
    label: "Ranking potential customers",
    description: "Applying the 4-factor weighted scoring model (fit, intent, recency, evidence).",
    status: "pending",
  },
  {
    id: "prepare_deliverables",
    label: "Preparing the final deliverables",
    description: "Compiling results.csv, results.md, and log.md.",
    status: "pending",
  },
];

/**
 * Lists research runs.
 * In demo mode, returns illustrative synthetic runs (never claiming they are real saved database records).
 */
export async function listResearchRuns(): Promise<ApiResponse<ResearchRun[]>> {
  if (BRAND_CONFIG.isDemoMode) {
    return {
      ok: true,
      data: DEMO_RUNS,
      isDemo: true,
    };
  }

  return backendFetch<ResearchRun[]>("/research/runs");
}

/**
 * Creates a new research run.
 * NOTE: Real backend endpoint paths will be finalized once the backend is hosted.
 */
export async function createResearchRun(
  input: CreateResearchInput
): Promise<ApiResponse<ResearchRun>> {
  if (BRAND_CONFIG.isDemoMode) {
    const now = new Date().toISOString();
    const runId = `demo-${Date.now().toString(36)}`;
    return {
      ok: true,
      isDemo: true,
      data: {
        id: runId,
        websiteUrl: input.websiteUrl,
        targetAudience: input.targetAudience,
        pricingTier: input.pricingTier,
        showcaseConsentGranted: input.showcaseConsentGranted,
        status: "waiting_for_payment",
        createdAt: now,
        updatedAt: now,
        isDemo: true,
        currentStageIndex: 0,
      },
    };
  }

  return backendFetch<ResearchRun>("/research/runs", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getResearchRun(
  runId: string
): Promise<ApiResponse<ResearchRun>> {
  if (BRAND_CONFIG.isDemoMode) {
    const existing = DEMO_RUNS.find((r) => r.id === runId);
    if (existing) {
      return { ok: true, data: existing, isDemo: true };
    }
    return {
      ok: false,
      statusCode: 404,
      error: "Demo research run not found on server; check local demo session.",
      isDemo: true,
    };
  }

  return backendFetch<ResearchRun>(`/research/runs/${encodeURIComponent(runId)}`);
}

export async function getResearchStatus(
  runId: string
): Promise<ApiResponse<Pick<ResearchRun, "id" | "status" | "stages" | "errorMessage" | "updatedAt">>> {
  if (BRAND_CONFIG.isDemoMode) {
    const existing = DEMO_RUNS.find((r) => r.id === runId);
    if (existing) {
      return {
        ok: true,
        isDemo: true,
        data: {
          id: existing.id,
          status: existing.status,
          updatedAt: existing.updatedAt,
        },
      };
    }
    return {
      ok: false,
      statusCode: 404,
      error: "Run status not found.",
      isDemo: true,
    };
  }

  return backendFetch(`/research/runs/${encodeURIComponent(runId)}/status`);
}

export async function getResearchResults(
  runId: string
): Promise<ApiResponse<ResearchDeliverables>> {
  if (BRAND_CONFIG.isDemoMode) {
    return {
      ok: true,
      data: getDemoDeliverables(runId),
      isDemo: true,
    };
  }

  return backendFetch<ResearchDeliverables>(
    `/research/runs/${encodeURIComponent(runId)}/results`
  );
}
