"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  Code2,
  Copy,
  Download,
  Info,
  Terminal,
} from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

interface ExecutionLogProps {
  logMd: string | null;
  onDownloadLog: () => void;
}

interface ParsedLogLine {
  type: "heading" | "error" | "warn" | "info" | "text";
  content: string;
}

function parseLogLines(raw: string): ParsedLogLine[] {
  return raw.split("\n").map((line) => {
    const trimmed = line.trim();
    if (trimmed.startsWith("#")) {
      return {
        type: "heading",
        content: trimmed.replace(/^#+\s*/, ""),
      };
    }
    if (/\b(ERROR|FAIL|FAILED|EXCEPTION)\b/i.test(trimmed)) {
      return { type: "error", content: trimmed.replace(/^-\s*/, "") };
    }
    if (/\b(WARN|WARNING)\b/i.test(trimmed)) {
      return { type: "warn", content: trimmed.replace(/^-\s*/, "") };
    }
    if (/\bINFO\b/i.test(trimmed)) {
      return { type: "info", content: trimmed.replace(/^-\s*/, "") };
    }
    return { type: "text", content: trimmed.replace(/^-\s*/, "") };
  });
}

export function ExecutionLog({ logMd, onDownloadLog }: ExecutionLogProps) {
  const [mode, setMode] = useState<"readable" | "raw">("readable");
  const [copied, setCopied] = useState(false);

  const parsedLines = useMemo(
    () => (logMd ? parseLogLines(logMd) : []),
    [logMd]
  );

  if (!logMd || !logMd.trim()) {
    return (
      <Alert variant="warning">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>Execution log (log.md) is unavailable</AlertTitle>
        <AlertDescription>
          No execution log was returned for this research run.
        </AlertDescription>
      </Alert>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(logMd);
      setCopied(true);
      toast.success("Execution log copied to clipboard");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Unable to copy log");
    }
  };

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5">
        <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
          <Terminal className="h-4 w-4 text-primary" />
          <span>log.md</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-border bg-surface-subtle p-0.5">
            <button
              type="button"
              onClick={() => setMode("readable")}
              className={cn(
                "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                mode === "readable"
                  ? "bg-surface text-foreground shadow-subtle"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              Readable view
            </button>
            <button
              type="button"
              onClick={() => setMode("raw")}
              className={cn(
                "inline-flex items-center gap-1 rounded px-2.5 py-1 text-xs font-medium transition-colors",
                mode === "raw"
                  ? "bg-surface text-foreground shadow-subtle"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Code2 className="h-3 w-3" />
              Raw Markdown
            </button>
          </div>

          <Button variant="outline" size="sm" onClick={handleCopy}>
            {copied ? (
              <Check className="h-3.5 w-3.5 text-primary" />
            ) : (
              <Copy className="h-3.5 w-3.5" />
            )}
            {copied ? "Copied" : "Copy log"}
          </Button>

          <Button variant="outline" size="sm" onClick={onDownloadLog}>
            <Download className="h-3.5 w-3.5" />
            Download log
          </Button>
        </div>
      </div>

      <CardContent className="p-5">
        {mode === "raw" ? (
          <pre className="max-h-[540px] overflow-auto rounded-md border border-border bg-background p-4 font-mono text-xs leading-relaxed text-foreground whitespace-pre-wrap">
            {logMd}
          </pre>
        ) : (
          <div className="max-h-[540px] space-y-2 overflow-auto pr-1">
            {parsedLines.map((line, i) => {
              if (!line.content) return null;

              if (line.type === "heading") {
                return (
                  <h3
                    key={i}
                    className="pt-3 pb-1 text-sm font-semibold text-foreground first:pt-0"
                  >
                    {line.content}
                  </h3>
                );
              }

              if (line.type === "error") {
                return (
                  <div
                    key={i}
                    className="flex items-start gap-2.5 rounded-md border border-red-200 bg-destructive-soft px-3 py-2 text-xs text-destructive"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span className="font-mono leading-relaxed">
                      {line.content}
                    </span>
                  </div>
                );
              }

              if (line.type === "warn") {
                return (
                  <div
                    key={i}
                    className="flex items-start gap-2.5 rounded-md border border-amber-200 bg-warning-soft px-3 py-2 text-xs text-warning-foreground"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
                    <span className="font-mono leading-relaxed">
                      {line.content}
                    </span>
                  </div>
                );
              }

              if (line.type === "info") {
                return (
                  <div
                    key={i}
                    className="flex items-start gap-2.5 rounded-md border border-border bg-background px-3 py-2 text-xs text-foreground"
                  >
                    <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                    <span className="font-mono leading-relaxed">
                      {line.content}
                    </span>
                  </div>
                );
              }

              return (
                <p
                  key={i}
                  className="px-1 text-xs leading-relaxed text-muted-foreground"
                >
                  {line.content}
                </p>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
