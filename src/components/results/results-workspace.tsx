"use client";

import { useMemo } from "react";
import {
  Activity,
  Calendar,
  FileSpreadsheet,
  FileText,
  Globe,
  Info,
  Terminal,
} from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { parseProspectsCsv } from "@/lib/csv/parse-prospects";
import { formatShortDate } from "@/lib/utils";
import type { ResearchDeliverables, ResearchRun } from "@/types/research";
import { DownloadMenu, triggerTextDownload } from "./download-menu";
import { ExecutionLog } from "./execution-log";
import { ProspectsTable } from "./prospects-table";
import { ResearchReport } from "./research-report";

interface ResultsWorkspaceProps {
  run: ResearchRun;
  deliverables: ResearchDeliverables;
}

export function ResultsWorkspace({
  run,
  deliverables,
}: ResultsWorkspaceProps) {
  const parsedCsv = useMemo(
    () => parseProspectsCsv(deliverables.resultsCsv),
    [deliverables.resultsCsv]
  );

  // Compute summary metrics strictly from parsed CSV
  const summary = useMemo(() => {
    const rows = parsedCsv.prospects;
    const total = rows.length;
    const uniqueAuthors = new Set(
      rows
        .map((r) => r.author.trim().toLowerCase())
        .filter((a) => a && a !== "unknown author")
    ).size;
    const aTier = rows.filter((r) => r.tier === "A").length;
    const scores = rows
      .map((r) => r.score)
      .filter((s): s is number => s !== null);
    const avgScore =
      scores.length > 0
        ? scores.reduce((sum, s) => sum + s, 0) / scores.length
        : null;
    const recent = rows.filter(
      (r) => r.ageDays !== null && r.ageDays <= 14
    ).length;

    return { total, uniqueAuthors, aTier, avgScore, recent };
  }, [parsedCsv.prospects]);

  return (
    <div className="space-y-6">
      {run.isDemo && (
        <Alert variant="info">
          <Info className="h-4 w-4" />
          <AlertDescription className="text-xs sm:text-sm">
            Viewing an illustrative demonstration workspace. All Reddit
            discussions, usernames, and scores shown here are synthetic demo
            records.
          </AlertDescription>
        </Alert>
      )}

      {/* Results header */}
      <Card>
        <CardContent className="flex flex-col justify-between gap-5 p-5 sm:p-6 lg:flex-row lg:items-start">
          <div className="min-w-0 flex-1 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-base font-semibold text-foreground">
                <Globe className="h-4 w-4 text-primary" />
                {run.websiteUrl}
              </span>
              <Badge variant="default">Completed</Badge>
              {run.isDemo && <Badge variant="outline">Demo</Badge>}
            </div>

            <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
              {run.targetAudience}
            </p>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 pt-1 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" />
                Researched {formatShortDate(run.completedAt || run.createdAt)}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Activity className="h-3.5 w-3.5 text-primary" />
                {summary.total} qualified discussions
                {summary.uniqueAuthors > 0
                  ? ` (${summary.uniqueAuthors} unique prospects)`
                  : ""}
              </span>
            </div>
          </div>

          <div className="shrink-0">
            <DownloadMenu deliverables={deliverables} />
          </div>
        </CardContent>
      </Card>

      {/* Concise summary strip */}
      {deliverables.resultsCsv && summary.total > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-border bg-surface p-4">
            <p className="text-xs text-muted-foreground">Unique prospects</p>
            <p className="mt-1 font-mono text-xl font-semibold text-foreground">
              {summary.uniqueAuthors || summary.total}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-surface p-4">
            <p className="text-xs text-muted-foreground">Tier A matches</p>
            <p className="mt-1 font-mono text-xl font-semibold text-primary">
              {summary.aTier}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-surface p-4">
            <p className="text-xs text-muted-foreground">Average score</p>
            <p className="mt-1 font-mono text-xl font-semibold text-foreground">
              {summary.avgScore !== null
                ? `${summary.avgScore.toFixed(2)} / 10`
                : "—"}
            </p>
          </div>
          <div className="rounded-lg border border-border bg-surface p-4">
            <p className="text-xs text-muted-foreground">Recent (&le; 14d)</p>
            <p className="mt-1 font-mono text-xl font-semibold text-foreground">
              {summary.recent}
            </p>
          </div>
        </div>
      )}

      {/* Three-tab deliverables workspace */}
      <Tabs defaultValue="prospects" className="w-full">
        <TabsList className="w-full justify-start overflow-x-auto sm:w-auto">
          <TabsTrigger value="prospects">
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Prospects
            {summary.total > 0 && (
              <span className="ml-1 rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                {summary.total}
              </span>
            )}
          </TabsTrigger>
          <TabsTrigger value="report">
            <FileText className="h-3.5 w-3.5" />
            Research report
          </TabsTrigger>
          <TabsTrigger value="log">
            <Terminal className="h-3.5 w-3.5" />
            Execution log
          </TabsTrigger>
        </TabsList>

        <TabsContent value="prospects">
          <ProspectsTable
            parsedCsv={parsedCsv}
            isMissingFile={!deliverables.resultsCsv}
          />
        </TabsContent>

        <TabsContent value="report">
          <ResearchReport
            markdown={deliverables.resultsMd}
            runId={run.id}
            onDownloadMarkdown={() =>
              deliverables.resultsMd &&
              triggerTextDownload(
                "results.md",
                deliverables.resultsMd,
                "text/markdown;charset=utf-8"
              )
            }
          />
        </TabsContent>

        <TabsContent value="log">
          <ExecutionLog
            logMd={deliverables.logMd}
            onDownloadLog={() =>
              deliverables.logMd &&
              triggerTextDownload(
                "log.md",
                deliverables.logMd,
                "text/markdown;charset=utf-8"
              )
            }
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
