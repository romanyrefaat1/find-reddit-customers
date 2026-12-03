"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, AlertCircle, Lock } from "lucide-react";
import { toast } from "sonner";
import { DemoCheckoutPanel } from "@/components/checkout/demo-checkout-panel";
import { useDemoRuns } from "@/components/providers/demo-runs-provider";
import { ExecutionView } from "@/components/research/execution-view";
import { ResultsWorkspace } from "@/components/results/results-workspace";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { BRAND_CONFIG } from "@/config/brand";
import { getDemoDeliverables } from "@/lib/api/mock-data";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import type {
  ExecutionStage,
  PricingTier,
  ResearchDeliverables,
  ResearchRun,
  RunStatus,
} from "@/types/research";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = Record<string, any>;

// Client components can only read NEXT_PUBLIC_* vars. Set BOTH in Vercel:
//   BETA_LOCK_ENABLED=true              (server: API routes)
//   NEXT_PUBLIC_BETA_LOCK_ENABLED=true  (client: this page)
const BETA_LOCKED = process.env.NEXT_PUBLIC_BETA_LOCK_ENABLED === "true";

// Supabase row (public.research_runs) -> ResearchRun
// NOTE: adjust column names here if your table differs.
function rowToRun(row: Row): ResearchRun {
  return {
    id: row.id,
    websiteUrl: row.website_url,
    targetAudience: row.target_audience ?? "",
    pricingTier: (row.pricing_tier ?? "private") as PricingTier,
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
  } as unknown as ResearchRun;
}

// Supabase row -> deliverables (results.csv / results.md / log.md live in the row)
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

