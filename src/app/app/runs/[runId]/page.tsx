"use client";

import { useEffect, useState } from "react";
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
import { getDemoDeliverables } from "@/lib/api/mock-data";
import type { ResearchDeliverables } from "@/types/research";

export default function ResearchRunPage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;

  const { getRun, updateDemoRun, hydrated } = useDemoRuns();
  const run = getRun(runId);

  const [viewMode, setViewMode] = useState<"execution" | "results">("results");
  const [deliverables, setDeliverables] = useState<ResearchDeliverables | null>(
    null
  );

  // Sync default viewMode based on run status
  useEffect(() => {
    if (!run) return;
    if (run.status === "completed") {
      setDeliverables(getDemoDeliverables(run.id));
    } else {
      setViewMode("execution");
    }
  }, [run]);

  // Simulate progressive stage execution in demo mode after simulated payment confirmation
  useEffect(() => {
    if (!run || !run.isDemo) return;
    if (
      run.status !== "payment_confirmed" &&
      run.status !== "queued" &&
      run.status !== "running" &&
      run.status !== "generating_results"
    ) {
      return;
    }

    const timer = setTimeout(() => {
      if (run.status === "payment_confirmed") {
        updateDemoRun(run.id, { status: "queued", currentStageIndex: 0 });
      } else if (run.status === "queued") {
        updateDemoRun(run.id, { status: "running", currentStageIndex: 1 });
      } else if (run.status === "running") {
        const current = run.currentStageIndex ?? 1;
        if (current < 4) {
          updateDemoRun(run.id, { currentStageIndex: current + 1 });
        } else {
          updateDemoRun(run.id, {
            status: "generating_results",
            currentStageIndex: 5,
          });
        }
      } else if (run.status === "generating_results") {
        const demoData = getDemoDeliverables(run.id);
        setDeliverables(demoData);
        updateDemoRun(run.id, {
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
  }, [run, updateDemoRun]);

  if (!hydrated) {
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
            We couldn&apos;t locate a research run with ID{" "}
            <code className="font-mono">{runId}</code>. It may have expired or
            not been created in this session.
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
            setDeliverables(getDemoDeliverables(run.id));
            setViewMode("results");
          }}
          onRetryDemo={run.isDemo ? handleRetryDemo : undefined}
        />
      )}
    </div>
  );
}
