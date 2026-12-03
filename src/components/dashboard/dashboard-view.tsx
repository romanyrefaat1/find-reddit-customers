"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  Calendar,
  ExternalLink,
  FolderSearch,
  Globe,
  Info,
  Plus,
  Users,
} from "lucide-react";
import { useDemoRuns } from "@/components/providers/demo-runs-provider";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { BRAND_CONFIG } from "@/config/brand";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import { formatShortDate } from "@/lib/utils";
import type { ResearchRun, RunStatus } from "@/types/research";

function getStatusBadge(status: RunStatus) {
  switch (status) {
    case "completed":
      return <Badge variant="default">Completed</Badge>;
    case "running":
    case "generating_results":
      return <Badge variant="warning">Running</Badge>;
    case "payment_confirmed":
    case "queued":
      return <Badge variant="secondary">Queued</Badge>;
    case "waiting_for_payment":
      return <Badge variant="outline">Awaiting payment</Badge>;
    case "failed":
      return <Badge variant="destructive">Failed</Badge>;
  }
}

export function DashboardView() {
  const { runs: demoRuns, hydrated } = useDemoRuns();
  const [liveRuns, setLiveRuns] = useState<ResearchRun[]>([]);
  const [liveLoading, setLiveLoading] = useState(!BRAND_CONFIG.isDemoMode);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [showEmptyPreview, setShowEmptyPreview] = useState(false);

  useEffect(() => {
    if (BRAND_CONFIG.isDemoMode) return;

    let active = true;
    const loadRuns = async () => {
      try {
        const res = await fetch("/api/research", { cache: "no-store" });
        const payload = (await res.json()) as {
          ok: boolean;
          data?: ResearchRun[];
          error?: string;
        };
        if (!active) return;
        if (res.ok && payload.ok && Array.isArray(payload.data)) {
          setLiveRuns(payload.data);
          setLiveError(null);
        } else {
          setLiveError(payload.error || "Unable to load research runs.");
        }
      } catch {
        if (active) {
          setLiveError("Unable to reach the research backend.");
        }
      } finally {
        if (active) setLiveLoading(false);
      }
    };

    loadRuns();

    const supabase = createSupabaseBrowserClient();
    const channel = supabase
      ? supabase
          .channel("dashboard-research-runs")
          .on(
            "postgres_changes",
            { event: "*", schema: "public", table: "research_runs" },
            () => {
              loadRuns();
            }
          )
          .subscribe()
      : null;

    return () => {
      active = false;
      if (supabase && channel) {
        supabase.removeChannel(channel);
      }
    };
  }, []);

  const isLoading = BRAND_CONFIG.isDemoMode ? !hydrated : liveLoading;
  const activeRuns = BRAND_CONFIG.isDemoMode ? demoRuns : liveRuns;
  const displayedRuns = showEmptyPreview ? [] : activeRuns;

  return (
    <div className="space-y-8">
      {/* Welcome hero card */}
      <section className="rounded-lg border border-border bg-surface p-6 shadow-card sm:p-8">
        <div className="flex flex-col justify-between gap-6 md:flex-row md:items-center">
          <div className="max-w-2xl space-y-2">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              What would you like to research?
            </h1>
            <p className="text-base text-muted-foreground">
              Tell us what you sell and who you&apos;re looking for. We&apos;ll
              find relevant conversations.
            </p>
          </div>
          <div className="shrink-0">
            <Button size="lg" asChild>
              <Link href="/app/new">
                <Plus className="h-4 w-4" />
                Start a new research run
              </Link>
            </Button>
          </div>
        </div>
      </section>

      {BRAND_CONFIG.isDemoMode && (
        <Alert variant="info">
          <Info className="h-4 w-4" />
          <AlertTitle>Demo environment active</AlertTitle>
          <AlertDescription className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <span>
              Because backend persistence is not connected yet, the runs below
              use illustrative synthetic demo data. They are not saved database
              records.
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowEmptyPreview((v) => !v)}
              className="shrink-0"
            >
              {showEmptyPreview ? "Show demo runs" : "Preview empty state"}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {!BRAND_CONFIG.isDemoMode && liveError && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Backend connection issue</AlertTitle>
          <AlertDescription>{liveError}</AlertDescription>
        </Alert>
      )}

      {/* Recent research list */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold tracking-tight text-foreground">
              Recent research
            </h2>
            <p className="text-sm text-muted-foreground">
              Open a completed run to inspect prospects, the Markdown report,
              and execution logs.
            </p>
          </div>
        </div>

        {isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-28 w-full rounded-lg" />
            <Skeleton className="h-28 w-full rounded-lg" />
          </div>
        ) : displayedRuns.length === 0 ? (
          <Card className="border-dashed bg-surface">
            <CardContent className="flex flex-col items-center justify-center py-14 text-center">
              <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-border bg-surface-subtle text-muted-foreground">
                <FolderSearch className="h-5 w-5" />
              </div>
              <h3 className="mt-4 text-base font-semibold text-foreground">
                No research runs yet.
              </h3>
              <p className="mt-1 max-w-sm text-sm text-muted-foreground">
                Your first customer discovery report is one research run away.
              </p>
              <Button className="mt-6" asChild>
                <Link href="/app/new">
                  Start your first run
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-4">
            {displayedRuns.map((run) => (
              <Card
                key={run.id}
                className="transition-colors hover:border-[#D3D9D5]"
              >
                <CardContent className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center sm:p-6">
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
                        <Globe className="h-3.5 w-3.5 text-primary" />
                        {run.websiteUrl}
                      </span>
                      {getStatusBadge(run.status)}
                      {run.isDemo && (
                        <Badge variant="outline" className="text-[11px]">
                          Demo run
                        </Badge>
                      )}
                    </div>

                    <p className="text-sm leading-relaxed text-muted-foreground line-clamp-2">
                      {run.targetAudience}
                    </p>

                    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 pt-1 text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        <Calendar className="h-3.5 w-3.5" />
                        {formatShortDate(run.createdAt)}
                      </span>
                      {typeof run.prospectsCount === "number" && (
                        <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                          <Users className="h-3.5 w-3.5 text-primary" />
                          {run.prospectsCount} prospects found
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Button variant="outline" asChild>
                      <Link href={`/app/runs/${run.id}`}>
                        {run.status === "completed"
                          ? "Open results"
                          : "View run"}
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
