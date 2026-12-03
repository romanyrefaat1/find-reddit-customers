"use client";

import { useMemo } from "react";
import { AlertTriangle, Download, FileText, Printer } from "lucide-react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

interface ResearchReportProps {
  markdown: string | null;
  runId: string;
  onDownloadMarkdown: () => void;
}

interface TocHeading {
  id: string;
  text: string;
  level: number;
}

function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-");
}

function extractHeadings(markdown: string): TocHeading[] {
  const headings: TocHeading[] = [];
  const lines = markdown.split("\n");
  for (const line of lines) {
    const match = /^(#{1,3})\s+(.+)$/.exec(line.trim());
    if (match) {
      const level = match[1].length;
      const text = match[2].replace(/[`*_]/g, "").trim();
      headings.push({ id: slugify(text), text, level });
    }
  }
  return headings;
}

export function ResearchReport({
  markdown,
  onDownloadMarkdown,
}: ResearchReportProps) {
  const headings = useMemo(
    () => (markdown ? extractHeadings(markdown) : []),
    [markdown]
  );

  if (!markdown || !markdown.trim()) {
    return (
      <Alert variant="warning">
        <AlertTriangle className="h-4 w-4" />
        <AlertTitle>Research report (results.md) is unavailable</AlertTitle>
        <AlertDescription>
          No Markdown research report was returned for this run.
        </AlertDescription>
      </Alert>
    );
  }

  const showToc = headings.length >= 3;

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      {showToc && (
        <aside className="no-print lg:col-span-3">
          <div className="sticky top-20 rounded-lg border border-border bg-surface p-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Contents
            </p>
            <nav aria-label="Report sections" className="mt-3 space-y-1.5">
              {headings.map((h, i) => (
                <a
                  key={`${h.id}-${i}`}
                  href={`#${h.id}`}
                  className="block truncate text-xs text-muted-foreground transition-colors hover:text-primary"
                  style={{ paddingLeft: `${(h.level - 1) * 10}px` }}
                >
                  {h.text}
                </a>
              ))}
            </nav>
          </div>
        </aside>
      )}

      <div className={showToc ? "lg:col-span-9" : "lg:col-span-12"}>
        <Card className="print-only-prose">
          <div className="no-print flex flex-wrap items-center justify-between gap-2 border-b border-border px-6 py-3.5">
            <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
              <FileText className="h-4 w-4 text-primary" />
              <span>results.md</span>
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => window.print()}
              >
                <Printer className="h-3.5 w-3.5" />
                Print
              </Button>
              <Button variant="outline" size="sm" onClick={onDownloadMarkdown}>
                <Download className="h-3.5 w-3.5" />
                Download Markdown
              </Button>
            </div>
          </div>

          <CardContent className="p-6 sm:p-8">
            <article className="prose prose-sm sm:prose-base max-w-none text-foreground prose-headings:scroll-mt-20 prose-headings:font-semibold prose-headings:tracking-tight prose-headings:text-foreground prose-p:leading-relaxed prose-p:text-foreground/90 prose-a:text-primary prose-a:no-underline hover:prose-a:underline prose-blockquote:border-l-primary prose-blockquote:bg-surface-subtle/50 prose-blockquote:py-1 prose-blockquote:px-4 prose-blockquote:rounded-r-md prose-code:rounded prose-code:bg-surface-subtle prose-code:px-1.5 prose-code:py-0.5 prose-code:font-mono prose-code:text-xs prose-table:border prose-table:border-border prose-th:bg-surface-subtle/70 prose-th:px-3 prose-th:py-2 prose-td:px-3 prose-td:py-2 prose-td:border-t prose-td:border-border">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                rehypePlugins={[rehypeSanitize]}
                components={{
                  h1: ({ children, ...props }) => {
                    const text = String(children);
                    return (
                      <h1 id={slugify(text)} {...props}>
                        {children}
                      </h1>
                    );
                  },
                  h2: ({ children, ...props }) => {
                    const text = String(children);
                    return (
                      <h2 id={slugify(text)} {...props}>
                        {children}
                      </h2>
                    );
                  },
                  h3: ({ children, ...props }) => {
                    const text = String(children);
                    return (
                      <h3 id={slugify(text)} {...props}>
                        {children}
                      </h3>
                    );
                  },
                }}
              >
                {markdown}
              </ReactMarkdown>
            </article>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