export default function ResearchRunPage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;

  const { getRun, updateDemoRun, hydrated } = useDemoRuns();
  const demoRun = getRun(runId);

  const [liveRun, setLiveRun] = useState<ResearchRun | null>(null);
  const [liveLoading, setLiveLoading] = useState(!BRAND_CONFIG.isDemoMode);
  const [liveError, setLiveError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<"execution" | "results">("execution");
  const [deliverables, setDeliverables] = useState<ResearchDeliverables | null>(
    null
  );

  const run = BRAND_CONFIG.isDemoMode ? demoRun : liveRun;

  // Live mode: read the run straight from Supabase (no backend / no /api/research).
  // Poll + Realtime subscription; stops polling once completed or failed.
  useEffect(() => {
    if (BRAND_CONFIG.isDemoMode) return;

    const supabase = createSupabaseBrowserClient();
    if (!supabase) {
      setLiveError(
        "Supabase is not configured. Check NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY."
      );
      setLiveLoading(false);
      return;
    }

    let active = true;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const stopPolling = () => {
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const applyRow = (row: Row) => {
      const next = rowToRun(row);
      setLiveRun(next);
      setLiveError(null);
      setDeliverables(rowToDeliverables(runId, row));

      if (next.status === "completed") {
        setViewMode("results");
        stopPolling();
      } else if (next.status === "failed") {
        stopPolling();
      }
    };

    const fetchRun = async () => {
      const { data, error } = await supabase
        .from("research_runs")
        .select("*")
        .eq("id", runId)
        .maybeSingle();

      if (!active) return;

      if (error) {
        setLiveError(`Supabase error: ${error.message}`);
      } else if (!data) {
        setLiveError("Research run not found.");
      } else {
        applyRow(data as Row);
      }
      setLiveLoading(false);
    };

    fetchRun();
    pollTimer = setInterval(fetchRun, 2500);

    const channel = supabase
      .channel(`research-run-${runId}`)
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "research_runs",
          filter: `id=eq.${runId}`,
        },
        (payload) => {
          const row = payload.new as Row | undefined;
          if (row && Object.keys(row).length > 0) {
            applyRow(row);
          }
        }
      )
      .subscribe();

    return () => {
      active = false;
      stopPolling();
      supabase.removeChannel(channel);
    };
  }, [runId]);

  // Demo mode: sync default viewMode & deliverables
  useEffect(() => {
    if (!BRAND_CONFIG.isDemoMode || !demoRun) return;
    if (demoRun.status === "completed") {
      setDeliverables(getDemoDeliverables(demoRun.id));
      setViewMode("results");
    } else {
      setViewMode("execution");
    }
  }, [demoRun]);

  // Demo mode: simulate progressive stage execution
  useEffect(() => {
    if (!BRAND_CONFIG.isDemoMode || !demoRun || !demoRun.isDemo) return;
    if (
      demoRun.status !== "payment_confirmed" &&
      demoRun.status !== "queued" &&
      demoRun.status !== "running" &&
      demoRun.status !== "generating_results"
    ) {
      return;
    }

    const timer = setTimeout(() => {
      if (demoRun.status === "payment_confirmed") {
        updateDemoRun(demoRun.id, { status: "queued", currentStageIndex: 0 });
      } else if (demoRun.status === "queued") {
        updateDemoRun(demoRun.id, { status: "running", currentStageIndex: 1 });
      } else if (demoRun.status === "running") {
        const current = demoRun.currentStageIndex ?? 1;
        if (current < 4) {
          updateDemoRun(demoRun.id, { currentStageIndex: current + 1 });
        } else {
          updateDemoRun(demoRun.id, {
            status: "generating_results",
            currentStageIndex: 5,
          });
        }
      } else if (demoRun.status === "generating_results") {
        const demoData = getDemoDeliverables(demoRun.id);
        setDeliverables(demoData);
        updateDemoRun(demoRun.id, {
          status: "completed",
          currentStageIndex: 6,
          completedAt: new Date().toISOString(),
          prospectsCount: 11,
          aTierCount: 3,
          averageScore: 7.07,
        });
        toast.success("Demo research run completed");
      }
    }, 950);

    return () => clearTimeout(timer);
  }, [demoRun, updateDemoRun]);

  const isLoading = BRAND_CONFIG.isDemoMode ? !hydrated : liveLoading;

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-44" />
        <Skeleton className="h-32 w-full rounded-lg" />
        <Skeleton className="h-64 w-full rounded-lg" />
      </div>
    );
  }

  if (!run) {
    return (
      <div className="mx-auto max-w-xl space-y-4 py-8">
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Research run not found</AlertTitle>
          <AlertDescription>
            {liveError || (
              <>
                We couldn&apos;t locate a research run with ID{" "}
                <code className="font-mono">{runId}</code>. It may have expired
                or not been created in this session.
              </>
            )}
          </AlertDescription>
        </Alert>
        <div className="flex gap-3">
          <Button variant="outline" asChild>
            <Link href="/app">Back to dashboard</Link>
          </Button>
          {BETA_LOCKED && !BRAND_CONFIG.isDemoMode ? (
            <Button disabled>
              <Lock className="h-4 w-4" />
              New runs locked (beta)
            </Button>
          ) : (
            <Button asChild>
              <Link href="/app/new">Start a new run</Link>
            </Button>
          )}
        </div>
      </div>
    );
  }

  const handleConfirmDemoPayment = () => {
    updateDemoRun(run.id, {
      status: "payment_confirmed",
      currentStageIndex: 0,
      errorMessage: undefined,
    });
    setViewMode("execution");
  };

  const handleFailDemoPayment = () => {
    updateDemoRun(run.id, {
      status: "failed",
      errorMessage:
        "Simulated payment failure in demo mode. No charge was attempted.",
    });
    setViewMode("execution");
  };

  const handleRetryDemo = () => {
    updateDemoRun(run.id, {
      status: "waiting_for_payment",
      currentStageIndex: 0,
      errorMessage: undefined,
    });
  };

  const showResults =
    run.status === "completed" && viewMode === "results" && deliverables;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="ghost" size="sm" asChild className="-ml-2">
          <Link href="/app">
            <ArrowLeft className="h-4 w-4" />
            Back to dashboard
          </Link>
        </Button>

        {run.status === "completed" && (
          <div className="inline-flex rounded-md border border-border bg-surface-subtle p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("results")}
              className={`rounded px-3 py-1 text-xs font-medium transition-colors ${
                viewMode === "results"
                  ? "bg-surface text-foreground shadow-subtle"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Results workspace
            </button>
            <button
              type="button"
              onClick={() => setViewMode("execution")}
              className={`rounded px-3 py-1 text-xs font-medium transition-colors ${
                viewMode === "execution"
                  ? "bg-surface text-foreground shadow-subtle"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Execution progress
            </button>
          </div>
        )}
      </div>

      {BETA_LOCKED &&
        !run.isDemo &&
        run.status !== "completed" &&
        run.status !== "failed" && (
          <Alert>
            <Lock className="h-4 w-4" />
            <AlertTitle>Private beta: processing is locked</AlertTitle>
            <AlertDescription>
              Runs are not processed automatically during the beta. This page
              updates live and will switch to your results as soon as this run
              is marked completed.
            </AlertDescription>
          </Alert>
        )}

      {run.status === "waiting_for_payment" && run.isDemo && (
        <DemoCheckoutPanel
          runId={run.id}
          websiteUrl={run.websiteUrl}
          pricingTier={run.pricingTier}
          onConfirmDemoPayment={handleConfirmDemoPayment}
          onFailDemoPayment={handleFailDemoPayment}
        />
      )}

      {showResults ? (
        <ResultsWorkspace run={run} deliverables={deliverables} />
      ) : (
        <ExecutionView
          run={run}
          logMd={deliverables?.logMd ?? null}
          onViewResults={() => {
            if (run.isDemo) {
              setDeliverables(getDemoDeliverables(run.id));
            }
            // Live mode: deliverables are already loaded from the Supabase row.
            setViewMode("results");
          }}
          onRetryDemo={run.isDemo ? handleRetryDemo : undefined}
        />
      )}
    </div>
  );
}