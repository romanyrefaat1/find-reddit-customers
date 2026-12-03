"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Circle,
  Code2,
  FileSpreadsheet,
  FileText,
  Globe,
  Loader2,
  RefreshCw,
  Terminal,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { DEFAULT_EXECUTION_STAGES } from "@/lib/api/research";
import { cn } from "@/lib/utils";
import type { ResearchRun, RunStatus } from "@/types/research";

interface ExecutionViewProps {
  run: ResearchRun;
  logMd: string | null;
  onViewResults: () => void;
  onRetryDemo?: () => void;
}

function getStatusLabel(status: RunStatus): string {
  switch (status) {
    case "waiting_for_payment":
      return "Waiting for payment";
    case "payment_confirmed":
      return "Payment confirmed";
    case "queued":
      return "Queued";
    case "running":
      return "Running";
    case "generating_results":
      return "Generating results";
    case "completed":
      return "Completed";
    case "failed":
      return "Failed";
  }
}

function getStatusBadgeVariant(status: RunStatus) {
  switch (status) {
    case "completed":
      return "default" as const;
    case "running":
    case "generating_results":
      return "warning" as const;
    case "failed":
      return "destructive" as const;
    default:
      return "secondary" as const;
  }
}

export function ExecutionView({
  run,
  logMd,
  onViewResults,
  onRetryDemo,
}: ExecutionViewProps) {
  const [showRawLog, setShowRawLog] = useState(false);

  const stageIndex = run.currentStageIndex ?? 0;
  const stages =
    run.stages ??
    DEFAULT_EXECUTION_STAGES.map((stage, idx) => {
      if (run.status === "completed") {
        return { ...stage, status: "completed" as const };
      }
      if (run.status === "failed") {
        if (idx < stageIndex) return { ...stage, status: "completed" as const };
        if (idx === stageIndex) return { ...stage, status: "failed" as const };
        return { ...stage, status: "pending" as const };
      }
      if (
        run.status === "waiting_for_payment" ||
        run.status === "payment_confirmed" ||
        run.status === "queued"
      ) {
        return { ...stage, status: "pending" as const };
      }
      if (idx < stageIndex) return { ...stage, status: "completed" as const };
      if (idx === stageIndex) return { ...stage, status: "active" as const };
      return { ...stage, status: "pending" as const };
    });

  const isWorking =
    run.status === "payment_confirmed" ||
    run.status === "queued" ||
    run.status === "running" ||
    run.status === "generating_results";

  const completedCount = stages.filter((s) => s.status === "completed").length;
  const progressPct =
    run.status === "completed"
      ? 100
      : Math.round((completedCount / stages.length) * 100);

  return (
    <div className="space-y-6">
      {/* Top context bar */}
      <Card>
        <CardContent className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4 sm:p-6">
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">
              Research website
            </p>
            <p className="flex items-center gap-1.5 text-sm font-semibold text-foreground truncate">
              <Globe className="h-3.5 w-3.5 shrink-0 text-primary" />
              {run.websiteUrl}
            </p>
          </div>
          <div className="space-y-1 sm:col-span-2 lg:col-span-1">
            <p className="text-xs font-medium text-muted-foreground">
              Target audience
            </p>
            <p className="text-sm text-foreground line-clamp-2">
              {run.targetAudience}
            </p>
          </div>
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">
              Current status
            </p>
            <div className="flex items-center gap-2">
              <Badge variant={getStatusBadgeVariant(run.status)}>
                {getStatusLabel(run.status)}
              </Badge>
              {run.isDemo && (
                <Badge variant="outline" className="text-[11px]">
                  Demo
                </Badge>
              )}
            </div>
          </div>
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">
              Research ID
            </p>
            <p className="font-mono text-xs text-foreground">{run.id}</p>
          </div>
        </CardContent>
      </Card>

      {/* Completion banner */}
      {run.status === "completed" && (
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
        >
          <Card className="border-primary/30 bg-primary-soft/40">
            <CardContent className="flex flex-col justify-between gap-5 p-6 sm:flex-row sm:items-center">
              <div className="space-y-2">
                <div className="inline-flex items-center gap-2 text-sm font-semibold text-primary">
                  <CheckCircle2 className="h-4 w-4" />
                  Your research is ready.
                </div>
                <p className="text-sm text-foreground">
                  All three deliverables have been prepared for review:
                </p>
                <div className="flex flex-wrap items-center gap-3 pt-0.5 font-mono text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1 text-foreground">
                    <FileSpreadsheet className="h-3.5 w-3.5 text-primary" />
                    results.csv
                  </span>
                  <span className="inline-flex items-center gap-1 text-foreground">
                    <FileText className="h-3.5 w-3.5 text-primary" />
                    results.md
                  </span>
                  <span className="inline-flex items-center gap-1 text-foreground">
                    <Terminal className="h-3.5 w-3.5 text-primary" />
                    log.md
                  </span>
                </div>
              </div>
              <Button size="lg" onClick={onViewResults} className="shrink-0">
                View my results
                <ArrowRight className="h-4 w-4" />
              </Button>
            </CardContent>
          </Card>
        </motion.div>
      )}

      {/* Failed banner */}
      {run.status === "failed" && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Research run could not be completed</AlertTitle>
          <AlertDescription className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <span>
              {run.errorMessage ||
                "An error occurred during payment verification or agent execution."}
            </span>
            {onRetryDemo && (
              <Button
                variant="outline"
                size="sm"
                onClick={onRetryDemo}
                className="shrink-0 bg-surface text-foreground"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Reset demo run
              </Button>
            )}
          </AlertDescription>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Progress stages */}
        <Card className="lg:col-span-5">
          <CardHeader className="border-b border-border pb-4">
            <div className="flex items-center justify-between">
              <CardTitle>Research progress</CardTitle>
              <span className="font-mono text-xs text-muted-foreground">
                {progressPct}%
              </span>
            </div>
            <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
              <motion.div
                className="h-full rounded-full bg-primary"
                initial={{ width: 0 }}
                animate={{ width: `${progressPct}%` }}
                transition={{ duration: 0.3, ease: "easeOut" }}
              />
            </div>
          </CardHeader>
          <CardContent className="pt-5">
            {run.status === "waiting_for_payment" && (
              <p className="mb-4 text-xs text-muted-foreground">
                Waiting for payment confirmation before starting the research
                agent.
              </p>
            )}
            <ol className="space-y-4">
              {stages.map((stage) => (
                <li key={stage.id} className="flex items-start gap-3">
                  <div className="mt-0.5 shrink-0">
                    {stage.status === "completed" ? (
                      <CheckCircle2 className="h-4 w-4 text-primary" />
                    ) : stage.status === "active" ? (
                      <Loader2 className="h-4 w-4 animate-spin text-primary" />
                    ) : stage.status === "failed" ? (
                      <AlertCircle className="h-4 w-4 text-destructive" />
                    ) : (
                      <Circle className="h-4 w-4 text-muted-foreground/45" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <p
                      className={cn(
                        "text-sm font-medium leading-snug",
                        stage.status === "pending"
                          ? "text-muted-foreground"
                          : "text-foreground"
                      )}
                    >
                      {stage.label}
                    </p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {stage.description}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>

        {/* Activity log (log.md) */}
        <Card className="lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border pb-4">
            <div>
              <CardTitle>Activity log</CardTitle>
              <p className="mt-0.5 text-xs text-muted-foreground">
                {isWorking
                  ? "Recording agent milestones from log.md..."
                  : "Execution timeline from log.md"}
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowRawLog((v) => !v)}
            >
              <Code2 className="h-3.5 w-3.5" />
              {showRawLog ? "Readable view" : "Raw Markdown"}
            </Button>
          </CardHeader>
          <CardContent className="pt-5">
            {!logMd ? (
              <div className="rounded-md border border-dashed border-border bg-background p-6 text-center text-sm text-muted-foreground">
                {run.status === "waiting_for_payment"
                  ? "No execution log yet. The agent will write log.md once payment is confirmed."
                  : "Waiting for execution log entries from the backend..."}
              </div>
            ) : showRawLog ? (
              <pre className="max-h-[420px] overflow-auto rounded-md border border-border bg-background p-4 font-mono text-xs leading-relaxed text-foreground whitespace-pre-wrap">
                {logMd}
              </pre>
            ) : (
              <div className="prose prose-sm max-h-[420px] overflow-auto pr-2 text-sm text-foreground prose-headings:text-sm prose-headings:font-semibold prose-headings:text-foreground prose-p:text-muted-foreground prose-li:text-muted-foreground prose-code:rounded prose-code:bg-surface-subtle prose-code:px-1 prose-code:py-0.5 prose-code:font-mono prose-code:text-xs">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  rehypePlugins={[rehypeSanitize]}
                >
                  {logMd}
                </ReactMarkdown>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
