"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, AlertCircle } from "lucide-react";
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
  ResearchDeliverables,
  ResearchRun,
  RunStatus,
} from "@/types/research";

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

  const fetchLiveResults = useCallback(async () => {
    try {
      const res = await fetch(
        `/api/research?runId=${encodeURIComponent(runId)}&results=1`,
        { cache: "no-store" }
      );
      const payload = (await res.json()) as {
        ok: boolean;
        data?: ResearchDeliverables;
      };
      if (res.ok && payload.ok && payload.data) {
        setDeliverables(payload.data);
      }
    } catch {
      // Ignore transient polling errors for deliverables
    }
  }, [runId]);

  // Live backend fetch + polling + Supabase Realtime subscription
  useEffect(() => {
    if (BRAND_CONFIG.isDemoMode) return;

    let active = true;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const fetchRun = async () => {
      try {
        const res = await fetch(
          `/api/research?runId=${encodeURIComponent(runId)}`,
          { cache: "no-store" }
        );
        const payload = (await res.json()) as {
          ok: boolean;
          data?: ResearchRun;
          error?: string;
        };
        if (!active) return;
        if (res.ok && payload.ok && payload.data) {
          setLiveRun(payload.data);
          setLiveError(null);
          if (payload.data.status === "completed") {
            setViewMode("results");
            await fetchLiveResults();
            if (pollTimer) {
              clearInterval(pollTimer);
              pollTimer = null;
            }
          } else if (payload.data.status === "failed") {
            await fetchLiveResults();
            if (pollTimer) {
              clearInterval(pollTimer);
              pollTimer = null;
            }
          } else {
            // Fetch live log.md while running
            await fetchLiveResults();
          }
        } else {
          setLiveError(payload.error || "Research run not found.");
        }
      } catch {
        if (active) {
          setLiveError("Unable to reach the research backend.");
        }
      } finally {
        if (active) setLiveLoading(false);
      }
    };

    fetchRun();

    // Poll every 2.5s while run is active as a reliable fallback alongside Supabase Realtime
    pollTimer = setInterval(fetchRun, 2500);

    // Subscribe to Supabase Realtime updates on public.research_runs if configured
    const supabase = createSupabaseBrowserClient();
    const channel = supabase
      ? supabase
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
              const row = payload.new as Record<string, unknown> | undefined;
              if (!row) return;
              const nextStatus = row.status as RunStatus | undefined;
              setLiveRun((prev) => {
                if (!prev) return prev;
                return {
                  ...prev,
                  status: nextStatus ?? prev.status,
                  currentStageIndex:
                    typeof row.current_stage_index === "number"
                      ? row.current_stage_index
                      : prev.currentStageIndex,
                  stages: Array.isArray(row.stages)
                    ? (row.stages as ExecutionStage[])
                    : prev.stages,
                  errorMessage:
                    typeof row.error_message === "string"
                      ? row.error_message
                      : prev.errorMessage,
                  prospectsCount:
                    typeof row.prospects_count === "number"
                      ? row.prospects_count
                      : prev.prospectsCount,
                  aTierCount:
                    typeof row.a_tier_count === "number"
                      ? row.a_tier_count
                      : prev.aTierCount,
                  averageScore:
                    typeof row.average_score === "number"
                      ? row.average_score
                      : prev.averageScore,
                  updatedAt:
                    typeof row.updated_at === "string"
                      ? row.updated_at
                      : prev.updatedAt,
                  completedAt:
                    typeof row.completed_at === "string"
                      ? row.completed_at
                      : prev.completedAt,
                };
              });

              if (
                row.results_csv !== undefined ||
                row.results_md !== undefined ||
                row.log_md !== undefined
              ) {
                const csv =
                  typeof row.results_csv === "string" ? row.results_csv : null;
                const md =
                  typeof row.results_md === "string" ? row.results_md : null;
                const log =
                  typeof row.log_md === "string" ? row.log_md : null;
                const missing: Array<"results.csv" | "results.md" | "log.md"> =
                  [];
                if (!csv) missing.push("results.csv");
                if (!md) missing.push("results.md");
                if (!log) missing.push("log.md");
                setDeliverables({
                  runId,
                  resultsCsv: csv,
                  resultsMd: md,
                  logMd: log,
                  isDemo: false,
                  missingFiles: missing,
                });
              }

              if (nextStatus === "completed") {
                setViewMode("results");
                fetchLiveResults();
              }
            }
          )
          .subscribe()
      : null;

    return () => {
      active = false;
      if (pollTimer) clearInterval(pollTimer);
      if (supabase && channel) {
        supabase.removeChannel(channel);
      }
    };
  }, [runId, fetchLiveResults]);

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
          <Button asChild>
            <Link href="/app/new">Start a new run</Link>
          </Button>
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
            } else {
              fetchLiveResults();
            }
            setViewMode("results");
          }}
          onRetryDemo={run.isDemo ? handleRetryDemo : undefined}
        />
      )}
    </div>
  );
}
