import fs from "node:fs/promises";
import path from "node:path";
import { createSupabaseServerReadClient } from "@/lib/supabase/server";
import type {
  ExecutionStage,
  ResearchDeliverables,
  ResearchRun,
  RunStatus,
} from "@/types/research";
import { getResearchResults, getResearchRun } from "./research";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = Record<string, any>;

const SAFE_RUN_ID_RE = /^[a-zA-Z0-9_-]+$/;

function rowToRun(row: Row): ResearchRun {
  return {
    id: row.id,
    websiteUrl: row.website_url,
    targetAudience: row.target_audience,
    pricingTier: row.pricing_tier,
    showcaseConsentGranted: Boolean(row.showcase_consent_granted),
    status: row.status as RunStatus,
    currentStageIndex: row.current_stage_index ?? 0,
    stages: Array.isArray(row.stages) ? (row.stages as ExecutionStage[]) : [],
    errorMessage: row.error_message ?? undefined,
    prospectsCount: row.prospects_count ?? 0,
    aTierCount: row.a_tier_count ?? 0,
    averageScore: row.average_score ?? 0,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    completedAt: row.completed_at ?? undefined,
    isDemo: false,
  };
}

function rowToDeliverables(runId: string, row: Row): ResearchDeliverables {
  const csv = typeof row.results_csv === "string" ? row.results_csv : null;
  const md = typeof row.results_md === "string" ? row.results_md : null;
  const log = typeof row.log_md === "string" ? row.log_md : null;
  const missing: Array<"results.csv" | "results.md" | "log.md"> = [];
  if (!csv) missing.push("results.csv");
  if (!md) missing.push("results.md");
  if (!log) missing.push("log.md");
  return {
    runId,
    resultsCsv: csv,
    resultsMd: md,
    logMd: log,
    isDemo: false,
    missingFiles: missing,
  };
}

async function readTextIfExists(filePath: string): Promise<string | null> {
  try {
    return await fs.readFile(filePath, "utf-8");
  } catch {
    return null;
  }
}

async function loadFromLocalDataStore(
  runId: string
): Promise<{ run: ResearchRun; deliverables: ResearchDeliverables } | null> {
  if (!SAFE_RUN_ID_RE.test(runId)) return null;

  const dataDir = path.join(process.cwd(), "backend", "data");
  const indexPath = path.join(dataDir, "runs_index.json");

  try {
    const raw = await fs.readFile(indexPath, "utf-8");
    const runs = JSON.parse(raw) as ResearchRun[];
    if (!Array.isArray(runs)) return null;

    const matched = runs.find((r) => r.id === runId);
    if (!matched) return null;

    const runDir = path.join(dataDir, runId);
    const [resultsCsv, resultsMd, logMd] = await Promise.all([
      readTextIfExists(path.join(runDir, "results.csv")),
      readTextIfExists(path.join(runDir, "results.md")),
      readTextIfExists(path.join(runDir, "log.md")),
    ]);

    const missing: Array<"results.csv" | "results.md" | "log.md"> = [];
    if (!resultsCsv) missing.push("results.csv");
    if (!resultsMd) missing.push("results.md");
    if (!logMd) missing.push("log.md");

    return {
      run: { ...matched, isDemo: Boolean(matched.isDemo) },
      deliverables: {
        runId,
        resultsCsv,
        resultsMd,
        logMd,
        isDemo: Boolean(matched.isDemo),
        missingFiles: missing,
      },
    };
  } catch {
    return null;
  }
}

export async function getServerResearchRunWithDeliverables(
  runId: string
): Promise<{ run: ResearchRun; deliverables: ResearchDeliverables } | null> {
  // 1. Try Supabase server-side (supports SUPABASE_URL, NEXT_PUBLIC_SUPABASE_URL, service role, or anon key)
  const supabase = createSupabaseServerReadClient();
  if (supabase) {
    try {
      const { data, error } = await supabase
        .from("research_runs")
        .select("*")
        .eq("id", runId)
        .maybeSingle();

      if (!error && data) {
        const row = data as Row;
        return {
          run: rowToRun(row),
          deliverables: rowToDeliverables(runId, row),
        };
      }
    } catch {
      // Fall through to backend/local store
    }
  }

  // 2. Try configured backend API (if BACKEND_API_URL is set)
  const backendRunRes = await getResearchRun(runId);
  if (backendRunRes.ok && backendRunRes.data) {
    const backendResultsRes = await getResearchResults(runId);
    const deliverables: ResearchDeliverables =
      backendResultsRes.ok && backendResultsRes.data
        ? backendResultsRes.data
        : {
            runId,
            resultsCsv: null,
            resultsMd: null,
            logMd: null,
            isDemo: Boolean(backendRunRes.data.isDemo),
            missingFiles: ["results.csv", "results.md", "log.md"],
          };
    return {
      run: backendRunRes.data,
      deliverables,
    };
  }

  // 3. Fall back to committed backend/data store on disk
  return loadFromLocalDataStore(runId);
}
