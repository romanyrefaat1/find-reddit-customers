export type PricingTier = "private" | "showcase";

export type RunStatus =
  | "waiting_for_payment"
  | "payment_confirmed"
  | "queued"
  | "running"
  | "generating_results"
  | "completed"
  | "failed";

export interface ExecutionStage {
  id: string;
  label: string;
  description: string;
  status: "pending" | "active" | "completed" | "failed";
}

export interface ResearchRun {
  id: string;
  websiteUrl: string;
  targetAudience: string;
  pricingTier: PricingTier;
  showcaseConsentGranted: boolean;
  status: RunStatus;
  createdAt: string;
  updatedAt: string;
  completedAt?: string;
  prospectsCount?: number;
  aTierCount?: number;
  averageScore?: number;
  errorMessage?: string;
  isDemo: boolean;
  currentStageIndex?: number;
  stages?: ExecutionStage[];
}

export interface CreateResearchInput {
  websiteUrl: string;
  targetAudience: string;
  pricingTier: PricingTier;
  showcaseConsentGranted: boolean;
  notes?: string;
}

export interface ResearchDeliverables {
  runId: string;
  resultsCsv: string | null;
  resultsMd: string | null;
  logMd: string | null;
  isDemo: boolean;
  missingFiles: Array<"results.csv" | "results.md" | "log.md">;
}
